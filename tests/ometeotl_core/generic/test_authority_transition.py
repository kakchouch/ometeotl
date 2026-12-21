"""Tests for the apply_transition authority command (F-38 through the boundary)."""

import pytest

from ometeotl_core.generic.authority import AuthorityCommandHandler, CommandEnvelope
from ometeotl_core.model import (
    Action,
    Actor,
    ConflictPolicy,
    DefaultTransitionTool,
    PolicyDecision,
    PolicyResolution,
    ResourceEffect,
    Space,
    SpaceRelation,
    TransitionRecord,
    TransitionResult,
)
from tests.ometeotl_core.model._transition_worlds import build_world


def payload(action_id, actor_id, effects=()):
    """The payload of an action of *actor_id* in s1."""
    return Action(
        id=action_id,
        actor_id=actor_id,
        world_id="w",
        space_id="s1",
        resource_effects=list(effects),
    ).to_dict()


def command(command_id, actor_id, actions, sequence=1):
    """An apply_transition command."""
    return CommandEnvelope(
        command_id=command_id,
        actor_id=actor_id,
        command_type="apply_transition",
        sequence=sequence,
        payload={"actions": actions},
    )


@pytest.fixture(name="handler")
def handler_fixture():
    """A handler holding a fresh world in authority mode."""
    return AuthorityCommandHandler(build_world())


@pytest.fixture(name="turn_handler")
def turn_handler_fixture():
    """A handler that lets an actor close a step (turn-based play)."""
    return AuthorityCommandHandler(build_world(), allow_actor_steps=True)


def test_by_default_only_the_system_closes_a_step(handler):
    """A step holds every actor's actions: an actor alone cannot close one,
    not even an empty one, so it can neither advance the clock nor grow the
    history. The refusal consumes no sequence number."""
    for sequence in (1, 2, 3):
        result = handler.submit(command(f"c{sequence}", "alice", [], sequence))
        assert (result.accepted, result.reason) == (
            False,
            "Only the system actor may apply a transition (allow_actor_steps is off)",
        )
    own = handler.submit(command("c4", "alice", [payload("a1", "alice")], 1))
    assert not own.accepted
    assert handler.world.clock == 0
    assert len(handler.world.history.records) == 0

    assert handler.submit(command("c5", "system", [payload("a1", "alice")])).accepted
    assert handler.world.clock == 1


def test_an_actor_applies_its_own_step(turn_handler):
    """Accepted, applied, recorded; the result is in the command's answer."""
    handler = turn_handler
    result = handler.submit(command("c1", "alice", [payload("a1", "alice")]))
    assert result.accepted
    assert TransitionResult.from_dict(result.applied).applied
    assert handler.world.clock == 1
    assert handler.audit_log[-1].reason == "accepted"


def test_an_actor_cannot_submit_another_actors_action(turn_handler):
    """Making bob act on alice's command is refused; the world is untouched."""
    handler = turn_handler
    result = handler.submit(
        command("c1", "alice", [payload("a1", "alice"), payload("b1", "bob")])
    )
    assert not result.accepted
    assert "only submit its own actions" in result.reason
    assert handler.world.clock == 0


def test_an_actor_cannot_close_an_empty_step(turn_handler):
    """An actor's step is a move of its own; advancing time is the system's."""
    result = turn_handler.submit(command("c1", "alice", []))
    assert not result.accepted
    assert "at least one action" in result.reason
    assert turn_handler.world.clock == 0


def test_the_system_may_close_an_empty_step(handler):
    """Time passes: the clock advances and the step is recorded."""
    assert handler.submit(command("c1", "system", [])).accepted
    assert handler.world.clock == 1
    assert len(handler.world.history.records) == 1


@pytest.mark.parametrize("flag", [1, "yes", None])
def test_allow_actor_steps_must_be_a_boolean(flag):
    """A truthy value does not open the door; the world stays unlocked."""
    world = build_world()
    with pytest.raises(TypeError, match="allow_actor_steps must be a boolean"):
        AuthorityCommandHandler(world, allow_actor_steps=flag)
    world.record_step(TransitionRecord(0))
    assert world.clock == 1


def test_the_system_submits_the_joint_actions(handler):
    """The system actor may submit every actor's actions of a step."""
    result = handler.submit(
        command("c1", "system", [payload("b1", "bob"), payload("a1", "alice")])
    )
    applied = TransitionResult.from_dict(result.applied)
    assert [entry.action_id for entry in applied.record.applied] == ["a1", "b1"]


def test_a_failed_step_is_accepted_and_says_why(handler):
    """The command was processed; the step was not applied; the world is unchanged."""

    class Impossible(ConflictPolicy):
        """Adds a resolution by an actor the world does not hold."""

        def resolve(self, conflicts, actions, world):
            """Add an inadmissible resolution."""
            ghost = Action(id="z", actor_id="ghost", world_id="w", space_id="s1")
            return PolicyDecision(resolutions=(PolicyResolution(ghost, ("a1",)),))

    handler = AuthorityCommandHandler(
        build_world(),
        transition_tool=DefaultTransitionTool(conflict_policy=Impossible()),
    )
    before = handler.world.to_dict()
    result = handler.submit(
        command(
            "c1",
            "system",
            [payload("a1", "alice", [ResourceEffect("fuel", "consume", 9)])],
        )
    )
    assert result.accepted
    outcome = TransitionResult.from_dict(result.applied)
    assert (outcome.applied, outcome.failure.code) == (False, "RESOLUTION-INADMISSIBLE")
    assert handler.world.to_dict() == before


