"""Object creation and component links in the objective transition (AM-6).

F-40: an effect may create an object (a complete payload, rebuilt by the rules
of an import, under an id the world does not hold) and add or remove a
component link between two actors; creations come first, so the action can
place, write and link what it creates. F-38: the other actions of the step do
not see it; two creations of one id, or a link added and removed, are write
collisions; a link that closes a cycle fails the step.
"""

import itertools

import pytest

from ometeotl_core.io.exporters import world_to_json
from ometeotl_core.io.importers import world_from_json
from ometeotl_core.model import (
    WRITE_COLLISION,
    Actor,
    ConflictPolicy,
    DefaultProjectionTool,
    DefaultTransitionTool,
    GenericObject,
    Perception,
    PolicyDecision,
    PolicyResolution,
    Resource,
    Space,
    find_write_collisions,
    written_keys,
)
from ometeotl_core.model.effects import (
    DELTA_COMPONENT_LINK_ADD,
    DELTA_COMPONENT_LINK_REMOVE,
    DELTA_CONTEXT_UPDATE,
    DELTA_OBJECT_CREATE,
    DELTA_OBJECT_STATE,
    EffectDelta,
    apply_effect_plan,
    created_objects,
    plan_action_effects,
)
from ometeotl_core.model.perception import PerceivedComponentLink, PerceivedSpace
from tests.ometeotl_core.model._transition_worlds import (
    TOKEN,
    act,
    build_world,
    consume,
    produce,
)


def composite(actor_id):
    """An actor that may take components."""
    actor = Actor(id=actor_id)
    actor.composition_mode = "composite"
    return actor


def world_with_armies():
    """The shared world, plus two composite actors ``army`` and ``navy`` in s1."""
    world = build_world()
    for actor_id in ("army", "navy"):
        world.add_object_to_space(composite(actor_id), "s1")
    return world


def creates(action_id, *objects, actor_id="alice", effects=(), **state_changes):
    """An action that creates *objects* (and declares other state changes)."""
    return act(
        action_id,
        actor_id,
        state_changes={
            "created_objects": [obj.to_dict() for obj in objects],
            **state_changes,
        },
        effects=effects,
    )


def links(action_id, add=(), remove=(), actor_id="alice"):
    """An action that adds and removes component links."""
    return act(
        action_id,
        actor_id,
        state_changes={
            "component_links": {
                "add": [list(pair) for pair in add],
                "remove": [list(pair) for pair in remove],
            }
        },
    )


def plan(action):
    """The plans of *action* against the shared world's spaces, no stocks."""
    return plan_action_effects(
        action, known_space_ids={"s1", "s2"}, is_stock_resource=lambda _id: False
    )


def state_kinds(action):
    """The delta kinds of the action's ``state_changes`` plan."""
    return [delta.kind for delta in plan(action)[0].deltas]


def components(world, actor_id):
    """The component ids of an actor of *world*."""
    return list(world.model_registry.get(actor_id).relations.get("component", []))


def stock_ore(quantity=5):
    """A stock resource the world does not hold yet."""
    ore = Resource(id="ore")
    ore.attributes.update({"resource_mode": "stock", "quantity": quantity})
    return ore


class KeepEveryone(ConflictPolicy):
    """Rejects nothing and adds nothing: leaves collisions to the order."""

    def resolve(self, conflicts, actions, world):
        return PolicyDecision()


class Settle(ConflictPolicy):
    """Keeps every action and adds the given resolution actions."""

    def __init__(self, *resolutions):
        self._resolutions = resolutions

    @property
    def name(self):
        return "settle"

    def resolve(self, conflicts, actions, world):
        return PolicyDecision(resolutions=self._resolutions)


# ---------------------------------------------------------------------------
# Effect semantics (F-40)
# ---------------------------------------------------------------------------


