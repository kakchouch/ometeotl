"""Tests for ometeotl_core.model.effects (single effect semantics, F-40)."""

import dataclasses

import pytest

from ometeotl_core.model.actions import Action, ResourceEffect
from ometeotl_core.model.effects import (
    DELTA_CONTEXT_UPDATE,
    DELTA_MEMBERSHIP_ADD,
    DELTA_MEMBERSHIP_REMOVE,
    DELTA_STOCK,
    STATE_CHANGES_EFFECT_TYPE,
    EffectDelta,
    EffectPlan,
    apply_effect_plan,
    plan_action_effects,
    resolve_known_space_id,
)
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.projection import DefaultProjectionTool

KNOWN = {"s1", "s2"}


def _action(effects=(), state_changes=None, space_id="s1"):
    """Build an action in space s1 with the given effects and state changes."""
    return Action(
        id="a1",
        actor_id="actor",
        world_id="w",
        space_id=space_id,
        resource_effects=list(effects),
        state_changes=dict(state_changes or {}),
    )


def _plan(action, known=None, stock=()):
    """Plan an action's effects against the known spaces and stock resources."""
    return plan_action_effects(
        action,
        known_space_ids=KNOWN if known is None else known,
        is_stock_resource=lambda rid: rid in stock,
    )


def _one(*args, **kwargs):
    """Plan an action and return its single plan."""
    plans = _plan(*args, **kwargs)
    assert len(plans) == 1
    return plans[0]


class _Recorder:
    """Applier that records calls and answers with configured results."""

    def __init__(self, removed=1, added=True):
        self.removed = removed
        self.added = added
        self.calls = []

    def remove_membership(self, delta):
        """Record a removal."""
        self.calls.append(("remove", delta.resource_id, delta.space_id, delta.role))
        return self.removed

    def add_membership(self, delta):
        """Record an addition."""
        self.calls.append(("add", delta.resource_id, delta.space_id, delta.role))
        return self.added

    def apply_stock_delta(self, delta):
        """Record a stock delta."""
        self.calls.append(("stock", delta.resource_id, delta.quantity))

    def update_context(self, delta):
        """Record a context update."""
        self.calls.append(("context", delta.updates))

    def update_object_state(self, delta):
        """Record an object state update."""
        self.calls.append(("object_state", delta.resource_id, delta.updates))


def test_resolve_known_space_id_candidate_fallback_none():
    """Candidate wins if known, then the fallback, else None."""
    assert resolve_known_space_id(KNOWN, "s2", fallback_space_id="s1") == "s2"
    assert resolve_known_space_id(KNOWN, "x", fallback_space_id="s1") == "s1"
    assert resolve_known_space_id(KNOWN, None, fallback_space_id="s1") == "s1"
    assert resolve_known_space_id(KNOWN, "x", fallback_space_id="y") is None
    assert resolve_known_space_id(KNOWN, "", fallback_space_id="y") is None


def test_delta_rejects_unknown_kind():
    """An EffectDelta kind outside the four neutral kinds is refused."""
    with pytest.raises(ValueError):
        EffectDelta(kind="teleport")


def test_consume_membership_known_source_emits_remove():
    """Consuming a non-stock resource removes it from the resolved source."""
    plan = _one(_action([ResourceEffect("r", "consume", 2.0, source_id="s2")]))
    assert plan.effect_index == 0
    assert plan.space_id == "s2"
    assert [d.kind for d in plan.deltas] == [DELTA_MEMBERSHIP_REMOVE]
    delta = plan.deltas[0]
    assert (delta.resource_id, delta.space_id, delta.role) == ("r", "s2", "occupies")


def test_consume_membership_falls_back_to_action_space():
    """An unknown source resolves to the action space when that is known."""
    plan = _one(_action([ResourceEffect("r", "consume", source_id="zzz")]))
    assert plan.deltas[0].space_id == "s1"
    assert plan.space_id == "s1"


