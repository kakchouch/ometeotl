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
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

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
from .effects import DELTA_MEMBERSHIP_REMOVE, DELTA_STOCK, EffectPlan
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


def _stock_available(world: World, resource_id: str) -> float:
    """The stored quantity of a stock resource (``Resource.quantity``)."""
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
        return (
            *self._stock_conflicts(world, taken),
            *self._membership_conflicts(world, removals),
        )

    @staticmethod
    def _stock_conflicts(
        world: World, taken: Mapping[str, Mapping[str, float]]
    ) -> list[Conflict]:
        conflicts = []
        for resource_id in sorted(taken):
            amounts = taken[resource_id]
            demanded = sum(amounts[action_id] for action_id in sorted(amounts))
            try:
                available = _stock_available(world, resource_id)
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
