"""
This module defines explicit relations between spaces.

Supported relation families include:
- adjacency (e.g. "adjacent_to")
- containment / hierarchy (e.g. "contains_space")
- intersection / overlap (e.g. "intersects_with")

Warning:
This module manages only space-to-space relations.
Object-to-space memberships are managed separately in spaces.py.
"""

from __future__ import annotations

import bisect
import copy
import dataclasses
from dataclasses import dataclass, field
from typing import Any, Collection, Dict, List, Mapping, Optional

from .base import (
    JsonMap,
    TokenGuardedStore,
    TokenMutationGuard,
    _canonical_json_map,
    _dict_from_data,
    _nested_list_from_data,
    _require_non_null_string,
)

SpaceId = str


@dataclass(frozen=True)
class SpaceRelationType:
    """Defines the types of relations that can exist between spaces."""

    name: str  # e.g. "adjacent_to", "contains_space", "intersects_with", etc.
    is_symmetric: bool = (
        False  # Whether the relation is symmetric (e.g. "adjacent_to" is
        # symmetric, "contains_space" is not)
    )
    is_antisymmetric: bool = (
        False  # Whether the relation is antisymmetric (e.g. "contains_space"
        # is antisymmetric, "adjacent_to" is not)
    )
    is_transitive: bool = (
        False  # Whether the relation is transitive (e.g. "contains_space" is
        # transitive, "adjacent_to" is not)
    )
    is_reflexive: bool = (
        False  # Whether the relation is reflexive (e.g. "contains_space" is
        # reflexive, "adjacent_to" is not)
    )


SPACE_RELATION_TYPES: Dict[str, SpaceRelationType] = {
    "adjacent_to": SpaceRelationType(
        name="adjacent_to",
        is_symmetric=True,
        is_antisymmetric=False,
        is_transitive=False,
        is_reflexive=False,
    ),
    "contains_space": SpaceRelationType(
        name="contains_space",
        is_transitive=True,
        is_reflexive=False,
        is_antisymmetric=True,
    ),  # Convention: Self-reflexivity is not allowed for "contains_space"
    # to avoid paradoxes and maintain a clear hierarchy of spaces.
    "intersects_with": SpaceRelationType(
        name="intersects_with",
        is_symmetric=True,
        is_antisymmetric=False,
        is_transitive=False,
        is_reflexive=False,
    ),
}


@dataclass(frozen=True)
class SpaceRelation:
    """Represents a relation between two spaces.

    Examples:
    - adjacency ("adjacent_to")
    - containment / hierarchy ("contains_space")
    - intersection ("intersects_with")

    Warning:
    This class manages only space-to-space relations.
    Object-to-space memberships are handled through SpaceObjectMembership
    and SpaceObjectGraph in spaces.py.
    """

    source_space_id: SpaceId
    target_space_id: SpaceId
    relation_type: str  # e.g. "adjacent_to", "contains", etc.
    metadata: JsonMap = field(default_factory=dict)

    def canonicalize(self) -> SpaceRelation:
        """Return a canonicalized version of the relation, where symmetric
        relations are ordered by space IDs."""
        relation_def = SPACE_RELATION_TYPES.get(self.relation_type)
        if relation_def is None:
            return self  # If the relation type is unknown, return as is
            # without canonicalization
        if relation_def.is_symmetric and self.source_space_id > self.target_space_id:
            return SpaceRelation(
                source_space_id=self.target_space_id,
                target_space_id=self.source_space_id,
                relation_type=self.relation_type,
                metadata=dict(self.metadata),
            )
        return self

    def to_dict(self) -> JsonMap:
        """Convert the SpaceRelation instance to a dictionary representation."""
        return {
            "source_space_id": self.source_space_id,
            "target_space_id": self.target_space_id,
            "relation_type": self.relation_type,
            "metadata": _canonical_json_map(self.metadata),
        }

    def __deepcopy__(self, memo: dict) -> "SpaceRelation":
        """Optimised deep copy: immutable str fields are shared; only
        the mutable metadata dict is deep-copied."""
        cls = self.__class__
        new_obj: SpaceRelation = cls.__new__(cls)
        memo[id(self)] = new_obj
        for f in dataclasses.fields(self):
            object.__setattr__(
                new_obj,
                f.name,
                copy.deepcopy(getattr(self, f.name), memo),
            )
        return new_obj

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpaceRelation":
        """Create a SpaceRelation instance from a dictionary representation."""
        return cls(
            source_space_id=_require_non_null_string(data, "source_space_id"),
            target_space_id=_require_non_null_string(data, "target_space_id"),
            relation_type=_require_non_null_string(data, "relation_type"),
            metadata=_dict_from_data(data, "metadata"),
        )


