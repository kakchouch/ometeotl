"""Object state writes and write collisions in the objective transition (AM-5).

F-40: an effect may set top-level keys of the state of an object the world
holds. F-38: two applied actions writing one key (of an object's state or of
the world's context) are a write collision, always reported to the policy;
settling it is the policy's decision, and a decision that leaves the last
writer to the order of the actions fails the step.
"""

import itertools

import pytest

from ometeotl_core.io.exporters import world_to_json
from ometeotl_core.io.importers import world_from_json
from ometeotl_core.model import (
    WRITE_COLLISION,
    Action,
    Conflict,
    ConflictDetector,
    ConflictPolicy,
    DefaultProjectionTool,
    DefaultTransitionTool,
    Perception,
    PolicyDecision,
    PolicyRejection,
    PolicyResolution,
    Resource,
    find_write_collisions,
    write_collision_key,
    written_keys,
)
from ometeotl_core.model.effects import (
    DELTA_CONTEXT_UPDATE,
    DELTA_OBJECT_STATE,
    EffectDelta,
    apply_effect_plan,
    plan_action_effects,
)
from ometeotl_core.model.transition import _StepFailure, _WorldSimulation
from tests.ometeotl_core.model._transition_worlds import (
    TOKEN,
    KeepEveryone,
    Settle,
    act,
    build_world,
    consume,
)


def writes(action_id, updates, actor_id="alice", **kwargs):
    """An action of *actor_id* that writes ``{object_id: {key: value}}``."""
    return act(
        action_id,
        actor_id,
        state_changes={"object_state_updates": updates},
        **kwargs,
    )


def context_write(action_id, updates, actor_id="alice"):
    """An action that writes keys of the world's context."""
    return act(action_id, actor_id, state_changes={"context_updates": updates})


def plan(action):
    """The plans of *action* against a world with spaces s1 and s2."""
    return plan_action_effects(
        action, known_space_ids={"s1", "s2"}, is_stock_resource=lambda _rid: False
    )


def state_deltas(action):
    """The object state deltas planned for *action*."""
    return [
        delta
        for one in plan(action)
        for delta in one.deltas
        if delta.kind == DELTA_OBJECT_STATE
    ]


class NoConflicts(ConflictDetector):
    """A detector that never reports anything."""

    def detect(self, world, actions, plans):
        return ()


class KeepFirstWriter(ConflictPolicy):
    """Keeps the first writer of a colliding key (by id), rejects the others."""

    def resolve(self, conflicts, actions, world):
        rejected = {}
        for conflict in conflicts:
            for action_id in conflict.action_ids[1:]:
                rejected[action_id] = PolicyRejection(
                    action_id, "LATER-WRITER", "Another action writes first"
                )
        return PolicyDecision(rejected=tuple(rejected[i] for i in sorted(rejected)))


def resolution(action, *resolves):
    """A resolution action and the actions it settles."""
    return PolicyResolution(action, resolves)


# ---------------------------------------------------------------------------
# Effect semantics (F-40)
# ---------------------------------------------------------------------------


def test_state_writes_plan_one_delta_per_object_in_canonical_order():
    """State writes plan one delta per object in canonical order."""
    action = writes("a", {"bob": {"z": 1, "a": [1, 2]}, "alice": {"k": "v"}})

    deltas = state_deltas(action)

    assert [(d.resource_id, d.updates) for d in deltas] == [
        ("alice", (("k", "v"),)),
        ("bob", (("a", [1, 2]), ("z", 1))),
    ]


def test_state_writes_plan_after_the_context_update():
    """State writes plan after the context update."""
    action = act(
        "a",
        state_changes={
            "context_updates": {"phase": 1},
            "object_state_updates": {"bob": {"hp": 3}},
        },
    )

    (state_plan,) = plan(action)

    assert [d.kind for d in state_plan.deltas] == [
        DELTA_CONTEXT_UPDATE,
        DELTA_OBJECT_STATE,
    ]


def test_an_empty_declaration_writes_nothing():
    """A declaration naming no object writes nothing."""
    assert state_deltas(writes("a", {})) == []


def test_a_planned_state_write_does_not_alias_the_action():
    """A planned state write does not alias the action."""
    action = writes("a", {"bob": {"list": [1]}})
    (delta,) = state_deltas(action)

    action.state_changes["object_state_updates"]["bob"]["list"].append(2)

    assert delta.updates == (("list", [1]),)


