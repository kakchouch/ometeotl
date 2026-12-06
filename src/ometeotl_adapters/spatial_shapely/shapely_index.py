"""ShapelySpatialIndex: mutable SpatialIndex backed by Shapely's STRtree.

``STRtree`` is immutable: it is built once from a list of geometries. A
mutable index on top of it keeps three things:

- ``_bounds``, the live entries (the source of truth);
- a *snapshot*: an ``STRtree`` over the entries as they were at the last
  rebuild, plus the ids in the order of the tree;
- ``_dirty``, the ids inserted, replaced or removed since that snapshot.

A query asks the tree, drops the ids that are dirty (the snapshot is wrong
about them) and scans the dirty ids that are still live. The tree is rebuilt,
lazily at the next query, once the dirty set outgrows ``max(32, sqrt(n))``.
Compared with rebuilding at every change this costs ``O(log n + k + sqrt n)``
per query and ``O(log n)`` amortised per change: a workload that alternates
moving one entry and querying (the usual simulation tick) stays cheap, and a
bulk load followed by queries builds the tree once. For a handful of entries
the tree is never built and every query is a scan of at most 32 boxes.

Semantics match :class:`~ometeotl_foundations.spatial.spatial_map.SpatialMap`'s
linear scan on ``BoundingBox``: intersection is closed (boundary contact
counts), a point on the boundary is in the box, degenerate boxes (a point, a
segment) are valid entries, and results are sorted ids. Bounds are stored and
compared as float64 whatever they were given as (the tree works in float64, and
the two paths must agree), and every ordinate is within ``MAX_ABS_ORDINATE``.

Not thread-safe: ``query`` may rebuild the snapshot, so every call, reads
included, mutates the index. Guard it with a lock to share it.
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Set, Tuple

import shapely  # type: ignore[import-untyped]
from shapely import STRtree  # type: ignore[import-untyped]

from ometeotl_core.model.base import ObjectId
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D

from ._support import ordinate_float

_MIN_DIRTY_BEFORE_REBUILD = 32


def _checked_bounds(bounds: object) -> BoundingBox:
    """Return *bounds* as a ``BoundingBox`` of floats within the ordinate limit.

    The index stores and queries these float64 values only: the STRtree works in
    float64, so keeping Python ints (above 2**53, ``2**53 + 1`` is not
    ``2**53``) would make a scanned entry and a tree entry answer differently.
    """
    if not isinstance(bounds, BoundingBox):
        raise TypeError(f"bounds must be a BoundingBox, got {type(bounds).__name__}")
    return BoundingBox(
        ordinate_float(bounds.min_x, "min_x"),
        ordinate_float(bounds.min_y, "min_y"),
        ordinate_float(bounds.max_x, "max_x"),
        ordinate_float(bounds.max_y, "max_y"),
    )


class ShapelySpatialIndex:
    """Mutable spatial index over axis-aligned bounding boxes.

    Implements :class:`~ometeotl_foundations.spatial.spatial_index.SpatialIndex`.
    Inserting an id that is already present replaces its bounds, as
    ``SpatialMap.set_extent`` does; removing an unknown id does nothing.
    Query results are sorted lists of ids. All bounds and query points must be
    finite and within ``MAX_ABS_ORDINATE``; they are converted to floats, so
    ``2**53 + 1`` and ``2**53`` are the same ordinate here.

    Not thread-safe (see the module docstring).
    """

    def __init__(self) -> None:
        self._bounds: Dict[ObjectId, BoundingBox] = {}
        self._tree: Optional[STRtree] = None
        self._tree_ids: Tuple[ObjectId, ...] = ()
        self._dirty: Set[ObjectId] = set()

    def __len__(self) -> int:
        return len(self._bounds)

    def __contains__(self, object_id: object) -> bool:
        return object_id in self._bounds

    # ------------------------------------------------------------------
    # SpatialIndex protocol
    # ------------------------------------------------------------------

    def insert(self, object_id: ObjectId, bounds: BoundingBox) -> None:
        """Register *object_id* with *bounds*, replacing any previous bounds.

        Raises:
            TypeError: If *object_id* is not a string or *bounds* is not a
                ``BoundingBox``.
            ValueError: If a bound is NaN, infinite or beyond the ordinate limit.
        """
        self._require_id(object_id)
        self._bounds[object_id] = _checked_bounds(bounds)
        self._dirty.add(object_id)

    def remove(self, object_id: ObjectId) -> None:
        """Remove *object_id*; does nothing if it is not present."""
        if self._bounds.pop(object_id, None) is not None:
            self._dirty.add(object_id)

    def query(self, bounds: BoundingBox) -> List[ObjectId]:
        """Return the sorted ids of the entries whose bounds intersect *bounds*.

        Boundary contact counts, as in ``BoundingBox.intersects``.

        Raises:
            TypeError: If *bounds* is not a ``BoundingBox``.
            ValueError: If a bound is NaN, infinite or beyond the ordinate limit.
        """
        window = _checked_bounds(bounds)
        self._rebuild_if_needed()
        found: Set[ObjectId] = set()
        if self._tree is not None:
            # No predicate: the tree compares envelopes, which is exactly the
            # closed AABB test, and keeps point and segment boxes (flat, hence
            # invalid as polygons) usable.
            query_box = shapely.box(
                window.min_x, window.min_y, window.max_x, window.max_y
            )
            hits = self._tree.query(query_box).tolist()
            found.update(
                object_id
                for index in hits
                if (object_id := self._tree_ids[index]) not in self._dirty
            )
        found.update(
            object_id
            for object_id in self._dirty
            if (entry := self._bounds.get(object_id)) is not None
            and entry.intersects(window)
        )
        return sorted(found)

    def query_point(self, point: Coordinate2D) -> List[ObjectId]:
        """Return the sorted ids of the entries whose bounds contain *point*.

        A point on the boundary of a box is in it, as in
        ``BoundingBox.contains_point``.

        Raises:
            TypeError: If *point* is not a ``Coordinate2D``.
            ValueError: If a coordinate is NaN, infinite or beyond the ordinate
                limit.
        """
        if not isinstance(point, Coordinate2D):
            raise TypeError(f"point must be a Coordinate2D, got {type(point).__name__}")
        return self.query(BoundingBox.from_point(point))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    @staticmethod
    def _require_id(object_id: object) -> None:
        if not isinstance(object_id, str):
            raise TypeError(f"object_id must be a str, got {type(object_id).__name__}")

    def _rebuild_if_needed(self) -> None:
        threshold = max(_MIN_DIRTY_BEFORE_REBUILD, math.isqrt(len(self._bounds)))
        if len(self._dirty) <= threshold:
            return
        ids = tuple(sorted(self._bounds))
        boxes = [self._bounds[object_id] for object_id in ids]
        self._tree = (
            STRtree(
                shapely.box(
                    [box.min_x for box in boxes],
                    [box.min_y for box in boxes],
                    [box.max_x for box in boxes],
                    [box.max_y for box in boxes],
                )
            )
            if boxes
            else None
        )
        self._tree_ids = ids
        self._dirty.clear()
