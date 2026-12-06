"""Parity: a Shapely geometry and a BoundingBox must answer alike on rectangles.

``BoundingBox`` is the reference. Every predicate of ``ShapelyGeometry`` is
compared with it on the same coordinates: rectangles, segments and points,
both argument orders, plus the DE-9IM ``contains`` divergence that the adapter
resolves on purpose (closed-set containment, i.e. Shapely's ``covers``).
"""

import itertools
import random

import pytest
from shapely.geometry import LineString, Point, box

from ometeotl_adapters.spatial_shapely import ShapelyGeometry
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from tests.ometeotl_foundations.spatial.test_bounding_box import (
    DEGENERATE_TOUCH_CASES,
)

# name: (a, b) - every topological configuration of two rectangles
RELATION_CASES = {
    "disjoint": ((0, 0, 2, 2), (5, 5, 7, 7)),
    "gap on x": ((0, 0, 2, 2), (3, 0, 5, 2)),
    "gap on y": ((0, 0, 2, 2), (0, 3, 2, 5)),
    "gap diagonal": ((0, 0, 3, 3), (6, 7, 10, 10)),
    "shared edge": ((0, 0, 5, 5), (5, 0, 10, 5)),
    "shared edge partial": ((0, 0, 5, 5), (5, 2, 9, 3)),
    "shared corner": ((0, 0, 5, 5), (5, 5, 10, 10)),
    "overlap": ((0, 0, 5, 5), (3, 3, 8, 8)),
    "overlap and shared edge": ((0, 0, 6, 5), (4, 0, 10, 5)),
    "overlap cross": ((0, 2, 10, 4), (4, 0, 6, 10)),
    "strictly inside": ((0, 0, 10, 10), (2, 2, 8, 8)),
    "inside, one shared edge": ((0, 0, 10, 10), (0, 2, 5, 8)),
    "inside, two shared edges": ((0, 0, 10, 10), (0, 0, 5, 5)),
    "inside, three shared edges": ((0, 0, 10, 10), (0, 0, 5, 10)),
    "identical": ((1, 1, 4, 4), (1, 1, 4, 4)),
    "segment inside": ((0, 0, 10, 10), (2, 5, 8, 5)),
    "segment on edge": ((0, 0, 10, 10), (2, 0, 8, 0)),
    "segment across edge": ((0, 0, 10, 10), (5, -3, 5, 3)),
    "segment outside": ((0, 0, 10, 10), (12, 0, 12, 5)),
    "segment end on corner": ((0, 0, 10, 10), (10, 10, 14, 10)),
    "point inside": ((0, 0, 10, 10), (5, 5, 5, 5)),
    "point on edge": ((0, 0, 10, 10), (5, 0, 5, 0)),
    "point on corner": ((0, 0, 10, 10), (10, 10, 10, 10)),
    "point outside": ((0, 0, 10, 10), (11, 5, 11, 5)),
    "segment on segment": ((0, 0, 6, 0), (2, 0, 4, 0)),
    "segment end on point": ((0, 0, 6, 0), (0, 0, 0, 0)),
    "points apart": ((0, 0, 0, 0), (3, 4, 3, 4)),
    "parallel segments": ((0, 0, 6, 0), (0, 2, 6, 2)),
    "crossing segments": ((0, 3, 6, 3), (3, 0, 3, 6)),
}
RELATION_CASES.update(
    {name: (a, b) for name, (a, b, _) in DEGENERATE_TOUCH_CASES.items()}
)

_EXACT = ("intersects", "touches", "contains")


def _both(rect):
    box_ = BoundingBox(*rect)
    return box_, ShapelyGeometry.from_bounds(box_)


def _disagreements(a, b):
    """Return what differs between BoundingBox and Shapely for the pair (a, b)."""
    box_a, shape_a = _both(a)
    box_b, shape_b = _both(b)
    found = []
    for name in _EXACT:
        expected = getattr(box_a, name)(box_b)
        if getattr(shape_a, name)(shape_b) is not expected:
            found.append(f"{name}: BoundingBox says {expected}")
        if getattr(shape_a, name)(box_b) is not expected:
            found.append(f"{name} (mixed operand): BoundingBox says {expected}")
    if shape_a.distance(shape_b) != pytest.approx(box_a.distance(box_b), abs=1e-12):
        found.append(
            f"distance: {shape_a.distance(shape_b)} != {box_a.distance(box_b)}"
        )
    if shape_a.distance(box_b) != pytest.approx(box_a.distance(box_b), abs=1e-12):
        found.append("distance (mixed operand)")
    return found


@pytest.mark.parametrize("a, b", RELATION_CASES.values(), ids=list(RELATION_CASES))
def test_named_pair_agrees_in_both_orders(a, b):
    """Each named rectangle pair agrees with BoundingBox in both argument orders."""
    for first, second in ((a, b), (b, a)):
        found = _disagreements(first, second)
        assert not found, found