@pytest.mark.parametrize(
    "updates, error",
    [
        (None, TypeError),
        ("bob", TypeError),
        (["bob"], TypeError),
        ({"bob": {}}, ValueError),
        ({"bob": {"hp": 1}, "ghost": {}}, ValueError),
        ({"bob": "hp"}, TypeError),
        ({"bob": [("hp", 1)]}, TypeError),
        ({"": {"hp": 1}}, ValueError),
        ({1: {"hp": 1}}, ValueError),
        ({"bob": {"": 1}}, ValueError),
        ({"bob": {2: 1}}, ValueError),
    ],
)
def test_a_malformed_state_write_is_refused_not_ignored(updates, error):
    """A malformed state write is refused not ignored."""
    with pytest.raises(error):
        plan(writes("a", updates))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"resource_id": None, "updates": (("k", 1),)},
        {"resource_id": "", "updates": (("k", 1),)},
        {"resource_id": "bob", "updates": (("", 1),)},
    ],
)
def test_state_delta_needs_an_object_and_keys(kwargs):
    """State delta needs an object and keys."""
    with pytest.raises(ValueError):
        EffectDelta(kind=DELTA_OBJECT_STATE, **kwargs)


def test_an_applier_without_object_state_writes_raises_a_clear_error():
    """An applier written before AM-5 gets a TypeError, not a skipped write."""

    class OldApplier:
        """The four delta methods of the protocol before object state writes."""

        def remove_membership(self, delta):
            return 0

        def add_membership(self, delta):
            return True

        def apply_stock_delta(self, delta):
            return None

        def update_context(self, delta):
            return None

    (state_plan,) = plan(writes("a", {"bob": {"hp": 1}}))

    with pytest.raises(TypeError, match="update_object_state"):
        apply_effect_plan(state_plan, OldApplier())


def test_written_keys_name_context_and_object_state_keys():
    """Written keys name context and object state keys."""
    action = act(
        "a",
        state_changes={
            "context_updates": {"phase": 1},
            "object_state_updates": {"bob": {"hp": 3}},
        },
    )

    assert written_keys(plan(action)) == {
        ("context", None, "phase"),
        ("object_state", "bob", "hp"),
    }


def test_find_write_collisions_names_every_writer_of_a_key():
    """Find write collisions names every writer of a key."""
    actions = [
        writes("a", {"bob": {"hp": 1, "xp": 1}}),
        writes("b", {"bob": {"hp": 2}}),
        writes("c", {"bob": {"hp": 3}, "alice": {"xp": 1}}),
    ]
    plans = {action.id: plan(action) for action in actions}

    (collision,) = find_write_collisions(actions, plans)

    assert collision.code == WRITE_COLLISION
    assert collision.action_ids == ("a", "b", "c")
    assert write_collision_key(collision) == ("object_state", "bob", "hp")


# ---------------------------------------------------------------------------
# World writes
# ---------------------------------------------------------------------------


def test_set_object_state_sets_keys_and_deletes_none():
    """Set object state sets keys and deletes none."""
    world = build_world()
    world.set_object_state("bob", {"hp": 3})

    world.set_object_state("bob", {"xp": [1]})

    assert world.state_owner("bob").state == {"hp": 3, "xp": [1]}


def test_set_object_state_writes_a_sub_space():
    """Set object state writes a sub space."""
    world = build_world()

    world.set_object_state("s2", {"population": 10})

    assert world.get_space("s2").state["population"] == 10


def test_set_object_state_writes_the_world_itself():
    """The world holds itself: its own id names its own state."""
    world = build_world()

    world.set_object_state("w", {"turn_phase": "move"})

    assert world.state_owner("w") is world
    assert world.state == {"turn_phase": "move"}


def test_set_object_state_copies_the_values():
    """Set object state copies the values."""
    world = build_world()
    value = {"nested": [1]}

    world.set_object_state("bob", {"k": value})
    value["nested"].append(2)

    assert world.state_owner("bob").state["k"] == {"nested": [1]}


@pytest.mark.parametrize(
    "object_id, updates, error",
    [
        ("ghost", {"k": 1}, ValueError),
        ("bob", "k", TypeError),
        ("bob", {"k": 1, "": 2}, ValueError),
        ("bob", {"k": 1, "bad": {1, 2}}, TypeError),
        ("bob", {"k": 1, "bad": float("nan")}, ValueError),
    ],
)
def test_set_object_state_checks_everything_before_writing(object_id, updates, error):
    """Set object state checks everything before writing."""
    world = build_world()

    with pytest.raises(error):
        world.set_object_state(object_id, updates)

    assert world.state_owner("bob").state == {}


