"""Space creation and space relations in the objective transition (AM-7).

F-40: an effect may create a space (a complete payload, rebuilt by the rules
of an import, under an id the world does not hold) and add or remove a
relation between two spaces; the action's own effects know the spaces it
creates, so it can place objects in them. F-38: the other actions of the
step do not see them; two creations of one id, a relation added and removed
(or added with two metadata) are write collisions; relations that break the
rules of their type on the joint result fail the step.
"""

import itertools

import pytest

from ometeotl_core.io.exporters import world_to_json
from ometeotl_core.io.importers import world_from_json
from ometeotl_core.io.llm_export import world_to_llm_view
from ometeotl_core.model import (
    WRITE_COLLISION,
    Action,
    Actor,
    DefaultProjectionTool,
    DefaultTransitionTool,
    Perception,
    PolicyResolution,
    Space,
    SpaceRelation,
    SpaceRelationGraph,
    World,
    find_write_collisions,
    written_keys,
)
from ometeotl_core.model.effects import (
    DELTA_COMPONENT_LINK_ADD,
    DELTA_CONTEXT_UPDATE,
    DELTA_OBJECT_CREATE,
    DELTA_OBJECT_STATE,
    DELTA_SPACE_CREATE,
    DELTA_SPACE_RELATION_ADD,
    DELTA_SPACE_RELATION_REMOVE,
    EffectDelta,
    apply_effect_plan,
    created_spaces,
    plan_action_effects,
)
from ometeotl_core.model.perception import PerceivedRelation, PerceivedSpace
from tests.ometeotl_core.model._transition_worlds import (
    TOKEN,
    KeepEveryone,
    Settle,
    act,
    build_world,
    produce,
)


def rel(source, target, relation_type="contains_space", **metadata):
    """A relation payload, as ``SpaceRelation.to_dict`` writes it."""
    return SpaceRelation(source, target, relation_type, metadata).to_dict()


def founds(action_id, *space_ids, actor_id="alice", effects=(), **state_changes):
    """An action that creates the spaces *space_ids* (and declares the rest)."""
    return act(
        action_id,
        actor_id,
        state_changes={
            "created_spaces": [Space(id=space_id).to_dict() for space_id in space_ids],
            **state_changes,
        },
        effects=effects,
    )


def relates(action_id, add=(), remove=(), actor_id="alice"):
    """An action that adds and removes space relations."""
    return act(
        action_id,
        actor_id,
        state_changes={"space_relations": {"add": list(add), "remove": list(remove)}},
    )


def plan(action):
    """The plans of *action* against the shared world's spaces, no stocks."""
    return plan_action_effects(
        action, known_space_ids={"s1", "s2"}, is_stock_resource=lambda _id: False
    )


def relations(world):
    """The world's space relations as (source, target, type) triples."""
    return [
        (r.source_space_id, r.target_space_id, r.relation_type)
        for r in world.space_relation_graph.relations
    ]


def rejected_codes(result):
    """The code of each rejected action, by action id."""
    return {entry.action_id: entry.code for entry in result.record.rejected}


# ---------------------------------------------------------------------------
# Effects (F-40)
# ---------------------------------------------------------------------------


def test_creations_plan_first_objects_then_spaces_then_every_other_change():
    """Spaces are created right after objects; relations come last."""
    action = act(
        "a",
        state_changes={
            "created_objects": [Actor(id="scout").to_dict()],
            "created_spaces": [Space(id="city").to_dict()],
            "context_updates": {"phase": 1},
            "object_state_updates": {"city": {"pop": 3}},
            "component_links": {"add": [["army", "scout"]]},
            "space_relations": {
                "add": [rel("s1", "city")],
                "remove": [rel("s1", "s2")],
            },
        },
    )

    assert [d.kind for d in plan(action)[0].deltas] == [
        DELTA_OBJECT_CREATE,
        DELTA_SPACE_CREATE,
        DELTA_CONTEXT_UPDATE,
        DELTA_OBJECT_STATE,
        DELTA_COMPONENT_LINK_ADD,
        DELTA_SPACE_RELATION_REMOVE,
        DELTA_SPACE_RELATION_ADD,
    ]