@pytest.mark.parametrize(
    "a, b, expected", DEGENERATE_TOUCH_CASES.values(), ids=list(DEGENERATE_TOUCH_CASES)
)
def test_degenerate_touch_cases_match_the_expected_answer(a, b, expected):
    """The foundations' own table of degenerate cases, asserted on Shapely."""
    _, shape_a = _both(a)
    _, shape_b = _both(b)
    assert shape_a.touches(shape_b) is expected
    assert shape_b.touches(shape_a) is expected


@pytest.mark.parametrize(
    "rect", [(0, 0, 3, 4), (0, 0, 4, 0), (2, 0, 2, 5), (1, 1, 1, 1)]
)
def test_area_centroid_and_bounds_agree(rect):
    """Area, centroid and bounds equal BoundingBox's for boxes, segments, points."""
    box_, shape = _both(rect)
    assert shape.area == box_.area
    assert shape.centroid == box_.centroid
    assert shape.bounds == box_


def test_every_rectangle_pair_of_a_small_grid_agrees():
    """Exhaustive: all 100 boxes with ordinates 0..3, 10 000 ordered pairs.

    The grid holds every configuration of two intervals per axis (gap, touch,
    overlap, containment, equality), degenerate ones included, so a mismatch
    cannot hide in a case nobody wrote down.
    """
    intervals = list(itertools.combinations_with_replacement(range(4), 2))
    rects = [(x0, y0, x1, y1) for x0, x1 in intervals for y0, y1 in intervals]
    wrapped = {rect: _both(rect) for rect in rects}
    mismatches = []
    for a, b in itertools.product(rects, repeat=2):
        box_a, shape_a = wrapped[a]
        box_b, shape_b = wrapped[b]
        for name in _EXACT:
            if getattr(shape_a, name)(shape_b) is not getattr(box_a, name)(box_b):
                mismatches.append((name, a, b))
        if shape_a.distance(shape_b) != pytest.approx(box_a.distance(box_b), abs=1e-12):
            mismatches.append(("distance", a, b))
    assert not mismatches, mismatches[:5]


def test_random_rectangles_with_inexact_floats_agree():
    """0.1 and 1/3 are not representable: predicates must still agree exactly."""
    rng = random.Random(20260)
    origins = [0.1, 0.2, 0.3, 1 / 3, 0.7, 1.0, 1e-9, 2.5]
    sizes = [0, 0.1, 0.25, 1 / 3, 1.0]

    def rectangle():
        x, y = rng.choice(origins), rng.choice(origins)
        return (x, y, x + rng.choice(sizes), y + rng.choice(sizes))

    for _ in range(2000):
        a, b = rectangle(), rectangle()
        found = _disagreements(a, b)
        assert not found, (a, b, found)
        box_a, shape_a = _both(a)
        assert shape_a.centroid.x == pytest.approx(box_a.centroid.x, abs=1e-12)
        assert shape_a.centroid.y == pytest.approx(box_a.centroid.y, abs=1e-12)
        assert shape_a.area == pytest.approx(box_a.area, abs=1e-12)


# ---------------------------------------------------------------------------
# The divergences the adapter resolves on purpose
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "outer, inner",
    [
        ((0, 0, 10, 10), (2, 0, 8, 0)),  # a segment lying on an edge
        ((0, 0, 10, 10), (5, 0, 5, 0)),  # a point on an edge
        ((0, 0, 10, 10), (10, 10, 10, 10)),  # a point on a corner
        ((0, 0, 0, 4), (0, 0, 0, 0)),  # the end point of a segment
    ],
    ids=["segment on edge", "point on edge", "point on corner", "segment end"],
)
def test_contains_is_closed_set_containment_not_shapely_contains(outer, inner):
    """Shapely's ``contains`` is False here; BoundingBox's is True; ours is True.

    A geometry lying wholly on the boundary of another has no interior point in
    common with it, which DE-9IM ``contains`` requires and ``covers`` does not.
    """
    _, shape_outer = _both(outer)
    _, shape_inner = _both(inner)
    assert shape_outer.shape.contains(shape_inner.shape) is False
    assert BoundingBox(*outer).contains(BoundingBox(*inner)) is True
    assert shape_outer.contains(shape_inner) is True


def test_a_flat_polygon_is_not_a_valid_degenerate_box():
    """Why ``from_bounds`` builds a LineString: ``box`` of a segment is invalid."""
    assert box(0, 0, 4, 0).is_valid is False
    assert box(1, 1, 1, 1).is_valid is False
    assert ShapelyGeometry.from_bounds(BoundingBox(0, 0, 4, 0)).shape.equals(
        LineString([(0, 0), (4, 0)])
    )
    assert ShapelyGeometry.from_bounds(BoundingBox(1, 1, 1, 1)).shape.equals(
        Point(1, 1)
    )
