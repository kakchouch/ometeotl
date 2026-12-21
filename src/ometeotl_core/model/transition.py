"""The objective transition: one step of joint actions applied to the world.

:class:`DefaultTransitionTool` applies the actions of one time step to the
real :class:`~ometeotl_core.model.world.World` (F-38):

1. the actions are taken in canonical order, by id, so the outcome never
   depends on the order they were submitted in;
2. each is checked for objective admissibility (F-37) at the world's clock;
   only an action whose verdict is ``True`` goes on: ``False`` and
   undetermined (``None``) both reject it, with the admissibility result;
3. an injected :class:`~ometeotl_core.model.conflicts.ConflictDetector`
   finds the conflicts among the admitted actions; the write collisions (two
   actions writing one key of an object's state or of the world's context,
   creating one id, adding and removing one component link or space
   relation) are always added, whatever the detector;
4. an injected :class:`~ometeotl_core.model.conflicts.ConflictPolicy`
   rejects actions and may add resolution actions, which must be admissible
   and are not submitted to the detector again (one resolution round); a
   decision that keeps two writers of one key fails the step, unless a
   resolution action writes that key (it is applied last, so it prevails);
   two actions creating one id always fail it;
5. the effects of the remaining actions, then of the resolution actions, are
   applied through the single effect semantics (F-40) to a simulation of the
   world; if the whole step holds (no stock below zero, no component link
   closing a cycle, no space relation breaking the rules of its type), it is
   written to the world and recorded in its history, which advances the
   clock (F-39).

Every action is planned against the world as the step began: an object or a
space an action creates exists for that action's own later effects, and for
the next steps, not for the other actions of the step.

All of the step or nothing: a step that cannot be applied in full leaves the
world unchanged, and its :class:`TransitionResult` says why. In authority mode
every write needs the authority token; go through the authority command
(``apply_transition``) so the step is serialized with every other write.

The admissibility of 2.2 lives in :mod:`ometeotl_core.model.admissibility`;
its names are re-exported here, where they were first published.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional, Sequence

from .actions import Action
from .actors import (
    component_ids,
    component_path_exists,
    require_component_link,
)
from .admissibility import (
    COEXISTENCE_CHECKS,
    PREREQUISITE_CAPABILITY,
    PREREQUISITE_RESOURCE,
    WORLD_CLOCK,
    ActionAdmissibilityResult,
    ActionAdmissibilityTool,
    AdmissibilityVerdict,
    CapabilityPrerequisiteEvaluator,
    CoexistenceCheck,
    DefaultActionAdmissibilityTool,
    PrerequisiteEvaluator,
    PrerequisiteResult,
    ResourcePrerequisiteEvaluator,
    default_prerequisite_evaluators,
)
from .base import (
    JsonMap,
    ModelObject,
    ObjectId,
    _canonical_json_map,
    _edit_relation_ids,
    _optional_field,
    _optional_mapping_from_data,
    _plain_json_mapping,
    _require_count,
    _require_json_safe,
    _require_mapping_payload,
    _require_text,
    _required_field,
    _required_string,
)
from .conflicts import (
    WRITE_COLLISION,
    WRITE_TARGET_CREATED_ID,
    Conflict,
    ConflictDetector,
    ConflictPolicy,
    PolicyDecision,
    PolicyResolution,
    RejectConflictsPolicy,
    ResourceOverConsumptionDetector,
    find_write_collisions,
    write_collision_key,
    written_keys,
)
from .effects import (
    DELTA_COMPONENT_LINK_ADD,
    DELTA_COMPONENT_LINK_REMOVE,
    DELTA_OBJECT_STATE,
    DELTA_SPACE_RELATION_ADD,
    DELTA_SPACE_RELATION_REMOVE,
    EffectDelta,
    EffectPlan,
    apply_effect_plan,
    created_objects,
    created_spaces,
    is_stock_resource_object,
    plan_action_effects,
    space_relation_of,
)
from .history import RecordedAction, RejectedAction, ResolutionOrigin, TransitionRecord
from .space_relations import (
    SpaceRelation,
    _cycle_message,
    checked_space_relation,
    relations_on_cycles,
    space_relation_key,
)
from .spaces import Space, SpaceObjectMembership
from .world import World

__all__ = [
    # Admissibility (F-37), re-exported.
    "COEXISTENCE_CHECKS",
    "PREREQUISITE_CAPABILITY",
    "PREREQUISITE_RESOURCE",
    "WORLD_CLOCK",
    "ActionAdmissibilityResult",
    "ActionAdmissibilityTool",
    "AdmissibilityVerdict",
    "CapabilityPrerequisiteEvaluator",
    "CoexistenceCheck",
    "DefaultActionAdmissibilityTool",
    "PrerequisiteEvaluator",
    "PrerequisiteResult",
    "ResourcePrerequisiteEvaluator",
    "default_prerequisite_evaluators",
    # Objective transition (F-38).
    "TransitionFailure",
    "TransitionResult",
    "TransitionTool",
    "DefaultTransitionTool",
    "plan_world_effects",
]


def plan_world_effects(action: Action, world: World) -> tuple[EffectPlan, ...]:
    """Plan an action's effects against the real world (F-40).

    The world's spaces are the known spaces; a resource is a stock when it is
    a ``Resource`` registered in the world whose ``resource_mode`` is
    ``stock``. Projection plans the same way against a perception.
    """

    def is_stock_resource(resource_id: ObjectId) -> bool:
        return is_stock_resource_object(world.model_registry.get(resource_id))

    return plan_action_effects(
        action,
        known_space_ids=world.space_object_graph.spaces,
        is_stock_resource=is_stock_resource,
    )


# ---------------------------------------------------------------------------
# Result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TransitionFailure:
    """Why a step was not applied; the world is unchanged.

    ``code`` names the cause (``STOCK-NEGATIVE``, ``RESOLUTION-INADMISSIBLE``,
    ``POLICY-ERROR``...), ``message`` says it in words, ``details`` keeps plain
    JSON (the conflicts and rejections found before the failure, for one).
    """

    code: str
    message: str
    details: JsonMap = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        _require_text(self.code, "TransitionFailure code")
        _require_text(self.message, "TransitionFailure message")
        object.__setattr__(
            self,
            "details",
            _plain_json_mapping(self.details, "TransitionFailure details"),
        )

    def to_dict(self) -> JsonMap:
        """Serialize the failure in canonical form."""
        return {
            "code": self.code,
            "message": self.message,
            "details": _canonical_json_map(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TransitionFailure":
        """Reconstruct a failure; raises ``TypeError`` / ``ValueError`` only."""
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        return cls(
            code=_required_string(payload, "code", owner),
            message=_required_string(payload, "message", owner),
            details=_optional_mapping_from_data(payload, "details", owner),
        )


@dataclass(frozen=True)
class TransitionResult:
    """The outcome of one step: its record if applied, its failure if not.

    ``step`` is the clock value the step ran at. Exactly one of ``record``
    (the step was applied and recorded; the clock is now ``step + 1``) and
    ``failure`` (the world is unchanged) is set.
    """

    step: int
    record: Optional[TransitionRecord] = None
    failure: Optional[TransitionFailure] = None

    def __post_init__(self) -> None:
        _require_count(self.step, "TransitionResult step")
        if (self.record is None) == (self.failure is None):
            raise ValueError("A TransitionResult has either a record or a failure")
        if self.record is not None:
            if not isinstance(self.record, TransitionRecord):
                raise TypeError(
                    "TransitionResult record must be a TransitionRecord, "
                    f"got {type(self.record).__name__}"
                )
            if self.record.step != self.step:
                raise ValueError(
                    f"The record is for step {self.record.step}, "
                    f"not for step {self.step}"
                )
        if self.failure is not None and not isinstance(self.failure, TransitionFailure):
            raise TypeError(
                "TransitionResult failure must be a TransitionFailure, "
                f"got {type(self.failure).__name__}"
            )

    @property
    def applied(self) -> bool:
        """Whether the step was applied to the world."""
        return self.record is not None

    def to_dict(self) -> JsonMap:
        """Serialize the result in canonical form."""
        return {
            "step": self.step,
            "applied": self.applied,
            "record": None if self.record is None else self.record.to_dict(),
            "failure": None if self.failure is None else self.failure.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TransitionResult":
        """Reconstruct a result; raises ``TypeError`` / ``ValueError`` only.

        A stated ``applied`` must agree with what the payload holds.
        """
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        raw_record = _optional_field(payload, "record")
        raw_failure = _optional_field(payload, "failure")
        result = cls(
            step=_required_field(payload, "step", owner),
            record=(
                None if raw_record is None else TransitionRecord.from_dict(raw_record)
            ),
            failure=(
                None
                if raw_failure is None
                else TransitionFailure.from_dict(raw_failure)
            ),
        )
        stated = _optional_field(payload, "applied", result.applied)
        if stated is not result.applied:
            raise ValueError(
                f"{owner}: 'applied' is {stated!r} but the payload holds "
                f"{'a record' if result.applied else 'a failure'}"
            )
        return result

    def to_llm_view(self) -> JsonMap:
        """A compact view of the step for an AI reader (P-6).

        Objective: this is what happened in the world, not what an actor
        perceives of it (P-5).
        """
        return {
            "kind": "transition_result",
            "epistemic_status": "certain",
            "step": self.step,
            "applied": self.applied,
            "record": None if self.record is None else self.record.to_llm_view(),
            "failure": None if self.failure is None else self.failure.to_dict(),
        }


# ---------------------------------------------------------------------------
# Application to the world
# ---------------------------------------------------------------------------


class _StepFailure(Exception):
    """A step cannot be applied in full; carries the failure to report."""

    def __init__(self, code: str, message: str, details: Optional[JsonMap] = None):
        super().__init__(message)
        self.failure = TransitionFailure(code, message, details or {})


class _WorldSimulation:
    """Applies effect deltas to a copy of the world's state, then commits.

    Memberships, stock quantities, context, object states, created objects
    and component links are simulated, so a step that turns out impossible (a
    stock below zero, a component cycle) changes nothing. Commit then replays
    the writes on the world, with the token; every check has already passed,
    so it does not fail halfway.
    """

    def __init__(self, world: World) -> None:
        self._world = world
        # The memberships the step touches: whether each is held after it.
        # The others are read from the world's index, not copied per step.
        self._held: dict[tuple[str, str, str], bool] = {}
        self._membership_writes: list[tuple[str, tuple[str, str, str]]] = []
        self._stock: dict[str, float] = {}
        self._stock_before: dict[str, float] = {}
        self._context: dict[str, Any] = {}
        self._object_state: dict[str, dict[str, Any]] = {}
        self._created: dict[str, ModelObject] = {}
        self._links: dict[tuple[str, str], bool] = {}
        self._created_spaces: dict[str, Space] = {}
        # Each space relation the step touches, by key: what it ends as
        # (``None``: removed).
        self._space_relations: dict[tuple[str, str, str], Optional[SpaceRelation]] = {}

    def _world_relation(self, key: tuple[str, str, str]) -> Optional[SpaceRelation]:
        """The relation the world holds under *key*, if any."""
        source_id, target_id, relation_type = key
        for relation in self._world.space_relation_graph.relations_from(
            source_id, relation_type
        ):
            if relation.target_space_id == target_id:
                return relation
        return None

    def _relation(self, key: tuple[str, str, str]) -> Optional[SpaceRelation]:
        """The relation the simulated world holds under *key*, if any."""
        if key in self._space_relations:
            return self._space_relations[key]
        return self._world_relation(key)

    def _object(self, object_id: str) -> Optional[ModelObject]:
        """An object the step creates, else one of the world's registry."""
        if object_id in self._created:
            return self._created[object_id]
        return self._world.model_registry.get(object_id)

    def _linked(self, composite_id: str, component_id: str) -> bool:
        """Whether the link holds in the simulated world."""
        if (composite_id, component_id) in self._links:
            return self._links[(composite_id, component_id)]
        composite = self._object(composite_id)
        return composite is not None and component_id in composite.relations.get(
            "component", ()
        )

    def _holds(self, key: tuple[str, str, str]) -> bool:
        """Whether the simulated world holds the membership *key*."""
        if key in self._held:
            return self._held[key]
        return self._world.space_object_graph.has_membership(*key)

    # DeltaApplier ---------------------------------------------------------

    def remove_membership(self, delta: EffectDelta) -> int:
        """Remove the membership if the (simulated) world holds it."""
        key = (str(delta.resource_id), str(delta.space_id), str(delta.role))
        if not self._holds(key):
            return 0
        self._held[key] = False
        self._membership_writes.append(("remove", key))
        return 1

    def add_membership(self, delta: EffectDelta) -> bool:
        """Add the membership unless it is already held."""
        key = (str(delta.resource_id), str(delta.space_id), str(delta.role))
        if self._holds(key):
            return False
        self._held[key] = True
        self._membership_writes.append(("add", key))
        return True

    def apply_stock_delta(self, delta: EffectDelta) -> None:
        """Accumulate the signed quantity on the simulated stock."""
        resource_id = str(delta.resource_id)
        if resource_id not in self._stock:
            resource = self._object(resource_id)
            try:
                before = resource.quantity  # type: ignore[union-attr]
            except (AttributeError, TypeError, ValueError) as exc:
                raise _StepFailure(
                    "STOCK-UNREADABLE",
                    f"The quantity of resource {resource_id!r} cannot be read: {exc}",
                    {"resource_id": resource_id},
                ) from exc
            self._stock_before[resource_id] = before
            self._stock[resource_id] = before
        self._stock[resource_id] += delta.quantity

    def update_context(self, delta: EffectDelta) -> None:
        """Merge the updates into the simulated context."""
        self._context.update(dict(delta.updates))

    def update_object_state(self, delta: EffectDelta) -> None:
        """Set the keys in the simulated state of the object; a later write wins.

        Two declared writers of one key never reach this point (the step
        fails first); a resolution action, applied last, overwrites.
        """
        self._object_state.setdefault(str(delta.resource_id), {}).update(
            dict(delta.updates)
        )

    def create_object(self, delta: EffectDelta) -> bool:
        """Hold the object the delta creates until commit.

        Two creations of one id never reach this point: the step fails first.
        """
        self._created[str(delta.resource_id)] = delta.created
        return True

    def remove_component_link(self, delta: EffectDelta) -> int:
        """Remove the link if the simulated world holds it."""
        link = (str(delta.resource_id), str(delta.related_id))
        if not self._linked(*link):
            return 0
        self._links[link] = False
        return 1

    def add_component_link(self, delta: EffectDelta) -> bool:
        """Add the link unless it is already held; cycles are checked later."""
        link = (str(delta.resource_id), str(delta.related_id))
        if self._linked(*link):
            return False
        self._links[link] = True
        return True

    def create_space(self, delta: EffectDelta) -> bool:
        """Hold the space the delta creates until commit."""
        self._created_spaces[str(delta.resource_id)] = delta.created
        return True

    def remove_space_relation(self, delta: EffectDelta) -> int:
        """Remove the relation if the simulated world holds it."""
        key = space_relation_key(space_relation_of(delta))
        if self._relation(key) is None:
            return 0
        self._space_relations[key] = None
        return 1

    def add_space_relation(self, delta: EffectDelta) -> bool:
        """Add the relation; the rules of its type are checked later.

        A relation the world held before the step stays as it is, as
        ``World.add_space_relation`` keeps it. One an earlier action of the
        step added is replaced: a resolution action, applied last, prevails
        (two declared additions that differ never reach this point).
        """
        relation = space_relation_of(delta)
        key = space_relation_key(relation)
        held = self._relation(key)
        if held == relation or (held is not None and key not in self._space_relations):
            return False
        self._space_relations[key] = relation
        return True

    # ----------------------------------------------------------------------

    def check(self) -> None:
        """Refuse the step if commit could not write every value.

        Every value commit writes is checked here, before the first write: a
        stock below zero or beyond float range (``inf``), a state write that
        is not plain JSON, or a component link that closes a cycle fails the
        step, so commit cannot stop halfway.
        """
        self._check_component_cycles()
        self._check_space_relations()
        for object_id, updates in sorted(self._object_state.items()):
            try:
                _plain_json_mapping(updates, f"State updates of {object_id!r}")
            except (TypeError, ValueError) as exc:
                raise _StepFailure(
                    "STATE-INVALID",
                    f"The state of {object_id!r} cannot be written: {exc}",
                    {"object_id": object_id},
                ) from exc
        overflow = {
            resource_id: str(quantity)
            for resource_id, quantity in sorted(self._stock.items())
            if not math.isfinite(quantity)
        }
        if overflow:
            raise _StepFailure(
                "STOCK-OVERFLOW",
                "The step would leave a stock beyond float range: "
                + ", ".join(f"{rid}={qty}" for rid, qty in overflow.items()),
                {"stocks": overflow},
            )
        negative = {
            resource_id: quantity
            for resource_id, quantity in sorted(self._stock.items())
            if quantity < 0
        }
        if negative:
            raise _StepFailure(
                "STOCK-NEGATIVE",
                "The step would leave a stock below zero: "
                + ", ".join(f"{rid}={qty}" for rid, qty in negative.items()),
                {"stocks": negative},
            )

    def _components(self, object_id: str) -> list[str]:
        """The component ids of an object in the simulated world."""
        ids = list(component_ids(self._object(object_id)))
        for (composite_id, component_id), linked in self._links.items():
            if composite_id == object_id:
                _edit_relation_ids(ids, component_id, add=linked)
        return ids

    def _check_component_cycles(self) -> None:
        """Refuse a step that closes a cycle of component links (A-7).

        The graph is the one ``World.set_component_link`` checks at commit:
        the ``component`` relations of every object, whatever its type, after
        the step. Only a cycle through a link the step adds (declared, or
        carried by an object it creates) is refused: one the world already
        holds is not the step's doing.
        """
        added = {link for link, linked in self._links.items() if linked}
        for object_id, obj in self._created.items():
            added.update((object_id, child) for child in component_ids(obj))
        for composite_id, component_id in sorted(added):
            if component_path_exists(component_id, composite_id, self._components):
                raise _StepFailure(
                    "COMPONENT-CYCLE",
                    f"The step's component links would close a cycle: "
                    f"{composite_id!r} would be a component of itself through "
                    f"{component_id!r}",
                    {"composite_id": composite_id, "component_id": component_id},
                )

    def _check_space_relations(self) -> None:
        """Refuse a step whose added space relations break their type's rules.

        The rules of the world's space relation graph
        (:func:`checked_space_relation`), applied once to the relations the
        world holds after the step: an antisymmetric relation may not coexist
        with its inverse, whichever actions added the two.
        """
        added = {
            key: relation
            for key, relation in self._space_relations.items()
            if relation is not None
        }
        if not added:
            return
        removed = {
            key for key, relation in self._space_relations.items() if relation is None
        }
        try:
            _require_coexisting_relations(self._world, removed, added)
        except _RelationBreach as breach:
            raise _StepFailure(
                "SPACE-RELATION-INVALID",
                f"The step's space relations break the rules of their type: "
                f"{breach}",
                {"relation": breach.relation.to_dict()},
            ) from breach

    def commit(self, authority_token: Optional[str]) -> None:
        """Write the simulated changes to the world.

        Created objects are registered and created spaces added first, so
        the writes that follow can reach them; component links and space
        relations are removed before any is added, so an exchange is never a
        cycle or an antisymmetry breach halfway through.
        """
        for object_id in sorted(self._created):
            self._world.register_object(
                self._created[object_id], authority_token=authority_token
            )
        for space_id in sorted(self._created_spaces):
            self._world.add_space(
                self._created_spaces[space_id], authority_token=authority_token
            )
        graph = self._world.space_object_graph
        for operation, (object_id, space_id, role) in self._membership_writes:
            membership = SpaceObjectMembership(
                object_id=object_id, space_id=space_id, role=role
            )
            if operation == "remove":
                graph.remove_object_membership(
                    membership, authority_token=authority_token
                )
            else:
                graph.add_object_membership(membership, authority_token=authority_token)
        for resource_id, quantity in sorted(self._stock.items()):
            if quantity == self._stock_before[resource_id]:
                continue  # unchanged: the stored value (5, or absent) stays as it is
            self._world.set_resource_quantity(
                resource_id, quantity, authority_token=authority_token
            )
        if self._context:
            self._world.update_context(self._context, authority_token=authority_token)
        for object_id, updates in sorted(self._object_state.items()):
            self._world.set_object_state(
                object_id, updates, authority_token=authority_token
            )
        for linked in (False, True):
            for (composite_id, component_id), state in sorted(self._links.items()):
                if state is linked:
                    self._world.set_component_link(
                        composite_id,
                        component_id,
                        linked,
                        authority_token=authority_token,
                    )
        self._commit_space_relations(authority_token)

    def _commit_space_relations(self, authority_token: Optional[str]) -> None:
        """Remove every relation the step ends or replaces, then add the new."""
        changed = {
            key: (self._world_relation(key), relation)
            for key, relation in sorted(self._space_relations.items())
        }
        for key, (before, after) in changed.items():
            if before is not None and before != after:
                self._world.space_relation_graph.remove_relation(
                    *key, authority_token=authority_token
                )
        for before, after in changed.values():
            if after is not None and before != after:
                self._world.add_space_relation(after, authority_token=authority_token)