def test_created_spaces_plan_by_id_and_carry_the_space():
    """One delta per space, by id, with its canonical payload and the space."""
    (state_plan,) = plan(founds("a", "town", "city"))

    assert [d.resource_id for d in state_plan.deltas] == ["city", "town"]
    assert dict(state_plan.deltas[0].updates) == Space(id="city").to_dict()
    assert created_spaces([state_plan]) == {
        "city": Space(id="city"),
        "town": Space(id="town"),
    }


def test_space_relations_plan_canonical_removals_then_additions():
    """A symmetric relation is stored once, in canonical order; metadata kept."""
    action = relates(
        "a",
        add=[
            rel("s2", "s1", "adjacent_to", km=4),
            rel("s1", "s2", "adjacent_to", km=4),
            rel("s2", "s1"),
        ],
        remove=[rel("s1", "s2", "intersects_with")],
    )

    deltas = plan(action)[0].deltas

    assert [
        (d.kind, d.resource_id, d.related_id, d.relation_type, dict(d.updates))
        for d in deltas
    ] == [
        (DELTA_SPACE_RELATION_REMOVE, "s1", "s2", "intersects_with", {}),
        (DELTA_SPACE_RELATION_ADD, "s1", "s2", "adjacent_to", {"km": 4}),
        (DELTA_SPACE_RELATION_ADD, "s2", "s1", "contains_space", {}),
    ]


def test_a_created_space_is_a_known_space_for_its_own_action():
    """The action places what it likes in the space it creates (F-40)."""
    action = founds("a", "city", effects=[produce("crate", target_id="city")])

    produce_plan = plan(action)[1]

    assert produce_plan.target_space_id == "city"


@pytest.mark.parametrize(
    "raw, error",
    [
        (None, TypeError),
        ({"id": "x"}, TypeError),
        (["x"], TypeError),
        ([{"object_type": "space"}], ValueError),  # no id
        ([Actor(id="x").to_dict()], ValueError),
        ([World(id="x").to_dict()], ValueError),
        ([{"id": "x", "object_type": "space", "schema_version": "9.9"}], ValueError),
        ([Space(id="x").to_dict(), Space(id="x").to_dict()], ValueError),
    ],
)
def test_a_created_space_no_import_would_accept_is_refused(raw, error):
    """Wrong types, no id, not a space (a world included), a duplicate."""
    with pytest.raises(error):
        plan(act("a", state_changes={"created_spaces": raw}))


def test_an_action_creates_an_id_once_as_an_object_or_as_a_space():
    """One id, two kinds: refused when planned."""
    action = act(
        "a",
        state_changes={
            "created_objects": [Actor(id="x").to_dict()],
            "created_spaces": [Space(id="x").to_dict()],
        },
    )

    with pytest.raises(ValueError, match="as objects and as spaces"):
        plan(action)


@pytest.mark.parametrize(
    "raw, error",
    [
        (None, TypeError),
        ([rel("s1", "s2")], TypeError),
        ({"add": rel("s1", "s2")}, TypeError),
        ({"add": ["s1"]}, TypeError),
        ({"link": [rel("s1", "s2")]}, ValueError),
        (
            {"add": [{"source_space_id": "s1", "relation_type": "adjacent_to"}]},
            ValueError,
        ),
        ({"add": [rel("s1", "s2", "next_to")]}, ValueError),
        ({"remove": [rel("s1", "s2", "next_to")]}, ValueError),
        ({"add": [rel("s1", "s1", "adjacent_to")]}, ValueError),
        (
            {
                "add": [rel("s1", "s2", "adjacent_to")],
                "remove": [rel("s2", "s1", "adjacent_to")],
            },
            ValueError,
        ),
    ],
)
def test_a_malformed_space_relation_declaration_is_refused(raw, error):
    """Unknown types, self-relations, one relation added and removed."""
    with pytest.raises(error):
        plan(act("a", state_changes={"space_relations": raw}))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": DELTA_SPACE_CREATE, "resource_id": "city"},
        {
            "kind": DELTA_SPACE_CREATE,
            "resource_id": "city",
            "created": Actor(id="city"),
        },
        {"kind": DELTA_SPACE_CREATE, "resource_id": "city", "created": Space(id="x")},
        {"kind": DELTA_SPACE_RELATION_ADD, "resource_id": "s1", "related_id": "s2"},
        {
            "kind": DELTA_SPACE_RELATION_REMOVE,
            "related_id": "s2",
            "relation_type": "adjacent_to",
        },
    ],
)
def test_space_deltas_name_what_they_change(kwargs):
    """A creation carries its space; a relation names both spaces and a type."""
    with pytest.raises(ValueError):
        EffectDelta(**kwargs)


