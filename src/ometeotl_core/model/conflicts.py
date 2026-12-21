"""Conflicts between the actions of one step, and how a policy settles them (F-38).

Actions of one step are simultaneous: their effects may overlap (A-16), on a
resource, a space or an objective. A :class:`ConflictDetector` finds the
overlaps; a :class:`ConflictPolicy` decides. Both are injected into the
transition tool, so the core imposes no rule of its own (P-1, A-23):

* the default detector, :class:`ResourceOverConsumptionDetector`, reports
  actions that consume or transfer more of a resource than is available;
* the default policy, :class:`RejectConflictsPolicy`, rejects every
  conflicting action with a diagnostic and never arbitrates.

A policy may also add resolution actions, which the transition applies in the
same step after checking their admissibility; they are not submitted to the
detector again, so a step has exactly one resolution round.

Write collisions are not a rule of a domain but an ambiguity of the step: two
actions that write the same key of one object's state, or of the world's
context, create the same id (an object or a space), add and remove the same
component link or space relation, or add one space relation with two
different metadata.
:func:`find_write_collisions` finds them, and the transition always
adds them to the detector's conflicts, under the code :data:`WRITE_COLLISION`,
whatever detector is injected. Settling them is the policy's decision, so it
stays explicit and replaceable; the transition only refuses a decision that
leaves the last writer to the order of the actions.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

from .actions import Action
from .base import (
    JsonMap,
    _canonical_json_map,
    _nested_list_from_data,
    _optional_mapping_from_data,
    _plain_json_mapping,
    _require_mapping_payload,
    _require_text,
    _required_field,
    _required_string,
)
from .effects import (
    DELTA_COMPONENT_LINK_ADD,
    DELTA_COMPONENT_LINK_REMOVE,
    DELTA_CONTEXT_UPDATE,
    DELTA_MEMBERSHIP_REMOVE,
    DELTA_OBJECT_CREATE,
    DELTA_OBJECT_STATE,
    DELTA_SPACE_CREATE,
    DELTA_SPACE_RELATION_ADD,
    DELTA_SPACE_RELATION_REMOVE,
    DELTA_STOCK,
    EffectPlan,
    created_objects,
)
from .resources import Resource
from .world import World


def _sorted_ids(value: Any, owner: str, *, allow_empty: bool = False) -> tuple:
    """A list of action ids, each a non-empty string, once, sorted."""
    if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
        raise TypeError(
            f"{owner} must be a list of action ids, got {type(value).__name__}"
        )
    for action_id in value:
        _require_text(action_id, f"{owner} action id")
    if not value and not allow_empty:
        raise ValueError(f"{owner} names no action")
    if len(set(value)) != len(value):
        raise ValueError(f"{owner} names an action twice")
    return tuple(sorted(value))


@dataclass(frozen=True)
class Conflict:
    """Actions of one step whose effects cannot all hold together.

    ``code`` names the kind of overlap (``RESOURCE-OVER-CONSUMED``...),
    ``action_ids`` the actions involved (sorted, each once; one action alone
    may over-consume), ``message`` says it in words and ``details`` keeps
    plain JSON worth recording.
    """

    code: str
    action_ids: tuple[str, ...]
    message: str
    details: JsonMap = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        _require_text(self.code, "Conflict code")
        _require_text(self.message, "Conflict message")
        object.__setattr__(
            self, "action_ids", _sorted_ids(self.action_ids, "Conflict action_ids")
        )
        object.__setattr__(
            self, "details", _plain_json_mapping(self.details, "Conflict details")
        )

    def to_dict(self) -> JsonMap:
        """Serialize the conflict in canonical form."""
        return {
            "code": self.code,
            "action_ids": list(self.action_ids),
            "message": self.message,
            "details": _canonical_json_map(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Conflict":
        """Reconstruct a conflict; raises ``TypeError`` / ``ValueError`` only."""
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        return cls(
            code=_required_string(payload, "code", owner),
            action_ids=tuple(_nested_list_from_data(payload, "action_ids")),
            message=_required_string(payload, "message", owner),
            details=_optional_mapping_from_data(payload, "details", owner),
        )


@dataclass(frozen=True)
class PolicyRejection:
    """An action a policy rejects, and why."""

    action_id: str
    code: str
    message: str
    details: JsonMap = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        _require_text(self.action_id, "PolicyRejection action_id")
        _require_text(self.code, "PolicyRejection code")
        _require_text(self.message, "PolicyRejection message")
        object.__setattr__(
            self,
            "details",
            _plain_json_mapping(self.details, "PolicyRejection details"),
        )

    def to_dict(self) -> JsonMap:
        """Serialize the rejection in canonical form."""
        return {
            "action_id": self.action_id,
            "code": self.code,
            "message": self.message,
            "details": _canonical_json_map(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PolicyRejection":
        """Reconstruct a rejection; raises ``TypeError`` / ``ValueError`` only."""
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        return cls(
            action_id=_required_string(payload, "action_id", owner),
            code=_required_string(payload, "code", owner),
            message=_required_string(payload, "message", owner),
            details=_optional_mapping_from_data(payload, "details", owner),
        )


@dataclass(frozen=True)
class PolicyResolution:
    """An action a policy adds to settle conflicts, and the actions it settles.

    The transition records it with its origin (the policy's name and
    ``resolves``), checks its admissibility like any action, and does not
    submit it to the detector again (F-38).
    """

    action: Action
    resolves: tuple[str, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.action, Action):
            raise TypeError(
                "PolicyResolution action must be an Action, "
                f"got {type(self.action).__name__}"
            )
        object.__setattr__(
            self, "resolves", _sorted_ids(self.resolves, "PolicyResolution resolves")
        )

    def to_dict(self) -> JsonMap:
        """Serialize the resolution in canonical form."""
        return {"action": self.action.to_dict(), "resolves": list(self.resolves)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PolicyResolution":
        """Reconstruct a resolution; raises ``TypeError`` / ``ValueError`` only."""
        payload = _require_mapping_payload(data)
        return cls(
            action=Action.from_dict(_required_field(payload, "action", cls.__name__)),
            resolves=tuple(_nested_list_from_data(payload, "resolves")),
        )


@dataclass(frozen=True)
class PolicyDecision:
    """What a policy decided: the actions it rejects and the ones it adds."""

    rejected: tuple[PolicyRejection, ...] = ()
    resolutions: tuple[PolicyResolution, ...] = ()

    def __post_init__(self) -> None:
        for name, entry_type in (
            ("rejected", PolicyRejection),
            ("resolutions", PolicyResolution),
        ):
            value = getattr(self, name)
            if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
                raise TypeError(
                    f"PolicyDecision {name} must be a list, got {type(value).__name__}"
                )
            for entry in value:
                if not isinstance(entry, entry_type):
                    raise TypeError(
                        f"PolicyDecision {name} entries must be {entry_type.__name__}, "
                        f"got {type(entry).__name__}"
                    )
            object.__setattr__(self, name, tuple(value))
        rejected_ids = [entry.action_id for entry in self.rejected]
        if len(set(rejected_ids)) != len(rejected_ids):
            raise ValueError("PolicyDecision rejects an action twice")
        added_ids = [entry.action.id for entry in self.resolutions]
        if len(set(added_ids)) != len(added_ids):
            raise ValueError("PolicyDecision adds two actions with the same id")

    def to_dict(self) -> JsonMap:
        """Serialize the decision in canonical form."""
        return {
            "rejected": [entry.to_dict() for entry in self.rejected],
            "resolutions": [entry.to_dict() for entry in self.resolutions],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PolicyDecision":
        """Reconstruct a decision; raises ``TypeError`` / ``ValueError`` only."""
        payload = _require_mapping_payload(data)
        return cls(
            rejected=tuple(
                PolicyRejection.from_dict(entry)
                for entry in _nested_list_from_data(payload, "rejected")
            ),
            resolutions=tuple(
                PolicyResolution.from_dict(entry)
                for entry in _nested_list_from_data(payload, "resolutions")
            ),
        )


class ConflictDetector(ABC):
    """Finds the conflicts among the admitted actions of one step (A-16).

    ``plans`` gives, for each action id, the effect plans the transition will
    apply (F-40), resolved against the world: a detector reads what the
    actions will do, never a second interpretation of their effects.
    """

    @abstractmethod
    def detect(
        self,
        world: World,
        actions: Sequence[Action],
        plans: Mapping[str, Sequence[EffectPlan]],
    ) -> Sequence[Conflict]:
        """Return the conflicts among *actions*; each names actions of the step."""


class ConflictPolicy(ABC):
    """Decides what happens to conflicting actions (F-38).

    ``name`` identifies the policy in the origin of the resolution actions it
    adds, so the history says who authored them (A-4, A-8).
    """

    @property
    def name(self) -> str:
        """The name recorded as the origin of the policy's resolution actions."""
        return type(self).__name__

    @abstractmethod
    def resolve(
        self,
        conflicts: Sequence[Conflict],
        actions: Sequence[Action],
        world: World,
    ) -> PolicyDecision:
        """Decide on *conflicts* among the admitted *actions*; reads *world* only."""


