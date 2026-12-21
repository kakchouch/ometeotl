"""Projection layer built from actions, perceptions, and resources.

Projection is a domain construct that derives explicit assumption sets from an
action considered under one actor-specific perception and a set of available
resources. Strategy nodes can later be built from these assumptions, but that
second-order strategizing does not belong here.
"""

from __future__ import annotations

import copy
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

from .actions import Action
from .actors import component_path_exists
from .base import (
    JsonMap,
    ObjectId,
    _canonical_json_map,
    _deep_plain_copy,
    _dict_from_data,
    _nested_list_from_data,
    _normalize_optional_bool,
    _require_mapping_payload,
    _require_non_empty,
    _require_non_null_string,
    _require_payload_strings,
    _str_from_data,
)
from .effects import (
    DELTA_COMPONENT_LINK_ADD,
    DELTA_COMPONENT_LINK_REMOVE,
    DELTA_SPACE_RELATION_ADD,
    STATE_CHANGES_EFFECT_TYPE,
    EffectDelta,
    EffectPlan,
    apply_effect_plan,
    created_spaces,
    effect_membership_role,
    is_stock_resource_object,
    plan_action_effects,
    space_relation_of,
)
from .perception import (
    PerceivedComponentLink,
    PerceivedMembership,
    PerceivedRelation,
    PerceivedSpace,
    Perception,
    _validate_epistemic_status,
)
from .resources import Resource
from .space_relations import (
    RelationKeyIndex,
    checked_space_relation,
    space_relation_key,
)
from .spaces import SpaceObjectMembership

VALID_ACTION_PROJECTION_STATUSES: frozenset[str] = frozenset(
    {"blocked", "partial", "projected"}
)

VALID_PROJECTED_PERCEPTION_CHANGE_TYPES: frozenset[str] = frozenset(
    {
        "state_changes",
        "resource_consume",
        "resource_produce",
        "resource_transfer",
        "object_added",
        "object_removed",
        "component_added",
        "component_removed",
        "space_added",
        "space_relation_added",
        "space_relation_removed",
    }
)


def _evaluate_projection_requirements(
    action: Action,
    perception: Perception,
    *,
    resource_index: Mapping[str, Resource],
) -> dict[str, Any]:
    """Evaluate baseline projection assumptions and status inputs.

    Whether a consumed or transferred resource is where the effect takes it
    from is read from the effect plan (F-40), so this check and the projected
    change resolve the same source space, role and stock mode. Effects that
    cannot be planned (a malformed ``object_state_updates``) add an
    unsatisfied ``effect_declaration`` assumption and are reported as
    ``plan_error``.
    """
    plan_error: Optional[str] = None
    try:
        plans = _plan_against_perception(action, perception, resource_index)
    except (TypeError, ValueError) as exc:
        plans = ()
        plan_error = str(exc)
    plans_by_index = {
        plan.effect_index: plan for plan in plans if plan.effect_index is not None
    }
    actor_match = action.actor_id == perception.actor_id

    assumption_payloads: list[dict[str, Any]] = [
        {
            "assumption_id": f"{action.id}:actor_binding",
            "assumption_type": "actor_binding",
            "description": "Action actor matches projection perception actor.",
            "subject_id": action.actor_id,
            "satisfied": actor_match,
            "rationale": (
                "Projection is actor-consistent."
                if actor_match
                else "Action actor and perception actor differ."
            ),
        },
        {
            "assumption_id": f"{action.id}:source_context",
            "assumption_type": "perception_context",
            "description": (
                "Projection is built from a perception context rather than world truth."
            ),
            "subject_id": perception.id,
            "satisfied": True,
            "rationale": "Perception is the explicit input basis for this projection.",
            "metadata": {"source_id": perception.source_id},
        },
        {
            "assumption_id": f"{action.id}:space_binding",
            "assumption_type": "space_binding",
            "description": "Action remains bound to its declared space during projection.",
            "subject_id": action.space_id,
            "satisfied": None,
            "rationale": (
                "Spatial feasibility resolution is deferred to later "
                "validation/projection stages."
            ),
        },
    ]

    missing_required_resources = False
    for idx, effect in enumerate(action.resource_effects):
        effect_requires_resource = effect.effect_type in {
            "consume",
            "transfer",
        }
        resource_available = effect.resource_id in resource_index
        if effect_requires_resource and resource_available and idx in plans_by_index:
            resource_available = _source_holds_resource(
                perception, effect, plans_by_index[idx]
            )
        if effect_requires_resource and not resource_available:
            missing_required_resources = True
        assumption_payloads.append(
            {
                "assumption_id": (
                    f"{action.id}:effect:{idx}:{effect.resource_id}:{effect.effect_type}"
                ),
                "assumption_type": "resource_effect",
                "description": (
                    "Action resource effect is projected against the supplied "
                    "resource set."
                ),
                "subject_id": effect.resource_id,
                "satisfied": (resource_available if effect_requires_resource else None),
                "rationale": (
                    "Required resource is present in the supplied projection set."
                    if effect_requires_resource and resource_available
                    else (
                        "Required resource is missing from the supplied projection set."
                        if effect_requires_resource
                        else (
                            "Produced resources do not require prior availability "
                            "in this projection layer."
                        )
                    )
                ),
                "metadata": {
                    "effect_type": effect.effect_type,
                    "quantity": effect.quantity,
                    "source_id": effect.source_id,
                    "target_id": effect.target_id,
                },
            }
        )

    for idx, prerequisite in enumerate(action.prerequisites):
        assumption_payloads.append(
            {
                "assumption_id": (
                    f"{action.id}:prerequisite:{idx}:{prerequisite.prerequisite_type}:"
                    f"{prerequisite.field_name}"
                ),
                "assumption_type": "prerequisite",
                "description": (
                    "Action prerequisite must be resolved by a later validation "
                    "or inference step."
                ),
                "subject_id": prerequisite.field_name,
                "satisfied": None,
                "rationale": (
                    "This projection layer records prerequisites but does not resolve "
                    "them generically."
                ),
                "metadata": {
                    "prerequisite_type": prerequisite.prerequisite_type,
                    "required_value": prerequisite.required_value,
                },
            }
        )

    assumption_payloads.extend(_component_link_assumptions(action, plans))
    assumption_payloads.extend(_space_relation_assumptions(action, plans, perception))

    if plan_error is not None:
        assumption_payloads.append(
            {
                "assumption_id": f"{action.id}:effect_declaration",
                "assumption_type": "effect_declaration",
                "description": "Action effects are declared in a plannable form.",
                "subject_id": action.id,
                "satisfied": False,
                "rationale": plan_error,
            }
        )

    return {
        "actor_match": actor_match,
        "missing_required_resources": missing_required_resources,
        "plan_error": plan_error,
        "assumption_payloads": assumption_payloads,
    }