@pytest.mark.parametrize(
    "actions",
    ["a1", {"id": "a1"}, [{"id": "a1"}], [{**payload("a1", "alice"), "id": None}]],
)
def test_a_malformed_command_is_rejected_not_raised(handler, actions):
    """A hostile payload is a rejected command, never an exception."""
    result = handler.submit(command("c1", "system", actions))
    assert not result.accepted
    assert result.reason.startswith("Invalid command payload")
    assert handler.world.clock == 0


def test_duplicate_and_out_of_order_commands_are_refused(handler):
    """The boundary's dedup and sequence rules hold for transitions too."""
    assert handler.submit(command("c1", "system", [], sequence=1)).accepted
    assert not handler.submit(command("c1", "system", [], sequence=2)).accepted
    assert not handler.submit(command("c2", "system", [], sequence=1)).accepted
    assert handler.world.clock == 1


def test_the_history_is_out_of_reach_without_the_boundary(handler):
    """The world is locked: recording or bounding the history needs the token."""
    with pytest.raises(PermissionError):
        handler.world.record_step(TransitionRecord(0))
    with pytest.raises(PermissionError):
        DefaultTransitionTool().apply(handler.world, [])
    assert handler.world.clock == 0


def test_the_transition_tool_is_type_checked():
    """Only a TransitionTool can be injected."""
    with pytest.raises(TypeError):
        AuthorityCommandHandler(build_world(), transition_tool=object())


def test_apply_transition_is_allowlisted_by_default(handler):
    """It joins the default command types; an explicit allowlist can drop it."""
    assert "apply_transition" in handler.allowed_command_types
    restricted = AuthorityCommandHandler(
        build_world(), allowed_command_types=["add_space"]
    )
    result = restricted.submit(command("c1", "alice", []))
    assert (result.accepted, result.reason) == (
        False,
        "Command type is not allowlisted",
    )


def test_a_failing_admissibility_tool_is_a_failed_step_not_a_crash():
    """Injected code that raises: the command is answered, audited, untouched."""
    from ometeotl_core.model import ActionAdmissibilityTool

    class Broken(ActionAdmissibilityTool):
        """Raises."""

        def evaluate(self, action, world, **kwargs):
            """Fail."""
            raise RuntimeError("boom")

    handler = AuthorityCommandHandler(
        build_world(),
        transition_tool=DefaultTransitionTool(admissibility_tool=Broken()),
    )
    result = handler.submit(command("c1", "system", [payload("a1", "alice")]))
    assert result.accepted
    outcome = TransitionResult.from_dict(result.applied)
    assert outcome.failure.code == "ADMISSIBILITY-ERROR"
    assert handler.audit_log[-1].command_id == "c1"


def test_a_resource_cannot_command_a_step():
    """The ownership check passes for a registered resource, admissibility does not."""
    handler = AuthorityCommandHandler(build_world(), allow_actor_steps=True)
    result = handler.submit(command("c1", "crate", [payload("x", "crate")]))
    outcome = TransitionResult.from_dict(result.applied)
    assert [entry.code for entry in outcome.record.rejected] == ["INADMISSIBLE"]


def test_the_handler_can_bound_the_history():
    """history_limit keeps the last records and counts the dropped ones."""
    handler = AuthorityCommandHandler(build_world(), history_limit=2)
    for sequence in range(1, 5):
        handler.submit(command(f"c{sequence}", "system", [], sequence=sequence))
    history = handler.world.history
    assert (history.clock, len(history.records), history.dropped_records) == (4, 2, 2)


@pytest.mark.parametrize(("limit", "error"), [(0, ValueError), ("2", TypeError)])
def test_a_bad_history_limit_leaves_the_world_unlocked(limit, error):
    """A refused bound does not leave a world locked by a handler that failed."""
    world = build_world()
    with pytest.raises(error):
        AuthorityCommandHandler(world, history_limit=limit)
    world.record_step(TransitionRecord(0))
    assert world.clock == 1


def test_a_step_writes_object_state_through_the_boundary(handler):
    """AM-5: a state write goes through the command, under the lock and token."""
    action = Action(
        id="a1",
        actor_id="alice",
        world_id="w",
        space_id="s1",
        state_changes={"object_state_updates": {"alice": {"hp": 3}}},
    ).to_dict()

    result = handler.submit(command("c1", "system", [action]))

    assert TransitionResult.from_dict(result.applied).applied
    assert handler.world.state_owner("alice").state == {"hp": 3}
    with pytest.raises(PermissionError):
        handler.world.set_object_state("alice", {"hp": 4})


def test_a_step_creates_an_object_through_the_boundary(handler):
    """AM-6: a creation goes through the command; the new object is guarded."""
    action = Action(
        id="a1",
        actor_id="alice",
        world_id="w",
        space_id="s1",
        state_changes={"created_objects": [Actor(id="scout").to_dict()]},
    ).to_dict()

    result = handler.submit(command("c1", "system", [action]))

    assert TransitionResult.from_dict(result.applied).applied
    scout = handler.world.model_registry.get("scout")
    assert scout == Actor(id="scout")
    with pytest.raises(PermissionError):
        scout.state["hp"] = 1


def test_a_step_creates_a_space_and_relates_it_through_the_boundary(handler):
    """AM-7: a space creation goes through the command; the new space is guarded."""
    action = Action(
        id="a1",
        actor_id="alice",
        world_id="w",
        space_id="s1",
        state_changes={
            "created_spaces": [Space(id="city").to_dict()],
            "space_relations": {
                "add": [SpaceRelation("s1", "city", "contains_space").to_dict()]
            },
        },
    ).to_dict()

    result = handler.submit(command("c1", "system", [action]))

    assert TransitionResult.from_dict(result.applied).applied
    city = handler.world.get_space("city")
    assert city == Space(id="city")
    assert handler.world.space_relation_graph.has_relation(
        "s1", "city", "contains_space"
    )
    with pytest.raises(PermissionError):
        city.state["pop"] = 1