@dataclass
class _StepState:
    """What one step has found so far; turned into a record or a failure."""

    step: int
    simulation: _WorldSimulation
    rejected: list[RejectedAction] = field(default_factory=list)
    conflicts: tuple[Conflict, ...] = ()
    applied: list[Action] = field(default_factory=list)
    resolutions: tuple[PolicyResolution, ...] = ()
    outcomes: list[JsonMap] = field(default_factory=list)

    def failure(self, stop: _StepFailure) -> TransitionFailure:
        """The failure, with the conflicts and rejections found before it."""
        details = dict(stop.failure.details)
        details["conflicts"] = [conflict.to_dict() for conflict in self.conflicts]
        details["rejected"] = [entry.to_dict() for entry in self.rejected]
        return TransitionFailure(stop.failure.code, stop.failure.message, details)

    def record(self, policy_name: str) -> TransitionRecord:
        """The record of the applied step (F-39)."""
        return TransitionRecord(
            self.step,
            applied=(
                *(RecordedAction(action) for action in self.applied),
                *(
                    RecordedAction(
                        resolution.action,
                        ResolutionOrigin(policy_name, resolution.resolves),
                    )
                    for resolution in self.resolutions
                ),
            ),
            rejected=tuple(sorted(self.rejected, key=lambda entry: entry.action_id)),
            metadata={
                "conflicts": [conflict.to_dict() for conflict in self.conflicts],
                "outcomes": self.outcomes,
            },
        )


