"""ShapelySpatialBackend: Shapely-backed implementation of SpatialBackend.

The backend is the only object foundations code needs to receive: it builds
:class:`~ometeotl_adapters.spatial_shapely.shapely_geometry.ShapelyGeometry`
values and an index; foundations never import this module.

Policies, decided once here:

- **Points in 3-D.** ``make_point_3d`` keeps the Z coordinate (it is serialised
  and round-tripped) but every predicate, ``distance``, ``bounds`` and
  ``centroid`` is 2-D: two points that differ only by Z intersect, and a
  buffer of a 3-D point is a 2-D polygon.
- **Polygons** are built from an exterior ring only; the ring is closed when it
  is not, and a ring that Shapely finds invalid (self-intersecting, collapsed,
  fewer than 3 distinct vertices) is refused. The vertex order is kept.
- **Buffers.** The distance is finite. ``0`` returns the geometry itself, a
  positive distance grows it with round corners, a negative one shrinks it
  (erosion). A geometry that disappears (a point or a line has no interior to
  erode; a polygon eroded beyond its inner radius) is refused rather than
  returned empty, and so is a buffer that would reach beyond the ordinate
  limit. Eroding a dumbbell can leave a ``MultiPolygon``.
- **Magnitudes.** Every ordinate is within ``+/-MAX_ABS_ORDINATE`` (see
  ``_support``): beyond it GEOS overflows. The check sits where numbers enter
  (factories here, ``from_dict``, ``BoundingBox`` operands, index bounds) and
  again on every ``ShapelyGeometry``.
- **Bounding boxes** are the exact geometry of the box: a ``Polygon``, or a
  ``LineString`` / ``Point`` when the box has no extent on one / both axes.
"""

from __future__ import annotations

from dataclasses import astuple, dataclass
from typing import List, Tuple

from shapely.geometry import Point, Polygon  # type: ignore[import-untyped]

from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D, Coordinate3D
from ometeotl_foundations.spatial.geometry import Geometry

from ._support import (
    MAX_ABS_ORDINATE,
    finite_float,
    geos_errors_as_value_error,
    ordinate_float,
)
from .shapely_geometry import ShapelyGeometry
from .shapely_index import ShapelySpatialIndex

MAX_BUFFER_QUAD_SEGS = 1024
"""Largest ``buffer_quad_segs``: 1024 is 4096 vertices per circle, far finer than
any use needs, and keeps a buffer's size bounded (an unbounded value would build
a geometry of billions of vertices from one integer)."""


def _xy(coord: object, name: str) -> Tuple[float, float]:
    if not isinstance(coord, Coordinate2D):
        raise TypeError(f"{name} must be a Coordinate2D, got {type(coord).__name__}")
    return ordinate_float(coord.x, f"{name}.x"), ordinate_float(coord.y, f"{name}.y")


