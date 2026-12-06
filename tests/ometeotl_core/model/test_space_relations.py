"""Tests for ometeotl_core.model.space_relations."""

import pytest

from ometeotl_core.model.space_relations import (
    SpaceRelation,
    SpaceRelationGraph,
)


def test_space_relation_graph_adjacency():
    """Verify that a symmetric adjacency relation is properly recorded."""
    graph = SpaceRelationGraph()

    relation = SpaceRelation(
        source_space_id="space-a",
        target_space_id="space-b",
        relation_type="adjacent_to",
    )

    graph.add_relation(relation)

    neighbors_a = graph.neighbors_of("space-a")
    neighbors_b = graph.neighbors_of("space-b")

    assert "space-b" in neighbors_a
    assert "space-a" in neighbors_b


def test_space_relation_graph_from_dict_null_collections_defaults_empty():
    """SpaceRelationGraph should treat null collections as empty."""
    graph = SpaceRelationGraph.from_dict({"relations": None})

    assert graph.relations == []


def test_space_relation_from_dict_null_required_raises():
    """Relation deserialization should reject null required IDs."""
    with pytest.raises(ValueError):
        SpaceRelation.from_dict(
            {
                "source_space_id": None,
                "target_space_id": "s2",
                "relation_type": "adjacent_to",
            }
        )


# ---------------------------------------------------------------------------
# Lookup index, ordering, public existence check
# ---------------------------------------------------------------------------


def test_has_relation_matches_symmetric_relations_in_both_directions():
    """A symmetric relation is found whichever way it is asked."""
    graph = SpaceRelationGraph()
    graph.add_relation(SpaceRelation("b", "a", "adjacent_to"))

    assert graph.has_relation("a", "b", "adjacent_to") is True
    assert graph.has_relation("b", "a", "adjacent_to") is True
    assert graph.has_relation("a", "b", "intersects_with") is False
    assert graph.has_relation("a", "c", "adjacent_to") is False


def test_has_relation_is_directional_for_containment():
    """A directed relation is only found in its own direction."""
    graph = SpaceRelationGraph()
    graph.add_relation(SpaceRelation("outer", "inner", "contains_space"))

    assert graph.has_relation("outer", "inner", "contains_space") is True
    assert graph.has_relation("inner", "outer", "contains_space") is False


def test_relations_stay_sorted_whatever_the_insertion_order():
    """Sorted insertion yields the same canonical order as a full sort."""
    pairs = [("d", "e"), ("a", "z"), ("c", "d"), ("a", "b"), ("b", "c")]
    graph = SpaceRelationGraph()
    for source, target in pairs:
        graph.add_relation(SpaceRelation(source, target, "adjacent_to"))
    graph.add_relation(SpaceRelation("a", "b", "intersects_with"))

    keys = [
        (r.source_space_id, r.target_space_id, r.relation_type) for r in graph.relations
    ]

    assert keys == sorted(keys)
    assert len(keys) == 6


def test_relations_from_and_to_filter_by_type_in_canonical_order():
    """Indexed queries return exactly what a scan of the list would."""
    graph = SpaceRelationGraph()
    graph.add_relation(SpaceRelation("hub", "x", "contains_space"))
    # Symmetric relations are stored canonically (smaller id first): this one
    # is kept as b -> hub, the next one as hub -> z.
    graph.add_relation(SpaceRelation("hub", "b", "adjacent_to"))
    graph.add_relation(SpaceRelation("z", "hub", "adjacent_to"))
    graph.add_relation(SpaceRelation("a", "hub", "adjacent_to"))
    graph.add_relation(SpaceRelation("hub", "a", "contains_space"))

    outgoing = [
        (r.target_space_id, r.relation_type) for r in graph.relations_from("hub")
    ]
    incoming = [(r.source_space_id, r.relation_type) for r in graph.relations_to("hub")]

    assert outgoing == [
        ("a", "contains_space"),
        ("x", "contains_space"),
        ("z", "adjacent_to"),
    ]
    assert incoming == [("a", "adjacent_to"), ("b", "adjacent_to")]
    assert graph.relations_from("hub") == [
        r for r in graph.relations if r.source_space_id == "hub"
    ]
    assert graph.relations_to("hub") == [
        r for r in graph.relations if r.target_space_id == "hub"
    ]
    assert graph.relations_from("hub", "contains_space") == [
        r for r in graph.relations if r.relation_type == "contains_space"
    ]
    assert graph.relations_from("unknown") == []
    assert graph.neighbors_of("hub") == ["a", "b", "z"]
    assert graph.children_of("hub") == ["a", "x"]
    assert graph.parents_of("x") == ["hub"]


