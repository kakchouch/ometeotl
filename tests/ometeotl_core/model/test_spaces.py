"""Tests for ometeotl_core.model.spaces."""

import pytest

from ometeotl_core.model.spaces import (
    Space,
    SpaceObjectGraph,
    SpaceObjectMembership,
)


def test_space_instantiation():
    """Verify that a space instantiates correctly."""
    space = Space(id="space-1")

    assert space.id == "space-1"
    assert space.object_type == "space"
    assert space.kind == "abstract"
    assert space.tags == []
    assert isinstance(space.dimensions, dict)


def test_space_object_graph_membership():
    """Verify that a space and membership can be added to the graph."""
    graph = SpaceObjectGraph()
    space = Space(id="space-1")

    graph.add_space(space)

    membership = SpaceObjectMembership(
        object_id="actor-1",
        space_id="space-1",
        role="occupies",
    )

    graph.add_object_membership(membership)

    found_spaces = graph.spaces_where_object_exists("actor-1")
    assert len(found_spaces) == 1
    assert found_spaces[0].id == "space-1"


def test_space_object_graph_lists_unique_object_ids_per_space():
    """list_objects_in_space remains stable even when one object has many roles."""
    graph = SpaceObjectGraph()
    graph.add_space(Space(id="space-roles"))
    graph.add_object_membership(
        SpaceObjectMembership(
            object_id="actor-dup",
            space_id="space-roles",
            role="occupies",
        )
    )
    graph.add_object_membership(
        SpaceObjectMembership(
            object_id="actor-dup",
            space_id="space-roles",
            role="observes",
        )
    )

    assert graph.list_objects_in_space("space-roles") == ["actor-dup"]


def test_space_from_dict_null_optional_maps_defaults_empty():
    """Space should accept null optional maps in from_dict."""
    space = Space.from_dict({"id": "s-null", "attributes": None, "relations": None})

    assert isinstance(space.attributes, dict)
    assert space.relations == {}


def test_space_object_graph_from_dict_null_collections_defaults_empty():
    """SpaceObjectGraph should treat null collections as empty."""
    graph = SpaceObjectGraph.from_dict({"spaces": None, "object_memberships": None})

    assert graph.spaces == {}
    assert graph.object_memberships == []


def test_space_object_membership_from_dict_null_required_raises():
    """Membership deserialization should reject null required IDs."""
    with pytest.raises(ValueError):
        SpaceObjectMembership.from_dict(
            {
                "object_id": None,
                "space_id": "s1",
                "role": "occupies",
            }
        )


# ---------------------------------------------------------------------------
# Ordering and hostile payloads
# ---------------------------------------------------------------------------


def test_space_object_graph_uses_one_ordering_for_constructor_and_insertion():
    """Memberships given to the constructor and added later share one order."""
    graph = SpaceObjectGraph(
        spaces={"s1": Space(id="s1"), "s2": Space(id="s2")},
        object_memberships=[
            SpaceObjectMembership("a", "s2"),
            SpaceObjectMembership("b", "s1"),
        ],
    )

    graph.add_object_membership(SpaceObjectMembership("c", "s1"))
    graph.add_object_membership(SpaceObjectMembership("a", "s1"))

    order = [(m.space_id, m.object_id) for m in graph.object_memberships]
    assert order == [("s1", "a"), ("s1", "b"), ("s1", "c"), ("s2", "a")]


@pytest.mark.parametrize("payload", [5, "text", [1]])
def test_space_object_graph_from_dict_rejects_non_mapping_payload(payload):
    """A graph payload that is not a mapping fails with TypeError."""
    with pytest.raises(TypeError):
        SpaceObjectGraph.from_dict(payload)


@pytest.mark.parametrize(
    "payload",
    [
        {"spaces": [1]},
        {"spaces": {"s": 5}},
        {"spaces": {"s": {"id": "s"}}, "object_memberships": [5]},
        {"object_memberships": "abc"},
    ],
)
def test_space_object_graph_from_dict_rejects_malformed_nested_entries(payload):
    """Nested entries of the wrong type fail with TypeError, not AttributeError."""
    with pytest.raises(TypeError):
        SpaceObjectGraph.from_dict(payload)


