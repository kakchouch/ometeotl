"""Tests for the objective transition (F-38): one atomic step on the world."""

import random

import pytest

from ometeotl_core.model import (
    ActionAdmissibilityTool,
    Actor,
    Conflict,
    ConflictDetector,
    ConflictPolicy,
    DefaultActionAdmissibilityTool,
    DefaultTransitionTool,
    PolicyDecision,
    PolicyRejection,
    PolicyResolution,
    RejectConflictsPolicy,
    ResourceOverConsumptionDetector,
)
from tests.ometeotl_core.model._transition_worlds import (
    TOKEN,
    act,
    build_world,
    consume,
    holders,
    need,
    produce,
    transfer,
)


@pytest.fixture(name="world")
def world_fixture():
    """A fresh world at clock 0."""
    return build_world()


def apply(world, *actions, tool=None, token=None):
    """Apply one step with the default tool (or *tool*)."""
    return (tool or DefaultTransitionTool()).apply(
        world, list(actions), authority_token=token
    )


def rejected_codes(result):
    """(action_id, code) of the rejected actions of an applied step."""
    return [(entry.action_id, entry.code) for entry in result.record.rejected]


def applied_ids(result):
    """Ids of the applied actions, in application order."""
    return [entry.action_id for entry in result.record.applied]


# ---------------------------------------------------------------------------
# Steps, clock and canonical order
# ---------------------------------------------------------------------------


def test_an_empty_step_lets_time_pass(world):
    """No action is still a step: recorded, and the clock advances."""
    result = apply(world)
    assert result.applied and result.step == 0
    assert world.clock == 1
    assert world.history.records == (result.record,)
    assert (result.record.applied, result.record.rejected) == ((), ())


def test_actions_are_applied_in_canonical_order(world):
    """Application order is by id, whatever order they were submitted in."""
    result = apply(world, act("c"), act("a"), act("b", "bob"))
    assert applied_ids(result) == ["a", "b", "c"]


def test_the_outcome_does_not_depend_on_submission_order():
    """Shuffled submissions give the same record and the same world."""
    actions = [
        act("a-fuel", effects=[consume("fuel", 3)]),
        act("b-fuel", "bob", effects=[consume("fuel", 4)]),
        act("a-move", effects=[transfer("crate", "s1", "s2")]),
        act("x-bad", "carol"),
    ]
    exports = set()
    for seed in range(5):
        world = build_world()
        shuffled = list(actions)
        random.Random(seed).shuffle(shuffled)
        result = DefaultTransitionTool().apply(world, shuffled)
        exports.add(repr((result.to_dict(), world.to_dict())))
    assert len(exports) == 1


def test_steps_follow_each_other(world):
    """Each step runs at the current clock and records that step."""
    first = apply(world, act("a1"))
    second = apply(world, act("a2"))
    assert (first.step, second.step, world.clock) == (0, 1, 2)
    assert [record.step for record in world.history.records] == [0, 1]


# ---------------------------------------------------------------------------
# Admissibility: only True goes on
# ---------------------------------------------------------------------------


def test_an_inadmissible_action_is_rejected_with_its_admissibility(world):
    """An unknown actor fails the spatial check: rejected, with the result."""
    result = apply(world, act("x", "carol"), act("a"))
    assert rejected_codes(result) == [("x", "INADMISSIBLE")]
    details = result.record.rejected[0].details
    assert details["admissibility"]["admissible"] is False
    assert applied_ids(result) == ["a"]


def test_an_undetermined_action_is_rejected_too(world):
    """A prerequisite nobody evaluates is not a pass: undetermined rejects."""
    result = apply(world, act("a", prerequisites=[need("licence", "heavy")]))
    assert rejected_codes(result) == [("a", "INADMISSIBLE")]
    admissibility = result.record.rejected[0].details["admissibility"]
    assert admissibility["admissible"] is None
    assert "undetermined" in result.record.rejected[0].message


def test_an_action_of_another_world_is_rejected(world):
    """The spatial check refuses an action meant for another world."""
    result = apply(world, act("a", world_id="elsewhere"))
    assert rejected_codes(result) == [("a", "INADMISSIBLE")]


def test_an_actor_without_validity_exists_at_any_step(world):
    """Option 2: no declared validity is no constraint, at every clock value."""
    for _ in range(3):
        assert applied_ids(apply(world, act(f"a{world.clock}"))) == [
            f"a{world.clock - 1}"
        ]