def _component_link_assumptions(
    action: Action, plans: Iterable[EffectPlan]
) -> list[dict[str, Any]]:
    """One unresolved assumption per component link the action declares.

    The transition refuses a link whose composite is not an actor, and an
    addition whose component is not an actor or whose composite is not in
    ``composite`` mode (A-7). A perception holds no actors, so the projection
    cannot tell: the rule is left to the step, and said so.
    """
    assumptions = []
    for plan in plans:
        for delta in plan.deltas:
            if delta.kind not in (
                DELTA_COMPONENT_LINK_ADD,
                DELTA_COMPONENT_LINK_REMOVE,
            ):
                continue
            composite_id, component_id = str(delta.resource_id), str(delta.related_id)
            assumptions.append(
                {
                    "assumption_id": (
                        f"{action.id}:{delta.kind}:{composite_id}->{component_id}"
                    ),
                    "assumption_type": "component_link",
                    "description": (
                        "Both ends are actors and the composite takes components."
                        if delta.kind == DELTA_COMPONENT_LINK_ADD
                        else "The composite is an actor."
                    ),
                    "subject_id": composite_id,
                    "satisfied": None,
                    "rationale": (
                        "A perception holds no actors: the composition rules are "
                        "checked when the step applies the link."
                    ),
                    "metadata": {
                        "composite_id": composite_id,
                        "component_id": component_id,
                        "delta_kind": delta.kind,
                    },
                }
            )
    return assumptions


def _space_relation_assumptions(
    action: Action, plans: Sequence[EffectPlan], perception: Perception
) -> list[dict[str, Any]]:
    """One unresolved assumption per added space relation the perception
    cannot check: one of its spaces is neither perceived nor created.

    The transition adds a relation only between spaces the world holds or
    the action creates; a space the actor does not perceive may or may not
    exist, so the rule is left to the step, and said so.
    """
    created = created_spaces(plans)
    assumptions = []
    for plan in plans:
        for delta in plan.deltas:
            if delta.kind != DELTA_SPACE_RELATION_ADD:
                continue
            unknown = sorted(
                space_id
                for space_id in {str(delta.resource_id), str(delta.related_id)}
                if space_id not in created
                and space_id not in perception.perceived_spaces
            )
            if not unknown:
                continue
            relation = space_relation_of(delta)
            assumptions.append(
                {
                    "assumption_id": (
                        f"{action.id}:{delta.kind}:{relation.source_space_id}->"
                        f"{relation.target_space_id}:{relation.relation_type}"
                    ),
                    "assumption_type": "space_relation",
                    "description": "Both spaces of the relation exist.",
                    "subject_id": relation.source_space_id,
                    "satisfied": None,
                    "rationale": (
                        f"The perception holds no space {', '.join(unknown)}: the "
                        "transition checks the spaces when the step applies."
                    ),
                    "metadata": {
                        "relation": relation.to_dict(),
                        "unperceived_space_ids": unknown,
                    },
                }
            )
    return assumptions