def test_creations_plan_first_then_every_other_state_change():
    """Creations first, then context, object states, link removals, additions."""
    action = creates(
        "a",
        Actor(id="scout"),
        context_updates={"phase": 1},
        object_state_updates={"scout": {"hp": 3}},
        component_links={"add": [["army", "scout"]], "remove": [["army", "bob"]]},
    )

    assert state_kinds(action) == [
        DELTA_OBJECT_CREATE,
        DELTA_CONTEXT_UPDATE,
        DELTA_OBJECT_STATE,
        DELTA_COMPONENT_LINK_REMOVE,
        DELTA_COMPONENT_LINK_ADD,
    ]


def test_created_objects_plan_by_id_with_their_canonical_payload():
    """One delta per object, by id, carrying what an export of it writes."""
    action = creates("a", Actor(id="z"), GenericObject(id="b", object_type="generic"))

    deltas = plan(action)[0].deltas

    assert [d.resource_id for d in deltas] == ["b", "z"]
    assert dict(deltas[1].updates) == Actor(id="z").to_dict()
    assert created_objects(plan(action)) == {
        "b": GenericObject(id="b", object_type="generic"),
        "z": Actor(id="z"),
    }


def test_component_links_plan_removals_then_additions_each_sorted():
    """Links are deduplicated and sorted; removals come before additions."""
    action = links(
        "a",
        add=[("navy", "bob"), ("army", "bob"), ("army", "bob")],
        remove=[("army", "alice")],
    )

    deltas = plan(action)[0].deltas

    assert [(d.kind, d.resource_id, d.related_id) for d in deltas] == [
        (DELTA_COMPONENT_LINK_REMOVE, "army", "alice"),
        (DELTA_COMPONENT_LINK_ADD, "army", "bob"),
        (DELTA_COMPONENT_LINK_ADD, "navy", "bob"),
    ]


def test_a_created_stock_resource_is_a_stock_for_its_own_action():
    """The action's own effects see what it creates (F-38)."""
    action = creates("a", stock_ore(), effects=[consume("ore", 2)])

    consume_plan = plan(action)[1]

    assert consume_plan.is_stock
    assert [d.quantity for d in consume_plan.deltas] == [-2.0]


def _with_relation(obj, name, target):
    obj.relations[name] = [target]
    return obj.to_dict()


@pytest.mark.parametrize(
    "raw, error",
    [
        (None, TypeError),
        ({"id": "x"}, TypeError),
        ("x", TypeError),
        (["x"], TypeError),
        ([{"object_type": "actor"}], ValueError),
        ([{"id": "x"}], ValueError),  # no object_type
        (
            [{"id": "x", "object_type": "actor", "relations": {"ally": "bob"}}],
            ValueError,
        ),
        ([{"id": "x", "object_type": "actor", "schema_version": "9.9"}], ValueError),
        (
            [
                Actor(id="x").to_dict(),
                GenericObject(id="x", object_type="generic").to_dict(),
            ],
            ValueError,
        ),
        ([Space(id="x").to_dict()], ValueError),
        ([{"id": "x", "object_type": "world"}], ValueError),
        ([_with_relation(composite("x"), "component", "bob")], ValueError),
    ],
)
def test_a_created_object_no_import_would_accept_is_refused(raw, error):
    """Wrong types, no id, a duplicate, a space, a payload carrying links."""
    action = act("a", state_changes={"created_objects": raw})

    with pytest.raises(error):
        plan(action)


