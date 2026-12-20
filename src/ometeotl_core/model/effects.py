"""Single effect semantics for actions (F-40).

An action declares effects (``state_changes`` and ``resource_effects``). This
module is the only place that says what those declarations *mean*: it turns an
:class:`~ometeotl_core.model.actions.Action` into ordered, neutral
:class:`EffectDelta` values with resolved space ids, and defines how the
outcome of a delta sequence is read back (``applied`` and its metadata).

Two consumers apply the deltas to different targets: the projection onto a
perception and (later) the objective transition on the real world. Neither
interprets an effect on its own; each only implements :class:`DeltaApplier`
for its own target. What counts as a known space and which resources are
stocks are injected, so this module knows neither a ``Perception`` nor a
``World``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Container, Mapping, NamedTuple, Optional, Protocol

from .actions import Action, ResourceEffect
from .base import JsonMap, ObjectId, _deep_plain_copy, _require_finite

DELTA_MEMBERSHIP_REMOVE = "membership_remove"
DELTA_MEMBERSHIP_ADD = "membership_add"
DELTA_STOCK = "stock_delta"
DELTA_CONTEXT_UPDATE = "context_update"
DELTA_OBJECT_STATE = "object_state_update"

VALID_DELTA_KINDS: frozenset[str] = frozenset(
    {
        DELTA_MEMBERSHIP_REMOVE,
        DELTA_MEMBERSHIP_ADD,
        DELTA_STOCK,
        DELTA_CONTEXT_UPDATE,
        DELTA_OBJECT_STATE,
    }
)

#: Keys of ``Action.state_changes`` this layer gives a meaning to.
CONTEXT_UPDATES_KEY = "context_updates"
OBJECT_STATE_UPDATES_KEY = "object_state_updates"

#: Effect type of the plan built from an action's ``state_changes``.
STATE_CHANGES_EFFECT_TYPE = "state_changes"

#: Role of the memberships an effect adds or removes when it names none.
DEFAULT_MEMBERSHIP_ROLE = "occupies"


@dataclass(frozen=True)
class EffectDelta:
    """One neutral change an effect asks of its target.

    ``membership_remove`` / ``membership_add`` use ``resource_id`` (the object),
    ``space_id`` and ``role``. ``stock_delta`` uses ``resource_id`` and the
    signed ``quantity``; stock is keyed by resource, not by space.
    ``context_update`` uses ``updates`` (ordered key/value pairs).
    ``object_state_update`` uses ``resource_id`` (the object whose ``state`` is
    written) and ``updates``: each top-level key is set to its value, no key is
    ever deleted.

    ``after_removal`` marks a ``membership_add`` that only applies when the
    ``membership_remove`` before it, in the same plan, removed something: an
    object that is not there cannot move.

    A delta owns its values: context updates are deep-copied from the action
    when planned, so editing the action afterwards does not change the plan.
    A delta that carries mapping values is therefore not hashable.
    """

    kind: str
    resource_id: Optional[ObjectId] = None
    space_id: Optional[ObjectId] = None
    role: Optional[str] = None
    quantity: float = 0.0
    updates: tuple[tuple[str, Any], ...] = ()
    after_removal: bool = False

    def __post_init__(self) -> None:
        if self.kind not in VALID_DELTA_KINDS:
            raise ValueError(f"Unknown effect delta kind: {self.kind}")
        if self.kind == DELTA_CONTEXT_UPDATE:
            return
        if self.kind == DELTA_OBJECT_STATE:
            _require_delta_string(self.resource_id, self.kind, "resource_id")
            for key, _value in self.updates:
                _require_delta_string(key, self.kind, "update key")
            return
        _require_delta_string(self.resource_id, self.kind, "resource_id")
        if self.kind == DELTA_STOCK:
            _require_finite(self.quantity, "EffectDelta quantity")
            return
        _require_delta_string(self.space_id, self.kind, "space_id")
        _require_delta_string(self.role, self.kind, "role")


def _require_delta_string(value: Any, kind: str, field_name: str) -> None:
    """A membership or stock delta must name what it changes."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"A {kind} delta needs a non-empty {field_name}")