def _plan_against_perception(
    action: Action,
    perception: Perception,
    resource_index: Mapping[str, Resource],
) -> tuple[EffectPlan, ...]:
    """Plan the action's effects against what the perception knows."""

    return plan_action_effects(
        action,
        known_space_ids=perception.perceived_spaces,
        is_stock_resource=lambda resource_id: is_stock_resource_object(
            resource_index.get(resource_id)
        ),
    )


def _source_holds_resource(
    perception: Perception, effect: Any, plan: EffectPlan
) -> bool:
    """Whether the effect's source, as its plan resolves it, holds the resource.

    A stock is drawn from its quantity, not from a membership. Otherwise the
    perceived source space must hold a membership of the role the effect
    moves; an unknown source holds nothing.
    """
    if plan.is_stock:
        return True
    if plan.source_space_id is None:
        return False
    return any(
        pm.membership.object_id == effect.resource_id
        and pm.membership.space_id == plan.source_space_id
        and pm.membership.role == effect_membership_role(effect)
        for pm in perception.perceived_memberships
    )


def _validate_action_projection_status(status: str) -> None:
    if status not in VALID_ACTION_PROJECTION_STATUSES:
        raise ValueError(
            f"Invalid action projection status: '{status}'. "
            f"Must be one of {sorted(VALID_ACTION_PROJECTION_STATUSES)}."
        )


def _mark_perception_as_projected(
    perception: Perception,
) -> None:
    for perceived_space in perception.perceived_spaces.values():
        perceived_space.epistemic_status = "projected"
    for perceived_membership in perception.perceived_memberships:
        perceived_membership.epistemic_status = "projected"
    for perceived_relation in perception.perceived_relations:
        perceived_relation.epistemic_status = "projected"
    for perceived_component_link in perception.perceived_component_links:
        perceived_component_link.epistemic_status = "projected"


def _remove_perceived_memberships(
    perception: Perception,
    *,
    object_id: ObjectId,
    space_id: ObjectId,
    role: str = "occupies",
) -> int:
    original_count = len(perception.perceived_memberships)
    perception.perceived_memberships = [
        perceived_membership
        for perceived_membership in perception.perceived_memberships
        if not (
            perceived_membership.membership.object_id == object_id
            and perceived_membership.membership.space_id == space_id
            and perceived_membership.membership.role == role
        )
    ]
    return original_count - len(perception.perceived_memberships)


def _has_perceived_membership(
    perception: Perception,
    *,
    object_id: ObjectId,
    space_id: ObjectId,
    role: str,
) -> bool:
    return any(
        perceived_membership.membership.object_id == object_id
        and perceived_membership.membership.space_id == space_id
        and perceived_membership.membership.role == role
        for perceived_membership in perception.perceived_memberships
    )


def _append_projected_membership(
    perception: Perception,
    *,
    object_id: ObjectId,
    space_id: ObjectId,
    generating_action_id: ObjectId,
    role: str = "occupies",
) -> bool:
    if _has_perceived_membership(
        perception,
        object_id=object_id,
        space_id=space_id,
        role=role,
    ):
        return False

    perception.perceived_memberships.append(
        PerceivedMembership(
            membership=SpaceObjectMembership(
                object_id=object_id,
                space_id=space_id,
                role=role,
                metadata={"projected_by_action_id": generating_action_id},
            ),
            epistemic_status="projected",
            noise_metadata={"projection_action_id": generating_action_id},
        )
    )
    return True


def _append_projected_component_link(
    perception: Perception,
    *,
    composite_id: ObjectId,
    component_id: ObjectId,
    generating_action_id: ObjectId,
) -> bool:
    """Append a projected component link to the perception.

    Returns True if the link was added, False if it already exists.
    """
    # Check if link already exists
    for link in perception.perceived_component_links:
        if link.composite_id == composite_id and link.component_id == component_id:
            return False

    link_id = f"{generating_action_id}:{composite_id}->{component_id}"
    perception.perceived_component_links.append(
        PerceivedComponentLink(
            link_id=link_id,
            composite_id=composite_id,
            component_id=component_id,
            epistemic_status="projected",
            noise_metadata={"projection_action_id": generating_action_id},
        )
    )
    return True