def test_consume_membership_unknown_everywhere_has_no_delta():
    """With no known space the consume plan is empty and not applied."""
    action = _action([ResourceEffect("r", "consume", source_id="zzz")], space_id="y")
    plan = _one(action)
    assert plan.deltas == ()
    assert plan.space_id is None
    outcome = apply_effect_plan(plan, _Recorder())
    assert outcome.applied is False
    assert outcome.metadata == {"quantity": 1.0, "removed_membership_count": 0}


def test_consume_membership_outcome_follows_removed_count():
    """Consume is applied iff something was removed; metadata carries the count."""
    plan = _one(_action([ResourceEffect("r", "consume", 3.0)]))
    done = apply_effect_plan(plan, _Recorder(removed=2))
    assert (done.space_id, done.applied) == ("s1", True)
    assert done.metadata == {"quantity": 3.0, "removed_membership_count": 2}
    nothing = apply_effect_plan(plan, _Recorder(removed=0))
    assert nothing.applied is False


def test_consume_stock_is_negative_delta_even_without_known_space():
    """A stock consume is always applied, keyed by resource, not by space."""
    action = _action(
        [ResourceEffect("r", "consume", 4.0, source_id="zzz")], space_id="y"
    )
    plan = _one(action, stock={"r"})
    assert len(plan.deltas) == 1
    assert plan.deltas[0].kind == DELTA_STOCK
    assert plan.deltas[0].quantity == -4.0
    assert plan.deltas[0].space_id is None
    rec = _Recorder()
    outcome = apply_effect_plan(plan, rec)
    assert rec.calls == [("stock", "r", -4.0)]
    assert outcome.applied is True
    assert outcome.metadata == {"quantity": 4.0, "method": "stock_delta"}
    assert outcome.space_id is None


def test_produce_membership_target_and_outcome():
    """Produce adds at the resolved target; applied iff newly added."""
    plan = _one(_action([ResourceEffect("r", "produce", 1.0, target_id="s2")]))
    assert [d.kind for d in plan.deltas] == [DELTA_MEMBERSHIP_ADD]
    assert plan.deltas[0].after_removal is False
    assert plan.deltas[0].role == "occupies"
    assert plan.space_id == "s2"
    added = apply_effect_plan(plan, _Recorder(added=True))
    assert added.applied is True
    assert added.metadata == {"quantity": 1.0}
    present = apply_effect_plan(plan, _Recorder(added=False))
    assert present.applied is False


def test_produce_membership_unknown_target_has_no_delta():
    """Produce into no known space does nothing and is not applied."""
    action = _action([ResourceEffect("r", "produce", target_id="zzz")], space_id="y")
    plan = _one(action)
    assert plan.deltas == ()
    assert apply_effect_plan(plan, _Recorder()).applied is False


def test_produce_stock_is_positive_delta():
    """A stock produce is a positive stock delta, always applied."""
    plan = _one(_action([ResourceEffect("r", "produce", 5.0)]), stock={"r"})
    assert [(d.kind, d.quantity) for d in plan.deltas] == [(DELTA_STOCK, 5.0)]
    outcome = apply_effect_plan(plan, _Recorder())
    assert outcome.applied is True
    assert outcome.space_id == "s1"
    assert outcome.metadata == {"quantity": 5.0, "method": "stock_delta"}


def test_transfer_membership_emits_remove_then_conditional_add():
    """A membership transfer is remove(source) then add(target) after removal."""
    effect = ResourceEffect("r", "transfer", 1.0, source_id="s1", target_id="s2")
    plan = _one(_action([effect]))
    assert [d.kind for d in plan.deltas] == [
        DELTA_MEMBERSHIP_REMOVE,
        DELTA_MEMBERSHIP_ADD,
    ]
    assert [d.space_id for d in plan.deltas] == ["s1", "s2"]
    assert [d.after_removal for d in plan.deltas] == [False, True]
    assert plan.space_id == "s2"


