"""Tests for AdjacencyGraph."""

import pytest

from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph


class TestUndirectedGraph:
    def setup_method(self):
        self.g = AdjacencyGraph()

    def test_empty(self):
        assert self.g.node_count == 0
        assert self.g.edge_count == 0
        assert self.g.nodes() == []
        assert self.g.edges() == []
        assert not self.g.is_directed

    def test_add_node(self):
        self.g.add_node("A")
        assert self.g.has_node("A")
        assert self.g.node_count == 1

    def test_add_node_idempotent(self):
        self.g.add_node("A")
        self.g.add_node("A")
        assert self.g.node_count == 1

    def test_add_edge_auto_creates_nodes(self):
        self.g.add_edge("A", "B")
        assert self.g.has_node("A")
        assert self.g.has_node("B")

    def test_edge_count_undirected(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("B", "C")
        assert self.g.edge_count == 2

    def test_edges_sorted(self):
        self.g.add_edge("B", "A")  # canonical: A < B
        self.g.add_edge("C", "B")
        assert self.g.edges() == [("A", "B"), ("B", "C")]

    def test_nodes_sorted(self):
        self.g.add_edge("Z", "A")
        self.g.add_node("M")
        assert self.g.nodes() == ["A", "M", "Z"]

    def test_has_edge_both_directions(self):
        self.g.add_edge("A", "B")
        assert self.g.has_edge("A", "B")
        assert self.g.has_edge("B", "A")  # undirected
        assert self.g.has_edge("B", "A")  # undirected

    def test_self_loop_undirected(self):
        self.g.add_edge("A", "A")
        assert self.g.edge_count == 1
        assert self.g.edges() == [("A", "A")]
        assert self.g.has_edge("A", "A")
        assert self.g.neighbors("A") == ["A"]
        self.g.add_edge("A", "B")
        self.g.add_edge("A", "C")
        # Self-loop is still present; A appears as its own neighbour.
        assert self.g.neighbors("A") == ["A", "B", "C"]
        assert self.g.neighbors("B") == ["A"]

    def test_degree_undirected(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("A", "C")
        assert self.g.degree("A") == 2
        assert self.g.degree("B") == 1

    def test_remove_edge(self):
        self.g.add_edge("A", "B")
        self.g.remove_edge("A", "B")
        assert not self.g.has_edge("A", "B")
        assert self.g.edge_count == 0

    def test_remove_edge_noop_if_absent(self):
        self.g.add_edge("A", "B")
        self.g.remove_edge("X", "Y")  # no-op
        assert self.g.edge_count == 1

    def test_remove_node_clears_incident_edges(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("A", "C")
        self.g.remove_node("A")
        assert not self.g.has_node("A")
        assert not self.g.has_edge("A", "B")
        assert not self.g.has_edge("A", "C")
        assert self.g.node_count == 2  # B and C remain

    def test_remove_node_noop_if_absent(self):
        self.g.remove_node("nonexistent")  # no error

    def test_edge_weight_default(self):
        self.g.add_edge("A", "B")
        assert self.g.get_edge_weight("A", "B") == 1.0
        assert self.g.get_edge_weight("B", "A") == 1.0  # both directions

    def test_edge_weight_custom(self):
        self.g.add_edge("A", "B", weight=3.5)
        assert self.g.get_edge_weight("A", "B") == 3.5

    def test_get_edge_weight_absent(self):
        assert self.g.get_edge_weight("A", "B") is None

    def test_node_metadata(self):
        self.g.add_node("A", metadata={"color": "red"})
        assert self.g.get_node_metadata("A") == {"color": "red"}

    def test_node_metadata_absent(self):
        self.g.add_node("A")
        assert self.g.get_node_metadata("A") == {}

    def test_round_trip(self):
        self.g.add_node("A", metadata={"x": 1})
        self.g.add_edge("A", "B", weight=2.0)
        self.g.add_edge("B", "C")
        d = self.g.to_dict()
        restored = AdjacencyGraph.from_dict(d)
        assert restored.nodes() == self.g.nodes()
        assert restored.edges() == self.g.edges()
        assert restored.get_edge_weight("A", "B") == 2.0
        assert not restored.is_directed

    def test_from_dict_wrong_type_raises(self):
        with pytest.raises(ValueError, match="adjacency_graph"):
            AdjacencyGraph.from_dict({"type": "other"})


class TestDirectedGraph:
    def setup_method(self):
        self.g = AdjacencyGraph.create(directed=True)

    def test_is_directed(self):
        assert self.g.is_directed

    def test_edge_direction(self):
        self.g.add_edge("A", "B")
        assert self.g.has_edge("A", "B")
        assert not self.g.has_edge("B", "A")
        assert not self.g.has_edge("B", "A")

    def test_self_loop_directed(self):
        self.g.add_edge("A", "A")
        assert self.g.edge_count == 1
        assert self.g.edges() == [("A", "A")]
        assert self.g.has_edge("A", "A")
        assert self.g.neighbors("A") == ["A"]
        self.g.add_edge("B", "A")
        self.g.add_edge("A", "C")
        # Self-loop is still present in the edge list.
        assert self.g.edges() == [("A", "A"), ("A", "C"), ("B", "A")]

    def test_edge_count_directed(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("B", "A")
        assert self.g.edge_count == 2

    def test_neighbors_directed(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("A", "C")
        self.g.add_edge("D", "A")
        assert self.g.neighbors("A") == ["B", "C"]  # out-only

    def test_degree_directed(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("A", "C")
        assert self.g.degree("A") == 2  # out-degree

    def test_remove_edge_directed(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("B", "A")
        self.g.remove_edge("A", "B")
        assert not self.g.has_edge("A", "B")
        assert self.g.has_edge("B", "A")  # other direction intact

    def test_round_trip_directed(self):
        self.g.add_edge("A", "B")
        self.g.add_edge("B", "A")
        d = self.g.to_dict()
        assert d["directed"] is True
        restored = AdjacencyGraph.from_dict(d)
        assert restored.is_directed
        assert restored.has_edge("A", "B")
        assert restored.has_edge("B", "A")


class TestStorageAndSerialisation:
    """Symmetric undirected storage and lossless round trips."""

    def test_isolated_node_without_metadata_survives_round_trip(self):
        g = AdjacencyGraph()
        g.add_node("lonely")
        g.add_edge("A", "B")

        restored = AdjacencyGraph.from_dict(g.to_dict())

        assert restored.nodes() == ["A", "B", "lonely"]
        assert restored.has_node("lonely")
        assert restored.degree("lonely") == 0

    def test_to_dict_lists_every_node_in_sorted_order(self):
        g = AdjacencyGraph()
        g.add_node("zeta", metadata={"k": 1})
        g.add_edge("beta", "alpha", weight=2.0)

        payload = g.to_dict()

        assert list(payload["nodes"]) == ["alpha", "beta", "zeta"]
        assert payload["nodes"] == {"alpha": {}, "beta": {}, "zeta": {"k": 1}}
        assert payload["edges"] == [["alpha", "beta", 2.0]]

    def test_from_dict_reads_payloads_without_node_entries(self):
        legacy = {
            "type": "adjacency_graph",
            "directed": False,
            "nodes": {"A": {"color": "red"}},
            "edges": [["A", "B", 1.5]],
        }

        g = AdjacencyGraph.from_dict(legacy)

        assert g.nodes() == ["A", "B"]
        assert g.get_node_metadata("A") == {"color": "red"}
        assert g.get_edge_weight("B", "A") == 1.5

    def test_undirected_queries_are_symmetric(self):
        g = AdjacencyGraph()
        g.add_edge("B", "A", weight=3.0)
        g.add_edge("A", "C")

        assert g.neighbors("A") == ["B", "C"]
        assert g.neighbors("B") == ["A"]
        assert g.degree("A") == 2
        assert g.has_edge("A", "B") and g.has_edge("B", "A")
        assert g.get_edge_weight("A", "B") == g.get_edge_weight("B", "A") == 3.0
        assert g.edges() == [("A", "B"), ("A", "C")]
        assert g.edge_count == 2

    def test_undirected_edge_weight_update_is_seen_from_both_endpoints(self):
        g = AdjacencyGraph()
        g.add_edge("A", "B", weight=1.0)
        g.add_edge("B", "A", weight=9.0)

        assert g.edge_count == 1
        assert g.get_edge_weight("A", "B") == 9.0
        assert g.to_dict()["edges"] == [["A", "B", 9.0]]

    def test_undirected_remove_edge_and_node_clean_both_endpoints(self):
        g = AdjacencyGraph()
        g.add_edge("A", "B")
        g.add_edge("B", "C")
        g.add_edge("A", "C")

        g.remove_edge("B", "A")
        assert g.neighbors("A") == ["C"]
        assert g.neighbors("B") == ["C"]

        g.remove_node("C")
        assert g.nodes() == ["A", "B"]
        assert g.neighbors("A") == []
        assert g.neighbors("B") == []
        assert g.edge_count == 0

    def test_undirected_self_loop_is_counted_once(self):
        g = AdjacencyGraph()
        g.add_edge("A", "A")

        assert g.edge_count == 1
        assert g.edges() == [("A", "A")]
        assert g.neighbors("A") == ["A"]
        g.remove_node("A")
        assert g.nodes() == []

    def test_directed_graph_keeps_out_neighbour_semantics(self):
        g = AdjacencyGraph.create(directed=True)
        g.add_edge("A", "B")
        g.add_edge("C", "A")

        assert g.neighbors("A") == ["B"]
        assert g.degree("A") == 1
        assert g.has_edge("A", "B") and not g.has_edge("B", "A")
        g.remove_node("A")
        assert g.edges() == []
        assert g.nodes() == ["B", "C"]

    def test_neighbor_queries_do_not_scan_the_whole_graph(self):
        """Neighbour lookup reads one adjacency entry, whatever the graph size."""
        g = AdjacencyGraph()
        for index in range(200):
            g.add_edge(f"n{index:03d}", f"n{index + 1:03d}")

        class CountingDict(dict):
            reads = 0

            def items(self):
                type(self).reads += 1
                return super().items()

            def values(self):
                type(self).reads += 1
                return super().values()

        g._adj = CountingDict(g._adj)

        assert g.neighbors("n100") == ["n099", "n101"]
        assert g.degree("n100") == 2
        assert CountingDict.reads == 0

    @pytest.mark.parametrize(
        "payload",
        [
            5,
            "text",
            {"type": "adjacency_graph", "nodes": [1]},
            {"type": "adjacency_graph", "edges": "abc"},
        ],
    )
    def test_from_dict_rejects_wrong_container_types(self, payload):
        with pytest.raises(TypeError):
            AdjacencyGraph.from_dict(payload)

    @pytest.mark.parametrize("edge", [["A"], ["A", "B"], 5, {"a": 1}])
    def test_from_dict_rejects_malformed_edges(self, edge):
        with pytest.raises(ValueError, match="each edge must be"):
            AdjacencyGraph.from_dict({"type": "adjacency_graph", "edges": [edge]})


class TestNonFiniteWeights:
    @pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
    def test_add_edge_refuses(self, bad):
        """add_edge refuses a NaN or infinite weight and leaves the graph as is."""
        g = AdjacencyGraph.create()
        with pytest.raises(ValueError, match="finite"):
            g.add_edge("a", "b", bad)
        assert g.node_count == 0

    @pytest.mark.parametrize("bad", [10**400, float("nan"), float("inf")])
    def test_from_dict_refuses(self, bad):
        """from_dict refuses a non-finite edge weight."""
        payload = {"type": "adjacency_graph", "edges": [["a", "b", bad]]}
        with pytest.raises(ValueError):
            AdjacencyGraph.from_dict(payload)

    @pytest.mark.parametrize("bad", ["nan", "2.5", True, None, [1]])
    def test_from_dict_refuses_a_weight_that_is_no_number(self, bad):
        """A string, a boolean or a null weight is refused, never converted."""
        payload = {"type": "adjacency_graph", "edges": [["a", "b", bad]]}
        with pytest.raises(TypeError, match="real number"):
            AdjacencyGraph.from_dict(payload)

    def test_from_dict_keeps_int_and_float_weights(self):
        """Plain numbers still load, ints as floats."""
        payload = {"type": "adjacency_graph", "edges": [["a", "b", 2], ["b", "c", 0.5]]}
        g = AdjacencyGraph.from_dict(payload)
        assert g.get_edge_weight("a", "b") == 2.0
        assert g.get_edge_weight("b", "c") == 0.5


class TestStrictDirectedFlag:
    @pytest.mark.parametrize("bad", ["false", "true", 0, 1, None, []])
    def test_from_dict_refuses_a_non_boolean_directed(self, bad):
        """``bool("false")`` is True: the flag is read, never coerced."""
        payload = {"type": "adjacency_graph", "directed": bad, "edges": []}
        with pytest.raises(TypeError, match="'directed' must be a boolean"):
            AdjacencyGraph.from_dict(payload)

    @pytest.mark.parametrize("directed", [True, False])
    def test_from_dict_reads_a_boolean_and_defaults_to_undirected(self, directed):
        """A real boolean is kept; an absent flag means undirected."""
        payload = {"type": "adjacency_graph", "directed": directed, "edges": []}
        assert AdjacencyGraph.from_dict(payload).is_directed is directed
        assert (
            AdjacencyGraph.from_dict({"type": "adjacency_graph"}).is_directed is False
        )


def _payload_with_node_metadata(meta):
    return {"type": "adjacency_graph", "nodes": {"a": meta}, "edges": []}


def test_from_dict_refuses_node_metadata_that_contains_itself():
    """A self-referencing metadata is a ValueError, not a RecursionError."""
    meta = {}
    meta["self"] = meta
    with pytest.raises(ValueError, match="metadata of node 'a'"):
        AdjacencyGraph.from_dict(_payload_with_node_metadata(meta))


def test_from_dict_refuses_node_metadata_nested_too_deeply():
    """Metadata nested 5000 levels deep is a ValueError, not a RecursionError."""
    meta = {}
    for _ in range(5000):
        meta = {"k": meta}
    with pytest.raises(ValueError, match="nested deeper than"):
        AdjacencyGraph.from_dict(_payload_with_node_metadata(meta))


@pytest.mark.parametrize("meta", [[], 0, False, "", "x", [1]])
def test_from_dict_refuses_node_metadata_that_is_not_a_mapping(meta):
    """Only null means 'no metadata': a falsy non-mapping is refused too."""
    with pytest.raises(TypeError, match="must be a mapping"):
        AdjacencyGraph.from_dict(_payload_with_node_metadata(meta))


@pytest.mark.parametrize("meta", [None, {}])
def test_from_dict_reads_null_or_empty_metadata_as_none(meta):
    """Null and an empty mapping both mean a node without metadata."""
    graph = AdjacencyGraph.from_dict(_payload_with_node_metadata(meta))
    assert graph.has_node("a")


class TestRefusedEdgeChangesNothing:
    """add_edge checks every argument before it adds a node."""

    @pytest.mark.parametrize(
        "source, target, weight, error",
        [
            ("a", 3, 1.0, TypeError),
            (3, "a", 1.0, TypeError),
            ("a", None, 1.0, ValueError),
            (None, "a", 1.0, ValueError),
            ("a", "b", float("nan"), ValueError),
        ],
    )
    @pytest.mark.parametrize("directed", [False, True])
    def test_no_stray_node_is_left(self, source, target, weight, error, directed):
        """A bad target used to be refused after the source node was stored."""
        g = AdjacencyGraph.create(directed=directed)
        g.add_edge("x", "y")
        before = g.to_dict()

        with pytest.raises(error):
            g.add_edge(source, target, weight)

        assert g.to_dict() == before
        assert g.nodes() == ["x", "y"]