def test_remove_relation_updates_every_query():
    """A removed relation disappears from the list and from the index."""
    graph = SpaceRelationGraph()
    graph.add_relation(SpaceRelation("a", "b", "adjacent_to"))
    graph.add_relation(SpaceRelation("a", "c", "adjacent_to"))

    graph.remove_relation("b", "a", "adjacent_to")
    graph.remove_relation("a", "missing", "adjacent_to")

    assert graph.neighbors_of("a") == ["c"]
    assert graph.neighbors_of("b") == []
    assert graph.has_relation("a", "b", "adjacent_to") is False
    assert [r.target_space_id for r in graph.relations] == ["c"]

    # The same relation can be added again after removal.
    graph.add_relation(SpaceRelation("a", "b", "adjacent_to"))
    assert graph.neighbors_of("a") == ["b", "c"]


def test_queries_follow_a_relations_list_changed_directly():
    """The index never serves stale answers when the public list is edited."""
    graph = SpaceRelationGraph()
    graph.add_relation(SpaceRelation("a", "b", "adjacent_to"))
    assert graph.neighbors_of("a") == ["b"]

    graph.relations.append(SpaceRelation("a", "c", "adjacent_to"))
    assert graph.neighbors_of("a") == ["b", "c"]
    assert graph.has_relation("c", "a", "adjacent_to") is True

    graph.relations = [SpaceRelation("x", "y", "adjacent_to")]
    assert graph.neighbors_of("a") == []
    assert graph.neighbors_of("y") == ["x"]
    assert graph.has_relation("a", "b", "adjacent_to") is False


def test_relation_graph_from_dict_rejects_malformed_payloads():
    """Malformed relation payloads fail with TypeError, not AttributeError."""
    for payload in (5, {"relations": "abc"}, {"relations": [5]}):
        with pytest.raises(TypeError):
            SpaceRelationGraph.from_dict(payload)


@pytest.mark.parametrize(
    ("relations", "message"),
    [
        ([SpaceRelation("a", "b", "friend_of")], "Unknown relation type"),
        ([SpaceRelation("a", "a", "adjacent_to")], "Self-relations"),
        ([SpaceRelation("a", "a", "contains_space")], "Self-relations"),
        (
            [
                SpaceRelation("a", "b", "contains_space"),
                SpaceRelation("b", "a", "contains_space"),
            ],
            "antisymmetry",
        ),
    ],
    ids=["unknown-type", "self-adjacent", "self-contains", "inverse-contains"],
)
def test_constructor_enforces_the_rules_of_add_relation(relations, message):
    """The constructor refuses what add_relation refuses, with the same message."""
    with pytest.raises(ValueError, match=message) as from_constructor:
        SpaceRelationGraph(relations=list(relations))

    graph = SpaceRelationGraph()
    with pytest.raises(ValueError, match=message) as from_add:
        for relation in relations:
            graph.add_relation(relation)
    assert str(from_constructor.value) == str(from_add.value)


def test_constructor_keeps_dedup_order_and_index():
    """Valid input is deduplicated, canonicalized, sorted and indexed."""
    graph = SpaceRelationGraph(
        relations=[
            SpaceRelation("z", "a", "adjacent_to"),
            SpaceRelation("a", "z", "adjacent_to"),
            SpaceRelation("b", "c", "contains_space"),
            SpaceRelation("a", "b", "contains_space"),
        ]
    )

    assert [
        (r.source_space_id, r.target_space_id, r.relation_type) for r in graph.relations
    ] == [
        ("a", "b", "contains_space"),
        ("a", "z", "adjacent_to"),
        ("b", "c", "contains_space"),
    ]
    assert graph.has_relation("z", "a", "adjacent_to") is True
    assert graph.children_of("a") == ["b"]
    assert graph.parents_of("c") == ["b"]


def test_constructor_and_add_relation_accept_the_same_input():
    """Building a graph by constructor or by add_relation gives the same graph."""
    relations = [
        SpaceRelation("b", "a", "intersects_with"),
        SpaceRelation("a", "c", "contains_space"),
        SpaceRelation("c", "d", "contains_space"),
        # Duplicates with other metadata, a symmetric pair in both directions.
        SpaceRelation("a", "c", "contains_space", {"n": 2}),
        SpaceRelation("x", "y", "adjacent_to", {"n": 1}),
        SpaceRelation("y", "x", "adjacent_to", {"n": 2}),
        SpaceRelation("y", "x", "adjacent_to", {"n": 3}),
    ]
    built = SpaceRelationGraph(relations=list(relations))
    added = SpaceRelationGraph()
    for relation in relations:
        added.add_relation(relation)

    assert built.to_dict() == added.to_dict()


def test_constructor_keeps_the_first_duplicate():
    """The constructor keeps the first of several duplicates, metadata included."""
    built = SpaceRelationGraph(
        relations=[
            SpaceRelation("y", "x", "adjacent_to", {"n": 1}),
            SpaceRelation("x", "y", "adjacent_to", {"n": 2}),
        ]
    )

    assert [r.metadata for r in built.relations] == [{"n": 1}]
