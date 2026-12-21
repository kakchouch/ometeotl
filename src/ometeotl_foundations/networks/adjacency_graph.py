"""AdjacencyGraph: standalone pure-Python mutable graph.

Satisfies the :class:`~ometeotl_foundations.networks.graph.Graph` Protocol.
Used as the backing type for ``NetworkSpace[AdjacencyGraph]`` when a
simple generic graph is needed independently of a Space (e.g. intermediate
computation, adapter input via ``GraphBackend.make_from_adjacency``).

Design notes:
- Not coupled to SpaceRelationGraph or any Space concept.
- Undirected graphs store each edge under both endpoints, so neighbour
  and degree queries cost O(degree); edges are reported once, in
  canonical (min_id, max_id) form. Directed graphs preserve the given
  direction.
- Weights default to 1.0; callers may store arbitrary floats.
- Node metadata is stored separately from edge data.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Tuple

from ometeotl_core.model.base import (
    _deep_plain_copy,
    _finite_float,
    _nested_list_from_data,
    _nested_mapping_from_data,
    _non_null_str,
    _payload_bool,
    _require_finite,
    _require_mapping_payload,
)

from .graph import Graph, JsonMap, NodeId


@dataclass
class AdjacencyGraph:
    """Pure-Python mutable graph satisfying the Graph Protocol.

    Attributes:
        _directed: Whether edges are ordered (directed).  Set at construction
            time via ``directed=True``; cannot be changed after creation.
        _adj: Adjacency dict mapping ``source_id → {target_id → weight}``.
            An undirected edge appears under both of its endpoints.
        _node_meta: Per-node metadata dicts.
    """

    _directed: bool = field(default=False)
    _adj: Dict[NodeId, Dict[NodeId, float]] = field(
        init=False, repr=False, default_factory=dict
    )
    _node_meta: Dict[NodeId, Dict[str, Any]] = field(
        init=False, repr=False, default_factory=dict
    )

    @classmethod
    def create(
        cls,
        directed: bool = False,
    ) -> "AdjacencyGraph":
        """Named constructor — cleaner than relying on the private ``_directed`` arg."""
        g = cls(_directed=directed)
        return g

    # ------------------------------------------------------------------
    # Graph Protocol — structural properties
    # ------------------------------------------------------------------

    @property
    def is_directed(self) -> bool:
        return self._directed

    @property
    def node_count(self) -> int:
        return len(self._adj)

    @property
    def edge_count(self) -> int:
        if self._directed:
            return sum(len(nbrs) for nbrs in self._adj.values())
        # An undirected edge is stored under both endpoints: count it from
        # the lexicographically smaller (or equal, for a self-loop) one.
        return sum(
            sum(1 for v in nbrs if node_id <= v) for node_id, nbrs in self._adj.items()
        )

    # ------------------------------------------------------------------
    # Graph Protocol — query methods
    # ------------------------------------------------------------------

    def nodes(self) -> List[NodeId]:
        return sorted(self._adj.keys())

    def edges(self) -> List[Tuple[NodeId, NodeId]]:
        result: List[Tuple[NodeId, NodeId]] = []
        for u, nbrs in self._adj.items():
            for v in nbrs:
                if self._directed or u <= v:
                    result.append((u, v))
        return sorted(result)

    def has_node(self, node_id: NodeId) -> bool:
        return node_id in self._adj

    def has_edge(self, source: NodeId, target: NodeId) -> bool:
        return target in self._adj.get(source, {})

    def neighbors(self, node_id: NodeId) -> List[NodeId]:
        """Return sorted out-neighbours (directed) or all neighbours (undirected)."""
        return sorted(self._adj.get(node_id, {}))

    def degree(self, node_id: NodeId) -> int:
        """Return out-degree (directed) or total degree (undirected)."""
        return len(self._adj.get(node_id, {}))

    # ------------------------------------------------------------------
    # Mutation
    # ------------------------------------------------------------------

    def add_node(
        self, node_id: NodeId, metadata: Optional[Dict[str, Any]] = None
    ) -> None:
        """Register *node_id*; idempotent if already present.

        Raises:
            TypeError: If *node_id* is not a string: ``from_dict`` refuses
                one on import, so the graph would not re-import.
            ValueError: If *node_id* is None.
        """
        _non_null_str(node_id, "AdjacencyGraph node id")
        if node_id not in self._adj:
            self._adj[node_id] = {}
        if metadata is not None:
            self._node_meta[node_id] = dict(metadata)

    def remove_node(self, node_id: NodeId) -> None:
        """Remove *node_id* and all its incident edges; no-op if absent."""
        if node_id not in self._adj:
            return
        own_neighbors = self._adj.pop(node_id)
        self._node_meta.pop(node_id, None)
        if self._directed:
            # Incoming edges are not indexed: every node has to be checked.
            for nbrs in self._adj.values():
                nbrs.pop(node_id, None)
        else:
            for neighbor in own_neighbors:
                self._adj.get(neighbor, {}).pop(node_id, None)

    def add_edge(
        self,
        source: NodeId,
        target: NodeId,
        weight: float = 1.0,
    ) -> None:
        """Add an edge; auto-creates nodes if absent.

        Adding an existing edge replaces its weight. An undirected edge is
        recorded under both endpoints. Nothing changes if an argument is
        refused: every argument is checked before the first node is added.

        Raises:
            TypeError: If *source* or *target* is not a string.
            ValueError: If an endpoint is None, or *weight* is NaN or an
                infinity.
        """
        _non_null_str(source, "AdjacencyGraph edge source")
        _non_null_str(target, "AdjacencyGraph edge target")
        _require_finite(weight, "edge weight")
        self.add_node(source)
        self.add_node(target)
        self._adj[source][target] = weight
        if not self._directed:
            self._adj[target][source] = weight

    def remove_edge(self, source: NodeId, target: NodeId) -> None:
        """Remove an edge; no-op if not present."""
        self._adj.get(source, {}).pop(target, None)
        if not self._directed:
            self._adj.get(target, {}).pop(source, None)

    # ------------------------------------------------------------------
    # Convenience (not on Graph Protocol)
    # ------------------------------------------------------------------

    def get_edge_weight(self, source: NodeId, target: NodeId) -> Optional[float]:
        """Return edge weight or None if the edge does not exist."""
        return self._adj.get(source, {}).get(target)

    def get_node_metadata(self, node_id: NodeId) -> Dict[str, Any]:
        """Return a copy of node metadata dict (empty if none set)."""
        return dict(self._node_meta.get(node_id, {}))

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Serialise to a plain dict.

        Every node is listed, in sorted order, with its metadata (possibly
        empty): an isolated node without metadata would otherwise be lost
        on a round trip.
        """
        return {
            "type": "adjacency_graph",
            "directed": self._directed,
            "nodes": {
                nid: dict(self._node_meta.get(nid, {})) for nid in sorted(self._adj)
            },
            "edges": [
                [u, v, self._adj[u][v]]
                for u, nbrs in sorted(self._adj.items())
                for v in sorted(nbrs)
                if self._directed or u <= v
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AdjacencyGraph":
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Raises:
            ValueError: If the ``"type"`` discriminator is wrong, required
                keys are missing, an edge entry is malformed, or a weight is
                NaN, infinite or too large for a float.
            TypeError: If ``directed`` is not a boolean, a weight is not a
                real number (a string or a boolean is refused, not converted),
                or the payload or one of its containers has the
                wrong type.
        """
        payload = _require_mapping_payload(data)
        if payload.get("type") != "adjacency_graph":
            raise ValueError(
                f"AdjacencyGraph.from_dict: expected type 'adjacency_graph',"
                f" got {payload.get('type')!r}"
            )
        g = cls(
            _directed=_payload_bool(payload, "directed", "AdjacencyGraph.from_dict")
        )
        for node_id, meta in _nested_mapping_from_data(payload, "nodes").items():
            if meta is not None and not isinstance(meta, Mapping):
                raise TypeError(
                    f"AdjacencyGraph.from_dict: metadata of node {node_id!r} "
                    f"must be a mapping, got {type(meta).__name__}"
                )
            g.add_node(
                _non_null_str(node_id, "AdjacencyGraph.from_dict: node id"),
                metadata=(
                    _deep_plain_copy(dict(meta), f"metadata of node {node_id!r}")
                    if meta
                    else None
                ),
            )
        for entry in _nested_list_from_data(payload, "edges"):
            if not isinstance(entry, (list, tuple)) or len(entry) != 3:
                raise ValueError(
                    "AdjacencyGraph.from_dict: each edge must be "
                    "[source, target, weight]"
                )
            weight = _finite_float(entry[2], "AdjacencyGraph.from_dict: edge weight")
            g.add_edge(
                _non_null_str(entry[0], "AdjacencyGraph.from_dict: edge source"),
                _non_null_str(entry[1], "AdjacencyGraph.from_dict: edge target"),
                weight=weight,
            )
        return g


# Conformance assertion — fails at import time if the Protocol is broken.
assert isinstance(
    AdjacencyGraph(), Graph
), "AdjacencyGraph does not satisfy the Graph Protocol"