def test_transfer_membership_add_only_when_removal_removed_something():
    """An object that was not removed is not added at the target."""
    effect = ResourceEffect("r", "transfer", 1.0, source_id="s1", target_id="s2")
    plan = _one(_action([effect]))

    moved = _Recorder(removed=1, added=True)
    outcome = apply_effect_plan(plan, moved)
    assert [c[0] for c in moved.calls] == ["remove", "add"]
    assert outcome.applied is True
    assert outcome.metadata == {
        "quantity": 1.0,
        "source_space_id": "s1",
        "target_space_id": "s2",
        "removed_membership_count": 1,
    }

    absent = _Recorder(removed=0, added=True)
    outcome = apply_effect_plan(plan, absent)
    assert [c[0] for c in absent.calls] == ["remove"]
    assert outcome.applied is False
    assert outcome.metadata["removed_membership_count"] == 0

    already_there = _Recorder(removed=1, added=False)
    assert apply_effect_plan(plan, already_there).applied is False


@pytest.mark.parametrize(
    "source,target",
    [("zzz", "s2"), ("s1", "zzz")],
)
def test_transfer_membership_with_unknown_side_falls_back_to_action_space(
    source, target
):
    """Each side is resolved on its own, falling back to the action space."""
    effect = ResourceEffect("r", "transfer", source_id=source, target_id=target)
    plan = _one(_action([effect]))
    assert plan.source_space_id == "s1"
    assert plan.target_space_id == ("s2" if target == "s2" else "s1")
    assert len(plan.deltas) == 2


def test_transfer_membership_unknown_side_has_no_delta():
    """If either side resolves to nothing, no membership delta is emitted."""
    effect = ResourceEffect("r", "transfer", source_id="zzz", target_id="s2")
    plan = _one(_action([effect], space_id="y"))
    assert plan.source_space_id is None
    assert plan.deltas == ()
    outcome = apply_effect_plan(plan, _Recorder())
    assert outcome.applied is False
    assert outcome.metadata["source_space_id"] is None


def test_transfer_stock_both_known_moves_quantity():
    """A stock transfer between two known sides is -q then +q."""
    effect = ResourceEffect("r", "transfer", 2.5, source_id="s1", target_id="s2")
    plan = _one(_action([effect]), stock={"r"})
    assert [d.quantity for d in plan.deltas] == [-2.5, 2.5]
    outcome = apply_effect_plan(plan, _Recorder())
    assert outcome.applied is True
    assert outcome.space_id == "s2"
    assert outcome.metadata == {
        "quantity": 2.5,
        "method": "stock_delta",
        "source_space_id": "s1",
        "target_space_id": "s2",
    }


def test_transfer_stock_one_side_known_contributes_only_that_side():
    """A side that is not known contributes nothing to the stock."""
    known = {"s2"}
    effect = ResourceEffect("r", "transfer", 2.0, source_id="zzz", target_id="s2")
    plan = _one(_action([effect], space_id="y"), known=known, stock={"r"})
    assert [d.quantity for d in plan.deltas] == [2.0]
    effect = ResourceEffect("r", "transfer", 2.0, source_id="s2", target_id="zzz")
    plan = _one(_action([effect], space_id="y"), known=known, stock={"r"})
    assert [d.quantity for d in plan.deltas] == [-2.0]


def test_transfer_stock_neither_known_still_emits_zero_delta():
    """With no known side a 0.0 stock delta still creates the resource key."""
    effect = ResourceEffect("r", "transfer", 9.0, source_id="a", target_id="b")
    plan = _one(_action([effect], space_id="y"), stock={"r"})
    assert [(d.kind, d.resource_id, d.quantity) for d in plan.deltas] == [
        (DELTA_STOCK, "r", 0.0)
    ]
    rec = _Recorder()
    outcome = apply_effect_plan(plan, rec)
    assert rec.calls == [("stock", "r", 0.0)]
    assert outcome.applied is True
    assert outcome.space_id is None


def test_unknown_effect_type_is_skipped_but_keeps_indexes():
    """An unknown effect type leaves no plan; later effects keep their index."""
    effects = [
        ResourceEffect("r", "vaporize"),
        ResourceEffect("r", "produce", target_id="s2"),
    ]
    plans = _plan(_action(effects))
    assert [(p.effect_index, p.effect_type) for p in plans] == [(1, "produce")]


