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


def test_queries_follow_an_edit_that_keeps_the_length():
    """The case a check of identity and length missed (code review)."""
    graph = SpaceRelationGraph([SpaceRelation("a", "b", "adjacent_to")])
    assert graph.has_relation("a", "b", "adjacent_to")

    graph.relations[0] = SpaceRelation("a", "c", "adjacent_to")

    assert graph.has_relation("a", "c", "adjacent_to")
    assert not graph.has_relation("a", "b", "adjacent_to")
    assert graph.neighbors_of("a") == ["c"]


def test_a_query_never_reorders_the_relations_and_the_export_stays_canonical():
    graph = SpaceRelationGraph([SpaceRelation("b", "c", "adjacent_to")])
    graph.relations.append(SpaceRelation("a", "b", "adjacent_to"))
    before = list(graph.relations)

    assert graph.neighbors_of("b") == ["a", "c"]

    assert graph.relations == before
    exported = graph.to_dict()["relations"]
    assert [r["source_space_id"] for r in exported] == ["a", "b"]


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


# ---------------------------------------------------------------------------
# Cycles of a transitive antisymmetric type (contains_space)
# ---------------------------------------------------------------------------


def _contains(*pairs):
    return [SpaceRelation(a, b, "contains_space") for a, b in pairs]


def test_add_relation_refuses_a_containment_cycle_longer_than_two():
    """a > b > c, then c > a would make every space contain itself."""
    graph = SpaceRelationGraph()
    for relation in _contains(("a", "b"), ("b", "c")):
        graph.add_relation(relation)

    with pytest.raises(ValueError, match="cycle"):
        graph.add_relation(_contains(("c", "a"))[0])
    assert len(graph.relations) == 2


@pytest.mark.parametrize(
    "build",
    [
        lambda relations: SpaceRelationGraph(relations=relations),
        lambda relations: SpaceRelationGraph.from_dict(
            {"relations": [r.to_dict() for r in relations]}
        ),
    ],
)
def test_construction_and_import_refuse_a_containment_cycle(build):
    """The constructor and an import apply the same rule, on the whole set."""
    with pytest.raises(ValueError, match="cycle"):
        build(_contains(("a", "b"), ("b", "c"), ("c", "d"), ("d", "a")))


def test_cycles_of_a_type_that_is_not_transitive_and_antisymmetric_are_allowed():
    """Adjacency goes round a ring; so do two containment trees that meet."""
    ring = [
        SpaceRelation(a, b, "adjacent_to")
        for a, b in (("a", "b"), ("b", "c"), ("c", "a"))
    ]
    diamond = _contains(("a", "b"), ("a", "c"), ("b", "d"), ("c", "d"))

    assert len(SpaceRelationGraph(relations=ring + diamond).relations) == 7
    graph = SpaceRelationGraph()
    for relation in ring + diamond:
        graph.add_relation(relation)
    assert len(graph.relations) == 7


def test_a_deep_containment_chain_imports_in_one_pass():
    """No recursion, no search per relation: a 20000-deep chain in any order.

    The payload is written by hand: a ``to_dict`` call per relation from a
    test would record 20000 audit artifacts.
    """
    payload = [
        {
            "source_space_id": f"s{i}",
            "target_space_id": f"s{i + 1}",
            "relation_type": "contains_space",
        }
        for i in reversed(range(20000))
    ]

    graph = SpaceRelationGraph.from_dict({"relations": payload})

    assert len(graph.relations) == 20000
    with pytest.raises(ValueError, match="cycle"):
        graph.add_relation(SpaceRelation("s20000", "s0", "contains_space"))


# ---------------------------------------------------------------------------
# Cycle checks: one search per added relation, one pass per set
# ---------------------------------------------------------------------------


def _reference_reaches(keys, start, goal, relation_type):
    """Forward breadth-first search: a path of one step at least."""
    seen, frontier = set(), [start]
    while frontier:
        node = frontier.pop()
        for source, target, kind in keys:
            if source == node and kind == relation_type and target not in seen:
                if target == goal:
                    return True
                seen.add(target)
                frontier.append(target)
    return False


def _random_keys(seed):
    import random

    rng = random.Random(seed)
    spaces = [f"s{i}" for i in range(8)]
    return {
        (rng.choice(spaces), rng.choice(spaces), "contains_space")
        for _ in range(rng.randint(0, 14))
    }


@pytest.mark.parametrize("seed", range(40))
def test_the_two_way_search_answers_as_a_forward_search(seed):
    from ometeotl_core.model.space_relations import RelationKeyIndex, _reaches

    keys = _random_keys(seed)
    index = RelationKeyIndex(keys)
    for start in (f"s{i}" for i in range(8)):
        for goal in (f"s{i}" for i in range(8)):
            assert _reaches(
                start, goal, "contains_space", index.successors, index.predecessors
            ) is _reference_reaches(keys, start, goal, "contains_space")


@pytest.mark.parametrize("seed", range(40))
def test_relations_on_cycles_are_those_whose_target_reaches_their_source(seed):
    from ometeotl_core.model.space_relations import relations_on_cycles

    keys = _random_keys(seed) | {("a", "b", "adjacent_to"), ("b", "a", "adjacent_to")}
    assert relations_on_cycles(keys) == sorted(
        key
        for key in keys
        if key[2] == "contains_space"
        and _reference_reaches(keys, key[1], key[0], "contains_space")
    )


def test_the_key_index_forgets_a_discarded_relation():
    from ometeotl_core.model.space_relations import RelationKeyIndex

    index = RelationKeyIndex([("a", "b", "contains_space")])
    index.discard(("a", "b", "contains_space"))
    index.discard(("x", "y", "contains_space"))

    assert index.keys == set()
    assert list(index.successors("a", "contains_space")) == []
    assert list(index.predecessors("b", "contains_space")) == []


@pytest.mark.parametrize("bottom_up", [True, False], ids=["bottom-up", "top-down"])
def test_adding_a_deep_hierarchy_one_relation_at_a_time_is_linear(bottom_up):
    """A forward search alone walks the subtree under each new parent:
    quadratic when the hierarchy is built from the leaves up (code review)."""
    import time

    order = reversed(range(20000)) if bottom_up else range(20000)
    graph = SpaceRelationGraph()
    start = time.perf_counter()
    for i in order:
        graph.add_relation(SpaceRelation(f"s{i}", f"s{i + 1}", "contains_space"))
    # About 0.2 s either way. Bottom-up, a forward search alone visits
    # about 2e8 spaces here (each new parent walks the chain below it).
    assert time.perf_counter() - start < 3.0
    with pytest.raises(ValueError, match="close a cycle"):
        graph.add_relation(SpaceRelation("s20000", "s0", "contains_space"))
