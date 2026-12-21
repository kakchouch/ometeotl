"""Authority mode guards the world's space object graph and relation graph."""

import copy

import pytest

from ometeotl_core.model.base import GuardedJsonDict, GuardedJsonList
from ometeotl_core.model.objects import GenericObject
from ometeotl_core.model.space_relations import SpaceRelation, SpaceRelationGraph
from ometeotl_core.model.spaces import Space, SpaceObjectGraph, SpaceObjectMembership
from ometeotl_core.model.world import World

TOKEN = "authority-token"


def _world() -> World:
    """World with spaces a, b and c, a relation a-b and object o in a."""
    world = World(id="w")
    for space_id in ("a", "b", "c"):
        world.add_space(Space(id=space_id, object_type="space"))
    world.add_space_relation(SpaceRelation("a", "b", "adjacent_to"))
    world.place_object("o", "a")
    return world


def _guarded_world() -> World:
    world = _world()
    world.enable_authority_mode(TOKEN)
    return world


def _membership(space_id: str = "b") -> SpaceObjectMembership:
    return SpaceObjectMembership(object_id="o", space_id=space_id)


# --- Graph methods need the token ------------------------------------------

GRAPH_METHOD_CALLS = {
    "add_space": lambda w, **kw: w.space_object_graph.add_space(
        Space(id="d", object_type="space"), **kw
    ),
    "add_object_membership": lambda w, **kw: (
        w.space_object_graph.add_object_membership(_membership(), **kw)
    ),
    "remove_object_membership": lambda w, **kw: (
        w.space_object_graph.remove_object_membership(_membership("a"), **kw)
    ),
    "add_relation": lambda w, **kw: w.space_relation_graph.add_relation(
        SpaceRelation("b", "c", "adjacent_to"), **kw
    ),
    "remove_relation": lambda w, **kw: w.space_relation_graph.remove_relation(
        "a", "b", "adjacent_to", **kw
    ),
}


@pytest.mark.parametrize("call", GRAPH_METHOD_CALLS.values(), ids=GRAPH_METHOD_CALLS)
def test_method_without_token(call):
    """A refused call changes nothing."""
    world = _guarded_world()
    before = world.to_dict()

    with pytest.raises(PermissionError):
        call(world)
    with pytest.raises(PermissionError):
        call(world, authority_token="wrong")

    assert world.to_dict() == before


@pytest.mark.parametrize("call", GRAPH_METHOD_CALLS.values(), ids=GRAPH_METHOD_CALLS)
def test_method_with_token(call):
    world = _guarded_world()
    before = world.to_dict()

    call(world, authority_token=TOKEN)

    assert world.to_dict() != before


def test_refused_noop_is_still_refused():
    """The token is checked before the graph looks at its content."""
    world = _guarded_world()
    with pytest.raises(PermissionError):
        world.space_relation_graph.remove_relation("b", "c", "adjacent_to")
    with pytest.raises(PermissionError):
        world.space_object_graph.remove_object_membership(_membership("c"))


# --- Public containers refuse direct edits ---------------------------------

DIRECT_EDITS = {
    "spaces[key] =": lambda w: w.space_object_graph.spaces.__setitem__(
        "d", Space(id="d", object_type="space")
    ),
    "spaces.pop": lambda w: w.space_object_graph.spaces.pop("a"),
    "spaces.clear": lambda w: w.space_object_graph.spaces.clear(),
    "spaces.update": lambda w: w.space_object_graph.spaces.update({}),
    "object_memberships.append": lambda w: (
        w.space_object_graph.object_memberships.append(_membership())
    ),
    "object_memberships.clear": lambda w: (
        w.space_object_graph.object_memberships.clear()
    ),
    "del object_memberships[0]": lambda w: (
        w.space_object_graph.object_memberships.__delitem__(0)
    ),
    "relations.append": lambda w: w.space_relation_graph.relations.append(
        SpaceRelation("b", "c", "adjacent_to")
    ),
    "relations.pop": lambda w: w.space_relation_graph.relations.pop(),
    "relations[:] =": lambda w: w.space_relation_graph.relations.__setitem__(
        slice(None), []
    ),
    "relations.sort": lambda w: w.space_relation_graph.relations.sort(),
}


@pytest.mark.parametrize("edit", DIRECT_EDITS.values(), ids=DIRECT_EDITS)
def test_direct_edit_refused(edit):
    world = _guarded_world()
    before = world.to_dict()

    with pytest.raises(PermissionError):
        edit(world)

    assert world.to_dict() == before


@pytest.mark.parametrize("edit", DIRECT_EDITS.values(), ids=DIRECT_EDITS)
def test_direct_edit_allowed_unguarded(edit):
    """Backward compatibility: a world not in authority mode stays editable."""
    edit(_world())


def test_direct_relation_edit_outside_authority_mode_reaches_the_index():
    world = _world()
    world.space_relation_graph.relations.append(SpaceRelation("b", "c", "adjacent_to"))

    assert world.space_relation_graph.has_relation("c", "b", "adjacent_to")
    assert world.space_relation_graph.neighbors_of("c") == ["b"]


def test_graphs_become_editable_again_once_authority_mode_is_disabled():
    world = _guarded_world()
    world.disable_authority_mode(TOKEN)

    world.space_relation_graph.relations.clear()
    world.space_object_graph.add_space(Space(id="d", object_type="space"))

    assert world.space_relation_graph.relations == []
    assert world.get_space("d") is not None


# --- Reads and world APIs keep working --------------------------------------