def space_relation_key(relation: SpaceRelation) -> tuple[SpaceId, SpaceId, str]:
    """What identifies a relation: ``(source, target, relation type)``.

    Two relations with one key are the same relation, whatever their
    metadata; a symmetric relation has one key once canonicalized.
    """
    return (
        relation.source_space_id,
        relation.target_space_id,
        relation.relation_type,
    )


def checked_space_relation(
    relation: SpaceRelation,
    known_keys: Collection[tuple[SpaceId, SpaceId, str]],
) -> SpaceRelation:
    """Return *relation* in canonical form after enforcing the type rules.

    The single implementation of the rules of a space relation graph, shared
    by its constructor, ``add_relation`` and the objective transition (F-38,
    F-40): the relation type must be known, a self-relation needs a reflexive
    type, and an antisymmetric relation may not coexist with its inverse.
    *known_keys* holds the keys of the relations it must coexist with. A
    duplicate is not an error here: the caller decides.

    Raises:
        ValueError: If one of the rules is violated.
    """
    normalized_relation = relation.canonicalize()
    relation_def = SPACE_RELATION_TYPES.get(normalized_relation.relation_type)

    if relation_def is None:
        raise ValueError(f"Unknown relation type: {normalized_relation.relation_type}")

    # Enforce self-reflexivity rules based on the relation definition
    if (
        not relation_def.is_reflexive
        and normalized_relation.source_space_id == normalized_relation.target_space_id
    ):
        raise ValueError(
            f"Relation of type '{normalized_relation.relation_type}' is not"
            " reflexive. Self-relations are not allowed for this relation"
            " type."
        )

    if relation_def.is_antisymmetric:
        inverse_key = (
            normalized_relation.target_space_id,
            normalized_relation.source_space_id,
            normalized_relation.relation_type,
        )
        if (
            normalized_relation.source_space_id != normalized_relation.target_space_id
            and inverse_key in known_keys
        ):
            raise ValueError(
                f"Cannot add relation '{normalized_relation.relation_type}'"
                f" from '{normalized_relation.source_space_id}' to"
                f" '{normalized_relation.target_space_id}' because it would"
                " violate antisymmetry with an existing inverse relation."
            )
    return normalized_relation