@dataclass(frozen=True)
class EffectPlan:
    """The ordered deltas of one declared effect, with what is needed to read
    its outcome.

    ``effect_index`` is the position in ``Action.resource_effects`` (``None``
    for the ``state_changes`` plan). ``space_id`` is the space the effect is
    reported against (source for consume, target for produce and transfer).
    """

    effect_index: Optional[int]
    effect_type: str
    resource_id: Optional[ObjectId]
    quantity: float
    is_stock: bool
    space_id: Optional[ObjectId]
    source_space_id: Optional[ObjectId]
    target_space_id: Optional[ObjectId]
    deltas: tuple[EffectDelta, ...]

    def __post_init__(self) -> None:
        _require_finite(self.quantity, "EffectPlan quantity")
        if (
            self.effect_type != STATE_CHANGES_EFFECT_TYPE
            and self.effect_type not in _SEMANTICS
        ):
            raise ValueError(f"Unknown effect type: {self.effect_type}")


@dataclass(frozen=True)
class EffectOutcome:
    """What applying an :class:`EffectPlan` achieved, as recorded by callers."""

    space_id: Optional[ObjectId]
    applied: bool
    metadata: JsonMap


class DeltaApplier(Protocol):
    """Applies deltas to one target (a projected perception, a world...)."""

    def remove_membership(self, delta: EffectDelta) -> int:
        """Remove matching memberships and return how many were removed."""

    def add_membership(self, delta: EffectDelta) -> bool:
        """Add the membership; return False when it was already present."""

    def apply_stock_delta(self, delta: EffectDelta) -> None:
        """Accumulate the signed quantity of a stock resource."""

    def update_context(self, delta: EffectDelta) -> None:
        """Merge the delta's updates into the target context."""

    def update_object_state(self, delta: EffectDelta) -> None:
        """Set the delta's keys in the state of the object it names.

        Added with object state writes (AM-5). Only an action declaring
        ``object_state_updates`` yields such a delta; an applier without this
        method gets a ``TypeError`` for it, never a write passed over.
        """


def resolve_known_space_id(
    known_space_ids: Container[ObjectId],
    candidate_space_id: Optional[ObjectId],
    *,
    fallback_space_id: ObjectId,
) -> Optional[ObjectId]:
    """Return the candidate if known, else the fallback if known, else None."""
    if candidate_space_id and candidate_space_id in known_space_ids:
        return candidate_space_id
    if fallback_space_id in known_space_ids:
        return fallback_space_id
    return None


def effect_membership_role(effect: ResourceEffect) -> str:
    """The role of the membership *effect* adds or removes (F-40)."""
    return effect.role or DEFAULT_MEMBERSHIP_ROLE


def _remove_delta(effect: ResourceEffect, space_id: ObjectId) -> EffectDelta:
    return EffectDelta(
        kind=DELTA_MEMBERSHIP_REMOVE,
        resource_id=effect.resource_id,
        space_id=space_id,
        role=effect_membership_role(effect),
    )


def _add_delta(
    effect: ResourceEffect, space_id: ObjectId, *, after_removal: bool = False
) -> EffectDelta:
    return EffectDelta(
        kind=DELTA_MEMBERSHIP_ADD,
        resource_id=effect.resource_id,
        space_id=space_id,
        role=effect_membership_role(effect),
        after_removal=after_removal,
    )


def _stock_delta(resource_id: ObjectId, quantity: float) -> EffectDelta:
    return EffectDelta(kind=DELTA_STOCK, resource_id=resource_id, quantity=quantity)


def _consume_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    source_space_id: Optional[ObjectId],
    _target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        return (_stock_delta(effect.resource_id, -effect.quantity),)
    if source_space_id is None:
        return ()
    return (_remove_delta(effect, source_space_id),)


def _produce_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    _source_space_id: Optional[ObjectId],
    target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        return (_stock_delta(effect.resource_id, effect.quantity),)
    if target_space_id is None:
        return ()
    return (_add_delta(effect, target_space_id),)