def test_set_object_state_needs_the_token_in_authority_mode():
    """Set object state needs the token in authority mode."""
    world = build_world()
    world.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        world.set_object_state("bob", {"hp": 1})
    with pytest.raises(PermissionError):
        world.state_owner("bob").state["hp"] = 1
    with pytest.raises(PermissionError):
        world.state["x"] = 1
    world.set_object_state("bob", {"hp": 1}, authority_token=TOKEN)
    world.set_object_state("w", {"x": 1}, authority_token=TOKEN)

    assert world.state_owner("bob").state == {"hp": 1}
    assert world.state == {"x": 1}


# ---------------------------------------------------------------------------
# Transition
# ---------------------------------------------------------------------------


def test_a_step_writes_object_state():
    """A step writes object state."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world, [writes("a", {"bob": {"hp": 3}, "s2": {"owner": "alice"}})]
    )

    assert result.applied
    assert world.state_owner("bob").state == {"hp": 3}
    assert world.get_space("s2").state == {"owner": "alice"}
    assert [entry.action_id for entry in result.record.applied] == ["a"]


def test_a_step_writes_the_state_of_the_world_itself():
    """An action may write the world's own state, through its id."""
    world = build_world()

    result = DefaultTransitionTool().apply(world, [writes("a", {"w": {"round": 2}})])

    assert result.applied
    assert world.state == {"round": 2}
    assert [entry.action_id for entry in result.record.applied] == ["a"]


def test_a_state_write_survives_a_json_roundtrip():
    """A state write survives a json roundtrip."""
    world = build_world()
    DefaultTransitionTool().apply(world, [writes("a", {"bob": {"hp": 3}})])

    copy = world_from_json(world_to_json(world)).world

    assert copy.state_owner("bob").state == {"hp": 3}
    recorded = copy.history.records[0].applied[0].to_action()
    assert recorded.state_changes == {"object_state_updates": {"bob": {"hp": 3}}}


def test_a_write_to_an_object_the_world_does_not_hold_rejects_the_action():
    """A write to an object the world does not hold rejects the action."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world, [writes("a", {"ghost": {"hp": 3}}), writes("b", {"bob": {"hp": 1}})]
    )

    assert result.applied
    (rejected,) = result.record.rejected
    assert (rejected.action_id, rejected.code) == ("a", "EFFECT-INVALID")
    assert "ghost" in rejected.message
    assert world.state_owner("bob").state == {"hp": 1}


@pytest.mark.parametrize("updates", [{"bob": "hp"}, None, {"ghost": {}}])
def test_a_malformed_state_write_rejects_the_action(updates):
    """A malformed, null or keyless state write rejects the action."""
    world = build_world()

    result = DefaultTransitionTool().apply(world, [writes("a", updates)])

    (rejected,) = result.record.rejected
    assert rejected.code == "EFFECT-INVALID"
    assert result.record.applied == ()


def test_writers_of_different_keys_all_apply():
    """Writers of different keys all apply."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world,
        [
            writes("a", {"bob": {"hp": 1}}),
            writes("b", {"bob": {"xp": 2}}, actor_id="bob"),
            context_write("c", {"phase": 1}),
            context_write("d", {"turn": 2}, actor_id="bob"),
        ],
    )

    assert [entry.action_id for entry in result.record.applied] == [
        "a",
        "b",
        "c",
        "d",
    ]
    assert world.state_owner("bob").state == {"hp": 1, "xp": 2}
    assert world.context == {"phase": 1, "turn": 2}


def test_two_writers_of_one_state_key_are_rejected_by_default():
    """Two writers of one state key are rejected by default."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert result.applied
    assert result.record.applied == ()
    assert sorted(entry.code for entry in result.record.rejected) == [
        "CONFLICT",
        "CONFLICT",
    ]
    (conflict,) = result.record.metadata["conflicts"]
    assert conflict["code"] == WRITE_COLLISION
    assert conflict["details"] == {
        "key": "hp",
        "object_id": "bob",
        "target": "object_state",
    }
    assert world.state_owner("bob").state == {}
    assert world.clock == 1


def test_two_writers_of_one_context_key_are_now_a_conflict():
    """Behaviour change of AM-5: the last writer used to win silently."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world,
        [context_write("a", {"phase": 1}), context_write("b", {"phase": 2}, "bob")],
    )

    assert result.record.applied == ()
    (conflict,) = result.record.metadata["conflicts"]
    assert conflict["details"] == {
        "key": "phase",
        "object_id": None,
        "target": "context",
    }
    assert "phase" not in world.context


