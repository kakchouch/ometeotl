"""SpatialExtent: geometric position of an object within a reference space.

SpatialExtent[G] records where a non-space object (actor, resource, etc.)
is located within a named coordinate frame.  It is intentionally distinct
from GeometricSpace[G]:

- GeometricSpace describes what shape a *space* IS.
- SpatialExtent describes where an *object* IS within a space.

The ``space_id`` is a loose reference (by ObjectId string) to the
GeometricSpace that defines the coordinate frame.  This keeps SpatialExtent
lightweight and avoids a hard dependency on the GeometricSpace collection.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Generic, Mapping, TypeVar

from ometeotl_core.model.base import (
    JsonMap,
    ObjectId,
    _canonical_json_map,
    _dict_from_data,
    _require_mapping_payload,
    _required_field,
    _required_string,
)

from .coordinate_system import CARTESIAN_2D, CoordinateSystem

G = TypeVar("G")


@dataclass(frozen=True)
class SpatialExtent(Generic[G]):
    """Geometric footprint or position of an object within a reference space.

    Attributes:
        space_id: Identifier of the coordinate-frame space (a loose
            reference to a GeometricSpace by ID).
        geometry: The object's footprint / position geometry.  Must
            satisfy the
            :class:`~ometeotl_foundations.spatial.geometry.Geometry`
            protocol.
        coordinate_system: The coordinate frame of *geometry*.  Defaults
            to :data:`~ometeotl_foundations.spatial.coordinate_system.CARTESIAN_2D`.
        metadata: Arbitrary key/value annotations.
    """

    space_id: ObjectId
    geometry: G
    coordinate_system: CoordinateSystem = field(default=CARTESIAN_2D)
    metadata: JsonMap = field(default_factory=dict)

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Serialise to a plain dict.

        The ``geometry`` entry is produced by ``self.geometry.to_dict()``.
        """
        geom_serialisable: Any = self.geometry
        return {
            "space_id": self.space_id,
            "geometry": geom_serialisable.to_dict(),
            "coordinate_system": self.coordinate_system.to_dict(),
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        geometry_deserializer: Callable[[JsonMap], G],
    ) -> "SpatialExtent[G]":
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Args:
            data: The serialised representation.
            geometry_deserializer: Callable that reconstructs G from its
                ``JsonMap`` representation (e.g. ``BoundingBox.from_dict``).

        Raises:
            TypeError: If *data* or a nested payload is not a mapping.
            ValueError: If required keys are absent.
        """
        owner = "SpatialExtent.from_dict"
        payload = _require_mapping_payload(data)
        return cls(
            space_id=_required_string(payload, "space_id", owner),
            geometry=geometry_deserializer(_required_field(payload, "geometry", owner)),
            coordinate_system=CoordinateSystem.from_dict(
                _required_field(payload, "coordinate_system", owner)
            ),
            metadata=_dict_from_data(payload, "metadata"),
        )