def _outcome_entry(action: Action, plan: EffectPlan, simulation: Any) -> JsonMap:
    """Apply one plan to the simulation and describe what it did."""
    outcome = apply_effect_plan(plan, simulation)
    return {
        "action_id": action.id,
        "effect_index": plan.effect_index,
        "effect_type": plan.effect_type,
        "resource_id": plan.resource_id,
        "space_id": outcome.space_id,
        "applied": outcome.applied,
        "metadata": outcome.metadata,
    }


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


class TransitionTool(ABC):
    """Contract for applying one step of joint actions to the world (F-38)."""

    @abstractmethod
    def apply(
        self,
        world: World,
        actions: Iterable[Action],
        *,
        authority_token: Optional[str] = None,
    ) -> TransitionResult:
        """Apply the step atomically; the result says what happened."""


class DefaultTransitionTool(TransitionTool):
    """Admissibility, then conflicts, then one atomic application (F-38).

    The admissibility tool, the conflict detector and the conflict policy are
    injected; by default the core admissibility tool, the resource
    over-consumption detector and the policy that rejects every conflicting
    action. The tool keeps no state between steps; it is not thread-safe on
    its own (use the authority command, which holds a lock).
    """

    def __init__(
        self,
        *,
        admissibility_tool: Optional[ActionAdmissibilityTool] = None,
        conflict_detector: Optional[ConflictDetector] = None,
        conflict_policy: Optional[ConflictPolicy] = None,
    ) -> None:
        self._admissibility = _injected(
            admissibility_tool,
            ActionAdmissibilityTool,
            DefaultActionAdmissibilityTool,
            "admissibility_tool",
        )
        self._detector = _injected(
            conflict_detector,
            ConflictDetector,
            ResourceOverConsumptionDetector,
            "conflict_detector",
        )
        self._policy = _injected(
            conflict_policy, ConflictPolicy, RejectConflictsPolicy, "conflict_policy"
        )

    def apply(
        self,
        world: World,
        actions: Iterable[Action],
        *,
        authority_token: Optional[str] = None,
    ) -> TransitionResult:
        """Apply the actions of the current step to *world*, all or nothing.

        Raises:
            TypeError: If *world* is not a ``World`` or an action not an
                ``Action``.
            ValueError: If two actions share an id.
            PermissionError: In authority mode, without the token; nothing is
                evaluated then.
        """
        if not isinstance(world, World):
            raise TypeError(f"world must be a World, got {type(world).__name__}")
        ordered = _canonical_actions(actions)
        world.check_authority_token(authority_token)
        state = _StepState(step=world.clock, simulation=_WorldSimulation(world))
        try:
            self._run(state, ordered, world)
        except _StepFailure as stop:
            return TransitionResult(step=state.step, failure=state.failure(stop))
        # Built before any write: a record that cannot be built changes nothing.
        record = state.record(self._policy.name)
        state.simulation.commit(authority_token)
        world.record_step(record, authority_token=authority_token)
        return TransitionResult(step=state.step, record=record)

    def _run(
        self, state: "_StepState", ordered: Sequence[Action], world: World
    ) -> None:
        """Every stage of the step, on the simulation; raises ``_StepFailure``."""
        admitted, plans = self._admit(ordered, world, state.rejected)
        state.conflicts = self._detect(world, admitted, plans)
        decision = self._decide(state.conflicts, admitted, world)
        state.applied, state.resolutions = self._settle(
            decision, admitted, ordered, state.rejected
        )
        resolution_plans = self._admit_resolutions(state.resolutions, world)
        _require_settled_writes(
            state.applied, plans, state.resolutions, resolution_plans
        )
        for action in state.applied:
            for plan in plans[action.id]:
                state.outcomes.append(_outcome_entry(action, plan, state.simulation))
        for resolution in state.resolutions:
            for plan in resolution_plans[resolution.action.id]:
                state.outcomes.append(
                    _outcome_entry(resolution.action, plan, state.simulation)
                )
        state.simulation.check()

    # Steps ----------------------------------------------------------------

    def _admit(
        self,
        ordered: Sequence[Action],
        world: World,
        rejected: list[RejectedAction],
    ) -> tuple[list[Action], dict[str, tuple[EffectPlan, ...]]]:
        """Keep the actions whose admissibility is True and whose effects plan."""
        admitted: list[Action] = []
        plans: dict[str, tuple[EffectPlan, ...]] = {}
        for action in ordered:
            result = self._evaluate(action, world)
            if result.admissible is not True:
                rejected.append(_inadmissible(action, result))
                continue
            try:
                plans[action.id] = _checked_plans(action, world)
            except (TypeError, ValueError) as exc:
                rejected.append(
                    RejectedAction(
                        action,
                        "EFFECT-INVALID",
                        f"The effects of action {action.id!r} cannot be applied: {exc}",
                    )
                )
                continue
            admitted.append(action)
        return admitted, plans

    def _evaluate(self, action: Action, world: World) -> ActionAdmissibilityResult:
        """Run the injected admissibility tool; a failure or a wrong answer stops."""
        try:
            result = self._admissibility.evaluate(action, world)
        except Exception as exc:  # noqa: BLE001 - injected code: the step stops
            raise _StepFailure(
                "ADMISSIBILITY-ERROR",
                f"The admissibility tool raised {type(exc).__name__} on action "
                f"{action.id!r}: {exc}",
                {"action_id": action.id},
            ) from exc
        if not isinstance(result, ActionAdmissibilityResult) or (
            result.action_id != action.id
        ):
            raise _StepFailure(
                "ADMISSIBILITY-ERROR",
                f"The admissibility tool did not return the result of action "
                f"{action.id!r}",
                {"action_id": action.id},
            )
        return result

    def _detect(
        self,
        world: World,
        admitted: Sequence[Action],
        plans: Mapping[str, tuple[EffectPlan, ...]],
    ) -> tuple[Conflict, ...]:
        """Run the injected detector, then add the write collisions.

        The collisions are added whatever the detector, so a step never
        settles them through the order of its actions (F-38); one the
        detector already reported (same actions, same key in its details,
        whatever its message) is not repeated. A failure or a wrong answer
        of the detector stops the step.
        """
        try:
            found = tuple(
                self._detector.detect(world, tuple(admitted), MappingProxyType(plans))
            )
        except Exception as exc:  # noqa: BLE001 - injected code: the step stops
            raise _StepFailure(
                "DETECTOR-ERROR",
                f"The conflict detector raised {type(exc).__name__}: {exc}",
            ) from exc
        known = {action.id for action in admitted}
        for conflict in found:
            if (
                not isinstance(conflict, Conflict)
                or not set(conflict.action_ids) <= known
            ):
                raise _StepFailure(
                    "DETECTOR-INVALID",
                    "The conflict detector returned something other than conflicts "
                    "among the admitted actions",
                )
        reported = {_collision_identity(c) for c in found if c.code == WRITE_COLLISION}
        collisions = find_write_collisions(admitted, plans)
        return found + tuple(
            c for c in collisions if _collision_identity(c) not in reported
        )

    def _decide(
        self,
        conflicts: Sequence[Conflict],
        admitted: Sequence[Action],
        world: World,
    ) -> PolicyDecision:
        """Ask the injected policy, only when there are conflicts."""
        if not conflicts:
            return PolicyDecision()
        try:
            decision = self._policy.resolve(tuple(conflicts), tuple(admitted), world)
        except Exception as exc:  # noqa: BLE001 - injected code: the step stops
            raise _StepFailure(
                "POLICY-ERROR",
                f"The conflict policy raised {type(exc).__name__}: {exc}",
            ) from exc
        if not isinstance(decision, PolicyDecision):
            raise _StepFailure(
                "POLICY-INVALID",
                "The conflict policy returned "
                f"{type(decision).__name__}, not a PolicyDecision",
            )
        if decision.resolutions:
            # The name is the origin recorded with every resolution action.
            name = self._policy.name
            if not isinstance(name, str) or not name:
                raise _StepFailure(
                    "POLICY-INVALID",
                    "A policy that adds resolution actions needs a non-empty name, "
                    f"got {name!r}",
                )
        return decision

    @staticmethod
    def _settle(
        decision: PolicyDecision,
        admitted: Sequence[Action],
        submitted: Sequence[Action],
        rejected: list[RejectedAction],
    ) -> tuple[list[Action], tuple[PolicyResolution, ...]]:
        """Apply the policy's rejections; check its resolution actions."""
        by_id = {action.id: action for action in admitted}
        for rejection in decision.rejected:
            if rejection.action_id not in by_id:
                raise _StepFailure(
                    "POLICY-INVALID",
                    f"The conflict policy rejects {rejection.action_id!r}, "
                    "which is not an admitted action of this step",
                )
            rejected.append(
                RejectedAction(
                    by_id[rejection.action_id],
                    rejection.code,
                    rejection.message,
                    rejection.details,
                )
            )
        rejected_ids = {rejection.action_id for rejection in decision.rejected}
        submitted_ids = {action.id for action in submitted}
        for resolution in decision.resolutions:
            try:
                _require_json_safe(
                    resolution.action.to_dict(),
                    f"Resolution action {resolution.action.id!r}",
                )
            except (TypeError, ValueError) as exc:
                raise _StepFailure(
                    "POLICY-INVALID",
                    f"A resolution action cannot be recorded: {exc}",
                ) from exc
            if resolution.action.id in submitted_ids:
                raise _StepFailure(
                    "POLICY-INVALID",
                    f"Resolution action {resolution.action.id!r} reuses the id of "
                    "an action of this step",
                )
            if not set(resolution.resolves) <= set(by_id):
                raise _StepFailure(
                    "POLICY-INVALID",
                    f"Resolution action {resolution.action.id!r} resolves actions "
                    "that are not admitted actions of this step",
                )
        applied = [action for action in admitted if action.id not in rejected_ids]
        resolutions = tuple(
            sorted(decision.resolutions, key=lambda resolution: resolution.action.id)
        )
        return applied, resolutions

    def _admit_resolutions(
        self, resolutions: Sequence[PolicyResolution], world: World
    ) -> dict[str, tuple[EffectPlan, ...]]:
        """A resolution action must be admissible, or the whole step fails."""
        plans: dict[str, tuple[EffectPlan, ...]] = {}
        for resolution in resolutions:
            action = resolution.action
            result = self._evaluate(action, world)
            if result.admissible is not True:
                raise _StepFailure(
                    "RESOLUTION-INADMISSIBLE",
                    f"Resolution action {action.id!r} is not admissible: the step "
                    "cannot be applied in full",
                    {"action_id": action.id, "admissibility": result.to_dict()},
                )
            try:
                plans[action.id] = _checked_plans(action, world)
            except (TypeError, ValueError) as exc:
                raise _StepFailure(
                    "RESOLUTION-EFFECT-INVALID",
                    f"The effects of resolution action {action.id!r} cannot be "
                    f"applied: {exc}",
                    {"action_id": action.id},
                ) from exc
        return plans


