"""
This module defines the Space class, which represents a container-like context
of existence in the model.

A Space may represent a physical location, a virtual environment, or any other
contextual domain in which actors, resources, perceptions, and objectives can
exist and interact.

This module also defines:
- SpaceObjectMembership, for explicit object-to-space membership relations
- SpaceObjectGraph, for managing collections of spaces and object memberships

Warning:
Space-to-space relations are managed separately through the space_relations module.
"""

from __future__ import annotations

import bisect
import copy
import dataclasses
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional

from .base import (
    JsonMap,
    ObjectId,
    TokenGuardedStore,
    _base_kwargs_from_typed_payload,
    _canonical_json_map,
    _dict_from_data,
    _nested_list_from_data,
    _nested_mapping_from_data,
    _require_matching_id,
    _require_non_empty,
    _require_non_null_string,
    _str_from_data,
)
from .objects import GenericObject


@dataclass
class Space(GenericObject):
    """A space is a container for objects and relations. It can represent a
    physical location, a virtual environment, or any other context in which
    actors, resources, perceptions, and objectives can exist and interact.
    The Space class extends GenericObject to include specific attributes and
    relations relevant to spaces.
    It can be used to model various types of spaces, such as rooms, buildings,
    outdoor areas, digital platforms, or conceptual spaces.
    """

    object_type: str = "space"

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.object_type != "space":
            self.object_type = "space"
        self.attributes.setdefault("kind", "abstract")
        self.attributes.setdefault("tags", [])
        self.attributes.setdefault("dimensions", {})
        self.attributes.setdefault("validity", {})
        self.attributes.setdefault("is_abstract", False)

    @property
    def kind(self) -> str:
        """Get the kind of the space. The kind can be used to specify the nature
        or category of the space, such as 'physical', 'virtual', 'conceptual',
        etc."""
        return str(self.attributes.get("kind", "abstract"))

    @kind.setter
    def kind(self, value: str) -> None:
        """Set the kind of the space.
        The kind can be used to specify the nature or category of the space,
        such as 'physical', 'virtual', 'conceptual', etc."""
        _require_non_empty(value, "Kind cannot be empty")
        self.attributes["kind"] = str(value)

    @property
    def dimensions(self) -> JsonMap:
        """Get the dimensions of the space. Dimensions can represent
        various measurable aspects of the space,
        such as coordinates, symbolic axes, categories or other relevant
        structures describing the space.
        """
        value = self.attributes.get("dimensions", {})
        return dict(value) if isinstance(value, Mapping) else {}

    def set_dimension(self, name: str, value: Any) -> None:
        """Set a dimension for the space."""
        _require_non_empty(name, "Dimension name cannot be empty")
        dimensions = self.dimensions
        dimensions[name] = value
        self.attributes["dimensions"] = dict(sorted(dimensions.items()))

    @property
    def validity(self) -> JsonMap:
        """Get the validity period for the space."""
        value = self.attributes.get("validity", {})
        return dict(value) if isinstance(value, Mapping) else {}

    def set_validity(
        self,
        start: Optional[Any] = None,
        end: Optional[Any] = None,
    ) -> None:
        """Set the validity period for the space."""
        validity: JsonMap = {}
        if start is not None:
            validity["start"] = start
        if end is not None:
            validity["end"] = end
        self.attributes["validity"] = validity

    @property
    def is_abstract(self) -> bool:
        """Return whether this space is abstract (non-canonical).

        Abstract spaces represent conceptual groupings, strategic partitions,
        or analytical views rather than entities in the ontological world.
        They commonly host abstract composite actors that aggregate
        real-world actors.
        """
        value = self.attributes.get("is_abstract", False)
        return bool(value)

    @is_abstract.setter
    def is_abstract(self, value: bool) -> None:
        """Set whether this space is abstract."""
        self.attributes["is_abstract"] = bool(value)

    def add_member(self, object_id: ObjectId) -> None:
        """DEPRECATED: Add a member to the space."""
        raise NotImplementedError(
            "Local memberships are disabled. Membership relations should be"
            " managed through SpaceObjectGraph and SpaceObjectMembership"
            " classes"
        )

    def remove_member(self, object_id: ObjectId) -> None:
        """DEPRECATED: Remove a member from the space."""
        raise NotImplementedError(
            "Local memberships are disabled. Membership relations should be"
            " managed through SpaceObjectGraph and SpaceObjectMembership"
            " classes"
        )

    def connect_to(
        self,
        other_space_id: ObjectId,
        relation: str = "adjacent_to",
    ) -> None:
        """DEPRECATED: Create a relation from this space to another space."""
        raise NotImplementedError(
            "Local space relations are disabled. Space relations should be"
            " managed through the space_relations module"
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Space":
        """Create a Space instance from a dictionary representation."""
        return cls(**_base_kwargs_from_typed_payload(data, "space"))


@dataclass
class SpaceObjectMembership:
    """Explicit canonical relation binding a generic object to a space.
    Warning : relations between spaces are managed through the space_relations module.
    """

    object_id: ObjectId
    space_id: ObjectId
    role: str = "occupies"
    validity: JsonMap = field(default_factory=dict)
    metadata: JsonMap = field(default_factory=dict)

    def to_dict(self) -> JsonMap:
        """Convert the SpaceObjectMembership instance to a dictionary representation."""
        return {
            "object_id": self.object_id,
            "space_id": self.space_id,
            "role": self.role,
            "validity": _canonical_json_map(self.validity),
            "metadata": _canonical_json_map(self.metadata),
        }

    def __deepcopy__(self, memo: dict) -> "SpaceObjectMembership":
        """Optimised deep copy: immutable str fields are shared; mutable
        dicts are deep-copied to ensure full insulation."""
        cls = self.__class__
        new_obj: SpaceObjectMembership = cls.__new__(cls)
        memo[id(self)] = new_obj
        for f in dataclasses.fields(self):
            object.__setattr__(
                new_obj,
                f.name,
                copy.deepcopy(getattr(self, f.name), memo),
            )
        return new_obj

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpaceObjectMembership":
        """Create a SpaceObjectMembership instance from a dictionary representation."""
        return cls(
            object_id=_require_non_null_string(data, "object_id"),
            space_id=_require_non_null_string(data, "space_id"),
            role=_str_from_data(data, "role", "occupies"),
            validity=_dict_from_data(data, "validity"),
            metadata=_dict_from_data(data, "metadata"),
        )


def _membership_sort_key(
    membership: SpaceObjectMembership,
) -> tuple[ObjectId, ObjectId, str]:
    """Canonical ordering of memberships: by space, then object, then role."""
    return (membership.space_id, membership.object_id, membership.role)


@dataclass
class SpaceObjectGraph(TokenGuardedStore):
    """Minimal graph structure to represent spaces and their relations with objects.

    A world guards its graph: under authority mode, the mutating methods need
    the authority token and ``spaces`` / ``object_memberships`` refuse direct
    edits (see ``TokenGuardedStore``).
    """

    _GUARDED_CONTAINERS = ("spaces", "object_memberships")

    spaces: Dict[ObjectId, Space] = field(default_factory=dict)
    object_memberships: List[SpaceObjectMembership] = field(default_factory=list)
    _membership_keys: set[tuple[ObjectId, ObjectId, str]] = field(
        default_factory=set,
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        for space_id, space in self.spaces.items():
            _require_matching_id(space_id, space.id, "Space graph space")
        unique_memberships = {
            self._membership_key(membership): membership
            for membership in self.object_memberships
        }
        # Same order as add_object_membership keeps: bisect.insort silently
        # misplaces entries in a list sorted by any other key.
        self.object_memberships = sorted(
            unique_memberships.values(), key=_membership_sort_key
        )
        self._membership_keys = set(unique_memberships)

    @staticmethod
    def _membership_key(
        membership: SpaceObjectMembership,
    ) -> tuple[ObjectId, ObjectId, str]:
        return (
            membership.object_id,
            membership.space_id,
            membership.role,
        )

    def add_space(self, space: Space, authority_token: Optional[str] = None) -> None:
        """Add a space to the graph, ensuring no duplicate IDs."""
        self._assert_mutation_allowed(authority_token)
        if space.id in self.spaces:
            raise ValueError(f"Space with id {space.id} already exists in the graph")
        dict.__setitem__(self.spaces, space.id, space)

    def get_space(self, space_id: ObjectId) -> Optional[Space]:
        """Retrieve a space by its ID, or return None if it does not exist."""
        return self.spaces.get(space_id)

    def require_space(self, space_id: ObjectId) -> Space:
        """Return the space with *space_id*, raising if the graph has none."""
        space = self.spaces.get(space_id)
        if space is None:
            raise ValueError(f"Space with id {space_id} does not exist in the graph")
        return space

    def add_object_membership(
        self,
        object_membership: SpaceObjectMembership,
        authority_token: Optional[str] = None,
    ) -> None:
        """Add an object membership relation and update the corresponding space."""
        self._assert_mutation_allowed(authority_token)
        self.require_space(object_membership.space_id)

        membership_key = self._membership_key(object_membership)
        if membership_key in self._membership_keys:
            return

        index = bisect.bisect_right(
            self.object_memberships,
            _membership_sort_key(object_membership),
            key=_membership_sort_key,
        )
        list.insert(self.object_memberships, index, object_membership)
        self._membership_keys.add(membership_key)

    def remove_object_membership(
        self,
        object_membership: SpaceObjectMembership,
        authority_token: Optional[str] = None,
    ) -> None:
        """Remove a membership relation and update the corresponding space."""
        self._assert_mutation_allowed(authority_token)
        membership_key = self._membership_key(object_membership)
        if membership_key not in self._membership_keys:
            return

        remaining = [
            existing
            for existing in self.object_memberships
            if self._membership_key(existing) != membership_key
        ]
        list.__setitem__(self.object_memberships, slice(None), remaining)
        self._membership_keys.discard(membership_key)

    def spaces_where_object_exists(self, object_id: ObjectId) -> List[Space]:
        """Find spaces where a given object ID exists based on objectmemberships."""

        space_ids = [
            object_membership.space_id
            for object_membership in self.object_memberships
            if object_membership.object_id == object_id
        ]
        return [
            self.spaces[space_id]
            for space_id in sorted(set(space_ids))
            if space_id in self.spaces
        ]

    def shared_spaces_ids_for_objects(
        self, leftobject_id: ObjectId, rightobject_id: ObjectId
    ) -> List[ObjectId]:
        """Find shared space IDs for two given object IDs."""
        left_space_ids = {
            m.space_id for m in self.object_memberships if m.object_id == leftobject_id
        }
        right_space_ids = {
            m.space_id for m in self.object_memberships if m.object_id == rightobject_id
        }
        return sorted(left_space_ids & right_space_ids)

    def list_objects_in_space(self, space_id: ObjectId) -> List[ObjectId]:
        """List object IDs that are members of a given space ID."""
        return sorted(
            {
                object_membership.object_id
                for object_membership in self.object_memberships
                if object_membership.space_id == space_id
            }
        )

    def to_dict(self) -> JsonMap:
        """Convert the SpaceObjectGraph instance to a dictionary representation."""
        return {
            "spaces": {
                space_id: space.to_dict()
                for space_id, space in sorted(self.spaces.items())
            },
            "object_memberships": [
                object_membership.to_dict()
                for object_membership in sorted(
                    self.object_memberships,
                    key=_membership_sort_key,
                )
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SpaceObjectGraph":
        """Create a SpaceObjectGraph instance from a dictionary representation.

        Raises:
            TypeError: If the payload, or one of its nested entries, is not
                the mapping / list the canonical form requires.
        """
        graph = cls()
        for space_id, space_data in _nested_mapping_from_data(data, "spaces").items():
            space = Space.from_dict(space_data)
            _require_matching_id(space_id, space.id, "Space graph space")
            graph.add_space(space)
        for object_membership_data in _nested_list_from_data(
            data, "object_memberships"
        ):
            graph.add_object_membership(
                SpaceObjectMembership.from_dict(object_membership_data)
            )
        return graph


def build_space_object_graph(
    spaces: Iterable[Space],
    object_memberships: Iterable[SpaceObjectMembership],
) -> SpaceObjectGraph:
    """Utility function to build a SpaceObjectGraph in a single operation."""
    graph = SpaceObjectGraph()
    for space in spaces:
        graph.add_space(space)
    for membership in object_memberships:
        graph.add_object_membership(membership)
    return graph