def test_an_applier_without_the_space_methods_raises_a_clear_error():
    """An applier written before AM-7 gets a TypeError, not a skipped space."""

    class Before:
        """No method of the protocol after component links."""

    (state_plan,) = plan(founds("a", "city"))

    with pytest.raises(TypeError, match="create_space"):
        apply_effect_plan(state_plan, Before())


def test_created_spaces_and_relations_are_written_keys():
    """A created space id and a relation are keys the step must not leave open."""
    action = founds("a", "city", space_relations={"add": [rel("s1", "city")]})

    assert written_keys(plan(action)) == {
        ("created_id", None, "city"),
        ("space_relation", "s1", "contains_space:city"),
    }


def _collisions(*actions):
    return find_write_collisions(
        actions, {action.id: plan(action) for action in actions}
    )


@pytest.mark.parametrize(
    "first, second, collide",
    [
        (founds("a", "x"), founds("b", "x"), True),
        (
            founds("a", "x"),
            act("b", state_changes={"created_objects": [Actor(id="x").to_dict()]}),
            True,
        ),
        (
            relates("a", add=[rel("s1", "s2")]),
            relates("b", add=[rel("s1", "s2")]),
            False,
        ),
        (
            relates("a", add=[rel("s1", "s2")]),
            relates("b", remove=[rel("s1", "s2")]),
            True,
        ),
        (
            relates("a", add=[rel("s1", "s2", "adjacent_to", km=1)]),
            relates("b", add=[rel("s2", "s1", "adjacent_to", km=2)]),
            True,
        ),
    ],
)
def test_space_write_collisions(first, second, collide):
    """One id created twice (object or space), a relation added and removed or
    added differently collide; two equal additions agree."""
    collisions = _collisions(first, second)

    assert bool(collisions) is collide
    if collide:
        (conflict,) = collisions
        assert conflict.code == WRITE_COLLISION
        assert set(conflict.action_ids) == {"a", "b"}


# ---------------------------------------------------------------------------
# Transition (F-38)
# ---------------------------------------------------------------------------


def test_a_step_creates_places_writes_and_relates_a_space():
    """The action's later effects reach the space it creates (F-40)."""
    world = build_world()
    action = founds(
        "a",
        "city",
        object_state_updates={"city": {"pop": 10}},
        space_relations={
            "add": [rel("s1", "city"), rel("s2", "city", "adjacent_to", km=3)]
        },
        effects=[produce("crate", target_id="city")],
    )

    result = DefaultTransitionTool().apply(world, [action])

    assert result.applied, result.failure
    city = world.get_space("city")
    assert city.state == {"pop": 10}
    assert relations(world) == [
        ("city", "s2", "adjacent_to"),
        ("s1", "city", "contains_space"),
    ]
    assert world.space_relation_graph.relations[0].metadata == {"km": 3}
    assert ("crate", "city") in {
        (m.object_id, m.space_id) for m in world.space_object_graph.object_memberships
    }


def test_a_created_space_is_guarded_by_the_world():
    """Committed through ``World.add_space``, which binds the guard."""
    world = build_world()
    world.enable_authority_mode(TOKEN)

    DefaultTransitionTool().apply(world, [founds("a", "city")], authority_token=TOKEN)

    with pytest.raises(PermissionError):
        world.get_space("city").state["pop"] = 1


@pytest.mark.parametrize(
    "other",
    [
        act("b", "bob", state_changes={"object_state_updates": {"city": {"x": 1}}}),
        relates("b", add=[rel("s1", "city")], actor_id="bob"),
    ],
)
def test_another_action_of_the_step_does_not_see_a_created_space(other):
    """It plans against the world as the step began (F-38)."""
    world = build_world()

    result = DefaultTransitionTool().apply(world, [founds("a", "city"), other])

    assert rejected_codes(result) == {"b": "EFFECT-INVALID"}
    assert world.get_space("city") is not None