@pytest.mark.parametrize(
    "raw, error",
    [
        (None, TypeError),
        ([["army", "bob"]], TypeError),
        ({"add": "army"}, TypeError),
        ({"add": [["army"]]}, TypeError),
        ({"add": [["army", "bob", "alice"]]}, TypeError),
        ({"add": [["army", ""]]}, ValueError),
        ({"add": [[1, "bob"]]}, ValueError),
        ({"add": [["army", "army"]]}, ValueError),
        ({"link": [["army", "bob"]]}, ValueError),
        ({"add": [["army", "bob"]], "remove": [["army", "bob"]]}, ValueError),
    ],
)
def test_a_malformed_component_link_declaration_is_refused(raw, error):
    """A link declaration that does not say what it links is refused."""
    with pytest.raises(error):
        plan(act("a", state_changes={"component_links": raw}))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"kind": DELTA_OBJECT_CREATE},
        {"kind": DELTA_COMPONENT_LINK_ADD, "resource_id": "army"},
        {"kind": DELTA_COMPONENT_LINK_REMOVE, "related_id": "bob"},
        {"kind": DELTA_COMPONENT_LINK_ADD, "resource_id": "a", "related_id": "a"},
    ],
)
def test_creation_and_link_deltas_name_what_they_change(kwargs):
    """A creation names its id; a link names two different actors."""
    with pytest.raises(ValueError):
        EffectDelta(**kwargs)


def test_an_applier_without_the_creation_methods_raises_a_clear_error():
    """An applier written before AM-6 gets a TypeError, not a skipped creation."""

    class Before(object):
        """Only the methods of the protocol before object creation."""

    (state_plan,) = plan(creates("a", Actor(id="scout")))

    with pytest.raises(TypeError, match="create_object"):
        apply_effect_plan(state_plan, Before())


def test_creations_and_links_are_written_keys():
    """A created id and a component link are keys the step must not leave open."""
    action = creates("a", Actor(id="scout"), component_links={"add": [["army", "x"]]})

    assert written_keys(plan(action)) == {
        ("created_id", None, "scout"),
        ("component_link", "army", "x"),
    }


def test_two_creations_of_one_id_collide_two_additions_of_one_link_do_not():
    """Two additions of a link agree; an addition and a removal do not."""
    a = creates("a", Actor(id="scout"), component_links={"add": [["army", "x"]]})
    b = creates("b", Actor(id="scout"), component_links={"add": [["army", "x"]]})
    c = links("c", remove=[("army", "x")])
    plans = {action.id: plan(action) for action in (a, b, c)}

    collisions = find_write_collisions([a, b], plans)
    assert [(c.details["target"], c.action_ids) for c in collisions] == [
        ("created_id", ("a", "b"))
    ]
    (link,) = find_write_collisions([a, c], plans)
    assert link.details == {
        "target": "component_link",
        "object_id": "army",
        "key": "x",
    }
    assert "add and remove" in link.message


# ---------------------------------------------------------------------------
# World writes
# ---------------------------------------------------------------------------


def test_set_component_link_adds_in_order_and_removes():
    """Links are kept sorted; the last removal leaves no empty relation."""
    world = world_with_armies()

    world.set_component_link("army", "bob", True)
    world.set_component_link("army", "alice", True)
    world.set_component_link("army", "alice", True)

    assert components(world, "army") == ["alice", "bob"]
    world.set_component_link("army", "alice", False)
    world.set_component_link("army", "bob", False)
    world.set_component_link("army", "bob", False)
    assert "component" not in world.model_registry.get("army").relations


@pytest.mark.parametrize(
    "composite_id, component_id, linked",
    [
        ("alice", "bob", True),  # not composite
        ("army", "fuel", True),  # not an actor
        ("fuel", "army", False),
        ("army", "ghost", True),
        ("army", "army", True),
    ],
)
def test_set_component_link_refuses_what_the_rules_forbid(
    composite_id, component_id, linked
):
    """Two different actors, and a composite one to add a link."""
    world = world_with_armies()

    with pytest.raises(ValueError):
        world.set_component_link(composite_id, component_id, linked)


def test_set_component_link_refuses_a_cycle():
    """A link that closes a cycle is refused before any write."""
    world = world_with_armies()
    world.set_component_link("army", "navy", True)

    with pytest.raises(ValueError, match="cycle"):
        world.set_component_link("navy", "army", True)
    assert components(world, "navy") == []


