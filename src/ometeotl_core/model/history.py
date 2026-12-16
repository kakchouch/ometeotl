"""The clock and history of a world (F-39).

A :class:`~ometeotl_core.model.world.World` counts the steps of the objective
transition with a monotonic integer clock and keeps an append-only history of
:class:`TransitionRecord`\\ s: the actions a step applied, the ones it rejected
and why, and the origin of the resolution actions a conflict policy added
(F-38). The clock counts steps; how long a step lasts is an interpretation
that stays outside the core (A-21).

The past is certain (A-8), so it cannot be edited: a record is frozen down to
the payloads it holds, and :class:`WorldHistory` only grows through
:meth:`WorldHistory.record_step`, which appends a record and advances the
clock together. A history may be bounded (``max_records``); the records it
drops are counted in ``dropped_records``, which every export carries, so a
truncation is never silent. In authority mode, recording a step or changing
the bound needs the authority token.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping, Optional, Union

from .actions import Action
from .base import (
    JsonMap,
    TokenGuardedStore,
    _nested_list_from_data,
    _optional_field,
    _optional_mapping_from_data,
    _plain_json_mapping,
    _require_count,
    _require_mapping_payload,
    _require_text,
    _required_field,
    _required_string,
)

ActionLike = Union[Action, Mapping[str, Any]]


def _frozen(value: Any) -> Any:
    """A read-only form of a plain JSON value (mappings and lists frozen)."""
    if isinstance(value, Mapping):
        return MappingProxyType({key: _frozen(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_frozen(item) for item in value)
    return value


def _thawed(value: Any) -> Any:
    """The plain JSON form of a value frozen by :func:`_frozen`."""
    if isinstance(value, Mapping):
        return {key: _thawed(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thawed(item) for item in value]
    return value


def _frozen_json(value: Any, where: str) -> Any:
    """Copy *value*, check it is plain JSON, and freeze it."""
    # A frozen value (from another record) is thawed first: the copy only
    # walks plain dicts and lists.
    return _frozen(_plain_json_mapping(_thawed(value), where))


def _frozen_action(action: Any, where: str) -> Any:
    """The canonical, frozen payload of an action.

    An ``Action`` is exported; a mapping is read as an action payload first,
    so a record only ever holds an action the library itself would accept.
    """
    if isinstance(action, Action):
        payload = action.to_dict()
    elif isinstance(action, Mapping):
        payload = Action.from_dict(_thawed(action)).to_dict()
    else:
        raise TypeError(
            f"{where} must be an Action or an action payload, "
            f"got {type(action).__name__}"
        )
    return _frozen_json(payload, where)


class _Immutable:
    """A value whose content is frozen: copies share it, pickles rebuild it.

    ``MappingProxyType`` cannot be pickled or deep-copied, and an immutable
    value needs no copy anyway. Its payloads are mappings, which do not hash,
    so the value does not either: a subclass sets ``__hash__ = None`` rather
    than inherit a dataclass hash that would raise.
    """

    def __copy__(self) -> Any:
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Any:
        return self

    def __reduce__(self) -> tuple[Any, tuple[JsonMap]]:
        return (type(self).from_dict, (self.to_dict(),))  # type: ignore[attr-defined]


@dataclass(frozen=True, eq=True)
class ResolutionOrigin(_Immutable):
    """Where a resolution action comes from (F-38, A-4, A-8).

    ``policy`` names the conflict policy that added the action; ``resolves``
    lists the ids of the conflicting actions it resolves, sorted, each once.
    """

    policy: str
    resolves: tuple[str, ...]

    def __post_init__(self) -> None:
        _require_text(self.policy, "ResolutionOrigin policy")
        if isinstance(self.resolves, (str, bytes)) or not isinstance(
            self.resolves, (list, tuple)
        ):
            raise TypeError(
                "ResolutionOrigin resolves must be a list of action ids, "
                f"got {type(self.resolves).__name__}"
            )
        for action_id in self.resolves:
            _require_text(action_id, "ResolutionOrigin resolved action id")
        if not self.resolves:
            raise ValueError("A resolution action resolves at least one action")
        if len(set(self.resolves)) != len(self.resolves):
            raise ValueError("ResolutionOrigin resolves an action id twice")
        object.__setattr__(self, "resolves", tuple(sorted(self.resolves)))

    def to_dict(self) -> JsonMap:
        """Serialize the origin in canonical form."""
        return {"policy": self.policy, "resolves": list(self.resolves)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ResolutionOrigin":
        """Reconstruct an origin; raises ``TypeError`` / ``ValueError`` only."""
        owner = cls.__name__
        return cls(
            policy=_required_string(data, "policy", owner),
            resolves=tuple(_nested_list_from_data(data, "resolves")),
        )


@dataclass(frozen=True, eq=True)
class RecordedAction(_Immutable):
    """An action a step applied, with its origin if a policy added it.

    ``action`` is the action's canonical payload, frozen. ``origin`` is
    ``None`` for an action its actor declared, and a :class:`ResolutionOrigin`
    for a resolution action (F-38): the two are never confused.
    """

    action: Any
    origin: Optional[ResolutionOrigin] = None

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "action", _frozen_action(self.action, "RecordedAction action")
        )
        if self.origin is not None and not isinstance(self.origin, ResolutionOrigin):
            raise TypeError(
                "RecordedAction origin must be a ResolutionOrigin or None, "
                f"got {type(self.origin).__name__}"
            )

    @property
    def action_id(self) -> str:
        """The id of the recorded action."""
        return str(self.action["id"])

    @property
    def is_resolution(self) -> bool:
        """Whether a conflict policy, not an actor, added this action."""
        return self.origin is not None

    def to_action(self) -> Action:
        """A new ``Action`` built from the recorded payload."""
        return Action.from_dict(_thawed(self.action))

    def to_dict(self) -> JsonMap:
        """Serialize the recorded action in canonical form."""
        return {
            "action": _thawed(self.action),
            "origin": None if self.origin is None else self.origin.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RecordedAction":
        """Reconstruct a recorded action; raises ``TypeError`` / ``ValueError``."""
        payload = _require_mapping_payload(data)
        raw_origin = _optional_field(payload, "origin")
        return cls(
            action=_required_field(payload, "action", cls.__name__),
            origin=(
                None if raw_origin is None else ResolutionOrigin.from_dict(raw_origin)
            ),
        )


@dataclass(frozen=True, eq=True)
class RejectedAction(_Immutable):
    """An action a step rejected, and why (F-38).

    ``code`` and ``message`` state the reason; ``details`` carries plain JSON
    worth keeping (an admissibility result, a conflict). Frozen, like the
    action payload.
    """

    action: Any
    code: str
    message: str
    details: Any = field(default_factory=dict)

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "action", _frozen_action(self.action, "RejectedAction action")
        )
        _require_text(self.code, "RejectedAction code")
        _require_text(self.message, "RejectedAction message")
        object.__setattr__(
            self, "details", _frozen_json(self.details, "RejectedAction details")
        )

    @property
    def action_id(self) -> str:
        """The id of the rejected action."""
        return str(self.action["id"])

    def to_dict(self) -> JsonMap:
        """Serialize the rejected action in canonical form."""
        return {
            "action": _thawed(self.action),
            "code": self.code,
            "message": self.message,
            "details": _thawed(self.details),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RejectedAction":
        """Reconstruct a rejected action; raises ``TypeError`` / ``ValueError``."""
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        return cls(
            action=_required_field(payload, "action", owner),
            code=_required_string(payload, "code", owner),
            message=_required_string(payload, "message", owner),
            details=_optional_mapping_from_data(payload, "details", owner),
        )


@dataclass(frozen=True, eq=True)
class TransitionRecord(_Immutable):
    """What one step of the objective transition did (F-39).

    ``step`` is the clock value during the step (the interaction time of its
    temporal checks); recording it advances the clock to ``step + 1``.
    ``applied`` lists the applied actions in the order they were applied,
    declared and resolution actions alike; ``rejected`` the rejected ones.
    An action id appears once in a record.
    """

    step: int
    applied: tuple[RecordedAction, ...] = ()
    rejected: tuple[RejectedAction, ...] = ()
    metadata: Any = field(default_factory=dict)

    __hash__ = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        _require_count(self.step, "TransitionRecord step")
        object.__setattr__(self, "applied", self._entries("applied", RecordedAction))
        object.__setattr__(self, "rejected", self._entries("rejected", RejectedAction))
        ids = [entry.action_id for entry in (*self.applied, *self.rejected)]
        if len(set(ids)) != len(ids):
            raise ValueError(
                "TransitionRecord lists an action twice: "
                f"{sorted({i for i in ids if ids.count(i) > 1})}"
            )
        object.__setattr__(
            self, "metadata", _frozen_json(self.metadata, "TransitionRecord metadata")
        )

    def _entries(self, name: str, entry_type: type) -> tuple[Any, ...]:
        value = getattr(self, name)
        if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
            raise TypeError(
                f"TransitionRecord {name} must be a list, got {type(value).__name__}"
            )
        for entry in value:
            if not isinstance(entry, entry_type):
                raise TypeError(
                    f"TransitionRecord {name} entries must be {entry_type.__name__}, "
                    f"got {type(entry).__name__}"
                )
        return tuple(value)

    def to_llm_view(self) -> JsonMap:
        """A compact view of the step for an AI reader (P-6).

        Who did what, what was rejected and why, and which actions a policy
        added: the objective past (``certain``), not a perception of it.
        """

        def summary(action: Any) -> JsonMap:
            return {
                "action_id": str(action["id"]),
                "actor_id": action.get("actor_id"),
                "action_type": action.get("action_type"),
                "space_id": action.get("space_id"),
            }

        return {
            "kind": "transition_record",
            "epistemic_status": "certain",
            "step": self.step,
            "applied": [
                {
                    **summary(entry.action),
                    "resolution": (
                        None if entry.origin is None else entry.origin.to_dict()
                    ),
                }
                for entry in self.applied
            ],
            "rejected": [
                {**summary(entry.action), "code": entry.code, "message": entry.message}
                for entry in self.rejected
            ],
        }

    def to_dict(self) -> JsonMap:
        """Serialize the record in canonical form."""
        return {
            "step": self.step,
            "applied": [entry.to_dict() for entry in self.applied],
            "rejected": [entry.to_dict() for entry in self.rejected],
            "metadata": _thawed(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TransitionRecord":
        """Reconstruct a record; raises ``TypeError`` / ``ValueError`` only."""
        payload = _require_mapping_payload(data)
        return cls(
            step=_required_field(payload, "step", cls.__name__),
            applied=tuple(
                RecordedAction.from_dict(entry)
                for entry in _nested_list_from_data(payload, "applied")
            ),
            rejected=tuple(
                RejectedAction.from_dict(entry)
                for entry in _nested_list_from_data(payload, "rejected")
            ),
            metadata=_optional_mapping_from_data(payload, "metadata", cls.__name__),
        )


class WorldHistory(TokenGuardedStore):
    """The clock of a world and the records of its steps (F-39).

    * ``clock``: the number of the next step; it only grows, by one per
      recorded step.
    * ``records``: the retained records, oldest first, as a tuple. Their
      steps follow each other and the last one is ``clock - 1``.
    * ``max_records``: the bound of the history, or ``None`` (unbounded).
    * ``dropped_records``: how many of the oldest records the bound dropped.

    Every counted step is accounted for: ``dropped_records + len(records)``
    is always ``clock``, so a missing record cannot pass for a shorter past.
    The only way forward is :meth:`record_step`. In authority mode it, and
    :meth:`set_max_records`, need the world's authority token.
    """

    def __init__(
        self,
        records: Any = (),
        *,
        clock: int = 0,
        max_records: Optional[int] = None,
        dropped_records: int = 0,
    ) -> None:
        _require_count(clock, "WorldHistory clock")
        _require_count(dropped_records, "WorldHistory dropped_records")
        _check_max_records(max_records)
        if isinstance(records, (str, bytes)) or not isinstance(records, (list, tuple)):
            raise TypeError(
                f"WorldHistory records must be a list, got {type(records).__name__}"
            )
        for record in records:
            if not isinstance(record, TransitionRecord):
                raise TypeError(
                    "WorldHistory records must be TransitionRecord, "
                    f"got {type(record).__name__}"
                )
        steps = [record.step for record in records]
        if steps and steps != list(range(steps[0], steps[0] + len(steps))):
            raise ValueError(
                f"WorldHistory record steps must follow each other: {steps}"
            )
        if steps and steps[-1] != clock - 1:
            raise ValueError(
                f"The last record is step {steps[-1]}, but the clock is {clock}: "
                "the last recorded step is always clock - 1"
            )
        if dropped_records + len(steps) != clock:
            # Every step the clock counted is either kept or counted as
            # dropped: a missing record cannot pass for a shorter past.
            raise ValueError(
                f"WorldHistory accounts for {dropped_records + len(steps)} steps "
                f"({len(steps)} kept, {dropped_records} dropped), but its clock "
                f"counted {clock}"
            )
        if max_records is not None and len(steps) > max_records:
            raise ValueError(
                f"WorldHistory holds {len(steps)} records, more than its bound "
                f"of {max_records}"
            )
        self._clock = clock
        self._records: list[TransitionRecord] = list(records)
        self._max_records = max_records
        self._dropped_records = dropped_records

    @property
    def clock(self) -> int:
        """The number of the next step (the steps recorded so far)."""
        return self._clock

    @property
    def records(self) -> tuple[TransitionRecord, ...]:
        """The retained records, oldest first."""
        return tuple(self._records)

    @property
    def max_records(self) -> Optional[int]:
        """The bound of the history, or ``None``."""
        return self._max_records

    @property
    def dropped_records(self) -> int:
        """How many of the oldest records the bound dropped."""
        return self._dropped_records

    def record_step(
        self, record: TransitionRecord, authority_token: Optional[str] = None
    ) -> None:
        """Append the record of the current step and advance the clock by one.

        Raises:
            PermissionError: In authority mode, without the token.
            TypeError: If *record* is not a ``TransitionRecord``.
            ValueError: If the record is not for the current step
                (``record.step != clock``).
        """
        self._assert_mutation_allowed(authority_token)
        if not isinstance(record, TransitionRecord):
            raise TypeError(
                f"record must be a TransitionRecord, got {type(record).__name__}"
            )
        if record.step != self._clock:
            raise ValueError(
                f"The record is for step {record.step}, but the current step is "
                f"{self._clock}"
            )
        self._records.append(record)
        self._clock += 1
        self._drop_beyond_bound()

    def set_max_records(
        self, max_records: Optional[int], authority_token: Optional[str] = None
    ) -> None:
        """Bound the history (``None``: unbounded); drops the excess now.

        Raises:
            PermissionError: In authority mode, without the token.
            TypeError / ValueError: If the bound is not ``None`` or an ``int``
                of at least 1.
        """
        self._assert_mutation_allowed(authority_token)
        _check_max_records(max_records)
        self._max_records = max_records
        self._drop_beyond_bound()

    def _drop_beyond_bound(self) -> None:
        if self._max_records is None:
            return
        excess = len(self._records) - self._max_records
        if excess > 0:
            del self._records[:excess]
            self._dropped_records += excess

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, WorldHistory):
            return NotImplemented
        return (
            self._clock == other._clock
            and self._max_records == other._max_records
            and self._dropped_records == other._dropped_records
            and self._records == other._records
        )

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return (
            f"WorldHistory(clock={self._clock}, records={len(self._records)}, "
            f"max_records={self._max_records}, "
            f"dropped_records={self._dropped_records})"
        )

    def to_dict(self) -> JsonMap:
        """Serialize the clock and the history in canonical form."""
        return {
            "clock": self._clock,
            "max_records": self._max_records,
            "dropped_records": self._dropped_records,
            "records": [record.to_dict() for record in self._records],
        }

    @classmethod
    def from_dict(cls, data: Optional[Mapping[str, Any]]) -> "WorldHistory":
        """Reconstruct a history; an absent one is a clock of 0, no records.

        A world exported before schema 1.1 has no ``history``: it imports as
        a fresh history (F-39).

        Raises:
            TypeError: If the payload or a field has a wrong type.
            ValueError: If a value is refused or the records do not agree with
                the clock.
        """
        if data is None:
            return cls()
        payload = _require_mapping_payload(data)
        return cls(
            tuple(
                TransitionRecord.from_dict(record)
                for record in _nested_list_from_data(payload, "records")
            ),
            clock=_optional_field(payload, "clock", 0),
            max_records=_optional_field(payload, "max_records"),
            dropped_records=_optional_field(payload, "dropped_records", 0),
        )


def _check_max_records(max_records: Any) -> None:
    """A bound is ``None`` or an ``int`` of at least 1."""
    if max_records is not None:
        _require_count(max_records, "WorldHistory max_records", minimum=1)