#: Code of the conflicts the transition reports for two writes of one key.
WRITE_COLLISION = "WRITE-COLLISION"

#: Targets of a written key: the world's context, the state of an object, an
#: id an action creates (object or space), a component link, a space relation.
WRITE_TARGET_CONTEXT = "context"
WRITE_TARGET_OBJECT_STATE = "object_state"
WRITE_TARGET_CREATED_ID = "created_id"
WRITE_TARGET_COMPONENT_LINK = "component_link"
WRITE_TARGET_SPACE_RELATION = "space_relation"

#: A written key: (target, object id or ``None``, key). The object id is
#: ``None`` for the context and for a created id (the key is the id); for a
#: component link it is the composite and the key is the component; for a
#: space relation it is the source space and the key is
#: ``"<relation type>:<target space>"`` (a known type holds no colon).
WrittenKey = tuple[str, Optional[str], str]

#: Targets whose keys are added and removed rather than written: two
#: additions that agree do not collide.
_LINK_TARGETS = frozenset({WRITE_TARGET_COMPONENT_LINK, WRITE_TARGET_SPACE_RELATION})


def _writes(plans: Iterable[EffectPlan]) -> dict[WrittenKey, set[str]]:
    """What the deltas of *plans* do to each key they write.

    A component link or a space relation is added or removed: two actions
    collide on it only if one adds what the other removes, or if they add
    one relation with different metadata. Any other key is written, and two
    writers collide.
    """
    writes: dict[WrittenKey, set[str]] = defaultdict(set)
    for plan in plans:
        for delta in plan.deltas:
            if delta.kind == DELTA_CONTEXT_UPDATE:
                for key, _ in delta.updates:
                    writes[(WRITE_TARGET_CONTEXT, None, str(key))].add("write")
            elif delta.kind == DELTA_OBJECT_STATE:
                for key, _ in delta.updates:
                    target = (WRITE_TARGET_OBJECT_STATE, str(delta.resource_id), key)
                    writes[target].add("write")
            elif delta.kind in (DELTA_OBJECT_CREATE, DELTA_SPACE_CREATE):
                writes[(WRITE_TARGET_CREATED_ID, None, str(delta.resource_id))].add(
                    "create"
                )
            elif delta.kind in (DELTA_SPACE_RELATION_ADD, DELTA_SPACE_RELATION_REMOVE):
                relation = (
                    WRITE_TARGET_SPACE_RELATION,
                    str(delta.resource_id),
                    f"{delta.relation_type}:{delta.related_id}",
                )
                writes[relation].add(
                    "add " + json.dumps(dict(delta.updates), sort_keys=True)
                    if delta.kind == DELTA_SPACE_RELATION_ADD
                    else "remove"
                )
            elif delta.kind in (DELTA_COMPONENT_LINK_ADD, DELTA_COMPONENT_LINK_REMOVE):
                link = (
                    WRITE_TARGET_COMPONENT_LINK,
                    str(delta.resource_id),
                    str(delta.related_id),
                )
                writes[link].add(
                    "add" if delta.kind == DELTA_COMPONENT_LINK_ADD else "remove"
                )
    return writes