def test_space_object_graph_from_dict_accepts_empty_containers():
    """Null or empty containers keep meaning 'no entries'."""
    graph = SpaceObjectGraph.from_dict({"spaces": None, "object_memberships": []})

    assert graph.spaces == {}
    assert graph.object_memberships == []


# ---------------------------------------------------------------------------
# Membership index
# ---------------------------------------------------------------------------


def _scan_spaces_of(graph, object_id):
    return sorted(
        {m.space_id for m in graph.object_memberships if m.object_id == object_id}
    )


def _scan_objects_in(graph, space_id):
    return sorted(
        {m.object_id for m in graph.object_memberships if m.space_id == space_id}
    )


def _random_graph(seed):
    import random

    rng = random.Random(seed)
    graph = SpaceObjectGraph()
    for space_id in ("s0", "s1", "s2"):
        graph.add_space(Space(id=space_id))
    for _ in range(40):
        membership = SpaceObjectMembership(
            rng.choice("abcde"),
            rng.choice(("s0", "s1", "s2")),
            rng.choice(("occupies", "owns")),
        )
        if rng.random() < 0.7:
            graph.add_object_membership(membership)
        else:
            graph.remove_object_membership(membership)
    return graph


@pytest.mark.parametrize("seed", range(10))
def test_membership_queries_answer_as_a_scan_does(seed):
    """The index gives what a scan of every membership gives."""
    graph = _random_graph(seed)
    held = {(m.object_id, m.space_id, m.role) for m in graph.object_memberships}

    for object_id in "abcdez":
        assert [s.id for s in graph.spaces_where_object_exists(object_id)] == (
            _scan_spaces_of(graph, object_id)
        )
        assert graph.memberships_of(object_id) == [
            m for m in graph.object_memberships if m.object_id == object_id
        ]
        for space_id in ("s0", "s1", "s2"):
            for role in ("occupies", "owns"):
                assert graph.has_membership(object_id, space_id, role) is (
                    (object_id, space_id, role) in held
                )
    for space_id in ("s0", "s1", "s2", "nowhere"):
        assert graph.list_objects_in_space(space_id) == _scan_objects_in(
            graph, space_id
        )
    assert graph.shared_spaces_ids_for_objects("a", "b") == sorted(
        set(_scan_spaces_of(graph, "a")) & set(_scan_spaces_of(graph, "b"))
    )


def test_the_index_follows_a_direct_edit_of_the_list():
    """``object_memberships`` stays public: an edit outside the methods is seen."""
    graph = SpaceObjectGraph(spaces={"s1": Space(id="s1")})
    graph.add_object_membership(SpaceObjectMembership("a", "s1"))

    graph.object_memberships.append(SpaceObjectMembership("b", "s1"))
    assert graph.has_membership("b", "s1")
    assert graph.list_objects_in_space("s1") == ["a", "b"]

    graph.object_memberships = [SpaceObjectMembership("c", "s1")]
    assert not graph.has_membership("a", "s1")
    assert graph.list_objects_in_space("s1") == ["c"]
    graph.add_object_membership(SpaceObjectMembership("c", "s1"))
    assert len(graph.object_memberships) == 1


def test_removal_drops_every_copy_a_direct_edit_left():
    """As before the index: a removal clears the key, duplicates included."""
    graph = SpaceObjectGraph(spaces={"s1": Space(id="s1")})
    graph.object_memberships.extend(
        [SpaceObjectMembership("a", "s1"), SpaceObjectMembership("a", "s1")]
    )

    graph.remove_object_membership(SpaceObjectMembership("a", "s1"))

    assert graph.object_memberships == []
    assert graph.memberships_of("a") == []