def test_admissibility_runs_at_the_world_clock(world):
    """An actor valid until step 0 acts at step 0, not at step 1 (F-39)."""
    mayfly = Actor(id="mayfly")
    mayfly.attributes["validity"] = {"start": 0, "end": 0}
    world.add_object_to_space(mayfly, "s1")
    assert applied_ids(apply(world, act("m0", "mayfly"))) == ["m0"]
    assert rejected_codes(apply(world, act("m1", "mayfly"))) == [("m1", "INADMISSIBLE")]


def test_a_prerequisite_is_checked_against_the_world(world):
    """The resource prerequisite reads the world's quantity before the step."""
    result = apply(
        world,
        act("ok", prerequisites=[need("resource", "fuel", 5)]),
        act("ko", "bob", prerequisites=[need("resource", "fuel", 6)]),
    )
    assert applied_ids(result) == ["ok"]
    assert rejected_codes(result) == [("ko", "INADMISSIBLE")]


# ---------------------------------------------------------------------------
# Effects on the world (F-40)
# ---------------------------------------------------------------------------


def test_stock_effects_change_the_quantity(world):
    """Consume and produce move the stored quantity."""
    apply(world, act("a", effects=[consume("fuel", 2), produce("fuel", 0.5)]))
    assert world.model_registry.get("fuel").quantity == 3.5


def test_a_membership_transfer_moves_the_object(world):
    """The crate leaves s1 and enters s2."""
    result = apply(world, act("a", effects=[transfer("crate", "s1", "s2")]))
    assert "crate" not in holders(world, "s1")
    assert holders(world, "s2") == ["crate"]
    outcome = result.record.metadata["outcomes"][0]
    assert (outcome["effect_type"], outcome["applied"]) == ("transfer", True)


def test_a_membership_of_another_role_is_its_own(world):
    """Producing 'controls' adds that membership, presence is untouched."""
    apply(world, act("a", effects=[produce("crate", target_id="s2", role="controls")]))
    assert holders(world, "s2", "controls") == ["crate"]
    assert holders(world, "s1") == ["alice", "bob", "crate", "fuel"]


def test_context_updates_reach_the_world_context(world):
    """state_changes.context_updates merge into world.context."""
    apply(world, act("a", state_changes={"context_updates": {"phase": {"n": 2}}}))
    assert world.context["phase"] == {"n": 2}


def test_outcomes_are_recorded_for_every_applied_effect(world):
    """The record says which effect of which action did what."""
    result = apply(
        world, act("a", effects=[consume("fuel", 1), produce("crate", target_id="s2")])
    )
    outcomes = result.record.metadata["outcomes"]
    assert [
        (o["action_id"], o["effect_index"], o["effect_type"]) for o in outcomes
    ] == [
        ("a", 0, "consume"),
        ("a", 1, "produce"),
    ]


@pytest.mark.parametrize("bad", [{1, 2}, float("nan"), object()])
def test_an_action_that_cannot_export_is_refused_before_the_step(world, bad):
    """The history records every action: one no export can write is refused."""
    with pytest.raises((TypeError, ValueError)):
        apply(world, act("a", state_changes={"context_updates": {"s": bad}}))
    assert world.clock == 0
    assert "s" not in world.context


def test_an_action_whose_effects_cannot_plan_is_rejected(world):
    """An effect emptied after construction cannot plan: that action is rejected."""
    broken = act("a", effects=[consume("fuel")])
    broken.resource_effects[0].resource_id = ""
    result = apply(world, broken, act("b", "bob"))
    assert rejected_codes(result) == [("a", "EFFECT-INVALID")]
    assert applied_ids(result) == ["b"]


# ---------------------------------------------------------------------------
# Conflicts with the default detector and policy
# ---------------------------------------------------------------------------


def test_over_consumption_rejects_every_action_involved(world):
    """3 + 4 fuel from a stock of 5: both rejected, the stock untouched."""
    result = apply(
        world,
        act("a", effects=[consume("fuel", 3)]),
        act("b", "bob", effects=[consume("fuel", 4)]),
    )
    assert rejected_codes(result) == [("a", "CONFLICT"), ("b", "CONFLICT")]
    assert world.model_registry.get("fuel").quantity == 5.0
    conflict = result.record.metadata["conflicts"][0]
    assert conflict["code"] == "RESOURCE-OVER-CONSUMED"
    assert conflict["details"] == {
        "resource_id": "fuel",
        "available": 5.0,
        "demanded": 7.0,
    }