def _transfer_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    source_space_id: Optional[ObjectId],
    target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        # A side that is not known contributes nothing to the stock; when
        # neither is, a zero delta still records the resource.
        deltas = []
        if source_space_id is not None:
            deltas.append(_stock_delta(effect.resource_id, -effect.quantity))
        if target_space_id is not None:
            deltas.append(_stock_delta(effect.resource_id, effect.quantity))
        if source_space_id is None and target_space_id is None:
            deltas.append(_stock_delta(effect.resource_id, 0.0))
        return tuple(deltas)
    if source_space_id is None or target_space_id is None:
        return ()
    return (
        _remove_delta(effect, source_space_id),
        _add_delta(effect, target_space_id, after_removal=True),
    )


def _object_state_deltas(raw: Any) -> list[EffectDelta]:
    """One ``object_state_update`` delta per object, by object id, keys sorted.

    ``raw`` is ``{object_id: {key: value}}``. Unlike a malformed context
    update, a malformed declaration raises: an object state write that does
    not say what it writes must not pass for one that writes nothing. So
    does an object entry with no key, whose object would otherwise never be
    checked.
    """
    where = f"state_changes[{OBJECT_STATE_UPDATES_KEY!r}]"
    if not isinstance(raw, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(raw).__name__}")
    for object_id in raw:
        _require_delta_string(object_id, DELTA_OBJECT_STATE, "object id")
    deltas = []
    for object_id in sorted(raw):
        updates = raw[object_id]
        if not isinstance(updates, Mapping):
            raise TypeError(
                f"{where}[{object_id!r}] must be a mapping, "
                f"got {type(updates).__name__}"
            )
        if not updates:
            raise ValueError(f"{where}[{object_id!r}] declares no key")
        for key in updates:
            _require_delta_string(key, DELTA_OBJECT_STATE, "update key")
        copied = _deep_plain_copy(dict(updates), f"{where}[{object_id!r}]")
        deltas.append(
            EffectDelta(
                kind=DELTA_OBJECT_STATE,
                resource_id=object_id,
                updates=tuple(sorted(copied.items())),
            )
        )
    return deltas


def _state_changes_plan(action: Action) -> EffectPlan:
    context_updates = action.state_changes.get(CONTEXT_UPDATES_KEY)
    deltas: list[EffectDelta] = []
    if isinstance(context_updates, Mapping):
        deltas.append(
            EffectDelta(
                kind=DELTA_CONTEXT_UPDATE,
                updates=tuple(
                    _deep_plain_copy(dict(context_updates), CONTEXT_UPDATES_KEY).items()
                ),
            )
        )
    if OBJECT_STATE_UPDATES_KEY in action.state_changes:
        deltas.extend(
            _object_state_deltas(action.state_changes[OBJECT_STATE_UPDATES_KEY])
        )
    return EffectPlan(
        effect_index=None,
        effect_type=STATE_CHANGES_EFFECT_TYPE,
        resource_id=None,
        quantity=0.0,
        is_stock=False,
        space_id=None,
        source_space_id=None,
        target_space_id=None,
        deltas=tuple(deltas),
    )


def plan_action_effects(
    action: Action,
    *,
    known_space_ids: Container[ObjectId],
    is_stock_resource: Callable[[ObjectId], bool],
) -> tuple[EffectPlan, ...]:
    """Turn an action's declared effects into ordered plans of neutral deltas.

    The ``state_changes`` plan (when the action has state changes) comes first,
    then one plan per resource effect in declaration order. Effect types this
    layer does not know are skipped and leave no trace.

    Raises:
        TypeError / ValueError: If ``state_changes`` declares object state
            updates that are not ``{object_id: {key: value}}`` with non-empty
            string ids and keys.
    """
    plans: list[EffectPlan] = []
    if action.state_changes:
        plans.append(_state_changes_plan(action))

    for idx, effect in enumerate(action.resource_effects):
        semantics = _SEMANTICS.get(effect.effect_type)
        if semantics is None:
            continue
        is_stock = bool(is_stock_resource(effect.resource_id))
        source_space_id = resolve_known_space_id(
            known_space_ids, effect.source_id, fallback_space_id=action.space_id
        )
        target_space_id = resolve_known_space_id(
            known_space_ids, effect.target_id, fallback_space_id=action.space_id
        )
        plans.append(
            EffectPlan(
                effect_index=idx,
                effect_type=effect.effect_type,
                resource_id=effect.resource_id,
                quantity=effect.quantity,
                is_stock=is_stock,
                space_id=(
                    source_space_id if semantics.reports_source else target_space_id
                ),
                source_space_id=source_space_id,
                target_space_id=target_space_id,
                deltas=semantics.build_deltas(
                    effect, is_stock, source_space_id, target_space_id
                ),
            )
        )
    return tuple(plans)


