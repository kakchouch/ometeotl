"""NetworkXGraph: mutation, validation, equality, copies and aliasing."""

import copy
import math
from fractions import Fraction

import networkx as nx
import pytest

from ometeotl_adapters.networks_networkx import NETWORKX_GRAPH_TYPE, NetworkXGraph
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from tests.ometeotl_adapters.networks_networkx._helpers import pair


class TestMutation:
    """The mutation API mirrors AdjacencyGraph."""

    def test_add_node_is_idempotent_and_keeps_metadata_without_argument(self):
        """Adding a known node without metadata changes nothing."""
        g = NetworkXGraph.create()
        g.add_node("a", {"k": 1})
        g.add_node("a")
        assert g.node_count == 1 and g.get_node_metadata("a") == {"k": 1}

    def test_add_node_metadata_replaces_instead_of_merging(self):
        """NetworkX merges attributes; the adapter replaces them, {} clears."""
        g = NetworkXGraph.create()
        g.add_node("a", {"k": 1, "j": 2})
        g.add_node("a", {"k": 3})
        assert g.get_node_metadata("a") == {"k": 3}
        g.add_node("a", {})
        assert g.get_node_metadata("a") == {}

    def test_remove_node_drops_its_edges_and_ignores_unknown_nodes(self):
        """remove_node cleans incident edges in both directions; absent is a no-op."""
        for graph_name in ("path_u", "in_only"):
            ref, nxg = pair(graph_name)
            for node in ("b", "z", "nope"):
                ref.remove_node(node)
                nxg.remove_node(node)
                assert nxg.nodes() == ref.nodes() and nxg.edges() == ref.edges()

    def test_add_edge_creates_nodes_and_replaces_the_weight(self):
        """An existing edge gets the new weight; undirected is symmetric."""
        g = NetworkXGraph.create()
        g.add_edge("a", "b", 2.0)
        g.add_edge("b", "a", 7.0)
        assert g.nodes() == ["a", "b"] and g.edge_count == 1
        assert g.get_edge_weight("a", "b") == g.get_edge_weight("b", "a") == 7.0

    def test_directed_edges_are_independent(self):
        """In a directed graph (a, b) and (b, a) are two edges."""
        g = NetworkXGraph.create(directed=True)
        g.add_edge("a", "b", 1.0)
        g.add_edge("b", "a", 2.0)
        assert g.edge_count == 2 and not g.has_edge("a", "c")
        g.remove_edge("a", "b")
        assert not g.has_edge("a", "b") and g.has_edge("b", "a")

    def test_remove_edge_absent_is_a_noop(self):
        """Removing an unknown edge or unknown nodes does nothing."""
        g = NetworkXGraph.create()
        g.add_edge("a", "b")
        g.remove_edge("a", "z")
        g.remove_edge("y", "z")
        assert g.edges() == [("a", "b")]
        g.remove_edge("b", "a")
        assert g.edges() == [] and g.nodes() == ["a", "b"]

    def test_default_weight_is_one(self):
        """An edge without weight weighs 1.0."""
        g = NetworkXGraph.create()
        g.add_edge("a", "b")
        assert g.get_edge_weight("a", "b") == 1.0
        assert g.get_edge_weight("a", "q") is None


class TestValidation:
    """Ids, weights and metadata are checked at every entry point."""

    @pytest.mark.parametrize("bad", [1, None, ("a",), b"a", 1.5])
    def test_node_ids_must_be_strings(self, bad):
        """A non-str id is a TypeError in add_node and add_edge, nothing is added."""
        g = NetworkXGraph.create()
        with pytest.raises(TypeError):
            g.add_node(bad)
        with pytest.raises(TypeError):
            g.add_edge("a", bad)
        with pytest.raises(TypeError):
            g.add_edge(bad, "a")
        assert g.node_count == 0

    @pytest.mark.parametrize("bad", [True, False, "1", None, [1], 1 + 2j])
    def test_weights_must_be_real_numbers(self, bad):
        """bool, strings, None, lists and complex numbers are TypeErrors."""
        g = NetworkXGraph.create()
        with pytest.raises(TypeError):
            g.add_edge("a", "b", bad)
        assert g.node_count == 0  # a refused edge creates no node

    @pytest.mark.parametrize(
        "bad", [math.nan, math.inf, -math.inf, 10**400, -(10**400)]
    )
    def test_weights_must_be_finite(self, bad):
        """NaN, infinities and ints beyond float range are ValueErrors."""
        g = NetworkXGraph.create()
        with pytest.raises(ValueError):
            g.add_edge("a", "b", bad)
        assert g.node_count == 0

    def test_integer_and_fraction_weights_are_stored_as_floats(self):
        """Real numbers are accepted and normalised to float."""
        g = NetworkXGraph.create()
        g.add_edge("a", "b", 3)
        g.add_edge("b", "c", Fraction(1, 2))
        assert g.get_edge_weight("a", "b") == 3.0
        assert type(g.get_edge_weight("a", "b")) is float
        assert g.get_edge_weight("b", "c") == 0.5

    @pytest.mark.parametrize("bad", [[("k", 1)], "text", 3])
    def test_metadata_must_be_a_mapping(self, bad):
        """A non-mapping metadata is a TypeError and leaves the graph unchanged."""
        g = NetworkXGraph.create()
        with pytest.raises(TypeError):
            g.add_node("a", bad)
        assert g.node_count == 0

    @pytest.mark.parametrize(
        "bad",
        [{"x": float("nan")}, {"x": [1, float("inf")]}, {"x": {"y": -math.inf}}],
        ids=["nan", "inf", "nested"],
    )
    def test_metadata_with_a_non_finite_number_is_refused(self, bad):
        """Otherwise the graph would export a payload its from_dict refuses."""
        g = NetworkXGraph.create()
        with pytest.raises(ValueError, match="non-finite number"):
            g.add_node("a", bad)
        assert g.node_count == 0

    def test_self_referencing_metadata_is_a_value_error(self):
        """Not a RecursionError from the copy: refused before copying."""
        loop: dict = {}
        loop["self"] = loop
        g = NetworkXGraph.create()
        with pytest.raises(ValueError):
            g.add_node("a", {"m": loop})
        assert g.node_count == 0

    def test_every_metadata_entry_point_is_checked(self):
        """from_networkx and from_adjacency go through the same check."""
        source = nx.Graph()
        source.add_node("a", x=float("nan"))
        with pytest.raises(ValueError, match="non-finite number"):
            NetworkXGraph.from_networkx(source)
        adj = AdjacencyGraph.create()
        adj.add_node("a", {"x": float("inf")})
        with pytest.raises(ValueError, match="non-finite number"):
            NetworkXGraph.from_adjacency(adj)

    def test_directed_must_be_a_bool(self):
        """create(directed=...) refuses other types."""
        with pytest.raises(TypeError):
            NetworkXGraph.create(directed=1)