@pytest.mark.parametrize("space_id", ["s1", "alice", "w"])
def test_a_space_under_an_id_the_world_holds_rejects_the_action(space_id):
    """A space, an object or the world itself: the id is taken."""
    world = build_world()
    spaces_before = dict(world.space_object_graph.spaces)

    result = DefaultTransitionTool().apply(world, [founds("a", space_id)])

    assert rejected_codes(result) == {"a": "EFFECT-INVALID"}
    assert world.space_object_graph.spaces == spaces_before


@pytest.mark.parametrize(
    "declaration",
    [
        {"add": [rel("s1", "nowhere")]},
        {"add": [rel("s1", "s2", "next_to")]},
    ],
)
def test_a_relation_the_world_cannot_hold_rejects_the_action(declaration):
    """A space neither the world nor the action holds; an unknown type."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world, [act("a", state_changes={"space_relations": declaration})]
    )

    assert rejected_codes(result) == {"a": "EFFECT-INVALID"}
    assert relations(world) == []


def test_removing_a_relation_to_a_space_the_world_lost_is_allowed():
    """A removal names a relation, not spaces that must still exist."""
    world = build_world()
    world.add_space_relation(SpaceRelation("s1", "gone", "contains_space"))

    result = DefaultTransitionTool().apply(
        world, [relates("a", remove=[rel("s1", "gone")])]
    )

    assert result.applied, result.failure
    assert relations(world) == []


def test_antisymmetry_broken_jointly_fails_the_step():
    """Each relation alone is fine; together they break ``contains_space``."""
    world = build_world()
    before = world_to_json(world)

    result = DefaultTransitionTool().apply(
        world,
        [
            relates("a", add=[rel("s1", "s2")]),
            relates("b", add=[rel("s2", "s1")], actor_id="bob"),
        ],
    )

    assert result.failure.code == "SPACE-RELATION-INVALID"
    assert result.failure.details["relation"]["relation_type"] == "contains_space"
    assert world_to_json(world) == before


def test_a_relation_against_an_inverse_the_world_holds_rejects_the_action():
    """One action alone breaks the rules against the world: it alone is lost."""
    world = build_world()
    world.add_space_relation(SpaceRelation("s1", "s2", "contains_space"))
    step = [
        relates("a", add=[rel("s2", "s1")]),
        act("b", "bob", state_changes={"context_updates": {"k": 1}}),
    ]

    result = DefaultTransitionTool().apply(world, step)

    assert rejected_codes(result) == {"a": "EFFECT-INVALID"}
    assert world.context == {"k": 1}
    assert relations(world) == [("s1", "s2", "contains_space")]


def test_an_action_that_contradicts_itself_is_rejected_alone():
    """A relation and its forbidden inverse in one action: planning refuses it."""
    world = build_world()
    step = [
        relates("a", add=[rel("s1", "s2"), rel("s2", "s1")]),
        act("b", "bob", state_changes={"context_updates": {"k": 1}}),
    ]

    result = DefaultTransitionTool().apply(world, step)

    assert rejected_codes(result) == {"a": "EFFECT-INVALID"}
    assert world.context == {"k": 1}
    with pytest.raises(ValueError, match="antisymmetry"):
        plan(step[0])  # refused when planned, so projection refuses it too


def test_a_relation_added_twice_with_different_metadata_is_refused():
    """Nothing says which metadata the action means; the same twice is one."""
    same = relates("a", add=[rel("s1", "s2", "adjacent_to", km=1)] * 2)
    differ = relates(
        "a",
        add=[
            rel("s1", "s2", "adjacent_to", km=1),
            rel("s2", "s1", "adjacent_to", km=2),
        ],
    )

    assert len(plan(same)[0].deltas) == 1
    with pytest.raises(ValueError, match="different metadata"):
        plan(differ)


def test_one_action_may_reverse_a_containment():
    """Removals are written before additions: no breach halfway through."""
    world = build_world()
    world.add_space_relation(SpaceRelation("s1", "s2", "contains_space"))

    result = DefaultTransitionTool().apply(
        world, [relates("a", add=[rel("s2", "s1")], remove=[rel("s1", "s2")])]
    )

    assert result.applied, result.failure
    assert relations(world) == [("s2", "s1", "contains_space")]


def test_adding_a_relation_the_world_holds_keeps_it_as_it_is():
    """As ``World.add_space_relation`` does: the first metadata stays."""
    world = build_world()
    world.add_space_relation(SpaceRelation("s1", "s2", "adjacent_to", {"km": 1}))

    result = DefaultTransitionTool().apply(
        world, [relates("a", add=[rel("s1", "s2", "adjacent_to", km=9)])]
    )

    assert result.applied, result.failure
    assert world.space_relation_graph.relations[0].metadata == {"km": 1}


def test_two_creations_of_one_space_id_are_rejected_by_default():
    """The default policy rejects both creators; no space is created."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world, [founds("a", "city"), founds("b", "city", actor_id="bob")]
    )

    assert rejected_codes(result) == {"a": "CONFLICT", "b": "CONFLICT"}
    assert world.get_space("city") is None


