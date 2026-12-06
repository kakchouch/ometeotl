"""NetworkXGraphBackend: NetworkX-backed implementation of GraphBackend.

The backend is the only object foundations code needs to receive: it builds
:class:`~ometeotl_adapters.networks_networkx.networkx_graph.NetworkXGraph`
values; foundations never import this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from ometeotl_foundations.networks.graph_backend import GraphBackend

from .networkx_graph import NetworkXGraph


@dataclass(frozen=True)
class NetworkXGraphBackend:
    """Factory of NetworkX-backed graphs."""

    def make_graph(self, directed: bool = False) -> NetworkXGraph:
        """Create an empty graph.

        Raises:
            TypeError: If *directed* is not a ``bool``.
        """
        return NetworkXGraph.create(directed=directed)

    def make_from_edges(
        self,
        edges: Iterable[Any],
        directed: bool = False,
    ) -> NetworkXGraph:
        """Create a graph from ``(source, target, weight)`` triples.

        Nodes are created from the edges. A pair listed twice keeps its last
        weight (an undirected pair is the same in both orders). The graph is
        built whole or not at all.

        Raises:
            TypeError: If an item is not a list or tuple, an id is not a
                ``str``, or a weight is not a real number.
            ValueError: If an item does not have three entries, or a weight is
                NaN or infinite.
        """
        graph = NetworkXGraph.create(directed=directed)
        for index, item in enumerate(edges):
            if not isinstance(item, (list, tuple)):
                raise TypeError(
                    f"edges[{index}] must be a (source, target, weight) triple, "
                    f"got {type(item).__name__}"
                )
            if len(item) != 3:
                raise ValueError(
                    f"edges[{index}] must be a (source, target, weight) triple, "
                    f"got {len(item)} entries"
                )
            graph.add_edge(item[0], item[1], item[2])
        return graph

    def make_from_adjacency(self, adj: AdjacencyGraph) -> NetworkXGraph:
        """Create a NetworkX-backed copy of an ``AdjacencyGraph``.

        Raises:
            TypeError: If *adj* is not an ``AdjacencyGraph``.
        """
        return NetworkXGraph.from_adjacency(adj)


# Conformance assertion - fails at import time if the GraphBackend protocol drifts.
assert isinstance(
    NetworkXGraphBackend(), GraphBackend
), "NetworkXGraphBackend does not satisfy the GraphBackend Protocol"