def test_set_component_link_needs_the_token_in_authority_mode():
    """Without the token nothing changes; a direct edit is refused too."""
    world = world_with_armies()
    world.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        world.set_component_link("army", "bob", True)
    with pytest.raises(PermissionError):
        world.model_registry.get("army").relations["component"] = ["bob"]
    world.set_component_link("army", "bob", True, authority_token=TOKEN)
    world.set_component_link("army", "alice", True, authority_token=TOKEN)
    world.set_component_link("army", "bob", False, authority_token=TOKEN)

    assert components(world, "army") == ["alice"]


# ---------------------------------------------------------------------------
# Transition
# ---------------------------------------------------------------------------


def test_a_step_creates_places_writes_and_links_what_it_creates():
    """The action's later effects reach what it creates (F-40)."""
    world = world_with_armies()
    action = creates(
        "a",
        Actor(id="scout"),
        object_state_updates={"scout": {"hp": 3}},
        component_links={"add": [["army", "scout"]]},
        effects=[produce("scout", target_id="s2")],
    )

    result = DefaultTransitionTool().apply(world, [action])

    assert result.applied
    assert world.model_registry.get("scout").state == {"hp": 3}
    assert components(world, "army") == ["scout"]
    assert [
        (m.space_id, m.role)
        for m in world.space_object_graph.object_memberships
        if m.object_id == "scout"
    ] == [("s2", "occupies")]