def _injected(value: Any, contract: type, default: type, name: str) -> Any:
    """The injected collaborator, checked against its contract, or the default."""
    if value is None:
        return default()
    if not isinstance(value, contract):
        raise TypeError(
            f"{name} must be a {contract.__name__}, got {type(value).__name__}"
        )
    return value


def _canonical_actions(actions: Iterable[Action]) -> list[Action]:
    """The actions sorted by id; refuses anything else and duplicate ids.

    Every action must export as plain JSON: the history records each one,
    applied or rejected, so an action no export can write is the caller's
    error, refused before anything is evaluated.
    """
    if isinstance(actions, (str, bytes, Mapping)):
        raise TypeError(
            f"actions must be a list of Action, got {type(actions).__name__}"
        )
    ordered = list(actions)
    for action in ordered:
        if not isinstance(action, Action):
            raise TypeError(
                f"actions must be Action objects, got {type(action).__name__}"
            )
        _require_json_safe(action.to_dict(), f"Action {action.id!r}")
    ids = [action.id for action in ordered]
    if len(set(ids)) != len(ids):
        raise ValueError(
            "Two actions of the step share an id: "
            f"{sorted({i for i in ids if ids.count(i) > 1})}"
        )
    return sorted(ordered, key=lambda action: action.id)