def test_collisions_are_reported_whatever_the_detector():
    """Collisions are reported whatever the detector."""
    world = build_world()

    result = DefaultTransitionTool(conflict_detector=NoConflicts()).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert result.record.applied == ()
    assert [c["code"] for c in result.record.metadata["conflicts"]] == [WRITE_COLLISION]


def test_a_collision_the_detector_already_reports_is_not_repeated():
    """A collision the detector already reports is not repeated."""

    class Collisions(ConflictDetector):
        """Reports the write collisions itself."""

        def detect(self, world, actions, plans):
            return find_write_collisions(actions, plans)

    world = build_world()

    result = DefaultTransitionTool(conflict_detector=Collisions()).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert len(result.record.metadata["conflicts"]) == 1


def test_a_collision_reported_in_other_words_is_not_repeated():
    """Same actions and same key: one collision, whatever the message."""

    class Reworded(ConflictDetector):
        """Reports the write collisions with its own message."""

        def detect(self, world, actions, plans):
            return tuple(
                Conflict(c.code, tuple(reversed(c.action_ids)), "mine", c.details)
                for c in find_write_collisions(actions, plans)
            )

    world = build_world()

    result = DefaultTransitionTool(conflict_detector=Reworded()).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    (conflict,) = result.record.metadata["conflicts"]
    assert conflict["message"] == "mine"


def test_a_keyless_collision_report_does_not_hide_the_key():
    """A detector's collision without the key details keeps the built-in one."""

    class Keyless(ConflictDetector):
        """Reports a write collision without saying which key."""

        def detect(self, world, actions, plans):
            return (Conflict(WRITE_COLLISION, ("a", "b"), "somewhere"),)

    world = build_world()

    result = DefaultTransitionTool(conflict_detector=Keyless()).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    conflicts = result.record.metadata["conflicts"]
    assert [c["details"].get("key") for c in conflicts] == [None, "hp"]


def test_a_policy_may_keep_one_writer():
    """A policy may keep one writer."""
    world = build_world()

    result = DefaultTransitionTool(conflict_policy=KeepFirstWriter()).apply(
        world,
        [writes("b", {"bob": {"hp": 2}}, "bob"), writes("a", {"bob": {"hp": 1}})],
    )

    assert [entry.action_id for entry in result.record.applied] == ["a"]
    assert [entry.code for entry in result.record.rejected] == ["LATER-WRITER"]
    assert world.state_owner("bob").state == {"hp": 1}


def test_a_policy_that_keeps_two_writers_fails_the_step():
    """A policy that keeps two writers fails the step."""
    world = build_world()

    result = DefaultTransitionTool(conflict_policy=KeepEveryone()).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert not result.applied
    assert result.failure.code == "POLICY-INVALID"
    (collision,) = result.failure.details["collisions"]
    assert collision["action_ids"] == ["a", "b"]
    assert world.state_owner("bob").state == {}
    assert world.clock == 0


def test_a_resolution_writing_the_key_settles_a_kept_collision():
    """A resolution writing the key settles a kept collision."""
    world = build_world()
    settle = writes("z-settle", {"bob": {"hp": 9}})

    result = DefaultTransitionTool(
        conflict_policy=Settle(resolution(settle, "a"))
    ).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert result.applied
    assert [entry.action_id for entry in result.record.applied] == [
        "a",
        "b",
        "z-settle",
    ]
    assert world.state_owner("bob").state == {"hp": 9}


def test_a_resolution_that_writes_another_key_does_not_settle_it():
    """A resolution that writes another key does not settle it."""
    world = build_world()
    settle = writes("z-settle", {"bob": {"xp": 9}})

    result = DefaultTransitionTool(
        conflict_policy=Settle(resolution(settle, "a"))
    ).apply(
        world,
        [writes("a", {"bob": {"hp": 1}}), writes("b", {"bob": {"hp": 2}}, "bob")],
    )

    assert result.failure.code == "POLICY-INVALID"
    assert world.state_owner("bob").state == {}