def written_keys(plans: Iterable[EffectPlan]) -> set[WrittenKey]:
    """The keys the deltas of *plans* write (F-38), as :data:`WrittenKey`."""
    return set(_writes(plans))


def _collision_message(key: WrittenKey, count: int) -> str:
    target, object_id, name = key
    if target == WRITE_TARGET_CREATED_ID:
        return f"{count} actions create id {name!r}"
    if target == WRITE_TARGET_COMPONENT_LINK:
        return (
            f"{count} actions add and remove the component link "
            f"{object_id!r} -> {name!r}"
        )
    if target == WRITE_TARGET_SPACE_RELATION:
        relation_type, _, target_space = name.partition(":")
        return (
            f"{count} actions add and remove, or add differently, the "
            f"{relation_type!r} relation {object_id!r} -> {target_space!r}"
        )
    where = (
        "the world's context"
        if object_id is None
        else f"the state of object {object_id!r}"
    )
    return f"{count} actions write key {name!r} of {where}"


def _key_order(key: WrittenKey) -> tuple[str, str, str]:
    target, object_id, name = key
    return (target, object_id or "", name)


def write_collision_key(conflict: Conflict) -> Optional[WrittenKey]:
    """The key a :data:`WRITE_COLLISION` conflict is about, else ``None``."""
    if conflict.code != WRITE_COLLISION:
        return None
    details = conflict.details
    return (details.get("target"), details.get("object_id"), details.get("key"))