def _checked_plans(action: Action, world: World) -> tuple[EffectPlan, ...]:
    """Plan an action against the world; an effect that cannot plan raises.

    ``TypeError`` / ``ValueError`` reject the action, or fail the step for a
    resolution action: an empty resource id, the creation of an id the world
    holds, a state write to an object neither the world nor the action holds,
    a component link the composition rules refuse, a space relation added
    between spaces neither the world nor the action holds, or that breaks the
    rules of its type against the world's relations. The action sees
    the world as the step began, and what it creates itself (F-38).
    """
    plans = plan_world_effects(action, world)
    created = created_objects(plans)
    spaces = created_spaces(plans)
    for object_id in sorted({*created, *spaces}):
        if world.state_owner(object_id) is not None:
            raise ValueError(f"it creates {object_id!r}, which the world holds")

    def lookup(object_id: ObjectId) -> Optional[ModelObject]:
        if object_id in created:
            return created[object_id]
        return world.model_registry.get(object_id)

    for plan in plans:
        for delta in plan.deltas:
            object_id = str(delta.resource_id)
            if (
                delta.kind == DELTA_OBJECT_STATE
                and object_id not in created
                and object_id not in spaces
                and world.state_owner(object_id) is None
            ):
                raise ValueError(
                    f"it writes the state of {object_id!r}, "
                    "which the world does not hold"
                )
            if delta.kind in (DELTA_COMPONENT_LINK_ADD, DELTA_COMPONENT_LINK_REMOVE):
                require_component_link(
                    object_id,
                    str(delta.related_id),
                    lookup,
                    adding=delta.kind == DELTA_COMPONENT_LINK_ADD,
                )
            if delta.kind == DELTA_SPACE_RELATION_ADD:
                for space_id in (object_id, str(delta.related_id)):
                    if space_id not in spaces and world.get_space(space_id) is None:
                        raise ValueError(
                            f"it relates space {space_id!r}, which neither the "
                            "world nor the action holds"
                        )
    _require_coexisting_relations(world, *_relation_changes(plans))
    return plans


