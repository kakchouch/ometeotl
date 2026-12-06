"""BoundingBox: pure-Python implementation of the Geometry protocol.

BoundingBox is an axis-aligned bounding box (AABB). It is the only
geometry implementation provided at the foundations layer, so the entire
spatial module is testable and usable without a library adapter.

Design notes:
- ``contains`` / ``intersects`` / ``touches`` / ``distance`` are only
  fully correct when both operands are BoundingBox instances.  When
  *other* is a different concrete type, these methods fall back to
  comparing AABB bounds (``other.bounds``), which is always a
  BoundingBox.  This fallback is documented on each method.
- All operations that produce a new geometry return a new BoundingBox;
  the original is never mutated (frozen dataclass).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping

from ometeotl_core.model.base import (
    _require_finite,
    _require_mapping_payload,
    _required_field,
)

from .coordinates import Coordinate2D
from .geometry import Geometry

JsonMap = Dict[str, Any]

_BOUNDING_BOX_TYPE = "bounding_box"


def _interiors_overlap(lo1: float, hi1: float, lo2: float, hi2: float) -> bool:
    """Return True if two intervals' interiors meet on one axis.

    The interior of ``[lo, hi]`` is the open interval ``(lo, hi)``, except for
    a degenerate interval (``lo == hi``), whose interior is the point itself.
    A box's interior is the product of its per-axis interiors, so two boxes'
    interiors meet exactly when they meet on every axis.
    """
    if lo1 == hi1 and lo2 == hi2:
        return lo1 == lo2
    if lo1 == hi1:
        return lo2 < lo1 < hi2
    if lo2 == hi2:
        return lo1 < lo2 < hi1
    return lo2 < hi1 and hi2 > lo1


def _midpoint(low: float, high: float) -> float:
    """Return the middle of ``[low, high]``, finite whenever both bounds are.

    ``(low + high) / 2`` keeps the smallest values (halving each bound first
    rounds a subnormal to zero) but its sum overflows near the float limit;
    halving first is the fallback for that case only.
    """
    total = low + high
    if math.isfinite(total):
        return total / 2.0
    return low / 2.0 + high / 2.0


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned bounding box implementing the Geometry protocol.

    Attributes:
        min_x: Left boundary.
        min_y: Bottom boundary.
        max_x: Right boundary.
        max_y: Top boundary.

    Raises:
        ValueError: If a bound is NaN or an infinity, or if ``min_x > max_x``
            or ``min_y > max_y``.
    """

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    def __post_init__(self) -> None:
        # Before the ordering checks: NaN compares False with everything and
        # would slip past them.
        _require_finite(self.min_x, "min_x")
        _require_finite(self.min_y, "min_y")
        _require_finite(self.max_x, "max_x")
        _require_finite(self.max_y, "max_y")
        if self.min_x > self.max_x:
            raise ValueError(f"min_x ({self.min_x}) must be <= max_x ({self.max_x})")
        if self.min_y > self.max_y:
            raise ValueError(f"min_y ({self.min_y}) must be <= max_y ({self.max_y})")

    # ------------------------------------------------------------------
    # Geometry protocol — properties
    # ------------------------------------------------------------------

    @property
    def area(self) -> float:
        """Area of the box. Zero for degenerate (point or line) boxes.

        Raises:
            ValueError: If the width, the height or the area is beyond the
                float range (it is never reported as infinity).
        """
        width = self.max_x - self.min_x
        height = self.max_y - self.min_y
        _require_finite(width, "width")
        _require_finite(height, "height")
        area = width * height
        _require_finite(area, "area")
        return area

    @property
    def centroid(self) -> Coordinate2D:
        """Centre of the box, finite for any box (even one spanning ±1e308)."""
        return Coordinate2D(
            x=_midpoint(self.min_x, self.max_x),
            y=_midpoint(self.min_y, self.max_y),
        )

    @property
    def bounds(self) -> "BoundingBox":
        """A BoundingBox is its own bounding box."""
        return self

    # ------------------------------------------------------------------
    # Geometry protocol — predicate methods
    # ------------------------------------------------------------------

    def contains(self, other: Geometry) -> bool:
        """Return True if no point of *other* lies outside this box.

        Closed-set containment (DE-9IM ``covers``): a geometry lying on the
        boundary of this box is contained, and a box contains itself.

        When *other* is not a BoundingBox, the comparison falls back to
        ``other.bounds`` (always a BoundingBox).  This means the result
        is based on bounding-box approximation, not exact containment.
        """
        b = other if isinstance(other, BoundingBox) else other.bounds
        return (
            self.min_x <= b.min_x
            and self.min_y <= b.min_y
            and self.max_x >= b.max_x
            and self.max_y >= b.max_y
        )

    def intersects(self, other: Geometry) -> bool:
        """Return True if the boxes have at least one point in common.

        DE-9IM semantics: boxes sharing only an edge or a corner intersect.
        Use :meth:`touches` to tell boundary contact from interior overlap.
        Falls back to ``other.bounds`` for non-BoundingBox operands.
        """
        b = other if isinstance(other, BoundingBox) else other.bounds
        return not (
            b.min_x > self.max_x
            or b.max_x < self.min_x
            or b.min_y > self.max_y
            or b.max_y < self.min_y
        )

    def touches(self, other: Geometry) -> bool:
        """Return True if the boxes share a boundary but not interior area.

        Uses DE-9IM semantics: at least one point in common, but
        interiors are disjoint.  A box with zero extent on an axis is a
        segment or a point, whose interior on that axis is the coordinate
        itself: two overlapping collinear segments do not touch, a segment
        ending on another one does.  Falls back to ``other.bounds`` for
        non-BoundingBox operands.
        """
        b = other if isinstance(other, BoundingBox) else other.bounds
        # Any common point (boundary or interior contact):
        not_disjoint = not (
            b.min_x > self.max_x
            or b.max_x < self.min_x
            or b.min_y > self.max_y
            or b.max_y < self.min_y
        )
        interior_overlap = _interiors_overlap(
            self.min_x, self.max_x, b.min_x, b.max_x
        ) and _interiors_overlap(self.min_y, self.max_y, b.min_y, b.max_y)
        return not_disjoint and not interior_overlap

    def distance(self, other: Geometry) -> float:
        """Minimum Euclidean distance to *other*; 0.0 if they overlap.

        Falls back to ``other.bounds`` for non-BoundingBox operands.

        Raises:
            ValueError: If a gap along one axis, or the distance itself, is
                beyond the float range (it is never reported as infinity).
        """
        b = other if isinstance(other, BoundingBox) else other.bounds
        dx = max(0.0, b.min_x - self.max_x, self.min_x - b.max_x)
        dy = max(0.0, b.min_y - self.max_y, self.min_y - b.max_y)
        _require_finite(dx, "x gap")
        _require_finite(dy, "y gap")
        # hypot, not sqrt(dx*dx + dy*dy): the squares overflow long before the
        # distance does.
        distance = math.hypot(dx, dy)
        _require_finite(distance, "distance")
        return distance

    # ------------------------------------------------------------------
    # Convenience — not on Geometry protocol
    # ------------------------------------------------------------------

    def contains_point(self, point: Coordinate2D) -> bool:
        """Return True if *point* lies inside or on the boundary of this box."""
        return (
            self.min_x <= point.x <= self.max_x and self.min_y <= point.y <= self.max_y
        )

    def expand(self, margin: float) -> "BoundingBox":
        """Return a new box expanded by *margin* on every side."""
        return BoundingBox(
            min_x=self.min_x - margin,
            min_y=self.min_y - margin,
            max_x=self.max_x + margin,
            max_y=self.max_y + margin,
        )

    def union(self, other: "BoundingBox") -> "BoundingBox":
        """Return the smallest box that contains both boxes."""
        return BoundingBox(
            min_x=min(self.min_x, other.min_x),
            min_y=min(self.min_y, other.min_y),
            max_x=max(self.max_x, other.max_x),
            max_y=max(self.max_y, other.max_y),
        )

    # ------------------------------------------------------------------
    # Constructors
    # ------------------------------------------------------------------

    @classmethod
    def from_center(
        cls,
        center: Coordinate2D,
        half_w: float,
        half_h: float,
    ) -> "BoundingBox":
        """Create a box from its centre and half-extents."""
        return cls(
            min_x=center.x - half_w,
            min_y=center.y - half_h,
            max_x=center.x + half_w,
            max_y=center.y + half_h,
        )

    @classmethod
    def from_point(cls, point: Coordinate2D) -> "BoundingBox":
        """Create a degenerate (zero-area) box at *point*.

        Useful when a point geometry is needed that still satisfies the
        Geometry protocol (``area == 0``, ``centroid == point``).
        """
        return cls(
            min_x=point.x,
            min_y=point.y,
            max_x=point.x,
            max_y=point.y,
        )

    # ------------------------------------------------------------------
    # Serialisation
    # ------------------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Serialise to a plain dict.

        The ``"type"`` key equals ``"bounding_box"`` and allows
        :meth:`from_dict` to round-trip correctly.
        """
        return {
            "type": _BOUNDING_BOX_TYPE,
            "min_x": self.min_x,
            "min_y": self.min_y,
            "max_x": self.max_x,
            "max_y": self.max_y,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "BoundingBox":
        """Reconstruct from a dict produced by :meth:`to_dict`.

        Raises:
            TypeError: If *data* is not a mapping, or a bound is not a number.
            ValueError: If required keys are absent, the ``type``
                discriminator does not match, or a bound is not finite.
        """
        payload = _require_mapping_payload(data)
        if payload.get("type") != _BOUNDING_BOX_TYPE:
            raise ValueError(
                f"Expected type '{_BOUNDING_BOX_TYPE}', got {payload.get('type')!r}"
            )
        bounds = {}
        for key in ("min_x", "min_y", "max_x", "max_y"):
            raw = _required_field(payload, key, "BoundingBox.from_dict")
            try:
                bounds[key] = float(raw)
            except OverflowError as exc:
                raise ValueError(
                    f"BoundingBox.from_dict: {key} is too large for a float"
                ) from exc
        return cls(**bounds)


# Runtime check that BoundingBox satisfies the Geometry protocol.
# This assertion fires at import time and catches any protocol drift.
assert isinstance(
    BoundingBox(0, 0, 1, 1), Geometry
), "BoundingBox does not satisfy the Geometry protocol"
