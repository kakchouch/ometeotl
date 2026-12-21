"""ShapelyGeometry: Shapely-backed implementation of the Geometry protocol.

``ShapelyGeometry`` wraps one Shapely geometry in an immutable value object
that agrees with :class:`~ometeotl_foundations.spatial.bounding_box.BoundingBox`
on every rectangle (degenerate ones included) and is exact on everything else
(triangles, L-shapes, buffered shapes...).

Semantics, decided once here:

- **``contains`` is closed-set containment** (DE-9IM ``covers``), like
  ``BoundingBox.contains``: a geometry lying on the boundary of this one is
  contained. Shapely's own ``contains`` is False for a point on a polygon edge,
  for a segment lying on an edge and for the end point of a line, which would
  make ``SpatialMap.ids_containing_point`` and ``derive_space_relations`` (an
  inner space sharing an edge is *contained*) disagree with ``BoundingBox``.
- **``intersects`` and ``touches`` are the DE-9IM predicates** as Shapely
  computes them; on rectangles they equal ``BoundingBox`` exactly, provided a
  degenerate rectangle is a ``Point`` or a ``LineString`` and not a flat
  polygon (see :meth:`ShapelyGeometry.from_bounds`).
- **All predicates are 2-D.** A Z coordinate is kept, serialised and
  round-tripped, but ignored by every predicate, ``distance`` and ``bounds``.
- **Mixed operands.** A :class:`BoundingBox` operand is converted exactly (a
  box is exactly representable). Any other geometry is compared by its
  ``bounds``, the convention of the foundations layer.

Invariants of every instance: a ``Point``, ``LineString``, ``Polygon`` or
``MultiPolygon``; not empty; every ordinate finite and within
``+/-MAX_ABS_ORDINATE`` (see ``_support``: beyond it GEOS overflows); valid in
the GEOS sense (no self-intersecting ring). They keep the predicates from
raising a topology error, keep ``area``, ``centroid`` and ``distance`` finite,
and keep ``bounds`` a valid ``BoundingBox``.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Optional, Set, Tuple

import shapely  # type: ignore[import-untyped]
from shapely.geometry import (  # type: ignore[import-untyped]
    LineString,
    MultiPolygon,
    Point,
    Polygon,
)
from shapely.geometry.base import BaseGeometry  # type: ignore[import-untyped]

from ometeotl_core.model.base import (
    JsonMap,
    _canonical_json,
    _nested_list_from_data,
    _require_mapping_payload,
)
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_foundations.spatial.geometry import Geometry

from ._support import (
    MAX_ABS_ORDINATE,
    finite_result,
    geos_errors_as_value_error,
    ordinate_float,
)

SHAPELY_GEOMETRY_TYPE = "shapely_geometry"
"""``"type"`` discriminator written by :meth:`ShapelyGeometry.to_dict`."""

_NON_FINITE_MESSAGE = "geometry holds a non-finite coordinate (NaN or Infinity)"
_TOO_LARGE_MESSAGE = f"geometry holds an ordinate beyond +/-{MAX_ABS_ORDINATE:g}"
_Position = Tuple[float, ...]


# ---------------------------------------------------------------------------
# Exact conversion of a BoundingBox
# ---------------------------------------------------------------------------


def _shape_from_bounds(bounds: BoundingBox) -> BaseGeometry:
    """Return the exact Shapely geometry of an axis-aligned box.

    A box with extent on both axes is a ``Polygon``; with extent on one axis
    only, a ``LineString``; with none, a ``Point``. A flat ``Polygon`` would be
    invalid, and Shapely answers ``touches``, ``contains`` and ``covers``
    wrongly for it. The polygon ring is counter-clockwise from the lower-left
    corner, so equal boxes serialise identically.

    Raises:
        ValueError: If a bound is NaN, infinite or beyond the ordinate limit.
    """
    min_x = ordinate_float(bounds.min_x, "min_x")
    min_y = ordinate_float(bounds.min_y, "min_y")
    max_x = ordinate_float(bounds.max_x, "max_x")
    max_y = ordinate_float(bounds.max_y, "max_y")
    if min_x == max_x and min_y == max_y:
        return Point(min_x, min_y)
    if min_x == max_x or min_y == max_y:
        return LineString([(min_x, min_y), (max_x, max_y)])
    return Polygon([(min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y)])


def _exact_shape(geometry: object) -> Optional[BaseGeometry]:
    """Return the exact Shapely geometry of *geometry*, or None if there is none."""
    if isinstance(geometry, ShapelyGeometry):
        return geometry.shape
    if isinstance(geometry, BoundingBox):
        return _shape_from_bounds(geometry)
    return None


def _operand_shape(other: object) -> BaseGeometry:
    """Return the Shapely geometry a predicate compares against.

    Exact for ``ShapelyGeometry`` and ``BoundingBox``; any other geometry is
    approximated by its ``bounds``, as ``BoundingBox`` itself does.

    Raises:
        TypeError: If *other* is no geometry (it has no ``bounds``).
    """
    shape = _exact_shape(other)
    if shape is not None:
        return shape
    bounds = getattr(other, "bounds", None)
    if isinstance(bounds, BoundingBox):
        return _shape_from_bounds(bounds)
    raise TypeError(
        f"Expected a geometry (ShapelyGeometry, BoundingBox or an object with "
        f"BoundingBox bounds), got {type(other).__name__}"
    )


# ---------------------------------------------------------------------------
# Canonical coordinates
# ---------------------------------------------------------------------------


def _flat_coordinates(shape: BaseGeometry) -> List[float]:
    """Return every ordinate of *shape* (x, y and z when present) in one list."""
    coordinates = shapely.get_coordinates(shape, include_z=shape.has_z)
    return list(coordinates.ravel().tolist())


def _positions(part: BaseGeometry, has_z: bool) -> List[List[float]]:
    """Return the positions of a point, line or ring as canonical lists.

    ``+ 0.0`` turns ``-0.0`` into ``0.0``: the same place has one text form.
    """
    coordinates = shapely.get_coordinates(part, include_z=has_z)
    return list((coordinates + 0.0).tolist())


def _coordinates(shape: BaseGeometry) -> Any:
    """Return *shape*'s coordinates nested like GeoJSON's ``coordinates``."""
    kind = shape.geom_type
    if kind == "Point":
        return _positions(shape, shape.has_z)[0]
    if kind == "LineString":
        return _positions(shape, shape.has_z)
    if kind == "Polygon":
        return [
            _positions(ring, shape.has_z) for ring in (shape.exterior, *shape.interiors)
        ]
    return [_coordinates(part) for part in shape.geoms]


# ---------------------------------------------------------------------------
# Reading coordinates from a payload
# ---------------------------------------------------------------------------


def _list_of(value: Any, name: str) -> List[Any]:
    if not isinstance(value, (list, tuple)):
        raise TypeError(f"{name} must be a list, got {type(value).__name__}")
    return list(value)


def _read_position(raw: Any, dimensions: Set[int]) -> _Position:
    values = _list_of(raw, "a position")
    if len(values) not in (2, 3):
        raise ValueError("a position holds 2 (x, y) or 3 (x, y, z) numbers")
    dimensions.add(len(values))
    if len(dimensions) > 1:
        raise ValueError("positions must all be 2-D or all be 3-D")
    return tuple(ordinate_float(value, "a coordinate") for value in values)


def _read_positions(
    raw: Any, dimensions: Set[int], name: str, minimum: int
) -> List[_Position]:
    items = _list_of(raw, name)
    if len(items) < minimum:
        raise ValueError(f"{name} needs at least {minimum} positions")
    return [_read_position(item, dimensions) for item in items]


def _read_point(raw: Any, dimensions: Set[int]) -> BaseGeometry:
    return Point(_read_position(raw, dimensions))


def _read_linestring(raw: Any, dimensions: Set[int]) -> BaseGeometry:
    return LineString(_read_positions(raw, dimensions, "a linestring", 2))


def _read_polygon(raw: Any, dimensions: Set[int]) -> BaseGeometry:
    rings = _list_of(raw, "a polygon")
    if not rings:
        raise ValueError("a polygon needs an exterior ring")
    parsed = [_read_positions(ring, dimensions, "a ring", 4) for ring in rings]
    for ring in parsed:
        if ring[0] != ring[-1]:
            raise ValueError("a ring must be closed (first position == last)")
    return Polygon(parsed[0], parsed[1:])


def _read_multipolygon(raw: Any, dimensions: Set[int]) -> BaseGeometry:
    parts = _list_of(raw, "a multipolygon")
    if not parts:
        raise ValueError("a multipolygon needs at least one polygon")
    return MultiPolygon([_read_polygon(part, dimensions) for part in parts])


_READERS: Dict[str, Callable[[Any, Set[int]], BaseGeometry]] = {
    "Point": _read_point,
    "LineString": _read_linestring,
    "Polygon": _read_polygon,
    "MultiPolygon": _read_multipolygon,
}


# ---------------------------------------------------------------------------
# The geometry
# ---------------------------------------------------------------------------


@dataclass(frozen=True, eq=False, repr=False)
class ShapelyGeometry:
    """Immutable Geometry-protocol wrapper around one Shapely geometry.

    Equality and hashing follow the canonical serialisation: two instances are
    equal when they have the same type, the same vertices in the same order
    (``-0.0`` and ``0.0`` are the same ordinate). Two polygons covering the
    same area but written from different start vertices are *not* equal; the
    predicates, which are topological, treat them alike.

    Instances are immutable and safe to share between threads.

    Attributes:
        shape: The wrapped Shapely ``Point``, ``LineString``, ``Polygon`` or
            ``MultiPolygon``. Shapely geometries are immutable.

    Raises:
        TypeError: If *shape* is not a Shapely geometry.
        ValueError: If *shape* is of another type, empty, invalid (for example
            a self-intersecting ring) or holds a NaN, an infinite or an
            oversized (beyond ``MAX_ABS_ORDINATE``) coordinate.
    """

    shape: BaseGeometry

    def __post_init__(self) -> None:
        shape = self.shape
        if not isinstance(shape, BaseGeometry):
            raise TypeError(
                f"shape must be a Shapely geometry, got {type(shape).__name__}"
            )
        if shape.geom_type not in _READERS:
            raise ValueError(
                f"Unsupported geometry type {shape.geom_type!r}; "
                f"expected one of {', '.join(_READERS)}"
            )
        if shape.is_empty:
            raise ValueError("an empty geometry has no extent")
        with geos_errors_as_value_error("invalid geometry"):
            ordinates = _flat_coordinates(shape)
            if not all(map(math.isfinite, ordinates)):
                raise ValueError(_NON_FINITE_MESSAGE)
            if max(map(abs, ordinates)) > MAX_ABS_ORDINATE:
                raise ValueError(_TOO_LARGE_MESSAGE)
            if not shape.is_valid:
                reason = shapely.is_valid_reason(shape)
                raise ValueError(f"invalid {shape.geom_type}: {reason}")

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    @classmethod
    def from_bounds(cls, bounds: BoundingBox) -> "ShapelyGeometry":
        """Return the exact geometry of *bounds*.

        A box with extent on both axes is a ``Polygon``, a box with extent on
        one axis a two-point ``LineString``, a box with none a ``Point``: the
        only representation on which Shapely's DE-9IM predicates agree with
        ``BoundingBox`` for degenerate boxes too.

        Raises:
            TypeError: If *bounds* is not a ``BoundingBox``.
            ValueError: If a bound is NaN, infinite or beyond the ordinate limit.
        """
        if not isinstance(bounds, BoundingBox):
            raise TypeError(f"Expected a BoundingBox, got {type(bounds).__name__}")
        return cls(_shape_from_bounds(bounds))

    @classmethod
    def from_geometry(cls, geometry: Geometry) -> "ShapelyGeometry":
        """Return *geometry* as a ``ShapelyGeometry``, without approximation.

        A ``ShapelyGeometry`` is returned as is and a ``BoundingBox`` is
        converted exactly. Any other geometry has no exact conversion.

        Raises:
            TypeError: If *geometry* is neither of the two.
        """
        if isinstance(geometry, ShapelyGeometry):
            return geometry
        if isinstance(geometry, BoundingBox):
            return cls.from_bounds(geometry)
        raise TypeError(
            f"Cannot convert {type(geometry).__name__} to a ShapelyGeometry "
            "without approximation; expected a ShapelyGeometry or a BoundingBox"
        )

    # ------------------------------------------------------------------
    # Geometry protocol - properties
    # ------------------------------------------------------------------

    @property
    def area(self) -> float:
        """Area (2-D). Zero for a point or a line.

        Raises:
            ValueError: If the area overflows (unreachable within the ordinate
                limit; checked so that a non-finite value never escapes).
        """
        return finite_result(float(self.shape.area), "area")

    @property
    def centroid(self) -> Coordinate2D:
        """Geometric centroid, as a 2-D coordinate (Z is dropped).

        Raises:
            ValueError: If the centroid overflows (unreachable within the
                ordinate limit; checked so that ``nan`` never escapes).
        """
        centre = self.shape.centroid
        return Coordinate2D(
            x=finite_result(float(centre.x), "centroid.x"),
            y=finite_result(float(centre.y), "centroid.y"),
        )

    @property
    def bounds(self) -> BoundingBox:
        """Axis-aligned bounding box (2-D)."""
        return BoundingBox(*self.shape.bounds)

    # ------------------------------------------------------------------
    # Geometry protocol - predicates
    # ------------------------------------------------------------------

    def contains(self, other: Geometry) -> bool:
        """Return True if *other* lies entirely within this geometry.

        Closed-set containment (DE-9IM ``covers``), as ``BoundingBox``: a
        geometry lying on the boundary of this one, including a point on an
        edge, counts as contained.

        Raises:
            TypeError: If *other* is no geometry.
            ValueError: If GEOS cannot evaluate the predicate.
        """
        with geos_errors_as_value_error("contains"):
            return bool(self.shape.covers(_operand_shape(other)))

    def intersects(self, other: Geometry) -> bool:
        """Return True if the geometries have at least one point in common.

        Boundary contact counts (DE-9IM ``intersects``).

        Raises:
            TypeError: If *other* is no geometry.
            ValueError: If GEOS cannot evaluate the predicate.
        """
        with geos_errors_as_value_error("intersects"):
            return bool(self.shape.intersects(_operand_shape(other)))

    def touches(self, other: Geometry) -> bool:
        """Return True if the geometries share boundary points but no interior.

        DE-9IM ``touches``: the interiors are disjoint while the geometries
        have a point in common.

        Raises:
            TypeError: If *other* is no geometry.
            ValueError: If GEOS cannot evaluate the predicate.
        """
        with geos_errors_as_value_error("touches"):
            return bool(self.shape.touches(_operand_shape(other)))

    def distance(self, other: Geometry) -> float:
        """Minimum Euclidean distance (2-D) to *other*; 0.0 if they intersect.

        Raises:
            TypeError: If *other* is no geometry.
            ValueError: If GEOS cannot evaluate the distance, or it overflows
                (unreachable within the ordinate limit).
        """
        with geos_errors_as_value_error("distance"):
            gap = float(self.shape.distance(_operand_shape(other)))
        return finite_result(gap, "distance")

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Serialise to a plain dict, deterministic and free of GEOS text.

        ``{"type": "shapely_geometry", "geometry_type": ..., "coordinates":
        ...}``, where ``geometry_type`` is ``Point``, ``LineString``,
        ``Polygon`` or ``MultiPolygon`` and ``coordinates`` is nested as in
        GeoJSON (a position is ``[x, y]`` or ``[x, y, z]``; polygon rings are
        closed; the exterior ring comes first). Floats are written in full:
        :meth:`from_dict` rebuilds exactly the same geometry. The result
        shares nothing with this object.
        """
        return self._canonical_dict()

    def _canonical_dict(self) -> JsonMap:
        """Build the canonical dict; the single source of ``to_dict``'s output.

        Equality and hashing read it too, so that they never go through
        ``to_dict`` (which the test suite wraps to record audit artifacts).
        """
        return {
            "type": SHAPELY_GEOMETRY_TYPE,
            "geometry_type": self.shape.geom_type,
            "coordinates": _coordinates(self.shape),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ShapelyGeometry":
        """Rebuild a geometry from a dict produced by :meth:`to_dict`.

        Usable as the ``geometry_deserializer`` of ``GeometricSpace.from_dict``
        and ``SpatialExtent.from_dict``. The payload is not trusted: it is read
        field by field, never kept, and a malformed or invalid geometry is
        refused.

        Raises:
            TypeError: If *data*, ``coordinates`` or a nested value has the
                wrong type, or a coordinate is not a number.
            ValueError: If the ``type`` or ``geometry_type`` is unknown, the
                coordinates are malformed (wrong arity, open ring, mixed 2-D
                and 3-D positions, NaN, infinity or an ordinate beyond
                ``MAX_ABS_ORDINATE``) or the geometry is invalid.
        """
        payload = _require_mapping_payload(data)
        # The two discriminators are compared as they are: a tag of another
        # type (a number, a list) is an unknown tag, a ValueError.
        tag = payload.get("type")
        if tag != SHAPELY_GEOMETRY_TYPE:
            raise ValueError(f"Expected type '{SHAPELY_GEOMETRY_TYPE}', got {tag!r}")
        geometry_type = payload.get("geometry_type")
        reader = _READERS.get(geometry_type) if isinstance(geometry_type, str) else None
        if reader is None:
            raise ValueError(f"Unsupported geometry_type {geometry_type!r}")
        # Every geometry type stores its coordinates as a list, a Point's flat
        # [x, y] included: the helper checks the outer container (and copies
        # it); the readers check the nesting below.
        coordinates = _nested_list_from_data(payload, "coordinates")
        dimensions: Set[int] = set()
        with geos_errors_as_value_error(f"invalid {geometry_type}"):
            shape = reader(coordinates, dimensions)
        return cls(shape)

    # ------------------------------------------------------------------
    # Value semantics
    # ------------------------------------------------------------------

    @functools.cached_property
    def _canonical_text(self) -> str:
        return _canonical_json(self._canonical_dict())

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ShapelyGeometry):
            return NotImplemented
        return self._canonical_text == other._canonical_text

    def __hash__(self) -> int:
        return hash(self._canonical_text)

    def __repr__(self) -> str:
        return f"ShapelyGeometry({self.shape.geom_type}, bounds={self.bounds!r})"


# Runtime check that ShapelyGeometry satisfies the Geometry protocol; fires at
# import time and catches any protocol drift, like the one in bounding_box.py.
assert isinstance(
    ShapelyGeometry(Point(0, 0)), Geometry
), "ShapelyGeometry does not satisfy the Geometry protocol"
