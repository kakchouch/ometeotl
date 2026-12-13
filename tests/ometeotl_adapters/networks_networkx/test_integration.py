"""NetworkXGraph inside the foundations: NetworkSpace and relation derivation."""

import pytest

from ometeotl_adapters.networks_networkx import NetworkXGraph, NetworkXGraphBackend
from ometeotl_core.model.spaces import Space
from ometeotl_foundations.networks.network_space import NetworkSpace
from ometeotl_foundations.networks.relation_derivation import (
    derive_space_relations_from_network,
)
from tests.ometeotl_adapters.networks_networkx._helpers import MATRIX, pair


def _relations(graph):
    return sorted(
        (r.source_space_id, r.target_space_id, r.relation_type) for r in graph.relations
    )


@pytest.mark.parametrize("name", ["empty_u", "isolated", "loop_u", "meta", "negative"])
def test_network_space_round_trips_equal(name):
    """to_dict / from_dict with the adapter deserializer gives an equal space."""
    _, graph = pair(name)
    space = NetworkSpace(space=Space(id="net"), graph=graph, metadata={"k": 1})
    restored = NetworkSpace.from_dict(
        space.to_dict(), graph_deserializer=NetworkXGraph.from_dict
    )
    # Space compares attribute dicts by identity of their layout, so the space
    # is compared through its dict; the graph is compared by content.
    assert restored.to_dict() == space.to_dict()
    assert restored.graph == space.graph
    assert isinstance(restored.graph, NetworkXGraph)


def test_network_space_graph_payload_has_the_adapter_type():
    """The serialised space names the adapter format."""
    _, graph = pair("path_u")
    space = NetworkSpace(space=Space(id="net"), graph=graph)
    assert space.to_dict()["graph"]["type"] == "networkx_graph"


def test_a_foundations_space_loads_into_the_adapter():
    """A space saved with AdjacencyGraph reloads with NetworkXGraph."""
    reference, graph = pair("meta")
    saved = NetworkSpace(space=Space(id="net"), graph=reference).to_dict()
    restored = NetworkSpace.from_dict(saved, graph_deserializer=NetworkXGraph.from_dict)
    assert restored.graph == graph


@pytest.mark.parametrize("name", sorted(MATRIX))
def test_relation_derivation_matches_the_reference(name):
    """derive_space_relations_from_network gives the same relations on both."""
    reference, graph = pair(name)
    from_reference = derive_space_relations_from_network(
        NetworkSpace(space=Space(id="net"), graph=reference)
    )
    from_adapter = derive_space_relations_from_network(
        NetworkSpace(space=Space(id="net"), graph=graph)
    )
    assert _relations(from_adapter) == _relations(from_reference)


def test_backend_graphs_feed_the_foundations():
    """A graph made by the backend works in a space and derives relations."""
    graph = NetworkXGraphBackend().make_from_edges([("a", "b", 1.0), ("b", "c", 1.0)])
    result = derive_space_relations_from_network(
        NetworkSpace(space=Space(id="net"), graph=graph)
    )
    assert _relations(result) == [("a", "b", "adjacent_to"), ("b", "c", "adjacent_to")]
