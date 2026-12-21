"""AdjacencyNetworkSpace: ready-to-use foundations-layer network class.

Analogous to GeometricSpace in the spatial layer but mutable, since
network topologies evolve over time.

The central design guarantee:
  ``_relations: SpaceRelationGraph`` IS the topology — the single canonical
  source of truth.  ``add_connection()`` delegates to
  ``SpaceRelationGraph.add_relation()``, which enforces all algebraic
  constraints defined in ometeotl_core:
    - symmetric relations (adjacent_to, intersects_with) are canonicalized
    - antisymmetric relations (contains_space) prevent inverses
    - self-loops are rejected for non-reflexive types
    - duplicate relations are silently ignored

There is no separate AdjacencyGraph that could drift out of sync.

Usage:
    net = AdjacencyNetworkSpace(space=city_space)
    net.add_node("district-1")
    net.add_connection("district-1", "district-2")         # adjacent_to
    net.add_connection("city", "district-1", "contains_space")

    # Direct zero-copy access to topology:
    sgraph = net.relations    # IS the SpaceRelationGraph

    # Graph Protocol view for a single relation type:
    g = net.as_graph("adjacent_to")   # SpaceRelationGraphAdapter

    # Frozen snapshot for passing to derive_space_relations_from_network:
    ns = net.to_network_space("adjacent_to")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional, Set

from ometeotl_core.model.base import (
    JsonMap,
    ObjectId,
    _canonical_json_map,
    _dict_from_data,
    _nested_list_from_data,
    _nested_mapping_from_data,
    _non_null_str,
    _require_mapping_payload,
    _required_field,
)
from ometeotl_core.model.space_relations import (
    SpaceRelation,
    SpaceRelationGraph,
)
from ometeotl_core.model.spaces import Space

from .graph_kind import UNDIRECTED_SIMPLE, GraphSpec
from .network_space import NetworkSpace
from .relation_graph_adapter import SpaceRelationGraphAdapter, relation_neighbors


@dataclass
class AdjacencyNetworkSpace:
    """Core Space paired with a SpaceRelationGraph as its topology.

    Attributes:
        space: The underlying ometeotl_core Space object.
        graph_spec: Structural descriptor of this network.
        metadata: Arbitrary key/value annotations.
        _relations: The canonical topology; created fresh in __post_init__.
        _node_ids: Explicitly registered node IDs (allows isolated nodes
            that have no connections yet).

    Proxied properties (read-only, delegate to ``space``):
        id, kind, is_abstract, dimensions
    """

    space: Space
    graph_spec: GraphSpec = field(default=UNDIRECTED_SIMPLE)
    metadata: JsonMap = field(default_factory=dict)
    _relations: SpaceRelationGraph = field(
        init=False, repr=False, default_factory=SpaceRelationGraph
    )
    _node_ids: Set[ObjectId] = field(init=False, repr=False, default_factory=set)

    # ------------------------------------------------------------------
    # Proxy properties — pure delegation
    # ------------------------------------------------------------------

    @property
    def id(self) -> ObjectId:
        return self.space.id

    @property
    def kind(self) -> str:
        return self.space.kind

    @property
    def is_abstract(self) -> bool:
        return self.space.is_abstract

    @property
    def dimensions(self) -> JsonMap:
        return self.space.dimensions

    # ------------------------------------------------------------------
    # Backing store access
    # ------------------------------------------------------------------

    @property
    def relations(self) -> SpaceRelationGraph:
        """The canonical SpaceRelationGraph.

        Direct access is zero-copy and returns the live object.
        Callers who need a full snapshot should use ``to_network_space()``.
        """
        return self._relations

    # ------------------------------------------------------------------
    # Node registration
    # ------------------------------------------------------------------

    def add_node(self, space_id: ObjectId) -> None:
        """Register *space_id* as a node in this network; idempotent.

        Raises:
            TypeError: If *space_id* is not a string: ``from_dict`` refuses
                one on import, so the network would not re-import.
            ValueError: If *space_id* is None.
        """
        self._node_ids.add(_non_null_str(space_id, "AdjacencyNetworkSpace node id"))

    def remove_node(self, space_id: ObjectId) -> None:
        """Remove *space_id* and all its relations; no-op if not present."""
        self._node_ids.discard(space_id)
        # Collect all relations involving space_id before mutating the graph.
        to_remove = [
            (r.source_space_id, r.target_space_id, r.relation_type)
            for r in (
                *self._relations.relations_from(space_id),
                *self._relations.relations_to(space_id),
            )
        ]
        for src, tgt, rel_type in to_remove:
            self._relations.remove_relation(src, tgt, rel_type)

    # ------------------------------------------------------------------
    # Connection mutation
    # ------------------------------------------------------------------

    def add_connection(
        self,
        source: ObjectId,
        target: ObjectId,
        relation_type: str = "adjacent_to",
        metadata: Optional[JsonMap] = None,
    ) -> None:
        """Add a connection between *source* and *target*.

        Delegates to ``SpaceRelationGraph.add_relation()``, which enforces
        all core algebraic constraints.  Propagates any ``ValueError``
        raised by the core (antisymmetry violations, self-loops, unknown
        relation types).

        Args:
            source: Source space ID.
            target: Target space ID.
            relation_type: Must be a key in ``SPACE_RELATION_TYPES``
                (``"adjacent_to"``, ``"contains_space"``,
                ``"intersects_with"``).
            metadata: Optional key/value annotations stored on the
                SpaceRelation (e.g. ``{"weight": 1.5}``).
        """
        self._relations.add_relation(
            SpaceRelation(
                source_space_id=source,
                target_space_id=target,
                relation_type=relation_type,
                metadata=metadata or {},
            )
        )

    def remove_connection(
        self,
        source: ObjectId,
        target: ObjectId,
        relation_type: str = "adjacent_to",
    ) -> None:
        """Remove a connection; no-op if not present."""
        self._relations.remove_relation(source, target, relation_type)

    # ------------------------------------------------------------------
    # Query methods
    # ------------------------------------------------------------------

    def nodes(self) -> List[ObjectId]:
        """Sorted union of explicitly registered IDs and IDs in relations."""
        ids: set[ObjectId] = set(self._node_ids)
        for r in self._relations.relations:
            ids.add(r.source_space_id)
            ids.add(r.target_space_id)
        return sorted(ids)

    def has_node(self, space_id: ObjectId) -> bool:
        if space_id in self._node_ids:
            return True
        return bool(
            self._relations.relations_from(space_id)
            or self._relations.relations_to(space_id)
        )

    def has_connection(
        self,
        source: ObjectId,
        target: ObjectId,
        relation_type: str = "adjacent_to",
    ) -> bool:
        """O(1) check, delegated to ``SpaceRelationGraph.has_relation``."""
        return self._relations.has_relation(source, target, relation_type)

    def neighbors(
        self,
        space_id: ObjectId,
        relation_type: str = "adjacent_to",
    ) -> List[ObjectId]:
        """Sorted neighbours for the given *relation_type*.

        For symmetric types (adjacent_to, intersects_with) returns all
        connected IDs in either direction.  For directed types
        (contains_space) returns out-neighbours only.
        """
        return relation_neighbors(self._relations, space_id, relation_type)

    def connections_of(
        self,
        space_id: ObjectId,
        relation_type: Optional[str] = None,
    ) -> List[SpaceRelation]:
        """Return sorted relations originating from *space_id*."""
        return self._relations.relations_from(space_id, relation_type)

    @property
    def node_count(self) -> int:
        return len(self.nodes())

    @property
    def connection_count(self) -> int:
        return len(self._relations.relations)

    # ------------------------------------------------------------------
    # Graph Protocol view and snapshot
    # ------------------------------------------------------------------

    def as_graph(
        self,
        relation_type: str = "adjacent_to",
    ) -> SpaceRelationGraphAdapter:
        """Return a read-only Graph Protocol view filtered to *relation_type*."""
        return SpaceRelationGraphAdapter(
            _relation_graph=self._relations,
            _node_ids=frozenset(self._node_ids),
            _relation_type=relation_type,
        )

    def to_network_space(
        self,
        relation_type: str = "adjacent_to",
    ) -> "NetworkSpace[SpaceRelationGraphAdapter]":
        """Return a frozen NetworkSpace snapshot for *relation_type*.

        Suitable as input to ``derive_space_relations_from_network``
        or any function expecting a ``NetworkSpace[G]``.
        """
        return NetworkSpace(
            space=self.space,
            graph=self.as_graph(relation_type),
            graph_spec=self.graph_spec,
            metadata=dict(self.metadata),
        )

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        return {
            "space": self.space.to_dict(),
            "graph_spec": self.graph_spec.to_dict(),
            "node_ids": sorted(self._node_ids),
            "relations": self._relations.to_dict(),
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AdjacencyNetworkSpace":
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Raises:
            TypeError: If *data* or a nested payload has the wrong type.
            ValueError: If required keys are absent or sub-objects
                cannot be reconstructed.
        """
        owner = "AdjacencyNetworkSpace.from_dict"
        payload = _require_mapping_payload(data)
        ns = cls(
            space=Space.from_dict(_required_field(payload, "space", owner)),
            graph_spec=GraphSpec.from_dict(
                _required_field(payload, "graph_spec", owner)
            ),
            metadata=_dict_from_data(payload, "metadata"),
        )
        for nid in _nested_list_from_data(payload, "node_ids"):
            ns.add_node(_non_null_str(nid, f"{owner}: node id"))
        relations = _nested_mapping_from_data(payload, "relations")
        for rel_data in _nested_list_from_data(relations, "relations"):
            ns._relations.add_relation(SpaceRelation.from_dict(rel_data))
        return ns
