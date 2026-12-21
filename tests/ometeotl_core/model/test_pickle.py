"""Pickling a world, its stores and its objects.

A pickle follows the rule of a deep copy: it never carries an owner's guard.
An object or store pickled alone comes back detached; a world comes back
guarding everything it holds. A world in authority mode refuses to be
pickled, since the pickle would carry its authority token.
"""

import copy
import pickle

import pytest

from ometeotl_core.model import Actor, DefaultTransitionTool, Space, World
from ometeotl_core.model.base import GuardedJsonDict, GuardedJsonList
from ometeotl_core.model.space_relations import SpaceRelation, SpaceRelationGraph
from ometeotl_core.model.spaces import SpaceObjectGraph, SpaceObjectMembership
from tests.ometeotl_core.model._transition_worlds import act, build_world

PROTOCOLS = list(range(pickle.HIGHEST_PROTOCOL + 1))
TOKEN = "pickle-token"


def _round_trip(value, protocol=pickle.DEFAULT_PROTOCOL):
    return pickle.loads(pickle.dumps(value, protocol=protocol))


def _full_world():
    """A world with nested object content, memberships, relations and one
    recorded step."""
    world = build_world()
    world.model_registry.get("alice").attributes["tags"] = ["a", {"deep": [1]}]
    world.context["phase"] = {"name": "opening"}
    world.add_space_relation(
        SpaceRelation(
            source_space_id="s1", target_space_id="s2", relation_type="adjacent_to"
        )
    )
    result = DefaultTransitionTool().apply(
        world, [act("a", state_changes={"object_state_updates": {"bob": {"hp": 3}}})]
    )
    assert result.applied
    return world


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_a_world_survives_a_round_trip(protocol):
    """Every protocol restores an equal world, history included."""
    world = _full_world()

    restored = _round_trip(world, protocol)

    assert restored == world
    assert restored is not world
    assert restored.history.records == world.history.records
    assert restored.space_relation_graph.neighbors_of("s1") == ["s2"]
    assert restored.space_object_graph.has_membership("alice", "s1")


def _direct_edits(world):
    """Edits without a token: of every container a world guards, and of its
    registry through its method."""
    alice = world.model_registry.get("alice")
    return {
        "nested object attribute": lambda: alice.attributes["tags"][1]["deep"].append(
            2
        ),
        "object state": lambda: world.model_registry.get("bob").state.clear(),
        "world context": lambda: world.context.update(phase="late"),
        "space": lambda: world.get_space("s1").attributes.update(kind="other"),
        "registry": lambda: world.model_registry.register(Actor(id="intruder")),
        "graph spaces": lambda: world.space_object_graph.spaces.clear(),
        "memberships": lambda: world.space_object_graph.object_memberships.clear(),
        "relations": lambda: world.space_relation_graph.relations.clear(),
    }


@pytest.mark.parametrize("edit", sorted(_direct_edits(build_world())))
def test_an_unpickled_world_guards_everything_it_holds(edit):
    """In authority mode, the restored world refuses each direct edit, as the
    original does: the world binds its content again when it is unpickled."""
    restored = _round_trip(_full_world())
    restored.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        _direct_edits(restored)[edit]()


def test_an_unpickled_world_needs_the_token_for_its_mutating_methods():
    restored = _round_trip(_full_world())
    restored.enable_authority_mode(TOKEN)

    with pytest.raises(PermissionError):
        restored.add_space(Space(id="s3"))
    restored.add_space(Space(id="s3"), authority_token=TOKEN)
    assert restored.get_space("s3") is not None


def test_an_unpickled_world_is_independent_of_the_original():
    world = _full_world()
    restored = _round_trip(world)

    restored.model_registry.get("alice").attributes["tags"][1]["deep"].append(2)
    restored.add_space(Space(id="s3"))

    assert world.model_registry.get("alice").attributes["tags"][1]["deep"] == [1]
    assert world.get_space("s3") is None


def test_a_world_in_authority_mode_refuses_to_be_pickled():
    """The pickle would carry the token; the message says what to do and
    never repeats the token."""
    world = _full_world()
    world.enable_authority_mode(TOKEN)

    with pytest.raises(TypeError, match="authority mode") as caught:
        pickle.dumps(world)
    assert TOKEN not in str(caught.value)
    assert "world_to_json" in str(caught.value)

    world.disable_authority_mode(TOKEN)
    assert _round_trip(world) == world


def test_an_object_pickled_alone_leaves_its_world_behind():
    """The guard is a bound method of the world: pickling it would pickle the
    whole world, a hidden copy of reality, and its token."""
    world = _full_world()
    world.enable_authority_mode(TOKEN)
    alice = world.model_registry.get("alice")

    data = pickle.dumps(alice)
    restored = pickle.loads(data)

    assert b"ometeotl_core.model.world" not in data
    assert TOKEN.encode() not in data
    assert restored == alice
    restored.attributes["tags"][1]["deep"].append(2)  # detached: editable
    with pytest.raises(PermissionError):
        alice.attributes["tags"][1]["deep"].append(2)  # the original is not