@dataclass(frozen=True)
class ShapelySpatialBackend:
    """Factory of Shapely-backed geometries and spatial indexes.

    Attributes:
        buffer_quad_segs: Line segments per quarter circle in a buffered
            corner (Shapely's ``quad_segs``), from 1 to
            :data:`MAX_BUFFER_QUAD_SEGS`. More segments approximate a circle
            better and make bigger geometries. Part of the backend rather
            than of each call because the foundations protocol has no room
            for it.
    """

    buffer_quad_segs: int = 16

    def __post_init__(self) -> None:
        segments = self.buffer_quad_segs
        if isinstance(segments, bool) or not isinstance(segments, int):
            raise TypeError(
                f"buffer_quad_segs must be an int, got {type(segments).__name__}"
            )
        if not 1 <= segments <= MAX_BUFFER_QUAD_SEGS:
            raise ValueError(
                f"buffer_quad_segs must be between 1 and {MAX_BUFFER_QUAD_SEGS}, "
                f"got {segments}"
            )

    def make_point(self, coord: Coordinate2D) -> ShapelyGeometry:
        """Create a point geometry from a 2-D coordinate.

        Raises:
            TypeError: If *coord* is not a ``Coordinate2D``.
            ValueError: If a coordinate is NaN, infinite or beyond the ordinate
                limit.
        """
        return ShapelyGeometry(Point(*_xy(coord, "coord")))

    def make_point_3d(self, coord: Coordinate3D) -> ShapelyGeometry:
        """Create a point geometry that keeps its Z coordinate.

        Z is stored and serialised, but every predicate is 2-D and ignores it.

        Raises:
            TypeError: If *coord* is not a ``Coordinate3D``.
            ValueError: If a coordinate is NaN, infinite or beyond the ordinate
                limit.
        """
        if not isinstance(coord, Coordinate3D):
            raise TypeError(f"coord must be a Coordinate3D, got {type(coord).__name__}")
        return ShapelyGeometry(
            Point(
                ordinate_float(coord.x, "coord.x"),
                ordinate_float(coord.y, "coord.y"),
                ordinate_float(coord.z, "coord.z"),
            )
        )

    def make_polygon(self, exterior: List[Coordinate2D]) -> ShapelyGeometry:
        """Create a polygon from an exterior ring of 2-D coordinates.

        The ring is closed here when it is not (a closing vertex equal to the
        first is accepted and not duplicated). The vertex order is kept.

        Raises:
            TypeError: If an item is not a ``Coordinate2D``.
            ValueError: If a coordinate is NaN, infinite or beyond the ordinate
                limit, the ring has fewer than 3 distinct vertices, or it is
                invalid (self-intersecting, collapsed to a line).
        """
        ring = [
            _xy(coord, f"exterior[{index}]") for index, coord in enumerate(exterior)
        ]
        if len(ring) > 1 and ring[0] == ring[-1]:
            ring.pop()
        if len(ring) < 3:
            raise ValueError("a polygon needs at least 3 distinct vertices")
        with geos_errors_as_value_error("make_polygon"):
            return ShapelyGeometry(Polygon(ring))

    def make_buffer(self, geom: Geometry, distance: float) -> ShapelyGeometry:
        """Return *geom* grown by *distance* (shrunk when negative).

        *geom* is a ``ShapelyGeometry`` or a ``BoundingBox`` (converted
        exactly). A distance of ``0`` returns the geometry itself. The Z
        coordinate of a 3-D point is dropped by the buffer.

        Raises:
            TypeError: If *geom* is neither of the two, or *distance* is no
                number.
            ValueError: If *distance* is NaN or infinite, the buffer would
                reach beyond the ordinate limit (``|ordinate| + |distance|``
                above ``MAX_ABS_ORDINATE``), or nothing is left of the
                geometry.
        """
        source = ShapelyGeometry.from_geometry(geom)
        offset = finite_float(distance, "distance")
        if offset == 0.0:
            return source
        farthest = max(abs(ordinate) for ordinate in astuple(source.bounds))
        if farthest + abs(offset) > MAX_ABS_ORDINATE:
            raise ValueError(
                f"a buffer of {offset} reaches beyond +/-{MAX_ABS_ORDINATE:g}"
            )
        with geos_errors_as_value_error("make_buffer"):
            buffered = source.shape.buffer(offset, quad_segs=self.buffer_quad_segs)
        if buffered.is_empty:
            raise ValueError(f"a buffer of {offset} leaves nothing of the geometry")
        return ShapelyGeometry(buffered)

    def make_bounding_box(
        self,
        min_x: float,
        min_y: float,
        max_x: float,
        max_y: float,
    ) -> ShapelyGeometry:
        """Create the exact geometry of an axis-aligned box.

        A ``Polygon``, or a ``LineString`` / ``Point`` when the box has no
        extent on one / both axes: the representation on which every
        predicate equals ``BoundingBox``'s, degenerate boxes included.

        Raises:
            TypeError: If a bound is no number.
            ValueError: If a bound is NaN, infinite or beyond the ordinate
                limit, or ``min > max``.
        """
        return ShapelyGeometry.from_bounds(
            BoundingBox(
                ordinate_float(min_x, "min_x"),
                ordinate_float(min_y, "min_y"),
                ordinate_float(max_x, "max_x"),
                ordinate_float(max_y, "max_y"),
            )
        )

    def make_index(self) -> ShapelySpatialIndex:
        """Create an empty spatial index."""
        return ShapelySpatialIndex()