class TestAliasing:
    """Nothing is shared with the caller, in either direction."""

    def test_metadata_is_copied_on_the_way_in(self):
        """Mutating the dict passed to add_node does not reach the graph."""
        source = {"pos": [1, 2], "tags": {"x": "y"}}
        g = NetworkXGraph.create()
        g.add_node("a", source)
        source["pos"].append(3)
        source["tags"]["x"] = "changed"
        source["new"] = 1
        assert g.get_node_metadata("a") == {"pos": [1, 2], "tags": {"x": "y"}}

    def test_metadata_is_copied_on_the_way_out(self):
        """Mutating a returned metadata (or to_dict) does not reach the graph."""
        g = NetworkXGraph.create()
        g.add_node("a", {"pos": [1, 2]})
        g.get_node_metadata("a")["pos"].append(3)
        g.to_dict()["nodes"]["a"]["pos"].append(4)
        g.to_networkx().nodes["a"]["pos"].append(5)
        assert g.get_node_metadata("a") == {"pos": [1, 2]}

    def test_to_networkx_is_an_independent_copy(self):
        """Editing the exported graph leaves the adapter graph untouched."""
        g = NetworkXGraph.create()
        g.add_edge("a", "b", 2.0)
        exported = g.to_networkx()
        exported.add_edge("a", "c")
        exported["a"]["b"]["weight"] = 99
        assert g.edges() == [("a", "b")] and g.get_edge_weight("a", "b") == 2.0

    def test_from_networkx_copies_the_source(self):
        """Editing the source graph after the import leaves the adapter graph."""
        source = nx.Graph()
        source.add_node("a", pos=[1])
        source.add_edge("a", "b", weight=2)
        g = NetworkXGraph.from_networkx(source)
        source.nodes["a"]["pos"].append(2)
        source.add_edge("b", "c")
        source["a"]["b"]["weight"] = 9
        assert g.get_node_metadata("a") == {"pos": [1]}
        assert g.nodes() == ["a", "b"] and g.get_edge_weight("a", "b") == 2.0

    def test_from_adjacency_copies_the_source(self):
        """Editing the reference after the conversion leaves the adapter graph."""
        ref, _ = pair("meta")
        g = NetworkXGraph.from_adjacency(ref)
        ref.add_edge("a", "b", 100.0)
        ref.remove_node("c")
        assert g.get_edge_weight("a", "b") == 1.5 and g.has_node("c")

    def test_deepcopy_is_independent(self):
        """A deep copy equals the graph and shares nothing with it."""
        g = NetworkXGraph.create(directed=True)
        g.add_node("a", {"pos": [1]})
        g.add_edge("a", "b", 2.0)
        clone = copy.deepcopy(g)
        assert clone == g and clone is not g
        clone.add_edge("b", "c")
        clone.add_node("a", {"pos": [2]})
        clone.add_edge("a", "b", 5.0)
        assert g.edges() == [("a", "b")] and g.get_edge_weight("a", "b") == 2.0
        assert g.get_node_metadata("a") == {"pos": [1]}