def test_a_policy_that_keeps_a_space_and_an_object_of_one_id_fails_the_step():
    """No two applied actions may create one id, whatever its kind."""
    world = build_world()
    step = [
        founds("a", "x"),
        act("b", "bob", state_changes={"created_objects": [Actor(id="x").to_dict()]}),
    ]

    result = DefaultTransitionTool(conflict_policy=KeepEveryone()).apply(world, step)

    assert result.failure.code == "POLICY-INVALID"
    assert world.get_space("x") is None and world.model_registry.get("x") is None


def test_a_resolution_relation_prevails_over_two_declared_ones():
    """Two additions that differ collide; a resolution adding it settles them."""
    world = build_world()
    step = [
        relates("a", add=[rel("s1", "s2", "adjacent_to", km=1)]),
        relates("b", add=[rel("s1", "s2", "adjacent_to", km=2)], actor_id="bob"),
    ]
    settle = PolicyResolution(
        relates("r", add=[rel("s1", "s2", "adjacent_to", km=3)]), ("a", "b")
    )

    result = DefaultTransitionTool(conflict_policy=Settle(settle)).apply(world, step)

    assert result.applied, result.failure
    assert world.space_relation_graph.relations[0].metadata == {"km": 3}


def test_a_failed_step_creates_no_space():
    """All or nothing: a breach elsewhere drops the creation too."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world,
        [
            founds("a", "city", space_relations={"add": [rel("s1", "s2")]}),
            relates("b", add=[rel("s2", "s1")], actor_id="bob"),
        ],
    )

    assert result.failure.code == "SPACE-RELATION-INVALID"
    assert world.get_space("city") is None


def test_a_world_after_space_creation_survives_a_json_roundtrip():
    """The space, its relation and the recorded action are exported."""
    world = build_world()
    DefaultTransitionTool().apply(
        world, [founds("a", "city", space_relations={"add": [rel("s1", "city")]})]
    )

    copy = world_from_json(world_to_json(world)).world

    assert copy == world
    assert relations(copy) == [("s1", "city", "contains_space")]
    recorded = copy.history.records[0].applied[0].to_action()
    assert recorded.state_changes["created_spaces"] == [Space(id="city").to_dict()]


def test_the_llm_view_lists_the_new_space_and_its_relation():
    """The world's view reads the space graph (F-5)."""
    world = build_world()
    DefaultTransitionTool().apply(
        world, [founds("a", "city", space_relations={"add": [rel("s1", "city")]})]
    )

    view = world_to_llm_view(world)

    assert "city" in view["members"]["spaces"]
    assert any(r["target_space_id"] == "city" for r in view["space_relations"])


def test_space_creation_does_not_depend_on_the_order_of_the_actions():
    """Canonical order: every permutation writes the same world."""
    step = [
        founds("a", "city", space_relations={"add": [rel("s1", "city")]}),
        relates("b", add=[rel("s1", "s2", "adjacent_to")], actor_id="bob"),
        relates("c", remove=[rel("s1", "s2", "intersects_with")]),
    ]
    exports = set()
    for order in itertools.permutations(step):
        world = build_world()
        world.add_space_relation(SpaceRelation("s1", "s2", "intersects_with"))
        DefaultTransitionTool().apply(world, list(order))
        exports.add(world_to_json(world))

    assert len(exports) == 1