def test_a_resolution_write_prevails_over_a_declared_one():
    """Over-consumed fuel triggers the policy; its resolution also writes hp."""

    class RejectCAndSettle(ConflictPolicy):
        """Rejects c and adds a resolution that writes bob's hp."""

        @property
        def name(self):
            return "reject_c_and_settle"

        def resolve(self, conflicts, actions, world):
            return PolicyDecision(
                rejected=(PolicyRejection("c", "LATE", "Too late for fuel"),),
                resolutions=(
                    resolution(writes("r", {"bob": {"hp": 0}}, "bob"), "b", "c"),
                ),
            )

    world = build_world()

    result = DefaultTransitionTool(conflict_policy=RejectCAndSettle()).apply(
        world,
        [
            writes("a", {"bob": {"hp": 5}}),
            act("b", "bob", [consume("fuel", 5.0)]),
            act("c", "bob", [consume("fuel", 1.0)]),
        ],
    )

    assert result.applied
    assert [entry.action_id for entry in result.record.applied] == ["a", "b", "r"]
    assert world.state_owner("bob").state == {"hp": 0}


def test_two_resolutions_writing_one_key_fail_the_step():
    """Two resolutions writing one key fail the step."""
    world = build_world()
    first = writes("r1", {"bob": {"hp": 1}})
    second = writes("r2", {"bob": {"hp": 2}})

    result = DefaultTransitionTool(
        conflict_policy=Settle(resolution(first, "a"), resolution(second, "b"))
    ).apply(
        world,
        [
            act("a", "alice", [consume("fuel", 5.0)]),
            act("b", "bob", [consume("fuel", 1.0)]),
        ],
    )

    assert result.failure.code == "POLICY-INVALID"
    assert "resolution" in result.failure.message
    assert world.state_owner("bob").state == {}
    assert world.model_registry.get("fuel").quantity == 5


def test_a_failed_step_writes_no_state():
    """A failed step writes no state."""
    world = build_world()

    result = DefaultTransitionTool(conflict_policy=KeepEveryone()).apply(
        world,
        [
            writes("a", {"bob": {"hp": 1}}),
            act("b", "bob", [consume("fuel", 6.0)]),
        ],
    )

    assert result.failure.code == "STOCK-NEGATIVE"
    assert world.state_owner("bob").state == {}


def test_state_writes_do_not_depend_on_the_order_of_the_actions():
    """State writes do not depend on the order of the actions."""
    actions = [
        writes("a", {"bob": {"hp": 1}, "s1": {"owner": "alice"}}),
        writes("b", {"bob": {"hp": 2}}, "bob"),
        writes("c", {"alice": {"hp": 7}}, "bob"),
        context_write("d", {"phase": 3}),
    ]
    outcomes = set()
    for permutation in itertools.permutations(actions):
        world = build_world()
        result = DefaultTransitionTool(conflict_policy=KeepFirstWriter()).apply(
            world, permutation
        )
        outcomes.add(world_to_json(world) + str(result.to_dict()))

    assert len(outcomes) == 1


def test_a_step_needs_the_token_to_write_state_in_authority_mode():
    """A step needs the token to write state in authority mode."""
    world = build_world()
    world.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        DefaultTransitionTool().apply(world, [writes("a", {"bob": {"hp": 1}})])
    result = DefaultTransitionTool().apply(
        world, [writes("a", {"bob": {"hp": 1}})], authority_token=TOKEN
    )

    assert result.applied
    assert world.state_owner("bob").state == {"hp": 1}


# ---------------------------------------------------------------------------
# Projection (F-40: one semantics, two targets)
# ---------------------------------------------------------------------------


def _project(action, context=None):
    """Project *action* through a perception of alice."""
    perception = Perception(
        id="p", actor_id="alice", source_id="w", context=dict(context or {})
    )
    return DefaultProjectionTool().project_action(action, perception)


def test_projection_carries_state_writes_in_its_projected_context():
    """Projection carries state writes in its projected context."""
    projection = _project(writes("a", {"bob": {"hp": 1}, "alice": {"xp": 2}}))

    context = projection.projected_state.perception.context

    assert context["projected_object_state"] == {
        "alice": {"xp": 2},
        "bob": {"hp": 1},
    }