def find_write_collisions(
    actions: Sequence[Action], plans: Mapping[str, Sequence[EffectPlan]]
) -> tuple[Conflict, ...]:
    """One :data:`WRITE_COLLISION` conflict per key two or more actions write.

    Two actions writing one key of a state or of the context, or creating one
    id, collide; on a component link or a space relation, only an addition
    and a removal do, or two additions of one relation with different
    metadata (two equal additions agree). Sorted by key; each conflict names
    every action writing the key and holds the key in its details
    (``target``, ``object_id``, ``key``).
    """
    writers: dict[WrittenKey, set[str]] = defaultdict(set)
    operations: dict[WrittenKey, set[str]] = defaultdict(set)
    for action in actions:
        for key, done in _writes(plans.get(action.id, ())).items():
            writers[key].add(action.id)
            operations[key].update(done)
    conflicts = []
    for key in sorted(writers, key=_key_order):
        action_ids = writers[key]
        if len(action_ids) < 2:
            continue
        if key[0] in _LINK_TARGETS and len(operations[key]) < 2:
            continue
        target, object_id, name = key
        conflicts.append(
            Conflict(
                WRITE_COLLISION,
                tuple(action_ids),
                _collision_message(key, len(action_ids)),
                {"target": target, "object_id": object_id, "key": name},
            )
        )
    return tuple(conflicts)


def _stock_available(
    world: World, resource_id: str, created: Mapping[str, Any]
) -> float:
    """The stored quantity of a stock resource (``Resource.quantity``).

    A resource an action of the step creates is read from its payload: only
    that action can take from it (F-38).
    """
    resource = created.get(resource_id)
    if resource is None:
        resource = world.model_registry.get(resource_id)
    if not isinstance(resource, Resource):
        raise ValueError(f"{resource_id!r} is not a registered resource")
    return resource.quantity