def test_a_step_needs_the_token_to_create_a_space_in_authority_mode():
    """The step goes through the authority boundary like every write."""
    world = build_world()
    world.enable_authority_mode(TOKEN)
    step = [founds("a", "city", space_relations={"add": [rel("s1", "city")]})]

    with pytest.raises(PermissionError):
        DefaultTransitionTool().apply(world, step)
    assert world.get_space("city") is None
    result = DefaultTransitionTool().apply(world, step, authority_token=TOKEN)

    assert result.applied
    assert relations(world) == [("s1", "city", "contains_space")]


# ---------------------------------------------------------------------------
# Projection (F-40: one semantics, two targets)
# ---------------------------------------------------------------------------


def _perception(*relations_):
    """A perception of alice that knows s1 and s2, and the given relations."""
    perception = Perception(id="p", actor_id="alice", source_id="w")
    perception.perceived_spaces = {
        space_id: PerceivedSpace(space=Space(id=space_id)) for space_id in ("s1", "s2")
    }
    perception.perceived_relations = [
        PerceivedRelation(relation=SpaceRelation.from_dict(r)) for r in relations_
    ]
    return perception


def _changes(projection, change_type):
    return [
        c for c in projection.projected_state.changes if c.change_type == change_type
    ]


def test_projection_carries_a_created_space_its_members_and_relations():
    """A perception holds spaces: the creation is projected (AM-7)."""
    projection = DefaultProjectionTool().project_action(
        founds(
            "a",
            "city",
            space_relations={"add": [rel("s1", "city")]},
            effects=[produce("crate", target_id="city")],
        ),
        _perception(),
    )

    state = projection.projected_state
    assert projection.status == "projected"
    city = state.perception.perceived_spaces["city"]
    assert city.epistemic_status == "projected"
    assert city.space == Space(id="city")
    (added,) = _changes(projection, "space_added")
    assert added.applied is True
    (relation,) = state.perception.perceived_relations
    assert (relation.relation.source_space_id, relation.relation.target_space_id) == (
        "s1",
        "city",
    )
    assert ("crate", "city") in {
        (m.membership.object_id, m.membership.space_id)
        for m in state.perception.perceived_memberships
    }


def test_projection_does_not_project_a_relation_its_type_forbids():
    """The graph's own rule function, against the perceived relations."""
    projection = DefaultProjectionTool().project_action(
        relates("a", add=[rel("s2", "s1")]), _perception(rel("s1", "s2"))
    )

    (change,) = _changes(projection, "space_relation_added")
    assert change.applied is False
    assert "antisymmetry" in change.metadata["reason"]


def test_projection_removes_a_perceived_relation():
    """A removal reports whether the perception held the relation."""
    projection = DefaultProjectionTool().project_action(
        relates("a", remove=[rel("s1", "s2")]), _perception(rel("s1", "s2"))
    )

    (change,) = _changes(projection, "space_relation_removed")
    assert change.applied is True
    assert projection.projected_state.perception.perceived_relations == []


def test_projection_assumes_a_space_it_does_not_perceive():
    """A relation to an unperceived space is projected, with an assumption."""
    projection = DefaultProjectionTool().project_action(
        relates("a", add=[rel("s1", "far")]), _perception()
    )

    (assumption,) = [
        a for a in projection.assumptions if a.assumption_type == "space_relation"
    ]
    assert assumption.satisfied is None
    assert assumption.metadata["unperceived_space_ids"] == ["far"]


def test_projection_keeps_a_perceived_space_of_the_created_id():
    """The perception already holds that id: the creation is not projected."""
    projection = DefaultProjectionTool().project_action(
        founds("a", "s2"), _perception()
    )

    (change,) = _changes(projection, "space_added")
    assert change.applied is False
    assert projection.projected_state.perception.perceived_spaces["s2"].space == Space(
        id="s2"
    )