def test_a_step_takes_from_a_stock_it_creates():
    """A created stock is read from its payload by the detector and the step."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world, [creates("a", stock_ore(5), effects=[consume("ore", 2)])]
    )

    assert result.applied, result.failure
    assert world.model_registry.get("ore").quantity == 3.0


def test_a_created_object_is_guarded_by_the_world():
    """In authority mode the created object refuses a direct edit."""
    world = build_world()
    world.enable_authority_mode(TOKEN)

    result = DefaultTransitionTool().apply(
        world, [creates("a", Actor(id="scout"))], authority_token=TOKEN
    )

    assert result.applied
    with pytest.raises(PermissionError):
        world.model_registry.get("scout").state["hp"] = 1


@pytest.mark.parametrize(
    "other",
    [
        act("b", state_changes={"object_state_updates": {"scout": {"hp": 1}}}),
        links("b", add=[("army", "scout")]),
    ],
)
def test_another_action_of_the_step_does_not_see_a_created_object(other):
    """It is planned against the world as the step began (F-38)."""
    world = world_with_armies()

    result = DefaultTransitionTool().apply(
        world, [creates("a", Actor(id="scout")), other]
    )

    assert [entry.action_id for entry in result.record.applied] == ["a"]
    (rejected,) = result.record.rejected
    assert (rejected.action_id, rejected.code) == ("b", "EFFECT-INVALID")


@pytest.mark.parametrize(
    "created",
    [
        [Actor(id="bob").to_dict()],  # a registered object
        [Actor(id="s2").to_dict()],  # a sub-space
        [Actor(id="w").to_dict()],  # the world itself
        [Space(id="s3").to_dict()],
        [{"id": "x"}],  # no object_type
    ],
)
def test_a_creation_the_world_cannot_take_rejects_the_action(created):
    """An existing id, a space, a payload no import accepts: EFFECT-INVALID."""
    world = build_world()
    before = world.model_registry.all_ids()

    result = DefaultTransitionTool().apply(
        world, [act("a", state_changes={"created_objects": created})]
    )

    (rejected,) = result.record.rejected
    assert rejected.code == "EFFECT-INVALID"
    assert world.model_registry.all_ids() == before


def test_a_non_finite_number_in_a_created_payload_is_refused_before_the_step():
    """The history records the action: one no export can write is refused."""
    ore = stock_ore()
    ore.attributes["quantity"] = float("nan")

    with pytest.raises(ValueError):
        DefaultTransitionTool().apply(build_world(), [creates("a", ore)])


@pytest.mark.parametrize(
    "declaration",
    [
        {"add": [["alice", "bob"]]},  # alice is not composite
        {"add": [["army", "fuel"]]},  # fuel is not an actor
        {"add": [["army", "ghost"]]},
        {"remove": [["fuel", "bob"]]},
    ],
)
def test_a_link_the_rules_forbid_rejects_the_action(declaration):
    """The composition rules are checked when the action is planned."""
    world = world_with_armies()

    result = DefaultTransitionTool().apply(
        world, [act("a", state_changes={"component_links": declaration})]
    )

    (rejected,) = result.record.rejected
    assert rejected.code == "EFFECT-INVALID"


def test_two_creations_of_one_id_are_rejected_by_default():
    """A write collision: the default policy rejects both creators."""
    world = build_world()

    result = DefaultTransitionTool().apply(
        world,
        [
            creates("a", Actor(id="scout")),
            creates("b", Actor(id="scout"), actor_id="bob"),
        ],
    )

    assert result.record.applied == ()
    (conflict,) = result.record.metadata["conflicts"]
    assert conflict["code"] == WRITE_COLLISION
    assert conflict["details"]["target"] == "created_id"
    assert world.model_registry.get("scout") is None


def test_a_policy_that_keeps_two_creators_fails_the_step():
    """The second creation has nothing to prevail over."""
    world = build_world()

    result = DefaultTransitionTool(conflict_policy=KeepEveryone()).apply(
        world,
        [
            creates("a", Actor(id="scout")),
            creates("b", Actor(id="scout"), actor_id="bob"),
        ],
    )

    assert result.failure.code == "POLICY-INVALID"
    assert world.clock == 0


def test_a_resolution_that_creates_a_kept_id_fails_the_step():
    """A creation is never settled by creating the same id again."""
    world = world_with_armies()
    kept = creates("a", Actor(id="scout"), component_links={"add": [["army", "bob"]]})
    other = links("b", remove=[("army", "bob")], actor_id="bob")
    policy = Settle(
        PolicyResolution(creates("r", Actor(id="scout")), ("a", "b")),
    )

    result = DefaultTransitionTool(conflict_policy=policy).apply(world, [kept, other])

    assert result.failure.code == "POLICY-INVALID"
    assert "create the same id" in result.failure.message


def test_a_link_added_and_removed_is_a_collision_two_additions_are_not():
    """Two additions agree and both apply; an addition and a removal collide."""
    world = world_with_armies()

    agreed = DefaultTransitionTool().apply(
        world,
        [
            links("a", add=[("army", "bob")]),
            links("b", add=[("army", "bob")], actor_id="bob"),
        ],
    )
    assert [entry.action_id for entry in agreed.record.applied] == ["a", "b"]
    assert components(world, "army") == ["bob"]

    split = DefaultTransitionTool().apply(
        world,
        [links("c", add=[("army", "alice")]), links("d", remove=[("army", "alice")])],
    )
    assert split.record.applied == ()
    assert [c["details"]["target"] for c in split.record.metadata["conflicts"]] == [
        "component_link"
    ]


def test_a_resolution_link_prevails():
    """A resolution touching the link is applied last: its link holds."""
    world = world_with_armies()
    policy = Settle(PolicyResolution(links("r", remove=[("army", "bob")]), ("a", "b")))

    result = DefaultTransitionTool(conflict_policy=policy).apply(
        world,
        [
            links("a", add=[("army", "bob")]),
            links("b", remove=[("army", "bob")], actor_id="bob"),
        ],
    )

    assert result.applied, result.failure
    assert components(world, "army") == []


def test_links_that_close_a_cycle_together_fail_the_step():
    """Each link alone is fine; jointly they close a cycle (A-7)."""
    world = world_with_armies()
    before = world_to_json(world)

    result = DefaultTransitionTool().apply(
        world,
        [
            links("a", add=[("army", "navy")]),
            links("b", add=[("navy", "army")], actor_id="bob"),
        ],
    )

    assert result.failure.code == "COMPONENT-CYCLE"
    assert world_to_json(world) == before


def test_one_action_may_reverse_a_link():
    """Removals are written before additions: no cycle halfway through."""
    world = world_with_armies()
    world.set_component_link("army", "navy", True)

    result = DefaultTransitionTool().apply(
        world, [links("a", add=[("navy", "army")], remove=[("army", "navy")])]
    )

    assert result.applied, result.failure
    assert (components(world, "army"), components(world, "navy")) == ([], ["army"])


def test_a_failed_step_creates_nothing():
    """All or nothing: a stock below zero elsewhere drops the creation too."""
    world = world_with_armies()

    result = DefaultTransitionTool(conflict_policy=KeepEveryone()).apply(
        world,
        [
            creates(
                "a", Actor(id="scout"), component_links={"add": [["army", "scout"]]}
            ),
            act("b", "bob", effects=[consume("fuel", 9)]),
        ],
    )

    assert result.failure.code == "STOCK-NEGATIVE"
    assert world.model_registry.get("scout") is None
    assert components(world, "army") == []


def test_a_world_after_creation_survives_a_json_roundtrip():
    """The created object, its link and the recorded action are exported."""
    world = world_with_armies()
    DefaultTransitionTool().apply(
        world,
        [creates("a", Actor(id="scout"), component_links={"add": [["army", "scout"]]})],
    )

    copy = world_from_json(world_to_json(world)).world

    assert copy == world
    assert components(copy, "army") == ["scout"]
    recorded = copy.history.records[0].applied[0].to_action()
    assert recorded.state_changes["created_objects"] == [Actor(id="scout").to_dict()]


def test_creation_does_not_depend_on_the_order_of_the_actions():
    """Every permutation gives the same world."""
    exports = set()
    for order in itertools.permutations(
        [
            creates(
                "a", Actor(id="scout"), component_links={"add": [["army", "scout"]]}
            ),
            links("b", add=[("navy", "bob")], actor_id="bob"),
            creates(
                "c",
                GenericObject(id="tower", object_type="generic"),
                effects=[produce("tower", target_id="s2")],
            ),
        ]
    ):
        world = world_with_armies()
        DefaultTransitionTool().apply(world, list(order))
        exports.add(world_to_json(world))

    assert len(exports) == 1


def test_a_step_needs_the_token_to_create_in_authority_mode():
    """Without the token nothing is evaluated."""
    world = world_with_armies()
    world.enable_authority_mode(TOKEN)
    step = [
        creates("a", Actor(id="scout"), component_links={"add": [["army", "scout"]]})
    ]

    with pytest.raises(PermissionError):
        DefaultTransitionTool().apply(world, step)
    result = DefaultTransitionTool().apply(world, step, authority_token=TOKEN)

    assert result.applied
    assert components(world, "army") == ["scout"]


# ---------------------------------------------------------------------------
# Projection (F-40: one semantics, two targets)
# ---------------------------------------------------------------------------


def _project(action):
    """Project *action* through a perception of alice that knows s1 and s2."""
    perception = Perception(id="p", actor_id="alice", source_id="w")
    perception.perceived_spaces = {
        space_id: PerceivedSpace(space=Space(id=space_id)) for space_id in ("s1", "s2")
    }
    return DefaultProjectionTool().project_action(action, perception)


def test_projection_reports_a_creation_as_not_projected_and_carries_the_rest():
    """The object is not projected; its membership and link are."""
    projection = _project(
        creates(
            "a",
            Actor(id="scout"),
            component_links={"add": [["army", "scout"]]},
            effects=[produce("scout", target_id="s2")],
        )
    )

    state = projection.projected_state
    changes = {change.change_type: change for change in state.changes}
    assert changes["object_added"].applied is False
    assert changes["object_added"].subject_id == "scout"
    assert changes["component_added"].applied is True
    assert [
        (link.composite_id, link.component_id)
        for link in state.perception.perceived_component_links
    ] == [("army", "scout")]
    assert [
        (m.membership.object_id, m.membership.space_id)
        for m in state.perception.perceived_memberships
    ] == [("scout", "s2")]


def test_projection_removes_a_perceived_link():
    """A removal reports how it went in the projection."""
    projection = _project(links("a", remove=[("army", "bob")]))

    (change,) = [
        c
        for c in projection.projected_state.changes
        if c.change_type == "component_removed"
    ]
    assert change.applied is False  # the perception held no such link


def test_projection_blocks_a_creation_no_import_would_accept():
    """A payload that cannot be rebuilt blocks the projection."""
    projection = _project(
        act("a", state_changes={"created_objects": [Space(id="x").to_dict()]})
    )

    assert projection.status == "blocked"


# ---------------------------------------------------------------------------
# Review fixes (PLAN 2.6): one composition graph, one rule set
# ---------------------------------------------------------------------------


def _link_directly(world, composite_id, *component_ids_):
    """Write component relations past the rules, as an imported world may."""
    world.model_registry.get(composite_id).relations["component"] = list(component_ids_)


def test_a_cycle_through_a_non_actor_fails_the_step_before_any_write():
    """The step and the world follow the same graph: every object's links."""
    world = world_with_armies()
    kit = Resource(id="kit")
    kit.relations["component"] = ["navy"]
    world.add_object_to_space(kit, "s1")
    _link_directly(world, "army", "kit")
    before = world_to_json(world)
    action = act(
        "a",
        state_changes={
            "context_updates": {"k": 1},
            "component_links": {"add": [["navy", "army"]]},
        },
    )

    result = DefaultTransitionTool().apply(world, [action])

    assert result.failure.code == "COMPONENT-CYCLE"
    details = result.failure.details
    assert (details["composite_id"], details["component_id"]) == ("navy", "army")
    assert world_to_json(world) == before
    with pytest.raises(ValueError, match="cycle"):
        world.set_component_link("navy", "army", True)