def test_a_store_pickled_alone_leaves_its_world_behind():
    world = _full_world()
    world.enable_authority_mode(TOKEN)

    data = pickle.dumps(world.model_registry)
    registry = pickle.loads(data)

    assert b"ometeotl_core.model.world" not in data
    registry.register(Actor(id="intruder"))  # detached: no token needed
    assert not world.model_registry.exists("intruder")


def _membership(object_id, space_id):
    return SpaceObjectMembership(object_id=object_id, space_id=space_id)


# Every way to copy a store: each copy has its own observed list and index.
_COPIERS = {
    "pickle": lambda store: _round_trip(store),
    "copy": copy.copy,
    "deepcopy": copy.deepcopy,
}


@pytest.mark.parametrize("copier", sorted(_COPIERS))
def test_a_copied_membership_graph_sees_same_length_edits(copier):
    """The copy observes a list of its own, so an edit through it that keeps
    the length reaches its index, and the original's index stays right."""
    graph = SpaceObjectGraph()
    for space_id in ("s1", "s2"):
        graph.add_space(Space(id=space_id))
    graph.add_object_membership(_membership("a", "s1"))
    assert [m.object_id for m in graph.memberships_in("s1")] == ["a"]
    restored = _COPIERS[copier](graph)
    assert [m.object_id for m in restored.memberships_in("s1")] == ["a"]

    restored.object_memberships[0] = _membership("a", "s2")

    assert restored.memberships_in("s1") == []
    assert [m.object_id for m in restored.memberships_in("s2")] == ["a"]
    assert [m.object_id for m in graph.memberships_in("s1")] == ["a"]
    assert graph.memberships_in("s2") == []


@pytest.mark.parametrize("copier", sorted(_COPIERS))
def test_a_copied_relation_graph_sees_same_length_edits(copier):
    graph = SpaceRelationGraph()
    graph.add_relation(
        SpaceRelation(
            source_space_id="a", target_space_id="b", relation_type="contains_space"
        )
    )
    assert graph.children_of("a") == ["b"]
    restored = _COPIERS[copier](graph)
    assert restored.children_of("a") == ["b"]

    restored.relations[0] = SpaceRelation(
        source_space_id="a", target_space_id="c", relation_type="contains_space"
    )

    assert restored.children_of("a") == ["c"]
    assert graph.children_of("a") == ["b"]


@pytest.mark.parametrize("copier", sorted(_COPIERS))
def test_a_method_write_to_a_copied_graph_leaves_the_original_alone(copier):
    """An index updated in place after a write must be the copy's own."""
    graph = SpaceObjectGraph()
    for space_id in ("s1", "s2"):
        graph.add_space(Space(id=space_id))
    graph.add_object_membership(_membership("a", "s1"))
    assert graph.memberships_in("s2") == []
    restored = _COPIERS[copier](graph)

    restored.add_object_membership(_membership("b", "s2"))
    restored.add_space(Space(id="s3"))

    assert [m.object_id for m in restored.memberships_in("s2")] == ["b"]
    assert graph.memberships_in("s2") == []
    assert len(graph.object_memberships) == 1
    assert "s3" in restored.spaces and "s3" not in graph.spaces


def test_guarded_containers_pickle_as_plain_containers():
    """Like a deep copy, a guarded container pickles to a plain one, even with
    a guard that cannot be pickled."""
    guarded = GuardedJsonDict({"k": [1, {"n": 2}]}, lambda: None)
    items = GuardedJsonList([{"k": 1}], lambda: None)

    restored, restored_items = _round_trip(guarded), _round_trip(items)

    assert restored == {"k": [1, {"n": 2}]}
    assert type(restored) is dict
    assert type(restored["k"]) is list
    assert type(restored["k"][1]) is dict
    assert restored_items == [{"k": 1}]
    assert type(restored_items) is list
    assert type(restored_items[0]) is dict


def test_a_shallow_copy_shares_entries_and_guard_not_store_containers():
    """``copy.copy`` keeps the guard and the entries and works in authority
    mode (it never goes through pickling). A store's copy gets containers of
    its own: they feed an index, which belongs to one store."""
    world = _full_world()
    world.enable_authority_mode(TOKEN)
    alice = world.model_registry.get("alice")

    shallow = copy.copy(alice)
    shallow_graph = copy.copy(world.space_object_graph)
    shallow_world = copy.copy(world)

    assert shallow.attributes is alice.attributes
    assert shallow._mutation_guard == alice._mutation_guard
    original = world.space_object_graph
    assert shallow_graph.object_memberships is not original.object_memberships
    assert shallow_graph.object_memberships == original.object_memberships
    assert all(
        copied is entry
        for copied, entry in zip(
            shallow_graph.object_memberships,
            original.object_memberships,
            strict=True,
        )
    )
    assert shallow_graph.spaces is not original.spaces
    assert shallow_graph.spaces["s1"] is original.spaces["s1"]
    assert shallow_graph._mutation_guard == original._mutation_guard
    with pytest.raises(PermissionError):
        shallow_graph.object_memberships.clear()
    assert shallow_world.model_registry is world.model_registry


def test_a_world_built_from_actors_round_trips():
    """A plain world with only registered objects, the case of the ticket."""
    world = World(id="w")
    world.register_object(Actor(id="a", attributes={"x": [1]}))

    assert _round_trip(world) == world