def test_state_changes_context_updates_mapping_emits_context_delta():
    """A mapping of context_updates becomes one ordered context_update delta."""
    action = _action(state_changes={"context_updates": {"b": 1, "a": 2}, "other": 3})
    plan = _one(action)
    assert plan.effect_index is None
    assert plan.effect_type == STATE_CHANGES_EFFECT_TYPE
    assert [d.kind for d in plan.deltas] == [DELTA_CONTEXT_UPDATE]
    assert plan.deltas[0].updates == (("b", 1), ("a", 2))
    rec = _Recorder()
    outcome = apply_effect_plan(plan, rec)
    assert rec.calls == [("context", (("b", 1), ("a", 2)))]
    assert outcome.applied is True
    assert outcome.metadata == {}
    assert outcome.space_id is None


@pytest.mark.parametrize(
    "raw, error",
    [
        ("text", TypeError),
        (3, TypeError),
        (["a"], TypeError),
        (None, TypeError),
        ({}, ValueError),
        ({"": 1}, ValueError),
    ],
)
def test_state_changes_malformed_context_updates_are_refused(raw, error):
    """A context write that does not say what it writes is refused when planned.

    Before, a non-mapping was ignored in silence and the action applied as if
    it wrote nothing; an object state write was already refused this way.
    """
    with pytest.raises(error):
        _plan(_action(state_changes={"context_updates": raw}))


def test_state_changes_without_context_updates_key_is_not_applied():
    """State changes without context_updates still yield a (not applied) plan."""
    plan = _one(_action(state_changes={"flag": True}))
    assert plan.deltas == ()


def test_no_state_changes_no_plan():
    """An action without state changes or effects plans nothing."""
    assert _plan(_action()) == ()


def test_plans_are_ordered_state_changes_first_then_declaration_order():
    """State changes come first, then resource effects with their index."""
    effects = [
        ResourceEffect("r2", "produce", target_id="s2"),
        ResourceEffect("r1", "consume", source_id="s1"),
        ResourceEffect("r2", "produce", target_id="s2"),
    ]
    plans = _plan(_action(effects, state_changes={"context_updates": {"k": 1}}))
    assert [(p.effect_index, p.effect_type, p.resource_id) for p in plans] == [
        (None, "state_changes", None),
        (0, "produce", "r2"),
        (1, "consume", "r1"),
        (2, "produce", "r2"),
    ]


def test_membership_deltas_default_to_the_occupies_role():
    """An effect that names no role adds and removes 'occupies' (F-40)."""
    effects = [
        ResourceEffect("r", "consume", source_id="s1"),
        ResourceEffect("r", "produce", target_id="s2"),
        ResourceEffect("r", "transfer", source_id="s1", target_id="s2"),
    ]
    roles = [
        d.role
        for p in _plan(_action(effects))
        for d in p.deltas
        if d.kind in (DELTA_MEMBERSHIP_ADD, DELTA_MEMBERSHIP_REMOVE)
    ]
    assert roles == ["occupies"] * 4


def test_membership_deltas_carry_the_role_the_effect_names():
    """AM-1: an effect may name the role of the membership it moves."""
    effects = [
        ResourceEffect("r", "consume", source_id="s1", role="controls"),
        ResourceEffect("r", "produce", target_id="s2", role="controls"),
        ResourceEffect("r", "transfer", source_id="s1", target_id="s2", role="hosts"),
    ]
    roles = [
        d.role
        for p in _plan(_action(effects))
        for d in p.deltas
        if d.kind in (DELTA_MEMBERSHIP_ADD, DELTA_MEMBERSHIP_REMOVE)
    ]
    assert roles == ["controls", "controls", "hosts", "hosts"]


def test_resource_effect_role_serializes_and_defaults_to_none():
    """Schema 1.1 writes the role; a 1.0 effect without it reads as None."""
    plain = ResourceEffect("r", "consume")
    named = ResourceEffect("r", "consume", role="controls")
    assert plain.to_dict()["role"] is None
    assert named.to_dict()["role"] == "controls"
    assert ResourceEffect.from_dict(named.to_dict()) == named
    old = {"resource_id": "r", "effect_type": "consume", "quantity": 1.0}
    assert ResourceEffect.from_dict(old).role is None


