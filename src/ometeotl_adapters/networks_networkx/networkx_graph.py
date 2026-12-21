"""NetworkXGraph: a NetworkX-backed implementation of the Graph protocol.

:class:`NetworkXGraph` owns a private ``networkx.Graph`` (undirected) or
``networkx.DiGraph`` (directed) and answers every
:class:`~ometeotl_foundations.networks.graph.Graph` query with exactly the
semantics of the pure-Python reference,
:class:`~ometeotl_foundations.networks.adjacency_graph.AdjacencyGraph`.
Where NetworkX differs, the reference wins:

- ``degree`` is the number of distinct neighbours (an undirected self-loop
  counts once; NetworkX's own ``degree`` counts it twice);
- ``neighbors`` and ``degree`` of an unknown node are ``[]`` and ``0``
  (NetworkX raises);
- ``edges`` are sorted, an undirected edge appears once in ``(min, max)``
  form, and a self-loop appears once.

What the adapter adds is a small set of algorithms (:meth:`shortest_path`,
:meth:`shortest_path_length`, :meth:`connected_components`) and an escape
hatch: :meth:`to_networkx` returns an independent ``networkx`` graph for any
algorithm the adapter does not wrap.

Policies, decided once here:

- **No aliasing.** Nothing handed in is stored by reference (metadata is
  deep-copied, ``from_networkx`` copies) and nothing internal is returned by
  reference. ``copy.deepcopy`` yields an independent graph.
- **Node ids are strings** at every entry point, even though NetworkX accepts
  any hashable (stricter than ``AdjacencyGraph.add_node``, on purpose).
- **Weights** are finite real numbers, stored as floats; ``bool`` is refused.
- **Determinism (F-1).** Two graphs with equal content give the same answer
  from every algorithm, ties included, whatever their mutation histories: the
  algorithms run on a copy whose nodes and edges are inserted in sorted order,
  never on the internal graph, whose insertion order depends on history.
- **Metadata** passes the same shape check as an imported payload (finite
  numbers, no self-reference, bounded depth), so every graph that can be built
  can be exported and imported again.
- **Errors.** ``TypeError`` / ``ValueError`` only; no ``NetworkXError`` leaks.
- **Not thread-safe.** The algorithms cache the sorted copy they run on, so a
  query may write to the graph; guard it with a lock to share it.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Tuple

import networkx as nx  # type: ignore[import-untyped]

from ometeotl_core.model.base import (
    _canonical_json_map,
    _deep_plain_copy,
    _require_mapping_payload,
)
from ometeotl_core.validation.syntactic import check_payload_shape
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from ometeotl_foundations.networks.graph import Graph, JsonMap, NodeId

from ._support import nx_errors_as_value_error, require_node_id, require_weight

NETWORKX_GRAPH_TYPE = "networkx_graph"
"""``"type"`` discriminator of :meth:`NetworkXGraph.to_dict`."""

_ADJACENCY_GRAPH_TYPE = "adjacency_graph"

_EdgeTriple = Tuple[NodeId, NodeId, float]


def _metadata_copy(metadata: object, name: str) -> Dict[str, Any]:
    """Return an independent plain copy of *metadata*, which must be a mapping.

    The metadata passes the shape check an imported payload passes (no NaN or
    infinity, no self-reference, bounded depth): a graph that ``from_dict``
    would refuse must not be buildable, and a self-referencing mapping would
    otherwise send the copy into endless recursion.

    Raises:
        TypeError: If *metadata* is not a mapping.
        ValueError: If it holds a non-finite number, contains itself or nests
            too deeply.
    """
    if not isinstance(metadata, Mapping):
        raise TypeError(f"{name} must be a mapping, got {type(metadata).__name__}")
    check_payload_shape(metadata)
    return _deep_plain_copy(dict(metadata))


class NetworkXGraph:
    """Mutable graph backed by NetworkX, satisfying the ``Graph`` protocol.

    Build one with :meth:`create`, :meth:`from_adjacency`,
    :meth:`from_networkx`, :meth:`from_dict` or a
    :class:`~ometeotl_adapters.networks_networkx.NetworkXGraphBackend`.
    Equality is by content (directedness, nodes with their metadata, edges
    with their weights); instances are mutable and therefore unhashable.
    """

    __hash__ = None  # type: ignore[assignment]

    def __init__(self, directed: bool = False) -> None:
        """Create an empty graph.

        Raises:
            TypeError: If *directed* is not a ``bool``.
        """
        if not isinstance(directed, bool):
            raise TypeError(f"directed must be a bool, got {type(directed).__name__}")
        self._graph: Any = nx.DiGraph() if directed else nx.Graph()
        # Sorted-order copy the algorithms run on, and whether it has a
        # negative weight; rebuilt lazily after any mutation.
        self._search_graph: Optional[Any] = None
        self._has_negative_weight = False

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    @classmethod
    def create(cls, directed: bool = False) -> "NetworkXGraph":
        """Named constructor, mirroring ``AdjacencyGraph.create``."""
        return cls(directed=directed)

    @classmethod
    def from_adjacency(cls, adj: AdjacencyGraph) -> "NetworkXGraph":
        """Return a copy of an ``AdjacencyGraph``, metadata and weights included.

        Raises:
            TypeError: If *adj* is not an ``AdjacencyGraph``, or holds an id or
                a weight this adapter refuses.
            ValueError: If a weight is not finite, or node metadata holds a
                non-finite number or contains itself (``AdjacencyGraph``
                does not check its metadata).
        """
        if not isinstance(adj, AdjacencyGraph):
            raise TypeError(f"adj must be an AdjacencyGraph, got {type(adj).__name__}")
        result = cls(directed=adj.is_directed)
        for node_id in adj.nodes():
            result.add_node(node_id, metadata=adj.get_node_metadata(node_id))
        for source, target in adj.edges():
            result.add_edge(source, target, adj.get_edge_weight(source, target))
        return result

    @classmethod
    def from_networkx(cls, graph: Any) -> "NetworkXGraph":
        """Return a validated copy of a ``networkx.Graph`` or ``DiGraph``.

        Subclasses are accepted. Node attributes become the node metadata
        (deep-copied). The edge attribute ``weight`` (default ``1.0``) is
        validated like :meth:`add_edge`; **every other edge attribute is
        dropped**.

        Raises:
            TypeError: If *graph* is not a NetworkX graph, is a multigraph
                (``MultiGraph`` / ``MultiDiGraph``), or has a node id that is
                not a ``str`` or a weight that is not a real number.
            ValueError: If a weight is NaN or infinite, or node attributes
                hold a non-finite number or contain themselves.
        """
        if not isinstance(graph, nx.Graph):
            raise TypeError(
                f"graph must be a networkx Graph or DiGraph, got {type(graph).__name__}"
            )
        if graph.is_multigraph():
            raise TypeError(
                f"multigraphs are not supported, got {type(graph).__name__}"
            )
        result = cls(directed=graph.is_directed())
        for node_id, attributes in graph.nodes(data=True):
            result.add_node(node_id, metadata=attributes)
        for source, target, attributes in graph.edges(data=True):
            result.add_edge(source, target, attributes.get("weight", 1.0))
        return result

    def to_networkx(self) -> Any:
        """Return an independent ``networkx`` graph with the same content.

        The escape hatch for any NetworkX algorithm this adapter does not
        wrap. Nodes then edges are inserted in sorted order (so the copy, and
        what NetworkX computes on it, does not depend on this graph's mutation
        history); node attributes are the (deep-copied) metadata and the edge
        attribute is ``weight``. Editing the copy never touches this graph.
        """
        return self._canonical_networkx(copy_metadata=True)

    # ------------------------------------------------------------------
    # Graph protocol - structural properties
    # ------------------------------------------------------------------

    @property
    def is_directed(self) -> bool:
        """Whether edges are ordered."""
        return bool(self._graph.is_directed())

    @property
    def node_count(self) -> int:
        """Number of nodes."""
        return int(self._graph.number_of_nodes())

    @property
    def edge_count(self) -> int:
        """Number of edges (an undirected pair, a self-loop: once each)."""
        return int(self._graph.number_of_edges())

    # ------------------------------------------------------------------
    # Graph protocol - queries
    # ------------------------------------------------------------------

    def nodes(self) -> List[NodeId]:
        """Return all node ids, sorted."""
        return sorted(self._graph.nodes)

    def edges(self) -> List[Tuple[NodeId, NodeId]]:
        """Return all edges, sorted; undirected ones once as ``(min, max)``."""
        return [(source, target) for source, target, _ in self._edge_triples()]

    def has_node(self, node_id: NodeId) -> bool:
        """Return True if *node_id* is in the graph."""
        return node_id in self._graph

    def has_edge(self, source: NodeId, target: NodeId) -> bool:
        """Return True if the edge exists (symmetric when undirected)."""
        return bool(self._graph.has_edge(source, target))

    def neighbors(self, node_id: NodeId) -> List[NodeId]:
        """Return the sorted neighbours (successors if directed); ``[]`` if unknown."""
        if node_id not in self._graph:
            return []
        return sorted(self._graph.adj[node_id])

    def degree(self, node_id: NodeId) -> int:
        """Return the number of distinct neighbours (out-degree when directed).

        ``0`` for an unknown node. A self-loop counts once, unlike NetworkX's
        own ``degree``.
        """
        if node_id not in self._graph:
            return 0
        return len(self._graph.adj[node_id])

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add_node(
        self, node_id: NodeId, metadata: Optional[Mapping[str, Any]] = None
    ) -> None:
        """Register *node_id*; idempotent if already present.

        Metadata given **replaces** the previous metadata (NetworkX would merge
        it); ``None`` keeps it. The mapping is copied, never aliased.

        Raises:
            TypeError: If *node_id* is not a ``str`` or *metadata* is not a
                mapping.
            ValueError: If *metadata* holds a non-finite number, contains
                itself or nests too deeply (nothing is changed).
        """
        require_node_id(node_id, "node id")
        stored = None if metadata is None else _metadata_copy(metadata, "metadata")
        self._search_graph = None
        self._graph.add_node(node_id)
        if stored is not None:
            attributes = self._graph.nodes[node_id]
            attributes.clear()
            attributes.update(stored)

    def remove_node(self, node_id: NodeId) -> None:
        """Remove *node_id* and its incident edges; no-op if absent."""
        if node_id in self._graph:
            self._search_graph = None
            self._graph.remove_node(node_id)

    def add_edge(self, source: NodeId, target: NodeId, weight: float = 1.0) -> None:
        """Add an edge, creating missing nodes; an existing edge's weight is replaced.

        Nothing changes if an argument is refused.

        Raises:
            TypeError: If an id is not a ``str`` or *weight* is not a real
                number (``bool`` included).
            ValueError: If *weight* is NaN, an infinity or too large for a float.
        """
        require_node_id(source, "edge source")
        require_node_id(target, "edge target")
        stored = require_weight(weight, "edge weight")
        self._search_graph = None
        self._graph.add_edge(source, target, weight=stored)

    def remove_edge(self, source: NodeId, target: NodeId) -> None:
        """Remove an edge; no-op if absent."""
        if self._graph.has_edge(source, target):
            self._search_graph = None
            self._graph.remove_edge(source, target)

    # ------------------------------------------------------------------
    # Convenience (not on the Graph protocol)
    # ------------------------------------------------------------------

    def get_edge_weight(self, source: NodeId, target: NodeId) -> Optional[float]:
        """Return the edge weight, or None if the edge does not exist."""
        if not self._graph.has_edge(source, target):
            return None
        return float(self._graph[source][target]["weight"])

    def get_node_metadata(self, node_id: NodeId) -> Dict[str, Any]:
        """Return a copy of the node's metadata (empty if none or unknown)."""
        if node_id not in self._graph:
            return {}
        return _deep_plain_copy(dict(self._graph.nodes[node_id]))

    # ------------------------------------------------------------------
    # Algorithms
    # ------------------------------------------------------------------

    def shortest_path(
        self, source: NodeId, target: NodeId, weighted: bool = True
    ) -> Optional[List[NodeId]]:
        """Return a shortest path from *source* to *target*, or None if none.

        With ``weighted=False`` every edge counts one (fewest hops). Ties are
        broken the same way for equal graphs (see the module docstring).

        Raises:
            ValueError: If *source* or *target* is not in the graph, a negative
                cycle is reachable from *source* (any negative edge of an
                undirected graph is one), even when *target* is *source* or
                unreachable, or the length overflows a float.
        """
        found = self._shortest(source, target, weighted)
        return None if found is None else found[1]

    def shortest_path_length(
        self, source: NodeId, target: NodeId, weighted: bool = True
    ) -> Optional[float]:
        """Return the length of a shortest path, or None if there is none.

        The hop count (as a float) when ``weighted=False``.

        Raises:
            ValueError: As :meth:`shortest_path`.
        """
        found = self._shortest(source, target, weighted)
        return None if found is None else found[0]

    def connected_components(self) -> List[List[NodeId]]:
        """Return the connected components (weakly connected when directed).

        Each component is sorted, and the list is sorted by its components.
        """
        if self._graph.is_directed():
            components = nx.weakly_connected_components(self._graph)
        else:
            components = nx.connected_components(self._graph)
        return sorted(sorted(component) for component in components)

    def _shortest(
        self, source: NodeId, target: NodeId, weighted: bool
    ) -> Optional[Tuple[float, List[NodeId]]]:
        """Return ``(length, path)`` on the canonical copy, None when unreachable."""
        for name, node_id in (("source", source), ("target", target)):
            if node_id not in self._graph:
                raise ValueError(f"shortest path: unknown {name} node {node_id!r}")
        graph = self._search_copy()
        with nx_errors_as_value_error("shortest path"):
            if not weighted:
                try:
                    path = nx.shortest_path(graph, source, target)
                except nx.NetworkXNoPath:
                    return None
                return float(len(path) - 1), list(path)
            if self._has_negative_weight:
                # Without a target, Bellman-Ford explores everything reachable
                # and so detects a negative cycle there; with one it answers
                # source == target with 0 before looking.
                lengths, paths = nx.single_source_bellman_ford(
                    graph, source, weight="weight"
                )
                if target not in paths:
                    return None
                length, path = lengths[target], paths[target]
            else:
                try:
                    length, path = nx.single_source_dijkstra(
                        graph, source, target, weight="weight"
                    )
                except nx.NetworkXNoPath:
                    return None
        if not math.isfinite(length):
            raise ValueError("shortest path: the length overflows a float")
        return float(length), list(path)

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Serialise to a plain dict, in the format of ``AdjacencyGraph.to_dict``.

        Same keys and ordering rules (every node, sorted, with its possibly
        empty metadata; edges sorted, undirected ones once as ``(min, max)``);
        only ``"type"`` differs: ``"networkx_graph"``. Metadata keys are sorted
        at every depth, so equal graphs serialise to the same text (F-1).
        """
        return {
            "type": NETWORKX_GRAPH_TYPE,
            "directed": self.is_directed,
            "nodes": {
                node_id: _canonical_json_map(self.get_node_metadata(node_id))
                for node_id in self.nodes()
            },
            "edges": [[u, v, weight] for u, v, weight in self._edge_triples()],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "NetworkXGraph":
        """Reconstruct from :meth:`to_dict`, or from ``AdjacencyGraph.to_dict``.

        Both formats are identical, so a payload of type ``"networkx_graph"``
        or ``"adjacency_graph"`` is accepted. Weights must be real numbers (a
        string or a boolean is refused, not converted) and ``directed`` a
        boolean; node ids follow every ``from_dict`` of the project: a string,
        never converted (the JSON edge endpoint ``1`` is refused), as the
        constructors refuse it. Validation is
        ``AdjacencyGraph.from_dict``'s, behind ``check_payload_shape`` (a payload
        that contains itself, nests too deeply or holds NaN / infinity is refused).

        Raises:
            TypeError: If the payload or one of its containers has the wrong
                type.
            ValueError: If the type is neither of the two, required keys are
                missing, or an edge or a number is malformed.
        """
        check_payload_shape(data)
        payload = _require_mapping_payload(data)
        kind = payload.get("type")
        if kind not in (NETWORKX_GRAPH_TYPE, _ADJACENCY_GRAPH_TYPE):
            raise ValueError(
                f"NetworkXGraph.from_dict: expected type '{NETWORKX_GRAPH_TYPE}' "
                f"or '{_ADJACENCY_GRAPH_TYPE}', got {kind!r}"
            )
        reference = AdjacencyGraph.from_dict({**payload, "type": _ADJACENCY_GRAPH_TYPE})
        return cls.from_adjacency(reference)

    # ------------------------------------------------------------------
    # Dunder
    # ------------------------------------------------------------------

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, NetworkXGraph):
            return NotImplemented
        if self.is_directed != other.is_directed:
            return False
        if self.nodes() != other.nodes():
            return False
        if any(
            self._graph.nodes[node_id] != other._graph.nodes[node_id]
            for node_id in self._graph.nodes
        ):
            return False
        return self._edge_triples() == other._edge_triples()

    def __repr__(self) -> str:
        kind = "directed" if self.is_directed else "undirected"
        return (
            f"NetworkXGraph({kind}, nodes={self.node_count}, edges={self.edge_count})"
        )

    # ------------------------------------------------------------------
    # Private
    # ------------------------------------------------------------------

    def _edge_triples(self) -> List[_EdgeTriple]:
        """Return ``(source, target, weight)`` sorted; undirected as (min, max)."""
        directed = self._graph.is_directed()
        return sorted(
            (
                (source, target, float(weight))
                if directed or source <= target
                else (target, source, float(weight))
            )
            for source, target, weight in self._graph.edges(data="weight")
        )

    def _search_copy(self) -> Any:
        """Return the cached sorted-order copy the algorithms run on.

        Built on first use after a mutation, so repeated queries on an
        unchanged graph do not re-sort it. Never handed out: algorithms only
        read it.
        """
        if self._search_graph is None:
            graph = self._canonical_networkx(copy_metadata=False)
            self._has_negative_weight = any(
                weight < 0 for _, _, weight in graph.edges(data="weight")
            )
            self._search_graph = graph
        return self._search_graph

    def _canonical_networkx(self, copy_metadata: bool) -> Any:
        """Return a ``networkx`` copy built in sorted order (history-independent)."""
        graph: Any = nx.DiGraph() if self._graph.is_directed() else nx.Graph()
        for node_id in self.nodes():
            graph.add_node(node_id)
            if copy_metadata:
                graph.nodes[node_id].update(self.get_node_metadata(node_id))
        for source, target, weight in self._edge_triples():
            graph.add_edge(source, target, weight=weight)
        return graph


# Conformance assertion - fails at import time if the Graph protocol drifts.
assert isinstance(
    NetworkXGraph.create(), Graph
), "NetworkXGraph does not satisfy the Graph Protocol"