class TestEquality:
    """Equality is by content; instances are unhashable."""

    def test_equal_content_is_equal_whatever_the_history(self):
        """Insertion order and removed leftovers do not matter."""
        a = NetworkXGraph.create()
        a.add_edge("a", "b", 2.0)
        a.add_edge("c", "d", 1.0)
        b = NetworkXGraph.create()
        b.add_edge("d", "c", 1.0)
        b.add_edge("x", "y")
        b.remove_node("x")
        b.remove_node("y")
        b.add_edge("b", "a", 2.0)
        assert a == b

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda g: g.add_edge("a", "b", 3.0),
            lambda g: g.add_node("a", {"k": 1}),
            lambda g: g.add_node("z"),
            lambda g: g.remove_edge("a", "b"),
        ],
        ids=["weight", "meta", "node", "edge"],
    )
    def test_any_content_difference_breaks_equality(self, mutate):
        """Weight, metadata, nodes and edges all take part in equality."""
        left, right = NetworkXGraph.create(), NetworkXGraph.create()
        for g in (left, right):
            g.add_edge("a", "b", 2.0)
        mutate(right)
        assert left != right

    def test_directedness_takes_part(self):
        """An empty directed graph is not an empty undirected one."""
        assert NetworkXGraph.create() != NetworkXGraph.create(directed=True)

    def test_other_types_are_not_equal_and_the_graph_is_unhashable(self):
        """No equality with an AdjacencyGraph or a networkx graph, no hash."""
        g = NetworkXGraph.create()
        assert g != AdjacencyGraph.create() and g != nx.Graph() and g != 0
        with pytest.raises(TypeError):
            hash(g)

    def test_repr_is_short(self):
        """The repr gives directedness and counts, not the content."""
        _, g = pair("loop_d")
        assert repr(g) == "NetworkXGraph(directed, nodes=2, edges=3)"


class TestFromNetworkx:
    """from_networkx validates what it imports."""

    def test_graph_and_digraph_are_imported(self):
        """Directedness, isolated nodes, attributes and weights come across."""
        source = nx.DiGraph()
        source.add_node("a", pos=(1, 2), tags={"x": 1})
        source.add_node("lonely")
        source.add_edge("a", "b", weight=2, color="red")
        source.add_edge("b", "c")
        g = NetworkXGraph.from_networkx(source)
        assert g.is_directed and g.nodes() == ["a", "b", "c", "lonely"]
        assert g.edges() == [("a", "b"), ("b", "c")]
        assert g.get_edge_weight("a", "b") == 2.0 and g.get_edge_weight("b", "c") == 1.0
        assert g.get_node_metadata("a") == {"pos": (1, 2), "tags": {"x": 1}}
        assert "color" not in g.to_networkx()["a"]["b"]  # other attributes are dropped

    def test_subclasses_are_accepted(self):
        """A subclass of nx.Graph is a graph."""

        class Roads(nx.Graph):
            """A user graph type."""

        source = Roads()
        source.add_edge("a", "b")
        assert NetworkXGraph.from_networkx(source).edges() == [("a", "b")]

    @pytest.mark.parametrize("factory", [nx.MultiGraph, nx.MultiDiGraph])
    def test_multigraphs_are_refused(self, factory):
        """Parallel edges have no place in the Graph semantics."""
        with pytest.raises(TypeError):
            NetworkXGraph.from_networkx(factory())

    @pytest.mark.parametrize("bad", [None, {"a": ["b"]}, AdjacencyGraph.create(), "g"])
    def test_non_graphs_are_refused(self, bad):
        """Anything that is not a networkx Graph is a TypeError."""
        with pytest.raises(TypeError):
            NetworkXGraph.from_networkx(bad)

    def test_non_string_nodes_are_refused(self):
        """NetworkX accepts any hashable; the adapter does not."""
        source = nx.Graph()
        source.add_edge(1, 2)
        with pytest.raises(TypeError):
            NetworkXGraph.from_networkx(source)

    @pytest.mark.parametrize("weight", ["x", True, None])
    def test_bad_weight_types_are_refused(self, weight):
        """A weight attribute that is not a real number is a TypeError."""
        source = nx.Graph()
        source.add_edge("a", "b", weight=weight)
        with pytest.raises(TypeError):
            NetworkXGraph.from_networkx(source)

    @pytest.mark.parametrize("weight", [math.nan, math.inf])
    def test_non_finite_weights_are_refused(self, weight):
        """NaN and infinity are ValueErrors."""
        source = nx.Graph()
        source.add_edge("a", "b", weight=weight)
        with pytest.raises(ValueError):
            NetworkXGraph.from_networkx(source)

    def test_to_networkx_round_trips_and_is_canonical(self):
        """Export then import gives an equal graph; export is in sorted order."""
        _, g = pair("meta")
        exported = g.to_networkx()
        assert isinstance(exported, nx.DiGraph)
        assert list(exported.nodes) == ["a", "b", "c"]
        assert exported.nodes["a"] == {"pos": [1, 2], "tags": {"x": "y"}}
        assert NetworkXGraph.from_networkx(exported) == g


def test_type_constant():
    """The discriminator is exported and used by to_dict."""
    assert NETWORKX_GRAPH_TYPE == "networkx_graph"
    assert NetworkXGraph.create().to_dict()["type"] == NETWORKX_GRAPH_TYPE