def test_a_cycle_the_world_already_holds_does_not_block_a_new_link():
    """Only a cycle through a link the step adds is the step's doing."""
    world = world_with_armies()
    for actor_id in ("x", "y"):
        world.add_object_to_space(composite(actor_id), "s1")
    _link_directly(world, "x", "y")
    _link_directly(world, "y", "x")

    result = DefaultTransitionTool().apply(world, [links("a", add=[("army", "x")])])

    assert result.applied, result.failure
    assert components(world, "army") == ["x"]
    world.set_component_link("navy", "y", True)
    assert components(world, "navy") == ["y"]


def test_a_created_object_that_closes_a_cycle_fails_the_step():
    """The links a created non-actor carries count as added by the step."""
    world = world_with_armies()
    _link_directly(world, "army", "kit")
    kit = Resource(id="kit")
    kit.relations["component"] = ["army"]

    result = DefaultTransitionTool().apply(world, [creates("a", kit)])

    assert result.failure.code == "COMPONENT-CYCLE"
    assert world.model_registry.get("kit") is None


def test_a_created_non_actor_keeps_its_component_relations():
    """Only an actor's links must go through component_links."""
    world = world_with_armies()
    kit = Resource(id="kit")
    kit.relations["component"] = ["fuel"]

    result = DefaultTransitionTool().apply(world, [creates("a", kit)])

    assert result.applied, result.failure
    assert components(world, "kit") == ["fuel"]