def test_a_resolution_may_rewrite_a_relation_the_world_holds():
    """Removed by one action, settled by a resolution: the new metadata holds."""
    world = build_world()
    world.add_space_relation(SpaceRelation("s1", "s2", "adjacent_to", {"km": 1}))
    step = [
        relates("a", remove=[rel("s1", "s2", "adjacent_to")]),
        relates("b", add=[rel("s1", "s2", "adjacent_to", km=2)], actor_id="bob"),
    ]
    settle = PolicyResolution(
        relates("r", add=[rel("s1", "s2", "adjacent_to", km=3)]), ("a", "b")
    )

    result = DefaultTransitionTool(conflict_policy=Settle(settle)).apply(world, step)

    assert result.applied, result.failure
    assert [r.metadata for r in world.space_relation_graph.relations] == [{"km": 3}]


def test_projection_finds_a_symmetric_relation_perceived_in_either_direction():
    """A perceived ``adjacent_to(s2, s1)`` is the relation ``(s1, s2)``."""
    perceived = rel("s2", "s1", "adjacent_to")

    removal = DefaultProjectionTool().project_action(
        relates("a", remove=[rel("s1", "s2", "adjacent_to")]), _perception(perceived)
    )
    addition = DefaultProjectionTool().project_action(
        relates("a", add=[rel("s1", "s2", "adjacent_to")]), _perception(perceived)
    )

    (removed,) = _changes(removal, "space_relation_removed")
    assert removed.applied is True
    assert removal.projected_state.perception.perceived_relations == []
    (added,) = _changes(addition, "space_relation_added")
    assert added.applied is False
    assert len(addition.projected_state.perception.perceived_relations) == 1


def _world_with_s3(*contains):
    world = build_world()
    world.add_space(Space(id="s3"))
    for outer, inner in contains:
        world.add_space_relation(SpaceRelation(outer, inner, "contains_space"))
    return world


def test_a_containment_cycle_against_the_world_rejects_the_action():
    """s1 > s2 > s3 held; s3 > s1 would close a cycle: the action alone is lost."""
    world = _world_with_s3(("s1", "s2"), ("s2", "s3"))

    result = DefaultTransitionTool().apply(world, [relates("a", add=[rel("s3", "s1")])])

    assert rejected_codes(result) == {"a": "EFFECT-INVALID"}


def test_a_containment_cycle_closed_jointly_fails_the_step():
    """Each relation alone is fine; together with the world's, a cycle."""
    world = _world_with_s3(("s1", "s2"))
    before = world_to_json(world)

    result = DefaultTransitionTool().apply(
        world,
        [
            relates("a", add=[rel("s2", "s3")]),
            relates("b", add=[rel("s3", "s1")], actor_id="bob"),
        ],
    )

    assert result.failure.code == "SPACE-RELATION-INVALID"
    assert world_to_json(world) == before


def test_projection_does_not_project_a_perceived_containment_cycle():
    """The same rule against the perceived relations."""
    perception = _perception(rel("s1", "s2"), rel("s2", "s3"))

    projection = DefaultProjectionTool().project_action(
        relates("a", add=[rel("s3", "s1")]), perception
    )

    (change,) = _changes(projection, "space_relation_added")
    assert change.applied is False
    assert "cycle" in change.metadata["reason"]


def test_projection_checks_each_relation_against_those_projected_before_it():
    """Two additions that only close a cycle with a perceived relation: the
    first is projected, the second would close it."""
    perception = _perception(rel("s1", "s2"))

    projection = DefaultProjectionTool().project_action(
        relates("a", add=[rel("s2", "s3"), rel("s3", "s1")]), perception
    )

    applied = {
        (c.subject_id, c.space_id): c.applied
        for c in _changes(projection, "space_relation_added")
    }
    assert applied == {("s2", "s3"): True, ("s3", "s1"): False}


def test_projection_forgets_a_removed_relation_before_the_additions():
    """Removing a relation then adding its inverse is an exchange, not a
    clash with the relation just removed."""
    projection = DefaultProjectionTool().project_action(
        relates("a", remove=[rel("s1", "s2")], add=[rel("s2", "s1")]),
        _perception(rel("s1", "s2")),
    )

    (change,) = _changes(projection, "space_relation_added")
    assert change.applied is True
    held = [
        (p.relation.source_space_id, p.relation.target_space_id)
        for p in projection.projected_state.perception.perceived_relations
    ]
    assert held == [("s2", "s1")]