def test_actions_within_the_stock_do_not_conflict(world):
    """2 + 3 fuel from 5: both applied, the stock is empty."""
    result = apply(
        world,
        act("a", effects=[consume("fuel", 2)]),
        act("b", "bob", effects=[consume("fuel", 3)]),
    )
    assert applied_ids(result) == ["a", "b"]
    assert world.model_registry.get("fuel").quantity == 0.0


def test_one_action_alone_can_over_consume(world):
    """Taking 6 of 5 is a conflict that names that action only."""
    result = apply(world, act("a", effects=[consume("fuel", 6)]), act("b", "bob"))
    assert rejected_codes(result) == [("a", "CONFLICT")]
    assert result.record.to_dict()["metadata"]["conflicts"][0]["action_ids"] == ["a"]


def test_an_object_can_be_taken_once(world):
    """Two actions taking the crate from s1 are both in conflict."""
    result = apply(
        world,
        act("a", effects=[transfer("crate", "s1", "s2")]),
        act("b", "bob", effects=[consume("crate", source_id="s1")]),
    )
    assert rejected_codes(result) == [("a", "CONFLICT"), ("b", "CONFLICT")]
    assert holders(world, "s1") == ["alice", "bob", "crate", "fuel"]


def test_taking_an_object_that_is_not_there_is_a_conflict(world):
    """Nothing to take: the action is rejected, not applied with no effect."""
    result = apply(world, act("a", effects=[consume("crate", source_id="s2")]))
    assert rejected_codes(result) == [("a", "CONFLICT")]
    assert result.record.metadata["conflicts"][0]["details"]["available"] == 0


def test_an_unreadable_quantity_is_a_conflict_not_a_pass(world):
    """A stock whose quantity cannot be read cannot be taken from."""
    world.model_registry.get("fuel").attributes["quantity"] = "plenty"
    result = apply(world, act("a", effects=[consume("fuel", 1)]))
    assert rejected_codes(result) == [("a", "CONFLICT")]
    assert (
        result.record.metadata["conflicts"][0]["code"] == "RESOURCE-QUANTITY-UNREADABLE"
    )


def test_production_in_the_same_step_does_not_cover_consumption(world):
    """Simultaneous actions: 6 taken from 5 conflicts even if 3 are produced."""
    result = apply(
        world,
        act("a", effects=[consume("fuel", 6)]),
        act("b", "bob", effects=[produce("fuel", 3)]),
    )
    assert rejected_codes(result) == [("a", "CONFLICT")]
    assert world.model_registry.get("fuel").quantity == 8.0


# ---------------------------------------------------------------------------
# Injected policies and detectors
# ---------------------------------------------------------------------------


class FirstComes(ConflictPolicy):
    """Keeps the first conflicting action by id, rejects the others."""

    @property
    def name(self):
        """Policy name recorded in origins."""
        return "first_comes"

    def resolve(self, conflicts, actions, world):
        """Reject every conflicting action but the first."""
        losers = sorted({i for c in conflicts for i in c.action_ids})[1:]
        return PolicyDecision(
            rejected=tuple(PolicyRejection(i, "LOST", "came later") for i in losers)
        )


class Share(ConflictPolicy):
    """Rejects the conflicting actions and adds one shared action instead."""

    def __init__(self, shared):
        self.shared = shared

    @property
    def name(self):
        """Policy name recorded in origins."""
        return "share"

    def resolve(self, conflicts, actions, world):
        """Replace the conflicting actions by the shared one."""
        ids = sorted({i for c in conflicts for i in c.action_ids})
        return PolicyDecision(
            rejected=tuple(PolicyRejection(i, "SHARED", "replaced") for i in ids),
            resolutions=(PolicyResolution(self.shared, tuple(ids)),),
        )


def contested_fuel():
    """Two actions over-consuming the fuel stock (3 + 4 of 5)."""
    return (
        act("a", effects=[consume("fuel", 3)]),
        act("b", "bob", effects=[consume("fuel", 4)]),
    )


def test_a_policy_can_arbitrate(world):
    """An injected policy keeps one action; the other is rejected its way."""
    result = apply(
        world,
        *contested_fuel(),
        tool=DefaultTransitionTool(conflict_policy=FirstComes()),
    )
    assert applied_ids(result) == ["a"]
    assert rejected_codes(result) == [("b", "LOST")]
    assert world.model_registry.get("fuel").quantity == 2.0


