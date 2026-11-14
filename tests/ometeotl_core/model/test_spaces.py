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