def test_the_projection_index_stays_current_whatever_the_delta_order():
    """The pipeline removes before it adds; the applier does not rely on it."""
    from ometeotl_core.model.effects import _space_relation_deltas
    from ometeotl_core.model.projection import _PerceptionDeltaApplier

    (forward,) = _space_relation_deltas({"add": [rel("s2", "s3")]})
    (removal,) = _space_relation_deltas({"remove": [rel("s2", "s3")]})
    (inverse,) = _space_relation_deltas({"add": [rel("s3", "s2")]})
    applier = _PerceptionDeltaApplier(
        _perception(), Action(id="x", actor_id="a", world_id="w", space_id="s1")
    )

    assert applier.add_space_relation(forward) is True
    assert applier.remove_space_relation(removal) == 1
    assert applier.add_space_relation(inverse) is True


# ---------------------------------------------------------------------------
# Cycle checks stay linear on large batches (code review)
# ---------------------------------------------------------------------------

_DEEP = 20000


def _chain_payloads(prefix, count):
    """Hand-written payloads: ``to_dict`` in a test records an audit artifact
    per call."""
    return [
        {
            "source_space_id": f"{prefix}{i}",
            "target_space_id": f"{prefix}{i + 1}",
            "relation_type": "contains_space",
        }
        for i in range(count)
    ]


def test_an_action_adding_a_deep_hierarchy_is_planned_in_one_pass():
    import time

    from ometeotl_core.model.effects import _space_relation_deltas

    payloads = _chain_payloads("s", _DEEP)
    start = time.perf_counter()
    deltas = _space_relation_deltas({"add": payloads})
    # About 0.15 s; one search per addition rebuilt the whole key map each time.
    assert time.perf_counter() - start < 3.0
    assert len(deltas) == _DEEP

    closing = {
        "source_space_id": f"s{_DEEP}",
        "target_space_id": "s0",
        "relation_type": "contains_space",
    }
    with pytest.raises(ValueError, match="cycle"):
        _space_relation_deltas({"add": payloads + [closing]})


def test_a_step_adding_many_relations_to_a_large_world_is_checked_in_one_pass():
    import time

    from ometeotl_core.model.space_relations import space_relation_key
    from ometeotl_core.model.transition import (
        _RelationBreach,
        _require_coexisting_relations,
    )

    world = World(id="w")
    world.space_relation_graph = SpaceRelationGraph(
        [SpaceRelation.from_dict(p) for p in _chain_payloads("s", _DEEP)]
    )
    added = {
        space_relation_key(relation): relation
        for relation in (
            SpaceRelation.from_dict(p) for p in _chain_payloads("t", _DEEP)
        )
    }
    start = time.perf_counter()
    _require_coexisting_relations(world, set(), added)
    # About 0.1 s; one search over the world per added relation is k x E.
    assert time.perf_counter() - start < 3.0

    closing = SpaceRelation(f"s{_DEEP}", "s0", "contains_space")
    added[space_relation_key(closing)] = closing
    with pytest.raises(_RelationBreach, match="close a cycle") as breach:
        _require_coexisting_relations(world, set(), added)
    assert breach.value.relation == closing


def test_projecting_many_relations_reads_the_perception_once():
    import time

    from ometeotl_core.model.effects import _space_relation_deltas
    from ometeotl_core.model.projection import _PerceptionDeltaApplier

    perception = Perception(id="p", actor_id="a", source_id="w")
    perception.perceived_relations = [
        PerceivedRelation(relation=SpaceRelation.from_dict(p))
        for p in _chain_payloads("s", _DEEP)
    ]
    closing = {
        "source_space_id": f"s{_DEEP}",
        "target_space_id": "s0",
        "relation_type": "contains_space",
    }
    deltas = _space_relation_deltas({"add": _chain_payloads("t", _DEEP) + [closing]})
    applier = _PerceptionDeltaApplier(
        perception, Action(id="x", actor_id="a", world_id="w", space_id="s0")
    )

    start = time.perf_counter()
    applied = [applier.add_space_relation(delta) for delta in deltas]
    # About 0.25 s; re-reading every perceived relation per delta is k x P.
    assert time.perf_counter() - start < 3.0
    assert sum(applied) == _DEEP
    assert len(perception.perceived_relations) == 2 * _DEEP