def test_a_resolution_action_is_applied_with_its_origin(world):
    """The policy's action runs in the same step and says where it comes from."""
    shared = act("z-share", "alice", effects=[consume("fuel", 5)])
    tool = DefaultTransitionTool(conflict_policy=Share(shared))
    result = apply(world, *contested_fuel(), tool=tool)
    assert applied_ids(result) == ["z-share"]
    entry = result.record.applied[0]
    assert entry.is_resolution
    assert entry.origin.to_dict() == {"policy": "share", "resolves": ["a", "b"]}
    assert world.model_registry.get("fuel").quantity == 0.0


def test_an_inadmissible_resolution_fails_the_whole_step(world):
    """A resolution by an unknown actor: nothing applied, nothing recorded."""
    before = world.to_dict()
    tool = DefaultTransitionTool(conflict_policy=Share(act("z", "ghost")))
    result = apply(world, *contested_fuel(), act("c", "alice"), tool=tool)
    assert not result.applied
    assert result.failure.code == "RESOLUTION-INADMISSIBLE"
    assert world.to_dict() == before
    assert world.clock == 0
    assert [c["code"] for c in result.failure.details["conflicts"]] == [
        "RESOURCE-OVER-CONSUMED"
    ]


def test_a_resolution_is_not_detected_again_but_cannot_overdraw(world):
    """One resolution round: an overdrawing resolution fails the step instead."""
    before = world.to_dict()
    greedy = act("z", "alice", effects=[consume("fuel", 9)])
    result = apply(
        world,
        *contested_fuel(),
        tool=DefaultTransitionTool(conflict_policy=Share(greedy)),
    )
    assert result.failure.code == "STOCK-NEGATIVE"
    assert result.failure.details["stocks"] == {"fuel": -4.0}
    assert world.to_dict() == before


@pytest.mark.parametrize(
    ("decision", "code"),
    [
        (
            PolicyDecision(rejected=(PolicyRejection("nobody", "X", "x"),)),
            "POLICY-INVALID",
        ),
        (
            PolicyDecision(resolutions=(PolicyResolution(act("a"), ("a",)),)),
            "POLICY-INVALID",
        ),
        (
            PolicyDecision(resolutions=(PolicyResolution(act("z"), ("ghost",)),)),
            "POLICY-INVALID",
        ),
        ("not a decision", "POLICY-INVALID"),
    ],
)
def test_a_policy_decision_outside_the_step_fails_it(world, decision, code):
    """Rejecting, reusing or resolving what the step does not hold is refused."""

    class Fixed(ConflictPolicy):
        """Answers with a fixed decision."""

        def resolve(self, conflicts, actions, world):
            """Return the fixed decision."""
            return decision

    before = world.to_dict()
    result = apply(
        world, *contested_fuel(), tool=DefaultTransitionTool(conflict_policy=Fixed())
    )
    assert (result.applied, result.failure.code) == (False, code)
    assert world.to_dict() == before


@pytest.mark.parametrize("name", ["", None, 7])
def test_a_resolving_policy_needs_a_name(world, name):
    """The name is the recorded origin: without one the step fails, untouched."""

    class Nameless(Share):
        """A Share policy with a bad name."""

        @property
        def name(self):
            """The bad name."""
            return name

    before = world.to_dict()
    tool = DefaultTransitionTool(conflict_policy=Nameless(act("z", "alice")))
    result = apply(world, *contested_fuel(), tool=tool)
    assert (result.applied, result.failure.code) == (False, "POLICY-INVALID")
    assert world.to_dict() == before


def test_a_failing_policy_fails_the_step(world):
    """Injected code that raises stops the step; the world is unchanged."""

    class Broken(ConflictPolicy):
        """Raises."""

        def resolve(self, conflicts, actions, world):
            """Fail."""
            raise RuntimeError("boom")

    result = apply(
        world, *contested_fuel(), tool=DefaultTransitionTool(conflict_policy=Broken())
    )
    assert result.failure.code == "POLICY-ERROR"
    assert "boom" in result.failure.message
    assert world.clock == 0


def test_the_policy_is_not_asked_without_conflicts(world):
    """No conflict, no decision to take."""

    class Loud(ConflictPolicy):
        """Fails if called."""

        def resolve(self, conflicts, actions, world):
            """Must not run."""
            raise AssertionError("called without conflicts")

    assert apply(
        world, act("a"), tool=DefaultTransitionTool(conflict_policy=Loud())
    ).applied