def _relation_changes(
    plans: Iterable[EffectPlan],
) -> tuple[set[tuple[str, str, str]], dict[tuple[str, str, str], SpaceRelation]]:
    """The keys of the space relations *plans* remove, and those they add."""
    removed: set[tuple[str, str, str]] = set()
    added: dict[tuple[str, str, str], SpaceRelation] = {}
    for plan in plans:
        for delta in plan.deltas:
            if delta.kind in (DELTA_SPACE_RELATION_ADD, DELTA_SPACE_RELATION_REMOVE):
                relation = space_relation_of(delta)
                if delta.kind == DELTA_SPACE_RELATION_ADD:
                    added[space_relation_key(relation)] = relation
                else:
                    removed.add(space_relation_key(relation))
    return removed, added


class _RelationBreach(ValueError):
    """A space relation that breaks the rules of its type; names it."""

    def __init__(self, relation: SpaceRelation, message: str) -> None:
        super().__init__(message)
        self.relation = relation


def _require_coexisting_relations(
    world: World,
    removed: set[tuple[str, str, str]],
    added: Mapping[tuple[str, str, str], SpaceRelation],
) -> None:
    """Refuse added space relations that break their type's rules once the
    world's relations are *removed* and *added* (F-38).

    The rules of the world's space relation graph
    (:func:`checked_space_relation`), applied to the relations the world
    holds after the change: an antisymmetric relation may not coexist with
    its inverse. One action is checked on its own when planned; the step, on
    the joint result.

    Raises:
        _RelationBreach: A ``ValueError`` naming the first relation, by key,
            that breaks a rule.
    """
    held = {
        space_relation_key(relation)
        for relation in world.space_relation_graph.relations
    }
    after = (held - removed) | set(added)
    # The cycles of the whole result in one linear pass, not one search per
    # added relation; an added relation on a cycle is one that closes it.
    on_cycles = set(relations_on_cycles(after))
    for key in sorted(added):
        try:
            checked_space_relation(added[key], after, cycles=False)
        except ValueError as exc:
            raise _RelationBreach(added[key], str(exc)) from exc
        if key in on_cycles:
            raise _RelationBreach(added[key], _cycle_message(added[key]))


