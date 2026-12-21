"""SpaceRelationGraphAdapter: read-only Graph Protocol view of a SpaceRelationGraph.

Bridges :class:`~ometeotl_core.model.space_relations.SpaceRelationGraph`
to the :class:`~ometeotl_foundations.networks.graph.Graph` Protocol so
that ``AdjacencyNetworkSpace`` (and any other consumer of a
``SpaceRelationGraph``) can be passed to functions that expect a ``Graph``.

Design notes:
- Read-only: this adapter exposes no mutation API.  Mutation goes through
  the owning ``AdjacencyNetworkSpace.add_connection`` / ``remove_connection``,
  which delegate to ``SpaceRelationGraph.add_relation`` / ``remove_relation``.
- Filters to a single ``relation_type`` so the directed/undirected semantics
  are unambiguous (each relation type has its own directedness).
- ``is_directed`` is derived from ``SPACE_RELATION_TYPES``:
    - symmetric types (adjacent_to, intersects_with) → undirected
    - antisymmetric types (contains_space) → directed
    - unknown custom types → directed (safe default)
- ``_node_ids`` carries the explicitly registered nodes from the owning
  ``AdjacencyNetworkSpace``, allowing isolated nodes to appear in ``nodes()``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, FrozenSet, List, Mapping, Tuple

from ometeotl_core.model.base import (
    _nested_list_from_data,
    _non_null_str,
    _require_mapping_payload,
    _require_non_null_string,
)
from ometeotl_core.model.space_relations import (
    SPACE_RELATION_TYPES,
    SpaceRelation,
    SpaceRelationGraph,
)

from .graph import Graph, JsonMap, NodeId


def relation_neighbors(
    relation_graph: SpaceRelationGraph,
    node_id: NodeId,
    relation_type: str,
) -> List[NodeId]:
    """Return the sorted neighbours of *node_id* for one relation type.

    Symmetric types (adjacent_to, intersects_with) connect in both
    directions; directed and unknown types yield out-neighbours only. Uses
    the graph's source/target index: the cost is the node's degree, not the
    size of the graph.
    """
    rel_def = SPACE_RELATION_TYPES.get(relation_type)
    nbrs = {
        r.target_space_id for r in relation_graph.relations_from(node_id, relation_type)
    }
    if rel_def is not None and rel_def.is_symmetric:
        nbrs.update(
            r.source_space_id
            for r in relation_graph.relations_to(node_id, relation_type)
        )
    return sorted(nbrs)


@dataclass
class SpaceRelationGraphAdapter:
    """Read-only Graph Protocol view of a SpaceRelationGraph filtered to one relation type.

    Attributes:
        _relation_graph: The backing SpaceRelationGraph.
        _node_ids: Explicitly registered node IDs from the owning
            AdjacencyNetworkSpace (includes isolated nodes that have no
            relations yet).
        _relation_type: The relation type to filter edges by.
    """

    _relation_graph: SpaceRelationGraph
    _node_ids: FrozenSet[NodeId] = field(default_factory=frozenset)
    _relation_type: str = field(default="adjacent_to")

    def __post_init__(self) -> None:
        """The string rule of ``from_dict``, so an export always re-imports."""
        _non_null_str(self._relation_type, "SpaceRelationGraphAdapter relation type")
        for node_id in self._node_ids:
            _non_null_str(node_id, "SpaceRelationGraphAdapter node id")

    # ------------------------------------------------------------------
    # Graph Protocol — structural properties
    # ------------------------------------------------------------------

    @property
    def is_directed(self) -> bool:
        rel_def = SPACE_RELATION_TYPES.get(self._relation_type)
        if rel_def is None:
            return True  # Unknown type → directed by default (safe)
        return not rel_def.is_symmetric

    @property
    def node_count(self) -> int:
        return len(self.nodes())

    @property
    def edge_count(self) -> int:
        return len(self.edges())

    # ------------------------------------------------------------------
    # Graph Protocol — query methods
    # ------------------------------------------------------------------

    def nodes(self) -> List[NodeId]:
        """Sorted union of explicitly registered node IDs and IDs in filtered relations."""
        ids: set[NodeId] = set(self._node_ids)
        for r in self._relation_graph.relations:
            if r.relation_type == self._relation_type:
                ids.add(r.source_space_id)
                ids.add(r.target_space_id)
        return sorted(ids)

    def edges(self) -> List[Tuple[NodeId, NodeId]]:
        result = [
            (r.source_space_id, r.target_space_id)
            for r in self._relation_graph.relations
            if r.relation_type == self._relation_type
        ]
        return sorted(result)

    def has_node(self, node_id: NodeId) -> bool:
        if node_id in self._node_ids:
            return True
        return bool(
            self._relation_graph.relations_from(node_id, self._relation_type)
            or self._relation_graph.relations_to(node_id, self._relation_type)
        )

    def has_edge(self, source: NodeId, target: NodeId) -> bool:
        """O(1), delegated to ``SpaceRelationGraph.has_relation``."""
        return self._relation_graph.has_relation(source, target, self._relation_type)

    def neighbors(self, node_id: NodeId) -> List[NodeId]:
        """For symmetric (undirected) types returns all adjacent IDs.
        For directed types returns out-neighbours only."""
        return relation_neighbors(self._relation_graph, node_id, self._relation_type)

    def degree(self, node_id: NodeId) -> int:
        return len(self.neighbors(node_id))

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        return {
            "type": "relation_graph_adapter",
            "relation_type": self._relation_type,
            "is_directed": self.is_directed,
            "node_ids": sorted(self._node_ids),
            "edges": [list(e) for e in self.edges()],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpaceRelationGraphAdapter":
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Raises:
            TypeError: If *data* or one of its containers has the wrong type.
            ValueError: If the ``"type"`` discriminator is wrong,
                ``"relation_type"`` is missing or unknown, or an edge is not a
                ``[source, target]`` pair.
        """
        owner = "SpaceRelationGraphAdapter.from_dict"
        payload = _require_mapping_payload(data)
        if payload.get("type") != "relation_graph_adapter":
            raise ValueError(
                f"{owner}: expected type 'relation_graph_adapter',"
                f" got {payload.get('type')!r}"
            )
        if "relation_type" not in payload:
            raise ValueError(f"{owner}: missing required key 'relation_type'")
        relation_type = _require_non_null_string(payload, "relation_type")
        if relation_type not in SPACE_RELATION_TYPES:
            raise ValueError(f"{owner}: unknown relation type {relation_type!r}")
        rg = SpaceRelationGraph()
        for edge in _nested_list_from_data(payload, "edges"):
            if not isinstance(edge, (list, tuple)) or len(edge) != 2:
                raise ValueError(f"{owner}: each edge must be [source, target]")
            rg.add_relation(
                SpaceRelation(
                    _non_null_str(edge[0], f"{owner}: edge source"),
                    _non_null_str(edge[1], f"{owner}: edge target"),
                    relation_type,
                )
            )
        node_ids: FrozenSet[NodeId] = frozenset(
            _non_null_str(nid, f"{owner}: node id")
            for nid in _nested_list_from_data(payload, "node_ids")
        )
        return cls(
            _relation_graph=rg,
            _node_ids=node_ids,
            _relation_type=relation_type,
        )


# Conformance assertion — fails at import time if the Protocol is broken.
assert isinstance(
    SpaceRelationGraphAdapter(SpaceRelationGraph()),
    Graph,
), "SpaceRelationGraphAdapter does not satisfy the Graph Protocol"