@pytest.mark.parametrize(
    ("role", "error"), [("", ValueError), (5, TypeError), (["x"], TypeError)]
)
def test_resource_effect_role_is_a_non_empty_string(role, error):
    """At construction and on import, a role is None or a non-empty string."""
    with pytest.raises(error):
        ResourceEffect("r", "consume", role=role)
    with pytest.raises(error):
        ResourceEffect.from_dict(
            {"resource_id": "r", "effect_type": "consume", "role": role}
        )


def test_projection_moves_only_the_membership_of_the_named_role():
    """Consuming 'controls' leaves the resource's 'occupies' membership alone."""
    from ometeotl_core.model.perception import PerceivedMembership, PerceivedSpace
    from ometeotl_core.model.spaces import Space, SpaceObjectMembership

    perception = Perception(
        id="p",
        actor_id="actor",
        source_id="w",
        perceived_spaces={"s1": PerceivedSpace(space=Space(id="s1"))},
        perceived_memberships=[
            PerceivedMembership(SpaceObjectMembership("r", "s1", role))
            for role in ("occupies", "controls")
        ],
    )
    action = _action([ResourceEffect("r", "consume", source_id="s1", role="controls")])
    action.actor_id = "actor"
    projection = DefaultProjectionTool().project_action(action, perception)
    remaining = [
        m.membership.role
        for m in projection.projected_state.perception.perceived_memberships
    ]
    assert remaining == ["occupies"]
    change = projection.projected_state.changes[0]
    assert (change.applied, change.metadata["removed_membership_count"]) == (True, 1)


def test_stock_flag_is_read_per_resource():
    """Only the resources the predicate calls stock use stock deltas."""
    effects = [
        ResourceEffect("gold", "produce", 1.0),
        ResourceEffect("ore", "produce", 1.0),
    ]
    plans = _plan(_action(effects), stock={"gold"})
    assert [p.is_stock for p in plans] == [True, False]
    assert [p.deltas[0].kind for p in plans] == [DELTA_STOCK, DELTA_MEMBERSHIP_ADD]


def test_plans_and_deltas_are_immutable():
    """Plans, deltas and their collections cannot be modified in place."""
    plan = _one(_action([ResourceEffect("r", "produce", target_id="s2")]))
    assert isinstance(plan.deltas, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.deltas = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        plan.deltas[0].space_id = "s1"
    ctx = _one(_action(state_changes={"context_updates": {"k": 1}}))
    assert isinstance(ctx.deltas[0].updates, tuple)


def test_planning_is_deterministic_and_does_not_touch_the_action():
    """Planning twice gives equal plans and leaves the action unchanged."""
    effects = [ResourceEffect("r", "transfer", 2.0, source_id="s1", target_id="s2")]
    action = _action(effects, state_changes={"context_updates": {"k": 1}})
    before = (list(action.resource_effects), dict(action.state_changes))
    assert _plan(action) == _plan(action)
    assert (action.resource_effects, action.state_changes) == before


class _Sequenced(_Recorder):
    """Applier whose successive removals answer the given counts in order."""

    def __init__(self, removals, added=True):
        super().__init__(added=added)
        self._removals = list(removals)

    def remove_membership(self, delta):
        """Record a removal and answer the next configured count."""
        super().remove_membership(delta)
        return self._removals.pop(0)


def _membership_plan(*deltas, effect_type="transfer"):
    """Build a hand-made membership plan from the given deltas."""
    return EffectPlan(
        effect_index=0,
        effect_type=effect_type,
        resource_id="r",
        quantity=1.0,
        is_stock=False,
        space_id="s3",
        source_space_id="s1",
        target_space_id="s3",
        deltas=tuple(deltas),
    )


def _remove(space_id):
    """A membership_remove delta for resource r."""
    return EffectDelta(DELTA_MEMBERSHIP_REMOVE, "r", space_id, "occupies")


def _add_after_removal(space_id):
    """A conditional membership_add delta for resource r."""
    return EffectDelta(
        DELTA_MEMBERSHIP_ADD, "r", space_id, "occupies", after_removal=True
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": DELTA_MEMBERSHIP_ADD},
        {"kind": DELTA_MEMBERSHIP_ADD, "resource_id": "r", "space_id": "s"},
        {"kind": DELTA_MEMBERSHIP_REMOVE, "resource_id": "r", "role": "occupies"},
        {"kind": DELTA_MEMBERSHIP_REMOVE, "space_id": "s", "role": "occupies"},
        {"kind": DELTA_MEMBERSHIP_ADD, "resource_id": "", "space_id": "s"},
        {"kind": DELTA_STOCK},
        {"kind": DELTA_STOCK, "resource_id": 5},
        {"kind": DELTA_STOCK, "resource_id": "r", "quantity": float("nan")},
        {"kind": DELTA_STOCK, "resource_id": "r", "quantity": float("inf")},
    ],
)
def test_delta_refuses_missing_or_invalid_fields(kwargs):
    """A delta must name what it changes, and a stock quantity must be finite."""
    with pytest.raises(ValueError):
        EffectDelta(**kwargs)