@dataclass
class SpaceRelationGraph(TokenGuardedStore):
    """Represents a graph of space-to-space relations.

    A world guards its graph: under authority mode, the mutating methods need
    the authority token and ``relations`` refuses direct edits (see
    ``TokenGuardedStore``).

    Warning:
    This class manages only relations between spaces.
    Object-to-space memberships are handled separately through
    SpaceObjectMembership and SpaceObjectGraph in spaces.py.

    This separation keeps the model clearer and allows flexible
    extension of relation types between spaces.
    """

    relations: List[SpaceRelation] = field(default_factory=list)
    _relation_keys: set[tuple[SpaceId, SpaceId, str]] = field(
        default_factory=set,
        init=False,
        repr=False,
    )
    # Derived lookup state, rebuilt from ``relations``; never serialized.
    _outgoing: Dict[SpaceId, List[SpaceRelation]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _incoming: Dict[SpaceId, List[SpaceRelation]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _indexed_relations: Optional[List[SpaceRelation]] = field(
        default=None, init=False, repr=False, compare=False
    )
    _indexed_count: int = field(default=-1, init=False, repr=False, compare=False)

    _GUARDED_CONTAINERS = ("relations",)

    def __post_init__(self) -> None:
        # Same rules as ``add_relation`` (``_checked_relation``), applied in
        # input order: an antisymmetric pair is refused at its second member.
        # Duplicates collapse onto one key, the first occurrence winning, as
        # ``add_relation`` ignores a relation it already holds.
        unique_relations: Dict[tuple[SpaceId, SpaceId, str], SpaceRelation] = {}
        for relation in self.relations:
            normalized_relation = self._checked_relation(relation, unique_relations)
            unique_relations.setdefault(
                self._relation_key(normalized_relation), normalized_relation
            )
        self.relations = [unique_relations[key] for key in sorted(unique_relations)]
        self._rebuild_index()

    @staticmethod
    def _checked_relation(
        relation: SpaceRelation,
        known_keys: Collection[tuple[SpaceId, SpaceId, str]],
    ) -> SpaceRelation:
        """The rules of :func:`checked_space_relation`, for this graph."""
        return checked_space_relation(relation, known_keys)

    @staticmethod
    def _relation_key(
        relation: SpaceRelation,
    ) -> tuple[SpaceId, SpaceId, str]:
        return space_relation_key(relation)

    # --- Lookup index -------------------------------------------------------
    #
    # Queries by source or target are the hot path of every traversal, and a
    # scan of ``relations`` per query makes a traversal O(nodes x relations).
    # The index answers them in O(degree). ``relations`` stays a public list,
    # so the index records which list object and length it was built from and
    # rebuilds itself when either changed behind its back.

    def _rebuild_index(self) -> None:
        # A list edited directly may no longer be in canonical order: restore
        # it, since sorted insertion and the per-space lists both rely on it.
        # list.sort, not self.relations.sort: restoring the order is not an
        # edit, and a guarded list would refuse it during a plain query.
        list.sort(self.relations, key=self._relation_key)
        outgoing: Dict[SpaceId, List[SpaceRelation]] = {}
        incoming: Dict[SpaceId, List[SpaceRelation]] = {}
        for relation in self.relations:
            outgoing.setdefault(relation.source_space_id, []).append(relation)
            incoming.setdefault(relation.target_space_id, []).append(relation)
        self._outgoing = outgoing
        self._incoming = incoming
        self._relation_keys = {self._relation_key(r) for r in self.relations}
        self._mark_index_current()

    def _mark_index_current(self) -> None:
        self._indexed_relations = self.relations
        self._indexed_count = len(self.relations)

    def set_mutation_guard(self, guard: Optional[TokenMutationGuard]) -> None:
        """Attach or detach the owner's guard, keeping the index current.

        Wrapping replaces the ``relations`` list object, which the index
        would otherwise read as an edit made behind its back.
        """
        self._ensure_index()
        super().set_mutation_guard(guard)
        self._mark_index_current()

    def _ensure_index(self) -> None:
        if self._indexed_relations is not self.relations or self._indexed_count != len(
            self.relations
        ):
            self._rebuild_index()

    def has_relation(
        self,
        source_space_id: SpaceId,
        target_space_id: SpaceId,
        relation_type: str,
    ) -> bool:
        """Return True if the relation exists.

        Symmetric relation types match in either direction, since they are
        stored in canonical form.
        """
        self._ensure_index()
        canonical = SpaceRelation(
            source_space_id=source_space_id,
            target_space_id=target_space_id,
            relation_type=relation_type,
        ).canonicalize()
        return self._relation_key(canonical) in self._relation_keys

    def add_relation(
        self,
        relation: SpaceRelation,
        authority_token: Optional[str] = None,
    ) -> None:
        """Add a relation between two spaces.

        No duplicate relations are allowed (same source, target, and relation type).
        Symmetric relations are automatically canonicalized to ensure a consistent representation.
        Antisymmetric relations are not automatically canonicalized, as direction matters.
        Self-relations are not allowed for non-reflexive relation types.
        """
        self._assert_mutation_allowed(authority_token)
        self._ensure_index()
        normalized_relation = self._checked_relation(relation, self._relation_keys)
        relation_key = self._relation_key(normalized_relation)

        # Check for duplicates based on the canonicalized relation
        if relation_key in self._relation_keys:
            return

        # Sorted insertion keeps ``relations`` and both index lists ordered
        # without re-sorting (and re-keying) the whole list on every add.
        index = bisect.bisect_right(
            self.relations, relation_key, key=self._relation_key
        )
        list.insert(self.relations, index, normalized_relation)
        bisect.insort(
            self._outgoing.setdefault(normalized_relation.source_space_id, []),
            normalized_relation,
            key=self._relation_key,
        )
        bisect.insort(
            self._incoming.setdefault(normalized_relation.target_space_id, []),
            normalized_relation,
            key=self._relation_key,
        )
        self._relation_keys.add(relation_key)
        self._mark_index_current()

    def remove_relation(
        self,
        source_space_id: SpaceId,
        target_space_id: SpaceId,
        relation_type: str,
        authority_token: Optional[str] = None,
    ) -> None:
        """Remove a relation between two spaces."""
        self._assert_mutation_allowed(authority_token)
        if not self.has_relation(source_space_id, target_space_id, relation_type):
            return
        relation_key = self._relation_key(
            SpaceRelation(
                source_space_id=source_space_id,
                target_space_id=target_space_id,
                relation_type=relation_type,
            ).canonicalize()
        )

        remaining = [r for r in self.relations if self._relation_key(r) != relation_key]
        list.__setitem__(self.relations, slice(None), remaining)
        for index, space_id in (
            (self._outgoing, relation_key[0]),
            (self._incoming, relation_key[1]),
        ):
            remaining = [
                r
                for r in index.get(space_id, [])
                if self._relation_key(r) != relation_key
            ]
            if remaining:
                index[space_id] = remaining
            else:
                index.pop(space_id, None)
        self._relation_keys.discard(relation_key)
        self._mark_index_current()

    def relations_from(
        self,
        space_id: SpaceId,
        relation_type: Optional[str] = None,
    ) -> List[SpaceRelation]:
        """Get all relations originating from a given space."""
        self._ensure_index()
        return [
            r
            for r in self._outgoing.get(space_id, ())
            if relation_type is None or r.relation_type == relation_type
        ]

    def relations_to(
        self,
        space_id: SpaceId,
        relation_type: Optional[str] = None,
    ) -> List[SpaceRelation]:
        """Get all relations targeting a given space."""
        self._ensure_index()
        return [
            r
            for r in self._incoming.get(space_id, ())
            if relation_type is None or r.relation_type == relation_type
        ]

    def children_of(self, space_id: SpaceId) -> List[SpaceId]:
        """Get all "contains_space" relations where the given space is the target.
        Convention : "contains_space" relations indicate that the source space
        contains the target space.
        If SRC contains TGT :
         then SRC is the parent
         and TGT is the child."""
        return sorted(
            relation.target_space_id
            for relation in self.relations_from(
                space_id, relation_type="contains_space"
            )
        )

    def parents_of(self, space_id: SpaceId) -> List[SpaceId]:
        """Get all "contains_space" relations where the given space is the source.
        Convention : "contains_space" relations indicate that the source space
        contains the target space.
        If SRC contains TGT :
         then SRC is the parent
         and TGT is the child."""
        return sorted(
            relation.source_space_id
            for relation in self.relations_to(space_id, relation_type="contains_space")
        )

    def neighbors_of(self, space_id: SpaceId) -> List[SpaceId]:
        """Get all spaces that are adjacent to the given space.
        Convention : "adjacent_to" relations indicate that the source space
        is adjacent to the target space.
        """
        outgoing_neighbors = {
            relation.target_space_id
            for relation in self.relations_from(space_id, relation_type="adjacent_to")
        }
        incoming_neighbors = {
            relation.source_space_id
            for relation in self.relations_to(space_id, relation_type="adjacent_to")
        }
        return sorted(outgoing_neighbors.union(incoming_neighbors))

    def intersects_with(self, space_id: SpaceId) -> List[SpaceId]:
        """Get all spaces that intersect with the given space.
        Convention : "intersects_with" relations indicate that the source space
        intersects with the target space.
        """
        outgoing_intersections = {
            relation.target_space_id
            for relation in self.relations_from(
                space_id, relation_type="intersects_with"
            )
        }
        incoming_intersections = {
            relation.source_space_id
            for relation in self.relations_to(space_id, relation_type="intersects_with")
        }
        return sorted(outgoing_intersections.union(incoming_intersections))

    def to_dict(self) -> JsonMap:
        """Convert the SpaceRelationGraph to a canonical dictionary representation."""
        return {
            "relations": [r.to_dict() for r in self.relations],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpaceRelationGraph":
        """Reconstruct a SpaceRelationGraph from a canonical dictionary representation."""
        graph = cls()
        for relation_data in _nested_list_from_data(data, "relations"):
            graph.add_relation(SpaceRelation.from_dict(relation_data))
        return graph