def _collision_identity(conflict: Conflict) -> tuple[Any, ...]:
    """What makes two write collisions the same one: actions and key."""
    return (frozenset(conflict.action_ids), write_collision_key(conflict))


def _require_settled_writes(
    applied: Sequence[Action],
    plans: Mapping[str, tuple[EffectPlan, ...]],
    resolutions: Sequence[PolicyResolution],
    resolution_plans: Mapping[str, tuple[EffectPlan, ...]],
) -> None:
    """Refuse a decision that leaves a write collision to the order of actions.

    Two resolution actions may not write one key. Two applied actions may
    write one key only if a resolution action writes it too: it is applied
    last, so the policy has said which value holds (F-38). No two applied
    actions, declared or added, may create one id: the second creation has
    nothing to prevail over.
    """
    resolution_actions = [resolution.action for resolution in resolutions]
    clashing = find_write_collisions(resolution_actions, resolution_plans)
    if clashing:
        raise _StepFailure(
            "POLICY-INVALID",
            "Two resolution actions write the same key: "
            + "; ".join(conflict.message for conflict in clashing),
            {"collisions": [conflict.to_dict() for conflict in clashing]},
        )
    everyone = [*applied, *resolution_actions]
    created_twice = [
        conflict
        for conflict in find_write_collisions(everyone, {**plans, **resolution_plans})
        if conflict.details.get("target") == WRITE_TARGET_CREATED_ID
    ]
    if created_twice:
        raise _StepFailure(
            "POLICY-INVALID",
            "The conflict policy keeps actions that create the same id: "
            + "; ".join(conflict.message for conflict in created_twice),
            {"collisions": [conflict.to_dict() for conflict in created_twice]},
        )
    settled = written_keys(
        plan for action in resolution_actions for plan in resolution_plans[action.id]
    )
    unsettled = [
        conflict
        for conflict in find_write_collisions(applied, plans)
        if write_collision_key(conflict) not in settled
    ]
    if unsettled:
        raise _StepFailure(
            "POLICY-INVALID",
            "The conflict policy keeps actions that write the same key, and no "
            "resolution action settles it: "
            + "; ".join(conflict.message for conflict in unsettled),
            {"collisions": [conflict.to_dict() for conflict in unsettled]},
        )


def _inadmissible(action: Action, result: ActionAdmissibilityResult) -> RejectedAction:
    """The rejection of an action whose admissibility is not True."""
    verdict = "not admissible" if result.admissible is False else "undetermined"
    failing = [
        check.code
        for check in (*result.coexistence, *result.prerequisites)
        if check.satisfied is not True
    ]
    return RejectedAction(
        action,
        "INADMISSIBLE",
        f"Action {action.id!r} is {verdict}: {', '.join(failing)}",
        {"admissibility": result.to_dict()},
    )
