"""Graph matrix and builders shared by the NetworkX adapter tests."""

from typing import Any, Dict, List, Tuple

from ometeotl_adapters.networks_networkx import NetworkXGraph
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph

Edge = Tuple[str, str, float]

# id: (directed, {node: metadata}, [edges]) - every shape the semantics differ on
MATRIX: Dict[str, Tuple[bool, Dict[str, Any], List[Edge]]] = {
    "empty_u": (False, {}, []),
    "empty_d": (True, {}, []),
    "isolated": (False, {"b": {}, "a": {"k": 1}, "c": {}}, []),
    "path_u": (False, {}, [("b", "a", 2.0), ("b", "c", 3.0)]),
    "loop_u": (False, {}, [("a", "a", 4.0), ("a", "b", 1.0)]),
    "loop_d": (True, {}, [("a", "a", 4.0), ("a", "b", 1.0), ("b", "a", 2.0)]),
    "in_only": (True, {}, [("a", "z", 1.0), ("b", "z", 2.0)]),
    "negative": (True, {}, [("a", "b", -2.5), ("b", "c", 1.0)]),
    "ints": (False, {}, [("a", "b", 2), ("b", "c", 0)]),
    "meta": (
        True,
        {"a": {"pos": [1, 2], "tags": {"x": "y"}}, "b": {}},
        [("a", "b", 1.5), ("c", "a", 0.5)],
    ),
}


def build(cls, directed, nodes, edges):
    """Build a *cls* graph by the same mutation sequence whatever the class."""
    graph = cls.create(directed=directed)
    for node_id, metadata in nodes.items():
        graph.add_node(node_id, metadata=metadata or None)
    for source, target, weight in edges:
        graph.add_edge(source, target, weight)
    return graph


def pair(name):
    """Return the ``(AdjacencyGraph, NetworkXGraph)`` of a MATRIX entry."""
    directed, nodes, edges = MATRIX[name]
    return (
        build(AdjacencyGraph, directed, nodes, edges),
        build(NetworkXGraph, directed, nodes, edges),
    )