@pytest.mark.parametrize("updates", [{"bob": "hp"}, None, {"bob": {}}])
def test_projection_blocks_a_malformed_state_write(updates):
    """A declaration that cannot plan blocks the projection, it does not raise."""
    projection = _project(writes("a", updates))

    assert projection.status == "blocked"
    assert projection.projected_state is None
    (declaration,) = [
        a for a in projection.assumptions if a.assumption_type == "effect_declaration"
    ]
    assert declaration.satisfied is False
    assert "object_state_updates" in declaration.rationale


def test_a_blocked_projection_still_reports_its_resource_effects():
    """A consumed resource with no plan to read its source is still listed."""
    perception = Perception(id="p", actor_id="alice", source_id="w")
    action = writes("a", {"bob": "hp"}, effects=[consume("fuel", 1)])

    projection = DefaultProjectionTool().project_action(
        action, perception, resources=[Resource(id="fuel")]
    )

    assert projection.status == "blocked"
    assert "resource_effect" in {a.assumption_type for a in projection.assumptions}


def test_one_malformed_action_does_not_stop_a_projection_batch():
    """The other actions of a batch are still projected."""
    perception = Perception(id="p", actor_id="alice", source_id="w")

    batch = DefaultProjectionTool().project_actions(
        [writes("a", {"bob": "hp"}), writes("b", {"bob": {"hp": 1}})], perception
    )

    assert [p.status for p in batch.projections] == ["blocked", "projected"]


def test_a_well_formed_projection_has_no_effect_declaration_assumption():
    """The assumption appears only when planning fails."""
    projection = _project(writes("a", {"bob": {"hp": 1}}))

    assert "effect_declaration" not in {
        a.assumption_type for a in projection.assumptions
    }


def test_projection_merges_with_projected_state_already_there():
    """Projection merges with projected state already there."""
    projection = _project(
        writes("a", {"bob": {"hp": 1}}),
        context={"projected_object_state": {"bob": {"xp": 4}, "eve": "junk"}},
    )

    context = projection.projected_state.perception.context

    assert context["projected_object_state"] == {
        "bob": {"hp": 1, "xp": 4},
        "eve": "junk",
    }


def test_projection_replaces_a_malformed_projected_entry():
    """Projection replaces a malformed projected entry."""
    projection = _project(
        writes("a", {"bob": {"hp": 1}}),
        context={"projected_object_state": {"bob": "junk"}},
    )

    context = projection.projected_state.perception.context

    assert context["projected_object_state"] == {"bob": {"hp": 1}}


def test_a_written_key_appears_once_whatever_the_writers():
    """A written key appears once whatever the writers."""
    action = Action(
        id="a",
        actor_id="alice",
        world_id="w",
        space_id="s1",
        state_changes={"object_state_updates": {"bob": {"hp": 1}}},
    )

    assert written_keys([*plan(action), *plan(action)]) == {
        ("object_state", "bob", "hp")
    }


def test_the_simulation_refuses_a_state_it_could_not_commit():
    """Every value commit writes is checked first, so commit never stops halfway."""
    simulation = _WorldSimulation(build_world())
    simulation.update_object_state(
        EffectDelta(kind=DELTA_OBJECT_STATE, resource_id="bob", updates=(("k", {1}),))
    )

    with pytest.raises(_StepFailure) as raised:
        simulation.check()

    assert raised.value.failure.code == "STATE-INVALID"


@pytest.mark.parametrize("raw", [None, ["k"], "k", {}])
def test_a_malformed_context_update_rejects_the_action_alone(raw):
    """It used to apply as if it wrote nothing; it is now EFFECT-INVALID."""
    world = build_world()
    step = [
        act("a", state_changes={"context_updates": raw}),
        act("b", "bob", state_changes={"context_updates": {"k": 1}}),
    ]

    result = DefaultTransitionTool().apply(world, step)

    assert [(e.action_id, e.code) for e in result.record.rejected] == [
        ("a", "EFFECT-INVALID")
    ]
    assert world.context == {"k": 1}


def test_a_malformed_context_update_blocks_the_projection():
    """The projection says why instead of projecting a write of nothing."""
    perception = Perception(id="p", actor_id="alice", source_id="w")

    projection = DefaultProjectionTool().project_action(
        act("a", state_changes={"context_updates": None}), perception
    )

    assert projection.status == "blocked"
    assert any(
        a.assumption_type == "effect_declaration" and a.satisfied is False
        for a in projection.assumptions
    )