class ContestedSpace(ConflictDetector):
    """Two actions in the same space conflict (a fight, say)."""

    def detect(self, world, actions, plans):
        """Group the actions by space."""
        by_space = {}
        for action in actions:
            by_space.setdefault(action.space_id, []).append(action.id)
        return [
            Conflict(
                "CONTESTED", tuple(ids), f"{space} is contested", {"space_id": space}
            )
            for space, ids in sorted(by_space.items())
            if len(ids) > 1
        ]


def test_a_detector_can_find_other_conflicts(world):
    """A contested space is a conflict the default detector does not know (AM-2)."""
    result = apply(
        world,
        act("a"),
        act("b", "bob"),
        tool=DefaultTransitionTool(conflict_detector=ContestedSpace()),
    )
    assert rejected_codes(result) == [("a", "CONFLICT"), ("b", "CONFLICT")]
    assert result.record.metadata["conflicts"][0]["code"] == "CONTESTED"


def test_the_detector_reads_the_plans_the_step_applies(world):
    """The plans it receives are the ones of the admitted actions, by id."""
    seen = {}

    class Spy(ConflictDetector):
        """Records what it receives."""

        def detect(self, world, actions, plans):
            """Record the plans."""
            seen.update(
                {key: [p.effect_type for p in value] for key, value in plans.items()}
            )
            return []

    apply(
        world,
        act("a", effects=[consume("fuel")]),
        act("x", "carol"),
        tool=DefaultTransitionTool(conflict_detector=Spy()),
    )
    assert seen == {"a": ["consume"]}


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (RuntimeError("boom"), "DETECTOR-ERROR"),
        ([Conflict("X", ("ghost",), "x")], "DETECTOR-INVALID"),
        (["not a conflict"], "DETECTOR-INVALID"),
    ],
)
def test_a_detector_that_fails_or_lies_fails_the_step(world, answer, code):
    """Its error or a conflict outside the step stops everything."""

    class Bad(ConflictDetector):
        """Raises or answers wrongly."""

        def detect(self, world, actions, plans):
            """Answer badly."""
            if isinstance(answer, Exception):
                raise answer
            return answer

    result = apply(world, act("a"), tool=DefaultTransitionTool(conflict_detector=Bad()))
    assert (result.applied, result.failure.code) == (False, code)
    assert world.clock == 0


def test_an_unreadable_stock_fails_a_step_that_writes_it(world):
    """Producing into a stock whose quantity cannot be read fails the step."""
    world.model_registry.get("fuel").attributes["quantity"] = True
    before = world.to_dict()
    result = apply(world, act("a", effects=[produce("fuel", 1)]))
    assert result.failure.code == "STOCK-UNREADABLE"
    assert world.to_dict() == before


# ---------------------------------------------------------------------------
# Authority mode
# ---------------------------------------------------------------------------


class Counting(ActionAdmissibilityTool):
    """Admissibility tool that counts its calls."""

    def __init__(self):
        self.calls = 0
        self.inner = DefaultActionAdmissibilityTool()

    def evaluate(self, action, world, **kwargs):
        """Count, then delegate."""
        self.calls += 1
        return self.inner.evaluate(action, world, **kwargs)


def test_without_the_token_nothing_is_evaluated_nor_written(world):
    """In authority mode the token is checked first."""
    world.enable_authority_mode(TOKEN)
    counting = Counting()
    tool = DefaultTransitionTool(admissibility_tool=counting)
    with pytest.raises(PermissionError):
        apply(world, act("a", effects=[consume("fuel")]), tool=tool)
    with pytest.raises(PermissionError):
        apply(world, act("a"), tool=tool, token="wrong")
    assert (counting.calls, world.clock) == (0, 0)


def test_with_the_token_the_step_writes_everything(world):
    """Memberships, stock, context and history, all under the token."""
    world.enable_authority_mode(TOKEN)
    action = act(
        "a",
        effects=[consume("fuel", 2), transfer("crate", "s1", "s2")],
        state_changes={"context_updates": {"phase": 1}},
    )
    result = apply(world, action, token=TOKEN)
    assert result.applied and world.clock == 1
    assert world.model_registry.get("fuel").quantity == 3.0
    assert holders(world, "s2") == ["crate"]
    assert world.context["phase"] == 1
    with pytest.raises(PermissionError):
        world.model_registry.get("fuel").attributes["quantity"] = 99