def test_queries_work_in_authority_mode():
    world = _guarded_world()
    relations = world.space_relation_graph
    objects = world.space_object_graph

    assert relations.has_relation("b", "a", "adjacent_to")
    assert relations.neighbors_of("a") == ["b"]
    assert [r.target_space_id for r in relations.relations_from("a")] == ["b"]
    assert objects.list_objects_in_space("a") == ["o"]
    assert [s.id for s in objects.spaces_where_object_exists("o")] == ["a"]
    assert world.to_dict()["space_relation_graph"]["relations"]


def test_world_apis_with_token_reach_the_guarded_graphs():
    world = _guarded_world()

    world.add_space(Space(id="d", object_type="space"), authority_token=TOKEN)
    world.add_space_relation(
        SpaceRelation("c", "d", "adjacent_to"), authority_token=TOKEN
    )
    world.place_object("o", "d", authority_token=TOKEN)

    assert world.space_relation_graph.has_relation("c", "d", "adjacent_to")
    assert world.space_object_graph.list_objects_in_space("d") == ["o"]


def test_object_membership_helpers_forward_the_token():
    world = _guarded_world()
    obj = GenericObject(id="o", object_type="generic")
    graph = world.space_object_graph

    with pytest.raises(PermissionError):
        obj.add_space_membership(graph, "b")
    with pytest.raises(PermissionError):
        obj.remove_space_membership(graph, "a")

    obj.add_space_membership(graph, "b", authority_token=TOKEN)
    obj.remove_space_membership(graph, "a", authority_token=TOKEN)

    assert [s.id for s in graph.spaces_where_object_exists("o")] == ["b"]


def test_guarded_insertions_keep_canonical_order():
    world = _guarded_world()
    graph = world.space_relation_graph
    for source, target in (("b", "c"), ("a", "c")):
        graph.add_relation(
            SpaceRelation(source, target, "adjacent_to"), authority_token=TOKEN
        )
    world.place_object("n", "b", authority_token=TOKEN)
    world.place_object("m", "b", authority_token=TOKEN)

    keys = [(r.source_space_id, r.target_space_id) for r in graph.relations]
    memberships = [
        (m.space_id, m.object_id) for m in world.space_object_graph.object_memberships
    ]
    assert keys == sorted(keys)
    assert memberships == sorted(memberships)


# --- Guard plumbing ---------------------------------------------------------


def test_world_wraps_the_graph_containers():
    world = _world()

    assert isinstance(world.space_object_graph.spaces, GuardedJsonDict)
    assert isinstance(world.space_object_graph.object_memberships, GuardedJsonList)
    assert isinstance(world.space_relation_graph.relations, GuardedJsonList)


def test_detaching_the_guard_restores_plain_containers():
    world = _guarded_world()
    objects, relations = world.space_object_graph, world.space_relation_graph

    objects.set_mutation_guard(None)
    relations.set_mutation_guard(None)

    assert type(objects.spaces) is dict
    # The indexed lists stay observed, not guarded: free to edit, and the
    # index sees the edit.
    assert isinstance(objects.object_memberships, list)
    assert isinstance(relations.relations, list)
    relations.relations.clear()
    assert not relations.has_relation("a", "b", "adjacent_to")
    assert [m.object_id for m in objects.memberships_in("a")] == ["o"]
    objects.object_memberships.clear()
    assert objects.memberships_in("a") == []


def test_world_round_trip_keeps_the_graphs_guarded():
    world = World.from_dict(_world().to_dict())
    world.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        world.space_relation_graph.relations.clear()
    with pytest.raises(PermissionError):
        world.space_object_graph.add_space(Space(id="d", object_type="space"))


def test_standalone_graphs_are_unguarded():
    objects = SpaceObjectGraph()
    relations = SpaceRelationGraph()

    objects.add_space(Space(id="a", object_type="space"))
    objects.spaces["b"] = Space(id="b", object_type="space")
    relations.add_relation(SpaceRelation("a", "b", "adjacent_to"))
    relations.relations.clear()

    assert sorted(objects.spaces) == ["a", "b"]
    assert relations.relations == []


def test_deep_copy_of_a_graph_alone_is_detached_from_the_world():
    """Copying one graph must not copy (or keep a reference to) its world."""
    world = _guarded_world()

    for graph in (world.space_object_graph, world.space_relation_graph):
        clone = copy.deepcopy(graph)
        assert clone._mutation_guard is None
        assert clone.to_dict() == graph.to_dict()

    clone = copy.deepcopy(world.space_relation_graph)
    clone.relations.clear()
    clone.add_relation(SpaceRelation("b", "c", "adjacent_to"))
    assert clone.has_relation("b", "c", "adjacent_to")
    assert world.space_relation_graph.has_relation("a", "b", "adjacent_to")


def test_deep_copy_of_a_world_guards_its_graphs_with_the_copy():
    world = _guarded_world()
    clone = copy.deepcopy(world)

    for graph in (clone.space_object_graph, clone.space_relation_graph):
        assert graph._mutation_guard.__self__ is clone
    with pytest.raises(PermissionError):
        clone.space_relation_graph.relations.clear()
    clone.space_relation_graph.remove_relation(
        "a", "b", "adjacent_to", authority_token=TOKEN
    )
    assert world.space_relation_graph.has_relation("a", "b", "adjacent_to")
    assert clone.space_relation_graph.relations == []


def test_deep_copy_of_the_registry_alone_is_detached_from_the_world():
    """The registry shares the graphs' guard plumbing (TokenGuardedStore)."""
    world = _guarded_world()
    world.register_object(GenericObject(id="g", object_type="generic"), TOKEN)

    clone = copy.deepcopy(world.model_registry)

    assert clone._mutation_guard is None
    clone.unregister("g")
    assert world.model_registry.get("g") is not None