def test_a_link_to_an_actor_no_longer_registered_can_be_removed():
    """A removal looks at the composite only: a dangling link is not stuck."""
    world = world_with_armies()
    _link_directly(world, "army", "ghost", "bob")
    _link_directly(world, "navy", "ghost")

    result = DefaultTransitionTool().apply(
        world, [links("a", remove=[("army", "ghost")])]
    )

    assert result.applied, result.failure
    assert components(world, "army") == ["bob"]
    world.set_component_link("navy", "ghost", False)
    assert "component" not in world.model_registry.get("navy").relations


def test_set_component_link_and_add_component_place_an_id_alike():
    """One relation-list rule for the guarded write and the plain method."""
    world = world_with_armies()
    _link_directly(world, "army", "bob", "alice")
    twin = composite("twin")
    twin.relations["component"] = ["bob", "alice"]

    world.set_component_link("army", "navy", True)
    twin.add_relation("component", "navy")

    assert components(world, "army") == twin.relations["component"]


def test_removing_a_relation_never_held_adds_no_empty_list():
    """The removal of an unknown relation changes nothing."""
    actor = Actor(id="z")

    actor.remove_relation("component", "bob")

    assert "component" not in actor.relations


def test_a_created_payload_is_rebuilt_once_per_step(monkeypatch):
    """Planning rebuilds it; the checks, the detector and commit reuse it."""
    from ometeotl_core.model import effects

    calls = []
    rebuild = effects.reconstruct_model_object

    def counting(payload):
        calls.append(payload.get("id"))
        return rebuild(payload)

    monkeypatch.setattr(effects, "reconstruct_model_object", counting)
    world = world_with_armies()
    action = creates("a", stock_ore(), effects=[consume("ore", 2)])

    result = DefaultTransitionTool().apply(world, [action])

    assert result.applied, result.failure
    assert calls == ["ore"]
    state_plan, _consume = plan(action)
    assert world.model_registry.get("ore") is not state_plan.deltas[0].created


