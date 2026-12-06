"""NetworkXGraphBackend: the GraphBackend factory."""

import math

import pytest

from ometeotl_adapters.networks_networkx import NetworkXGraph, NetworkXGraphBackend
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from ometeotl_foundations.networks.graph import Graph
from ometeotl_foundations.networks.graph_backend import GraphBackend
from tests.ometeotl_adapters.networks_networkx._helpers import pair

BACKEND = NetworkXGraphBackend()


def test_backend_satisfies_the_protocol():
    """The backend is a GraphBackend, and it is a frozen value without fields."""
    assert isinstance(BACKEND, GraphBackend)
    assert BACKEND == NetworkXGraphBackend()
    with pytest.raises(AttributeError):
        BACKEND.extra = 1


def test_make_graph():
    """make_graph builds an empty graph of the requested directedness."""
    for directed in (False, True):
        graph = BACKEND.make_graph(directed=directed)
        assert isinstance(graph, Graph) and isinstance(graph, NetworkXGraph)
        assert graph.is_directed is directed and graph.node_count == 0
    assert not BACKEND.make_graph().is_directed


def test_make_graph_refuses_a_non_bool():
    """directed must be a bool."""
    with pytest.raises(TypeError):
        BACKEND.make_graph(directed="yes")


def test_make_from_edges_matches_the_reference():
    """The same triples give the same graph as AdjacencyGraph.add_edge."""
    triples = [("b", "a", 2.0), ("b", "c", 3), ("c", "c", 1.0)]
    reference = AdjacencyGraph.create()
    for source, target, weight in triples:
        reference.add_edge(source, target, weight)
    graph = BACKEND.make_from_edges(triples)
    assert graph == NetworkXGraph.from_adjacency(reference)
    assert graph.edges() == reference.edges()


def test_make_from_edges_directed_and_last_weight_wins():
    """A repeated pair keeps its last weight; directedness is honoured."""
    graph = BACKEND.make_from_edges(
        [("a", "b", 1.0), ("a", "b", 5.0), ("b", "a", 2.0)], directed=True
    )
    assert graph.edge_count == 2 and graph.get_edge_weight("a", "b") == 5.0
    undirected = BACKEND.make_from_edges([("a", "b", 1.0), ("b", "a", 5.0)])
    assert undirected.edge_count == 1 and undirected.get_edge_weight("a", "b") == 5.0


def test_make_from_edges_accepts_lists_and_generators():
    """Triples may be lists, and the edges any iterable."""
    graph = BACKEND.make_from_edges(([s, t, 1.0] for s, t in ["ab", "bc"]))
    assert graph.edges() == [("a", "b"), ("b", "c")]
    assert BACKEND.make_from_edges([]).node_count == 0


@pytest.mark.parametrize(
    ("edges", "error"),
    [
        ([("a", "b")], ValueError),
        ([("a", "b", 1.0, 2.0)], ValueError),
        ([()], ValueError),
        (["abc"], TypeError),
        ([None], TypeError),
        ([{"a": 1, "b": 2, "c": 3}], TypeError),
        ([(1, "b", 1.0)], TypeError),
        ([("a", None, 1.0)], TypeError),
        ([("a", "b", "heavy")], TypeError),
        ([("a", "b", True)], TypeError),
        ([("a", "b", math.nan)], ValueError),
        ([("a", "b", math.inf)], ValueError),
        ([("a", "b", 10**400)], ValueError),
        (5, TypeError),
    ],
    ids=[
        "two",
        "four",
        "empty",
        "str",
        "none",
        "mapping",
        "int_id",
        "none_id",
        "str_w",
        "bool_w",
        "nan",
        "inf",
        "huge",
        "not_iterable",
    ],
)
def test_make_from_edges_refuses_malformed_input(edges, error):
    """A malformed item or number is a TypeError or ValueError, never another."""
    with pytest.raises(error):
        BACKEND.make_from_edges(edges)


def test_make_from_adjacency_copies():
    """The conversion is a copy that equals the source in content."""
    for name in ("meta", "loop_u", "in_only", "empty_d"):
        reference, _ = pair(name)
        graph = BACKEND.make_from_adjacency(reference)
        assert isinstance(graph, NetworkXGraph)
        assert graph.to_dict() == {**reference.to_dict(), "type": "networkx_graph"}


@pytest.mark.parametrize("bad", [None, NetworkXGraph.create(), {"type": "x"}])
def test_make_from_adjacency_refuses_other_types(bad):
    """Only an AdjacencyGraph is converted."""
    with pytest.raises(TypeError):
        BACKEND.make_from_adjacency(bad)