def test_well_formed_deltas_are_accepted():
    """Each kind accepts the fields it needs and nothing more."""
    EffectDelta(DELTA_MEMBERSHIP_ADD, "r", "s", "occupies")
    EffectDelta(DELTA_STOCK, "r", quantity=-2.0)
    EffectDelta(DELTA_CONTEXT_UPDATE, updates=(("k", 1),))


def test_plan_refuses_unknown_effect_type_and_non_finite_quantity():
    """A hand-built plan cannot carry an effect type or quantity nobody reads."""
    with pytest.raises(ValueError):
        _membership_plan(effect_type="vaporize")
    with pytest.raises(ValueError):
        dataclasses.replace(_membership_plan(), quantity=float("nan"))


def test_unknown_effect_type_never_reaches_the_target():
    """The refusal happens before any delta is applied."""
    recorder = _Recorder()
    with pytest.raises(ValueError):
        apply_effect_plan(_membership_plan(_remove("s1"), effect_type="x"), recorder)
    assert recorder.calls == []


def test_removed_count_adds_up_every_removal():
    """Two removals report their total, not only the last one."""
    applier = _Sequenced([1, 2])
    outcome = apply_effect_plan(_membership_plan(_remove("s1"), _remove("s2")), applier)
    assert outcome.metadata["removed_membership_count"] == 3


def test_conditional_add_follows_the_removal_just_before_it():
    """An after_removal add reads the removal that precedes it."""
    skipped = _Sequenced([1, 0])
    outcome = apply_effect_plan(
        _membership_plan(_remove("s1"), _remove("s2"), _add_after_removal("s3")),
        skipped,
    )
    assert [call[0] for call in skipped.calls] == ["remove", "remove"]
    assert outcome.applied is False
    assert outcome.metadata["removed_membership_count"] == 1

    done = _Sequenced([0, 1])
    outcome = apply_effect_plan(
        _membership_plan(_remove("s1"), _remove("s2"), _add_after_removal("s3")),
        done,
    )
    assert [call[0] for call in done.calls] == ["remove", "remove", "add"]
    assert outcome.applied is True


def test_context_updates_are_detached_from_the_action():
    """Editing the action after planning leaves the plan unchanged."""
    action = _action(state_changes={"context_updates": {"k": {"n": 1}}})
    plan = _one(action)
    action.state_changes["context_updates"]["k"]["n"] = 2
    assert plan.deltas[0].updates == (("k", {"n": 1}),)


def test_projection_context_is_detached_from_action_and_plan():
    """The projected context owns its values: editing it changes nothing else."""
    action = _action(state_changes={"context_updates": {"k": {"n": 1}}})
    action.actor_id = "actor"
    perception = Perception(id="p", actor_id="actor", source_id="w")
    projection = DefaultProjectionTool().project_action(action, perception)
    projected = projection.projected_state.perception
    projected.context["k"]["n"] = 99
    assert action.state_changes["context_updates"]["k"] == {"n": 1}


@pytest.mark.parametrize(
    "build",
    [
        lambda: ResourceEffect("", "consume"),
        lambda: ResourceEffect.from_dict({"resource_id": "", "effect_type": "consume"}),
    ],
)
def test_resource_effect_needs_a_resource(build):
    """An empty resource id is refused when built, not later at planning."""
    with pytest.raises(ValueError):
        build()