@pytest.mark.parametrize(
    "created",
    [None, Actor(id="other"), {"id": "scout"}],
)
def test_a_creation_delta_carries_the_object_it_names(created):
    """No delta creates an object it does not hold."""
    with pytest.raises(ValueError):
        EffectDelta(DELTA_OBJECT_CREATE, resource_id="scout", created=created)


def test_projection_does_not_project_a_link_that_closes_a_perceived_cycle():
    """The perception's own links are checked; actor rules are an assumption."""
    perception = Perception(id="p", actor_id="alice", source_id="w")
    perception.perceived_spaces = {"s1": PerceivedSpace(space=Space(id="s1"))}
    perception.perceived_component_links = [
        PerceivedComponentLink(link_id="l", composite_id="navy", component_id="army")
    ]

    projection = DefaultProjectionTool().project_action(
        links("a", add=[("army", "navy")]), perception
    )

    (change,) = [
        c
        for c in projection.projected_state.changes
        if c.change_type == "component_added"
    ]
    assert change.applied is False
    assert "cycle" in change.metadata["reason"]
    (assumption,) = [
        a for a in projection.assumptions if a.assumption_type == "component_link"
    ]
    assert assumption.satisfied is None
    assert assumption.metadata["component_id"] == "navy"


def test_projected_state_changes_are_not_applied_when_only_a_creation_is():
    """The state_changes entry says what was projected, not what was declared."""
    created_only = _project(creates("a", Actor(id="scout")))
    with_context = _project(creates("b", Actor(id="scout"), context_updates={"k": 1}))

    def state_entry(projection):
        (entry,) = [
            c
            for c in projection.projected_state.changes
            if c.change_type == "state_changes"
        ]
        return entry.applied

    assert state_entry(created_only) is False
    assert state_entry(with_context) is True


def test_a_node_reached_twice_is_not_a_cycle():
    """A diamond (two paths to one component) closes no cycle."""
    from ometeotl_core.model.actors import component_path_exists

    graph = {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": ["a"]}

    assert not component_path_exists("a", "z", lambda node: graph.get(node, ()))
    assert component_path_exists("b", "a", lambda node: graph.get(node, ()))
