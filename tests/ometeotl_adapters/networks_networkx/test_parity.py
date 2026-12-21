"""NetworkXGraph answers every Graph query like the AdjacencyGraph reference.

NetworkX differs from the reference on self-loop degree, unknown nodes and
edge orientation; the matrix below is where those differences would show.
"""

import pytest

from ometeotl_adapters.networks_networkx import NetworkXGraph
from ometeotl_foundations.networks.graph import Graph
from tests.ometeotl_adapters.networks_networkx._helpers import MATRIX, pair

PROBES = ["a", "b", "c", "z", "nope", ""]


@pytest.fixture(params=sorted(MATRIX))
def graphs(request):
    """Yield the (reference, adapter) pair of one matrix entry."""
    return pair(request.param)


def test_satisfies_the_graph_protocol(graphs):
    """The adapter graph is a Graph at runtime."""
    assert isinstance(graphs[1], Graph)


def test_structure_matches(graphs):
    """Directedness and the counts agree."""
    ref, nxg = graphs
    assert nxg.is_directed == ref.is_directed
    assert nxg.node_count == ref.node_count
    assert nxg.edge_count == ref.edge_count


def test_nodes_and_edges_match(graphs):
    """Sorted nodes and canonical, sorted edges agree."""
    ref, nxg = graphs
    assert nxg.nodes() == ref.nodes()
    assert nxg.edges() == ref.edges()


def test_node_queries_match_including_unknown_nodes(graphs):
    """has_node, neighbors and degree agree, unknown nodes included."""
    ref, nxg = graphs
    for node in PROBES:
        assert nxg.has_node(node) == ref.has_node(node)
        assert nxg.neighbors(node) == ref.neighbors(node)
        assert nxg.degree(node) == ref.degree(node)


def test_edge_queries_match(graphs):
    """has_edge and get_edge_weight agree on every ordered pair of probes."""
    ref, nxg = graphs
    for source in PROBES:
        for target in PROBES:
            assert nxg.has_edge(source, target) == ref.has_edge(source, target)
            assert nxg.get_edge_weight(source, target) == ref.get_edge_weight(
                source, target
            )


def test_metadata_matches(graphs):
    """get_node_metadata agrees, an empty dict for unknown nodes."""
    ref, nxg = graphs
    for node in PROBES:
        assert nxg.get_node_metadata(node) == ref.get_node_metadata(node)


def test_to_dict_is_the_reference_format_with_its_own_type(graphs):
    """to_dict equals the reference dict, only the type discriminator differs."""
    ref, nxg = graphs
    assert nxg.to_dict() == {**ref.to_dict(), "type": "networkx_graph"}


def test_from_adjacency_equals_the_independent_build(graphs):
    """Converting the reference gives the graph built directly."""
    ref, nxg = graphs
    assert NetworkXGraph.from_adjacency(ref) == nxg


def test_undirected_self_loop_degree_is_one():
    """NetworkX's own degree counts an undirected loop twice; the adapter once."""
    ref, nxg = pair("loop_u")
    assert nxg.to_networkx().degree("a") == 3  # the library's answer
    assert nxg.degree("a") == ref.degree("a") == 2  # the loop and the edge to b


def test_directed_degree_is_out_degree():
    """A node reached only by edges has degree 0 and no neighbours."""
    _, nxg = pair("in_only")
    assert nxg.degree("z") == 0 and nxg.neighbors("z") == []
    assert nxg.neighbors("a") == ["z"]


@pytest.mark.parametrize(
    "source, target, weight",
    [("a", 3, 1.0), (3, "a", 1.0), ("a", None, 1.0), ("a", "b", float("nan"))],
)
def test_a_refused_edge_changes_neither_backend(graphs, source, target, weight):
    """Both backends check every argument before they add a node."""
    for graph in graphs:
        before = graph.to_dict()
        with pytest.raises((TypeError, ValueError)):
            graph.add_edge(source, target, weight)
        assert graph.to_dict() == before