class ResourceOverConsumptionDetector(ConflictDetector):
    """Actions that consume or transfer more of a resource than is available.

    * Stock: the amounts the actions take (their negative stock deltas) are
      added up and compared with ``Resource.quantity`` before the step;
      production in the same step does not count, since the actions are
      simultaneous. An unreadable quantity is a conflict too, never a pass.
    * Membership: an object held in a space with a role can be taken once. If
      more actions remove it than there are such memberships (one, or none),
      every one of them is in conflict.

    One action alone can over-consume: its conflict names it alone.
    """

    def detect(
        self,
        world: World,
        actions: Sequence[Action],
        plans: Mapping[str, Sequence[EffectPlan]],
    ) -> Sequence[Conflict]:
        taken: dict[str, dict[str, float]] = defaultdict(dict)
        removals: dict[tuple[str, str, str], set[str]] = defaultdict(set)
        for action in actions:
            for plan in plans.get(action.id, ()):
                for delta in plan.deltas:
                    if delta.kind == DELTA_STOCK and delta.quantity < 0:
                        amounts = taken[str(delta.resource_id)]
                        amounts[action.id] = (
                            amounts.get(action.id, 0.0) - delta.quantity
                        )
                    elif delta.kind == DELTA_MEMBERSHIP_REMOVE:
                        key = (
                            str(delta.resource_id),
                            str(delta.space_id),
                            str(delta.role),
                        )
                        removals[key].add(action.id)
        created = created_objects(
            plan for action in actions for plan in plans.get(action.id, ())
        )
        return (
            *self._stock_conflicts(world, taken, created),
            *self._membership_conflicts(world, removals),
        )

    @staticmethod
    def _stock_conflicts(
        world: World,
        taken: Mapping[str, Mapping[str, float]],
        created: Mapping[str, Any],
    ) -> list[Conflict]:
        conflicts = []
        for resource_id in sorted(taken):
            amounts = taken[resource_id]
            demanded = sum(amounts[action_id] for action_id in sorted(amounts))
            try:
                available = _stock_available(world, resource_id, created)
            except (TypeError, ValueError) as exc:
                conflicts.append(
                    Conflict(
                        "RESOURCE-QUANTITY-UNREADABLE",
                        tuple(amounts),
                        f"The quantity of resource {resource_id!r} cannot be read, "
                        f"so taking {demanded} of it cannot be allowed: {exc}",
                        {"resource_id": resource_id, "demanded": demanded},
                    )
                )
                continue
            if demanded > available:
                conflicts.append(
                    Conflict(
                        "RESOURCE-OVER-CONSUMED",
                        tuple(amounts),
                        f"Actions take {demanded} of resource {resource_id!r}, "
                        f"but only {available} is available",
                        {
                            "resource_id": resource_id,
                            "available": available,
                            "demanded": demanded,
                        },
                    )
                )
        return conflicts

    @staticmethod
    def _membership_conflicts(
        world: World, removals: Mapping[tuple[str, str, str], set[str]]
    ) -> list[Conflict]:
        held = {
            (membership.object_id, membership.space_id, membership.role)
            for membership in world.space_object_graph.object_memberships
        }
        conflicts = []
        for key in sorted(removals):
            action_ids = removals[key]
            available = 1 if key in held else 0
            if len(action_ids) > available:
                object_id, space_id, role = key
                conflicts.append(
                    Conflict(
                        "MEMBERSHIP-OVER-CONSUMED",
                        tuple(action_ids),
                        f"{len(action_ids)} action(s) take {object_id!r} ({role}) "
                        f"from space {space_id!r}, which holds {available}",
                        {
                            "resource_id": object_id,
                            "space_id": space_id,
                            "role": role,
                            "available": available,
                        },
                    )
                )
        return conflicts


class RejectConflictsPolicy(ConflictPolicy):
    """Rejects every conflicting action, with its conflicts; never arbitrates.

    Choosing one action over another would favour an actor: the default
    leaves that choice to a policy a caller injects (F-38).
    """

    @property
    def name(self) -> str:
        return "reject_conflicts"

    def resolve(
        self,
        conflicts: Sequence[Conflict],
        actions: Sequence[Action],
        world: World,
    ) -> PolicyDecision:
        involved: dict[str, list[Conflict]] = defaultdict(list)
        for conflict in conflicts:
            for action_id in conflict.action_ids:
                involved[action_id].append(conflict)
        return PolicyDecision(
            rejected=tuple(
                PolicyRejection(
                    action_id,
                    "CONFLICT",
                    "In conflict: "
                    + ", ".join(sorted({c.code for c in involved[action_id]})),
                    {"conflicts": [c.to_dict() for c in involved[action_id]]},
                )
                for action_id in sorted(involved)
            )
        )