def _stock_outcome(plan: EffectPlan, **sides: Optional[ObjectId]) -> EffectOutcome:
    """A stock effect always applies; its metadata names the stock method."""
    return EffectOutcome(
        plan.space_id,
        True,
        {"quantity": plan.quantity, "method": DELTA_STOCK, **sides},
    )


def _outcome_consume(plan: EffectPlan, removed: int, _added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(plan)
    return EffectOutcome(
        plan.space_id,
        removed > 0,
        {"quantity": plan.quantity, "removed_membership_count": removed},
    )


def _outcome_produce(plan: EffectPlan, _removed: int, added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(plan)
    return EffectOutcome(plan.space_id, added, {"quantity": plan.quantity})


def _outcome_transfer(plan: EffectPlan, removed: int, added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(
            plan,
            source_space_id=plan.source_space_id,
            target_space_id=plan.target_space_id,
        )
    return EffectOutcome(
        plan.space_id,
        removed > 0 and added,
        {
            "quantity": plan.quantity,
            "source_space_id": plan.source_space_id,
            "target_space_id": plan.target_space_id,
            "removed_membership_count": removed,
        },
    )


class _EffectSemantics(NamedTuple):
    """Everything one effect type means, in one place."""

    build_deltas: Callable[..., tuple[EffectDelta, ...]]
    reports_source: bool  # report the source space (else the target)
    outcome: Callable[[EffectPlan, int, bool], EffectOutcome]


_SEMANTICS: dict[str, _EffectSemantics] = {
    "consume": _EffectSemantics(_consume_deltas, True, _outcome_consume),
    "produce": _EffectSemantics(_produce_deltas, False, _outcome_produce),
    "transfer": _EffectSemantics(_transfer_deltas, False, _outcome_transfer),
}


def _object_state_writer(applier: DeltaApplier) -> Callable[[EffectDelta], None]:
    """The applier's ``update_object_state``; one written before AM-5 raises."""
    writer = getattr(applier, "update_object_state", None)
    if not callable(writer):
        raise TypeError(
            f"{type(applier).__name__} cannot apply an object state write: "
            "it has no update_object_state method (DeltaApplier, F-40)"
        )
    return writer


def apply_effect_plan(plan: EffectPlan, applier: DeltaApplier) -> EffectOutcome:
    """Apply a plan's deltas in order through ``applier`` and read its outcome.

    The conditional rule of a transfer lives here: a ``membership_add`` flagged
    ``after_removal`` is skipped (and counts as not added) unless the removal
    just before it removed at least one membership. The removed count of the
    outcome adds up every removal of the plan.
    """
    removed = 0
    last_removed = 0
    added = False
    for delta in plan.deltas:
        if delta.kind == DELTA_MEMBERSHIP_REMOVE:
            last_removed = applier.remove_membership(delta)
            removed += last_removed
        elif delta.kind == DELTA_MEMBERSHIP_ADD:
            if delta.after_removal and last_removed <= 0:
                continue
            added = applier.add_membership(delta)
        elif delta.kind == DELTA_STOCK:
            applier.apply_stock_delta(delta)
        elif delta.kind == DELTA_OBJECT_STATE:
            _object_state_writer(applier)(delta)
        else:
            applier.update_context(delta)

    if plan.effect_type == STATE_CHANGES_EFFECT_TYPE:
        return EffectOutcome(None, bool(plan.deltas), {})
    return _SEMANTICS[plan.effect_type].outcome(plan, removed, added)
