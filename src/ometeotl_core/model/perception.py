"""
This module defines Perception and its constituent perceived elements.

A Perception is an actor-specific, partial, and potentially distorted
representation of a World or Space. It is the epistemic layer through
which actors reason and decide (specs A-9, A-10, F-5, F-14).

Each perceived element carries:
- a deep copy of the source data (insulated from world mutations);
- an epistemic status quantifying the actor's degree of confidence:
    "certain"    — directly observed, no uncertainty;
    "believed"   — inferred or remembered, probably true;
    "hypothesis" — speculative, may or may not hold;
    "projected"  — anticipated based on a model but not observed;
    "error"      — identified as incorrect (diagnosed hallucination).
- a noise_metadata dict documenting any distortion applied by a Sensor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Union

from .base import (
    SUPPORTED_SCHEMA_VERSION,
    JsonMap,
    ObjectId,
    _canonical_json_map,
    _dict_from_data,
    _nested_list_from_data,
    _nested_mapping_from_data,
    _require_id_keyed,
    _require_matching_id,
    _require_non_null_mapping,
    _require_non_null_string,
    _require_payload_strings,
    _str_from_data,
    _validate_schema_version,
)
from .space_relations import SpaceRelation
from .spaces import Space, SpaceObjectMembership

SpaceId = str

VALID_EPISTEMIC_STATUSES: frozenset = frozenset(
    {"certain", "believed", "hypothesis", "projected", "error"}
)


def _validate_epistemic_status(status: str) -> None:
    if status not in VALID_EPISTEMIC_STATUSES:
        raise ValueError(
            f"Invalid epistemic status: '{status}'. "
            f"Must be one of {sorted(VALID_EPISTEMIC_STATUSES)}."
        )


# ---------------------------------------------------------------------------
# Perceived element wrappers
# ---------------------------------------------------------------------------


@dataclass
class PerceivedSpace:
    """A copy of a Space as perceived by a given actor through a Sensor.

    The space value is a deep copy; changes to the world do not propagate
    here after sensing.
    """

    space: Space
    epistemic_status: str = "certain"
    noise_metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, (), ("epistemic_status",))
        _validate_epistemic_status(self.epistemic_status)

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the perceived space."""
        return {
            "space": self.space.to_dict(),
            "epistemic_status": self.epistemic_status,
            "noise_metadata": _canonical_json_map(self.noise_metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PerceivedSpace":
        """Reconstruct a PerceivedSpace from its canonical representation."""
        return cls(
            space=Space.from_dict(_require_non_null_mapping(data, "space")),
            epistemic_status=_str_from_data(data, "epistemic_status", "certain"),
            noise_metadata=_dict_from_data(data, "noise_metadata"),
        )


@dataclass
class PerceivedMembership:
    """A copy of a SpaceObjectMembership as perceived by a given actor."""

    membership: SpaceObjectMembership
    epistemic_status: str = "certain"
    noise_metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, (), ("epistemic_status",))
        _validate_epistemic_status(self.epistemic_status)

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the perceived membership."""
        return {
            "membership": self.membership.to_dict(),
            "epistemic_status": self.epistemic_status,
            "noise_metadata": _canonical_json_map(self.noise_metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PerceivedMembership":
        """Reconstruct a PerceivedMembership from its canonical representation."""
        return cls(
            membership=SpaceObjectMembership.from_dict(
                _require_non_null_mapping(data, "membership")
            ),
            epistemic_status=_str_from_data(data, "epistemic_status", "certain"),
            noise_metadata=_dict_from_data(data, "noise_metadata"),
        )


@dataclass
class PerceivedRelation:
    """A copy of a SpaceRelation as perceived by a given actor."""

    relation: SpaceRelation
    epistemic_status: str = "certain"
    noise_metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, (), ("epistemic_status",))
        _validate_epistemic_status(self.epistemic_status)

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the perceived relation."""
        return {
            "relation": self.relation.to_dict(),
            "epistemic_status": self.epistemic_status,
            "noise_metadata": _canonical_json_map(self.noise_metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PerceivedRelation":
        """Reconstruct a PerceivedRelation from its canonical representation."""
        return cls(
            relation=SpaceRelation.from_dict(
                _require_non_null_mapping(data, "relation")
            ),
            epistemic_status=_str_from_data(data, "epistemic_status", "certain"),
            noise_metadata=_dict_from_data(data, "noise_metadata"),
        )


@dataclass
class PerceivedComponentLink:
    """A perceived composition relation linking a composite actor to a component.

    This represents a perceived link in the ontological composite actor hierarchy.
    The epistemic status reflects how certain the perceiving actor is about
    the composition relation itself.
    """

    link_id: str
    composite_id: ObjectId
    component_id: ObjectId
    epistemic_status: str = "certain"
    noise_metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(
            self, ("link_id", "composite_id", "component_id"), ("epistemic_status",)
        )
        _validate_epistemic_status(self.epistemic_status)

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the perceived component link."""
        return {
            "link_id": self.link_id,
            "composite_id": self.composite_id,
            "component_id": self.component_id,
            "epistemic_status": self.epistemic_status,
            "noise_metadata": _canonical_json_map(self.noise_metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PerceivedComponentLink":
        """Reconstruct a PerceivedComponentLink from its canonical representation."""
        return cls(
            link_id=_require_non_null_string(data, "link_id"),
            composite_id=_require_non_null_string(data, "composite_id"),
            component_id=_require_non_null_string(data, "component_id"),
            epistemic_status=_str_from_data(data, "epistemic_status", "certain"),
            noise_metadata=_dict_from_data(data, "noise_metadata"),
        )


# ---------------------------------------------------------------------------
# Stable sort keys for perceived-element collections
# ---------------------------------------------------------------------------


def _sort_key_perceived_membership(pm: "PerceivedMembership") -> tuple[str, str, str]:
    return (pm.membership.space_id, pm.membership.object_id, pm.membership.role)


def _sort_key_perceived_relation(pr: "PerceivedRelation") -> tuple[str, str, str]:
    return (
        pr.relation.source_space_id,
        pr.relation.target_space_id,
        pr.relation.relation_type,
    )


def _sort_key_perceived_component_link(
    pcl: "PerceivedComponentLink",
) -> tuple[str, str, str]:
    return (pcl.composite_id, pcl.component_id, pcl.link_id)


# ---------------------------------------------------------------------------
# Perception
# ---------------------------------------------------------------------------


@dataclass
class Perception:
    """Actor-specific partial representation of a World or Space.

    A Perception is built by a Sensor from a World instance. It contains
    only the subset of world elements the sensor chose to copy, and each
    element may be distorted by noise rules. The epistemic status of each
    element records the actor's degree of confidence in that element.

    Core specs: A-9 (partial perception), A-10 (reality/perception
    dissociation), A-11 (manipulability), F-5 (LLM view), F-14 (epistemic
    validation).
    """

    id: str
    actor_id: ObjectId
    source_id: ObjectId  # ID of the world or space this perception is derived from
    schema_version: str = SUPPORTED_SCHEMA_VERSION
    timestamp: Optional[Union[int, float, str]] = None
    perceived_spaces: Dict[SpaceId, PerceivedSpace] = field(default_factory=dict)
    perceived_memberships: List[PerceivedMembership] = field(default_factory=list)
    perceived_relations: List[PerceivedRelation] = field(default_factory=list)
    perceived_component_links: List[PerceivedComponentLink] = field(
        default_factory=list
    )
    context: JsonMap = field(default_factory=dict)
    provenance: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, ("id", "actor_id", "source_id"))
        if self.timestamp is not None and not isinstance(
            self.timestamp, (int, float, str)
        ):
            raise TypeError(
                f"timestamp must be int, float, or str, got {type(self.timestamp).__name__}"
            )
        # Current like every model object (F-8): readable versions migrate.
        self.schema_version = _validate_schema_version(self.schema_version)
        # The same rule from_dict enforces: a perception built here must
        # re-import. Entries added later are the producer's to key correctly.
        _require_id_keyed(
            self.perceived_spaces,
            PerceivedSpace,
            "Perception perceived space",
            id_of=lambda perceived: getattr(perceived.space, "id", None),
        )

    # --- Query API ----------------------------------------------------------

    def get_perceived_space(self, space_id: SpaceId) -> Optional[PerceivedSpace]:
        """Return the perceived version of a space, or None if not perceived."""
        return self.perceived_spaces.get(space_id)

    def memberships_for_object(self, object_id: ObjectId) -> List[PerceivedMembership]:
        """Return all perceived memberships associated with a given object ID."""
        return [
            pm
            for pm in self.perceived_memberships
            if pm.membership.object_id == object_id
        ]

    def memberships_in_space(self, space_id: SpaceId) -> List[PerceivedMembership]:
        """Return all perceived memberships whose space is the given space ID."""
        return [
            pm
            for pm in self.perceived_memberships
            if pm.membership.space_id == space_id
        ]

    def relations_for_space(self, space_id: SpaceId) -> List[PerceivedRelation]:
        """Return all perceived relations involving the given space ID."""
        return [
            pr
            for pr in self.perceived_relations
            if (
                pr.relation.source_space_id == space_id
                or pr.relation.target_space_id == space_id
            )
        ]

    def component_links_for_composite(
        self, composite_id: ObjectId
    ) -> List[PerceivedComponentLink]:
        """Return all perceived component links originating from a composite actor."""
        return [
            pcl
            for pcl in self.perceived_component_links
            if pcl.composite_id == composite_id
        ]

    def composite_for_component(
        self, component_id: ObjectId
    ) -> List[PerceivedComponentLink]:
        """Return all perceived component links where a component is linked."""
        return [
            pcl
            for pcl in self.perceived_component_links
            if pcl.component_id == component_id
        ]

    # --- Serialization ------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the perception (satisfies F-1, F-2, F-3)."""
        return {
            "id": self.id,
            "object_type": "perception",
            "schema_version": self.schema_version,
            "actor_id": self.actor_id,
            "source_id": self.source_id,
            "timestamp": self.timestamp,
            "perceived_spaces": {
                space_id: ps.to_dict()
                for space_id, ps in sorted(self.perceived_spaces.items())
            },
            "perceived_memberships": [
                pm.to_dict()
                for pm in sorted(
                    self.perceived_memberships, key=_sort_key_perceived_membership
                )
            ],
            "perceived_relations": [
                pr.to_dict()
                for pr in sorted(
                    self.perceived_relations, key=_sort_key_perceived_relation
                )
            ],
            "perceived_component_links": [
                pcl.to_dict()
                for pcl in sorted(
                    self.perceived_component_links,
                    key=_sort_key_perceived_component_link,
                )
            ],
            "context": _canonical_json_map(self.context),
            "provenance": _canonical_json_map(self.provenance),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Perception":
        """Reconstruct a Perception from its canonical dictionary representation."""
        perceived_spaces: Dict[SpaceId, PerceivedSpace] = {}
        for space_id, ps_data in _nested_mapping_from_data(
            data, "perceived_spaces"
        ).items():
            perceived_space = PerceivedSpace.from_dict(ps_data)
            _require_matching_id(
                space_id, perceived_space.space.id, "Perception perceived space"
            )
            perceived_spaces[perceived_space.space.id] = perceived_space
        return Perception(
            id=_require_non_null_string(data, "id"),
            actor_id=_require_non_null_string(data, "actor_id"),
            source_id=_require_non_null_string(data, "source_id"),
            schema_version=_validate_schema_version(data.get("schema_version")),
            timestamp=data.get("timestamp"),
            perceived_spaces=perceived_spaces,
            perceived_memberships=[
                PerceivedMembership.from_dict(pm_data)
                for pm_data in _nested_list_from_data(data, "perceived_memberships")
            ],
            perceived_relations=[
                PerceivedRelation.from_dict(pr_data)
                for pr_data in _nested_list_from_data(data, "perceived_relations")
            ],
            perceived_component_links=[
                PerceivedComponentLink.from_dict(pcl_data)
                for pcl_data in _nested_list_from_data(
                    data, "perceived_component_links"
                )
            ],
            context=_dict_from_data(data, "context"),
            provenance=_dict_from_data(data, "provenance"),
        )

    def to_llm_view(self) -> JsonMap:
        """Return an LLM-oriented view of this perception."""
        from ometeotl_core.io.llm_export import LLMViewBuilder, LLMViewContext

        builder = LLMViewBuilder()
        return builder.perception_view(self, context=LLMViewContext())