def _remove_projected_component_link(
    perception: Perception,
    *,
    composite_id: ObjectId,
    component_id: ObjectId,
) -> int:
    """Remove component links from a perception.

    Returns the number of links removed.
    """
    original_count = len(perception.perceived_component_links)
    perception.perceived_component_links = [
        link
        for link in perception.perceived_component_links
        if not (link.composite_id == composite_id and link.component_id == component_id)
    ]
    return original_count - len(perception.perceived_component_links)


def _projected_perception_id(perception: Perception, action: Action) -> str:
    return f"projection-{perception.id}-{action.id}"


@dataclass
class ProjectionAssumption:
    """One explicit assumption extracted during action projection."""

    assumption_id: str
    assumption_type: str
    description: str
    subject_id: Optional[ObjectId] = None
    epistemic_status: str = "projected"
    satisfied: Optional[bool] = None
    rationale: str = ""
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(
            self,
            ("assumption_id", "assumption_type", "description"),
            ("epistemic_status", "rationale"),
        )
        _require_non_empty(
            self.assumption_id,
            "ProjectionAssumption assumption_id cannot be empty",
        )
        _require_non_empty(
            self.assumption_type,
            "ProjectionAssumption assumption_type cannot be empty",
        )
        _require_non_empty(
            self.description,
            "ProjectionAssumption description cannot be empty",
        )
        _validate_epistemic_status(self.epistemic_status)

    def to_dict(self) -> JsonMap:
        """Serialize the assumption in canonical form."""
        return {
            "assumption_id": self.assumption_id,
            "assumption_type": self.assumption_type,
            "description": self.description,
            "subject_id": self.subject_id,
            "epistemic_status": self.epistemic_status,
            "satisfied": self.satisfied,
            "rationale": self.rationale,
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ProjectionAssumption":
        """Reconstruct an assumption from serialized data."""
        return cls(
            assumption_id=_require_non_null_string(data, "assumption_id"),
            assumption_type=_require_non_null_string(data, "assumption_type"),
            description=_require_non_null_string(data, "description"),
            subject_id=(str(data["subject_id"]) if data.get("subject_id") else None),
            epistemic_status=_str_from_data(data, "epistemic_status", "projected"),
            satisfied=_normalize_optional_bool(
                data.get("satisfied"),
                field_name="ProjectionAssumption.satisfied",
            ),
            rationale=_str_from_data(data, "rationale", ""),
            metadata=_dict_from_data(data, "metadata"),
        )


@dataclass
class ProjectedPerceptionChange:
    """One explicit change applied while projecting a successor perception."""

    change_id: str
    change_type: str
    subject_id: Optional[ObjectId] = None
    space_id: Optional[ObjectId] = None
    applied: Optional[bool] = None
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, ("change_id", "change_type"))
        _require_non_empty(
            self.change_id,
            "ProjectedPerceptionChange change_id cannot be empty",
        )
        _require_non_empty(
            self.change_type,
            "ProjectedPerceptionChange change_type cannot be empty",
        )

    def to_dict(self) -> JsonMap:
        return {
            "change_id": self.change_id,
            "change_type": self.change_type,
            "subject_id": self.subject_id,
            "space_id": self.space_id,
            "applied": self.applied,
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ProjectedPerceptionChange":
        return cls(
            change_id=_require_non_null_string(data, "change_id"),
            change_type=_require_non_null_string(data, "change_type"),
            subject_id=(str(data["subject_id"]) if data.get("subject_id") else None),
            space_id=(str(data["space_id"]) if data.get("space_id") else None),
            applied=_normalize_optional_bool(
                data.get("applied"),
                field_name="ProjectedPerceptionChange.applied",
            ),
            metadata=_dict_from_data(data, "metadata"),
        )


@dataclass
class ProjectedPerceptionState:
    """Projected successor perception derived from an action outcome."""

    source_perception_id: ObjectId
    generating_action_id: ObjectId
    perception: Perception
    changes: list[ProjectedPerceptionChange] = field(default_factory=list)
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, ("source_perception_id", "generating_action_id"))
        _require_non_empty(
            self.source_perception_id,
            "ProjectedPerceptionState source_perception_id cannot be empty",
        )
        _require_non_empty(
            self.generating_action_id,
            "ProjectedPerceptionState generating_action_id cannot be empty",
        )
        _require_non_empty(
            self.perception.actor_id,
            "ProjectedPerceptionState perception actor_id is invalid",
        )

    def to_dict(self) -> JsonMap:
        return {
            "source_perception_id": self.source_perception_id,
            "generating_action_id": self.generating_action_id,
            "perception": self.perception.to_dict(),
            "changes": [
                change.to_dict()
                for change in sorted(
                    self.changes,
                    key=lambda change: change.change_id,
                )
            ],
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ProjectedPerceptionState":
        perception_payload = _require_mapping_payload(data).get("perception")
        if not isinstance(perception_payload, Mapping):
            raise ValueError("ProjectedPerceptionState perception must be a mapping")
        return cls(
            source_perception_id=_require_non_null_string(data, "source_perception_id"),
            generating_action_id=_require_non_null_string(data, "generating_action_id"),
            perception=Perception.from_dict(perception_payload),
            changes=[
                ProjectedPerceptionChange.from_dict(raw_change)
                for raw_change in _nested_list_from_data(data, "changes")
            ],
            metadata=_dict_from_data(data, "metadata"),
        )


def _apply_projected_stock_delta(
    perception: Perception,
    resource_id: ObjectId,
    delta: float,
) -> None:
    """Accumulate a signed quantity for a stock resource in the projection."""
    stock_deltas = dict(perception.context.get("projected_stock_deltas") or {})
    stock_deltas[resource_id] = float(stock_deltas.get(resource_id) or 0) + delta
    perception.context["projected_stock_deltas"] = _canonical_json_map(stock_deltas)


def _perceived_relation_key(perceived: PerceivedRelation) -> tuple[str, str, str]:
    """The canonical key of a perceived relation.

    A perception built by hand, by generation or from a payload may hold a
    symmetric relation in either direction; a delta names it canonically.
    """
    return space_relation_key(perceived.relation.canonicalize())


class _PerceptionDeltaApplier:
    """Applies effect deltas to a projected perception (the subjective target).

    A created object and a component link are reported one by one in
    ``changes``: the perception cannot hold an object, so its creation is
    reported as not projected, never dropped (F-40).
    """

    def __init__(self, perception: Perception, action: Action) -> None:
        self._perception = perception
        self._action = action
        self.changes: list[ProjectedPerceptionChange] = []
        # Built on the first relation delta, then kept current: one pass over
        # the perceived relations per action, not one per relation.
        self._relation_index: Optional[RelationKeyIndex] = None

    def remove_membership(self, delta: EffectDelta) -> int:
        """Remove the perceived memberships the delta names."""
        return _remove_perceived_memberships(
            self._perception,
            object_id=delta.resource_id,
            space_id=delta.space_id,
            role=delta.role,
        )

    def add_membership(self, delta: EffectDelta) -> bool:
        """Append the projected membership the delta names."""
        return _append_projected_membership(
            self._perception,
            object_id=delta.resource_id,
            space_id=delta.space_id,
            generating_action_id=self._action.id,
            role=delta.role,
        )

    def apply_stock_delta(self, delta: EffectDelta) -> None:
        """Accumulate the stock delta in the projected context."""
        _apply_projected_stock_delta(
            self._perception, delta.resource_id, delta.quantity
        )

    def update_context(self, delta: EffectDelta) -> None:
        """Merge the delta updates into the projected context."""
        # The perception gets its own copy: two targets never share a value.
        self._perception.context.update(
            _deep_plain_copy(dict(delta.updates), "context_updates")
        )

    def update_object_state(self, delta: EffectDelta) -> None:
        """Carry the state write in the projected context, as stocks are.

        A perception holds no object states: the projected values go under
        ``projected_object_state``, keyed by object id, then by state key.
        """
        current = self._perception.context.get("projected_object_state")
        projected = (
            _deep_plain_copy(dict(current), "projected_object_state")
            if isinstance(current, Mapping)
            else {}
        )
        entry = projected.get(str(delta.resource_id))
        if not isinstance(entry, dict):
            entry = projected[str(delta.resource_id)] = {}
        entry.update(_deep_plain_copy(dict(delta.updates), "object_state_updates"))
        self._perception.context["projected_object_state"] = _canonical_json_map(
            projected
        )

    def create_object(self, delta: EffectDelta) -> bool:
        """Report the creation as not projected: a perception holds no object."""
        object_id = str(delta.resource_id)
        self.changes.append(
            ProjectedPerceptionChange(
                change_id=f"{self._action.id}:object_added:{object_id}",
                change_type="object_added",
                subject_id=object_id,
                applied=False,
                metadata={
                    "reason": "a perception holds no objects: the creation is "
                    "not projected; its memberships and component links are"
                },
            )
        )
        return False

    def remove_component_link(self, delta: EffectDelta) -> int:
        """Remove the perceived link and report it."""
        removed = _remove_projected_component_link(
            self._perception,
            composite_id=str(delta.resource_id),
            component_id=str(delta.related_id),
        )
        self._report_link("component_removed", delta, removed > 0)
        return removed

    def create_space(self, delta: EffectDelta) -> bool:
        """Carry the created space as a projected perceived space.

        A perception that already holds a space under that id keeps it: the
        creation is reported as not projected.
        """
        space_id = str(delta.resource_id)
        added = space_id not in self._perception.perceived_spaces
        if added:
            self._perception.perceived_spaces[space_id] = PerceivedSpace(
                space=copy.deepcopy(delta.created),
                epistemic_status="projected",
                noise_metadata={"projection_action_id": self._action.id},
            )
        self.changes.append(
            ProjectedPerceptionChange(
                change_id=f"{self._action.id}:space_added:{space_id}",
                change_type="space_added",
                subject_id=space_id,
                space_id=space_id,
                applied=added,
                metadata=(
                    {}
                    if added
                    else {"reason": "the perception already holds this space id"}
                ),
            )
        )
        return added

    def _perceived_relations(self) -> RelationKeyIndex:
        if self._relation_index is None:
            self._relation_index = RelationKeyIndex(
                _perceived_relation_key(perceived)
                for perceived in self._perception.perceived_relations
            )
        return self._relation_index

    def remove_space_relation(self, delta: EffectDelta) -> int:
        """Remove the perceived relation and report it."""
        key = space_relation_key(space_relation_of(delta))
        kept = [
            perceived
            for perceived in self._perception.perceived_relations
            if _perceived_relation_key(perceived) != key
        ]
        removed = len(self._perception.perceived_relations) - len(kept)
        self._perception.perceived_relations = kept
        self._perceived_relations().discard(key)
        self._report_relation("space_relation_removed", delta, removed > 0)
        return removed

    def add_space_relation(self, delta: EffectDelta) -> bool:
        """Append the projected relation and report it.

        The rules of its type are checked against the perceived relations,
        with the rule function the world's graph uses: a relation the
        transition would refuse is not projected.
        """
        relation = space_relation_of(delta)
        known = self._perceived_relations()
        if space_relation_key(relation) in known.keys:
            self._report_relation("space_relation_added", delta, False)
            return False
        try:
            checked_space_relation(
                relation, known.keys, known.successors, known.predecessors
            )
        except ValueError as exc:
            self._report_relation("space_relation_added", delta, False, str(exc))
            return False
        self._perception.perceived_relations.append(
            PerceivedRelation(
                relation=relation,
                epistemic_status="projected",
                noise_metadata={"projection_action_id": self._action.id},
            )
        )
        known.add(space_relation_key(relation))
        self._report_relation("space_relation_added", delta, True)
        return True

    def _report_relation(
        self,
        change_type: str,
        delta: EffectDelta,
        applied: bool,
        reason: Optional[str] = None,
    ) -> None:
        relation = space_relation_of(delta)
        metadata: JsonMap = {"relation": relation.to_dict()}
        if reason is not None:
            metadata["reason"] = reason
        self.changes.append(
            ProjectedPerceptionChange(
                change_id=(
                    f"{self._action.id}:{change_type}:{relation.source_space_id}->"
                    f"{relation.target_space_id}:{relation.relation_type}"
                ),
                change_type=change_type,
                subject_id=relation.source_space_id,
                space_id=relation.target_space_id,
                applied=applied,
                metadata=metadata,
            )
        )

    def _perceived_components(self, object_id: ObjectId) -> list[ObjectId]:
        return [
            link.component_id
            for link in self._perception.perceived_component_links
            if link.composite_id == object_id
        ]

    def add_component_link(self, delta: EffectDelta) -> bool:
        """Append the projected link and report it.

        A link that closes a cycle of the perceived links is not projected:
        the transition would refuse it (A-7). The other composition rules
        need actors, which a perception does not hold; they are an
        assumption of the projection.
        """
        composite_id, component_id = str(delta.resource_id), str(delta.related_id)
        if component_path_exists(
            component_id, composite_id, self._perceived_components
        ):
            self._report_link(
                "component_added",
                delta,
                False,
                reason="it would close a cycle of the perceived component links",
            )
            return False
        added = _append_projected_component_link(
            self._perception,
            composite_id=str(delta.resource_id),
            component_id=str(delta.related_id),
            generating_action_id=self._action.id,
        )
        self._report_link("component_added", delta, added)
        return added

    def _report_link(
        self,
        change_type: str,
        delta: EffectDelta,
        applied: bool,
        reason: Optional[str] = None,
    ) -> None:
        composite_id, component_id = str(delta.resource_id), str(delta.related_id)
        metadata: JsonMap = {"composite_id": composite_id, "component_id": component_id}
        if reason is not None:
            metadata["reason"] = reason
        self.changes.append(
            ProjectedPerceptionChange(
                change_id=(
                    f"{self._action.id}:{change_type}:{composite_id}->{component_id}"
                ),
                change_type=change_type,
                subject_id=composite_id,
                applied=applied,
                metadata=metadata,
            )
        )


def _build_projected_perception_state(
    action: Action,
    perception: Perception,
    resource_index: Optional[Mapping[str, "Resource"]] = None,
) -> ProjectedPerceptionState:
    projected_perception = copy.deepcopy(perception)
    projected_perception.id = _projected_perception_id(perception, action)
    _mark_perception_as_projected(projected_perception)

    provenance = dict(projected_perception.provenance)
    provenance.update(
        {
            "projection_basis": "perception",
            "source_perception_id": perception.id,
            "generating_action_id": action.id,
        }
    )
    projected_perception.provenance = _canonical_json_map(provenance)

    applier = _PerceptionDeltaApplier(projected_perception, action)
    changes: list[ProjectedPerceptionChange] = []
    for plan in _plan_against_perception(action, perception, resource_index or {}):
        if plan.effect_type == STATE_CHANGES_EFFECT_TYPE:
            projected_state_changes = dict(
                projected_perception.context.get("projected_state_changes") or {}
            )
            projected_state_changes[action.id] = dict(action.state_changes)
            projected_perception.context["projected_state_changes"] = (
                _canonical_json_map(projected_state_changes)
            )
            outcome = apply_effect_plan(plan, applier)
            changes.append(
                ProjectedPerceptionChange(
                    change_id=f"{action.id}:state_changes",
                    change_type="state_changes",
                    subject_id=action.id,
                    applied=outcome.applied,
                    metadata={"state_changes": dict(action.state_changes)},
                )
            )
            continue

        outcome = apply_effect_plan(plan, applier)
        changes.append(
            ProjectedPerceptionChange(
                # The effect index keeps ids unique when one action carries
                # several effects of the same type on the same resource.
                change_id=(
                    f"{action.id}:resource_effect:{plan.effect_index}:"
                    f"{plan.resource_id}:{plan.effect_type}"
                ),
                change_type=f"resource_{plan.effect_type}",
                subject_id=plan.resource_id,
                space_id=outcome.space_id,
                applied=outcome.applied,
                metadata=outcome.metadata,
            )
        )

    changes.extend(applier.changes)
    return ProjectedPerceptionState(
        source_perception_id=perception.id,
        generating_action_id=action.id,
        perception=projected_perception,
        changes=changes,
        metadata={"projection_basis": "perception"},
    )


@dataclass
class ActionProjection:
    """Projection result for one action under one perception and resource set."""

    action_id: ObjectId
    actor_id: ObjectId
    source_perception_id: ObjectId
    source_id: ObjectId
    status: str = "projected"
    resource_ids: list[ObjectId] = field(default_factory=list)
    assumptions: list[ProjectionAssumption] = field(default_factory=list)
    projected_state: Optional[ProjectedPerceptionState] = None
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(
            self,
            ("action_id", "actor_id", "source_perception_id", "source_id"),
            ("status",),
        )
        _require_non_empty(
            self.action_id,
            "ActionProjection action_id cannot be empty",
        )
        _require_non_empty(
            self.actor_id,
            "ActionProjection actor_id cannot be empty",
        )
        _require_non_empty(
            self.source_perception_id,
            "ActionProjection source_perception_id cannot be empty",
        )
        _require_non_empty(
            self.source_id,
            "ActionProjection source_id cannot be empty",
        )
        _validate_action_projection_status(self.status)

    def to_dict(self) -> JsonMap:
        """Serialize the action projection in canonical form."""
        return {
            "action_id": self.action_id,
            "actor_id": self.actor_id,
            "source_perception_id": self.source_perception_id,
            "source_id": self.source_id,
            "status": self.status,
            "resource_ids": sorted(self.resource_ids),
            "assumptions": [
                assumption.to_dict()
                for assumption in sorted(
                    self.assumptions,
                    key=lambda assumption: assumption.assumption_id,
                )
            ],
            "projected_state": (
                self.projected_state.to_dict()
                if self.projected_state is not None
                else None
            ),
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ActionProjection":
        """Reconstruct an action projection from serialized data."""
        return cls(
            action_id=_require_non_null_string(data, "action_id"),
            actor_id=_require_non_null_string(data, "actor_id"),
            source_perception_id=_require_non_null_string(data, "source_perception_id"),
            source_id=_require_non_null_string(data, "source_id"),
            status=_str_from_data(data, "status", "projected"),
            resource_ids=[
                str(item) for item in _nested_list_from_data(data, "resource_ids")
            ],
            assumptions=[
                ProjectionAssumption.from_dict(raw_assumption)
                for raw_assumption in _nested_list_from_data(data, "assumptions")
            ],
            projected_state=(
                ProjectedPerceptionState.from_dict(data["projected_state"])
                if data.get("projected_state") is not None
                else None
            ),
            metadata=_dict_from_data(data, "metadata"),
        )


@dataclass
class ProjectionBatch:
    """Deterministic batch of action projections for one perception context."""

    actor_id: ObjectId
    source_perception_id: ObjectId
    source_id: ObjectId
    projections: list[ActionProjection] = field(default_factory=list)
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(
            self, ("actor_id", "source_perception_id", "source_id")
        )
        _require_non_empty(
            self.actor_id,
            "ProjectionBatch actor_id cannot be empty",
        )
        _require_non_empty(
            self.source_perception_id,
            "ProjectionBatch source_perception_id cannot be empty",
        )
        _require_non_empty(
            self.source_id,
            "ProjectionBatch source_id cannot be empty",
        )

    def to_dict(self) -> JsonMap:
        """Serialize the batch in canonical form."""
        return {
            "actor_id": self.actor_id,
            "source_perception_id": self.source_perception_id,
            "source_id": self.source_id,
            "projections": [
                projection.to_dict()
                for projection in sorted(
                    self.projections,
                    key=lambda projection: projection.action_id,
                )
            ],
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ProjectionBatch":
        """Reconstruct a projection batch from serialized data."""
        return cls(
            actor_id=_require_non_null_string(data, "actor_id"),
            source_perception_id=_require_non_null_string(data, "source_perception_id"),
            source_id=_require_non_null_string(data, "source_id"),
            projections=[
                ActionProjection.from_dict(raw_projection)
                for raw_projection in _nested_list_from_data(data, "projections")
            ],
            metadata=_dict_from_data(data, "metadata"),
        )


class ProjectionTool(ABC):
    """Contract for deriving assumptions from actions and perceptions."""

    @abstractmethod
    def project_action(
        self,
        action: Action,
        perception: Perception,
        *,
        resources: Iterable[Resource] = (),
    ) -> ActionProjection:
        """Project one action into an explicit assumption set."""

    def project_actions(
        self,
        actions: Iterable[Action],
        perception: Perception,
        *,
        resources: Iterable[Resource] = (),
    ) -> ProjectionBatch:
        """Project multiple actions in a deterministic batch."""
        resource_list = list(resources)
        projections = [
            self.project_action(action, perception, resources=resource_list)
            for action in sorted(actions, key=lambda action: action.id)
        ]
        return ProjectionBatch(
            actor_id=perception.actor_id,
            source_perception_id=perception.id,
            source_id=perception.source_id,
            projections=projections,
            metadata={"projection_basis": "perception"},
        )


class DefaultProjectionTool(ProjectionTool):
    """Minimal projection tool based on action, perception, and resource inputs.

    This default tool does not execute actions and does not build strategy nodes.
    It only externalizes the assumptions that a later strategy-building step may
    consume.
    """

    def project_action(
        self,
        action: Action,
        perception: Perception,
        *,
        resources: Iterable[Resource] = (),
    ) -> ActionProjection:
        """Project one action against the perception.

        ``blocked`` (no projected state) when the action is another actor's,
        or when its effects cannot be planned: a malformed
        ``object_state_updates`` is reported by an unsatisfied
        ``effect_declaration`` assumption, not raised, so one bad action does
        not stop a batch.
        """
        resource_index = {resource.id: resource for resource in resources}
        evaluation = _evaluate_projection_requirements(
            action,
            perception,
            resource_index=resource_index,
        )
        assumptions = [
            ProjectionAssumption.from_dict(payload)
            for payload in evaluation["assumption_payloads"]
        ]

        status = "projected"
        if not evaluation["actor_match"] or evaluation["plan_error"] is not None:
            status = "blocked"
        elif evaluation["missing_required_resources"]:
            status = "partial"

        projected_state = None
        if status != "blocked":
            projected_state = _build_projected_perception_state(
                action, perception, resource_index
            )

        return ActionProjection(
            action_id=action.id,
            actor_id=perception.actor_id,
            source_perception_id=perception.id,
            source_id=perception.source_id,
            status=status,
            resource_ids=sorted(resource_index.keys()),
            assumptions=assumptions,
            projected_state=projected_state,
            metadata={"projection_basis": "perception"},
        )


def project_actions(
    actions: Iterable[Action],
    perception: Perception,
    *,
    resources: Iterable[Resource] = (),
    projection_tool: Optional[ProjectionTool] = None,
) -> ProjectionBatch:
    """Project multiple actions into assumption sets using the provided tool."""
    resolved_tool = projection_tool or DefaultProjectionTool()
    return resolved_tool.project_actions(actions, perception, resources=resources)