# ---------------------------------------------------------------------------
# Inputs and injection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("actions", "error"),
    [
        ("a", TypeError),
        ({"a": 1}, TypeError),
        ([{"id": "a"}], TypeError),
        ([act("a"), act("a")], ValueError),
    ],
)
def test_malformed_steps_are_refused(world, actions, error):
    """A step is a list of distinct Action objects."""
    with pytest.raises(error):
        DefaultTransitionTool().apply(world, actions)
    assert world.clock == 0


def test_the_world_must_be_a_world():
    """A space is not a world."""
    with pytest.raises(TypeError):
        DefaultTransitionTool().apply("w", [])


@pytest.mark.parametrize(
    "kwargs",
    [
        {"admissibility_tool": object()},
        {"conflict_detector": RejectConflictsPolicy()},
        {"conflict_policy": ResourceOverConsumptionDetector()},
    ],
)
def test_injected_collaborators_are_type_checked(kwargs):
    """Each collaborator must implement its contract."""
    with pytest.raises(TypeError):
        DefaultTransitionTool(**kwargs)


# ---------------------------------------------------------------------------
# Review fixes: nothing half applied, nothing raised past a failure
# ---------------------------------------------------------------------------


def test_a_stock_beyond_float_range_fails_the_step_before_any_write(world):
    """1e308 + 1e308 overflows: the move of the crate is not committed either."""
    before = world.to_dict()
    result = apply(
        world,
        act("a0", effects=[transfer("crate", "s1", "s2")]),
        act("a1", effects=[produce("fuel", 1e308)]),
        act("a2", "bob", effects=[produce("fuel", 1e308)]),
    )
    assert (result.applied, result.failure.code) == (False, "STOCK-OVERFLOW")
    assert world.to_dict() == before
    assert holders(world, "s2") == []


def test_only_an_actor_can_act(world):
    """A resource without validity is no actor: its action is rejected."""
    result = apply(world, act("x", "crate", effects=[transfer("fuel", "s1", "s2")]))
    assert rejected_codes(result) == [("x", "INADMISSIBLE")]
    temporal = result.record.rejected[0].details["admissibility"]["coexistence"][0]
    assert temporal["code"] == "TEMP-NO-VALIDITY"


@pytest.mark.parametrize(
    "answer",
    [RuntimeError("boom"), "not a result", "other-action"],
)
def test_an_admissibility_tool_that_fails_or_lies_fails_the_step(world, answer):
    """Injected code: its error or a wrong answer is a failure, not a crash."""

    class Bad(ActionAdmissibilityTool):
        """Raises, answers something else, or answers for another action."""

        def evaluate(self, action, world, **kwargs):
            """Answer badly."""
            if isinstance(answer, Exception):
                raise answer
            if answer == "other-action":
                return DefaultActionAdmissibilityTool().evaluate(act("other"), world)
            return answer

    result = apply(
        world, act("a"), tool=DefaultTransitionTool(admissibility_tool=Bad())
    )
    assert (result.applied, result.failure.code) == (False, "ADMISSIBILITY-ERROR")
    assert world.clock == 0


def test_a_resolution_action_that_cannot_export_fails_the_step(world):
    """The policy's action must be recordable: otherwise POLICY-INVALID, untouched."""
    bad = act("z", state_changes={"context_updates": {"k": {1, 2}}})
    before = world.to_dict()
    result = apply(
        world, *contested_fuel(), tool=DefaultTransitionTool(conflict_policy=Share(bad))
    )
    assert (result.applied, result.failure.code) == (False, "POLICY-INVALID")
    assert world.to_dict() == before


def test_an_unchanged_stock_keeps_its_stored_value(world):
    """A net-zero stock change writes nothing: 5 stays 5, not 5.0."""
    apply(world, act("a", effects=[transfer("fuel", "s1", "s2", 1)]))
    stored = world.to_dict()["model_registry"]["objects"]["fuel"]["attributes"][
        "quantity"
    ]
    assert (stored, type(stored)) == (5, int)


def test_a_stock_without_quantity_is_not_given_one_by_a_net_zero_step(world):
    """No change, no write: the attribute stays absent."""
    world.add_object_to_space(type(world.model_registry.get("fuel"))(id="ore"), "s1")
    apply(world, act("a", effects=[transfer("ore", "s1", "s2", 0)]))
    assert "quantity" not in world.model_registry.get("ore").attributes