def test_the_index_survives_the_world_guard_and_a_deep_copy():
    """Wrapping the list for authority mode, or copying, keeps queries right."""
    import copy

    from ometeotl_core.model.world import World

    world = World(id="w")
    world.add_space(Space(id="s1"))
    world.place_object("a", "s1")
    world.enable_authority_mode("token")

    assert world.space_object_graph.has_membership("a", "s1")
    clone = copy.deepcopy(world.space_object_graph)
    assert clone.list_objects_in_space("s1") == ["a"]
    assert clone == world.space_object_graph


SAME_LENGTH_EDITS = {
    "item assigned": lambda memberships, new: memberships.__setitem__(0, new),
    "slice assigned": lambda memberships, new: memberships.__setitem__(
        slice(0, 1), [new]
    ),
    "popped then inserted": lambda memberships, new: (
        memberships.pop(0),
        memberships.insert(0, new),
    ),
}


@pytest.mark.parametrize("edit", SAME_LENGTH_EDITS.values(), ids=SAME_LENGTH_EDITS)
def test_the_index_sees_an_edit_that_keeps_the_length(edit):
    """The case a check of identity and length missed (code review)."""
    graph = SpaceObjectGraph(spaces={"s": Space(id="s"), "t": Space(id="t")})
    graph.add_object_membership(SpaceObjectMembership("a", "s"))
    assert graph.has_membership("a", "s")

    edit(graph.object_memberships, SpaceObjectMembership("a", "t"))

    assert graph.has_membership("a", "t")
    assert not graph.has_membership("a", "s")
    assert graph.list_objects_in_space("t") == ["a"]
    assert [m.space_id for m in graph.memberships_of("a")] == ["t"]


def test_a_query_never_reorders_the_list():
    """A caller iterating the list while querying sees every entry once."""
    graph = SpaceObjectGraph(spaces={"s": Space(id="s")})
    graph.add_object_membership(SpaceObjectMembership("b", "s"))
    graph.object_memberships.append(SpaceObjectMembership("a", "s"))
    before = list(graph.object_memberships)

    seen = []
    for membership in graph.object_memberships:
        seen.append(membership.object_id)
        assert graph.list_objects_in_space("s") == ["a", "b"]

    assert seen == ["b", "a"]
    assert graph.object_memberships == before


def test_removal_and_export_do_not_rely_on_the_list_order():
    """Out of order after a direct edit: the right entry goes, the export
    stays canonical."""
    graph = SpaceObjectGraph(spaces={"s": Space(id="s")})
    graph.object_memberships.extend(
        [
            SpaceObjectMembership("c", "s"),
            SpaceObjectMembership("a", "s"),
            SpaceObjectMembership("b", "s"),
        ]
    )

    graph.remove_object_membership(SpaceObjectMembership("a", "s"))

    assert [m.object_id for m in graph.object_memberships] == ["c", "b"]
    exported = graph.to_dict()["object_memberships"]
    assert [m["object_id"] for m in exported] == ["b", "c"]


def test_a_copy_watches_its_own_list():
    """A deep copy's list is observed too, and independent of the original."""
    import copy

    graph = SpaceObjectGraph(spaces={"s": Space(id="s"), "t": Space(id="t")})
    graph.add_object_membership(SpaceObjectMembership("a", "s"))
    clone = copy.deepcopy(graph)

    clone.object_memberships[0] = SpaceObjectMembership("a", "t")

    assert clone.has_membership("a", "t")
    assert graph.has_membership("a", "s")
    assert not graph.has_membership("a", "t")


def test_membership_queries_do_not_scan_every_membership():
    """10000 memberships, 10000 queries: answered from the index."""
    import time

    graph = SpaceObjectGraph(spaces={f"s{i}": Space(id=f"s{i}") for i in range(100)})
    graph.object_memberships = [
        SpaceObjectMembership(f"o{i}", f"s{i % 100}") for i in range(10000)
    ]

    start = time.perf_counter()
    for i in range(10000):
        assert graph.has_membership(f"o{i}", f"s{i % 100}")
        graph.spaces_where_object_exists(f"o{i}")
    # About 0.03 s from the index; a scan per query would take over 10 s.
    assert time.perf_counter() - start < 2.0
