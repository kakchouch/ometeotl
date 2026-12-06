"""Tests for BoundingBox — the pure-Python Geometry implementation."""

import pytest

from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D

# ---------------------------------------------------------------------------
# Construction
# ---------------------------------------------------------------------------


class TestConstruction:
    def test_valid(self):
        b = BoundingBox(0.0, 0.0, 1.0, 1.0)
        assert b.min_x == 0.0 and b.max_y == 1.0

    def test_degenerate_point(self):
        b = BoundingBox(5.0, 5.0, 5.0, 5.0)
        assert b.area == 0.0

    def test_invalid_min_x_gt_max_x(self):
        with pytest.raises(ValueError, match="min_x"):
            BoundingBox(2.0, 0.0, 1.0, 1.0)

    def test_invalid_min_y_gt_max_y(self):
        with pytest.raises(ValueError, match="min_y"):
            BoundingBox(0.0, 2.0, 1.0, 1.0)

    def test_frozen(self):
        b = BoundingBox(0.0, 0.0, 1.0, 1.0)
        with pytest.raises((AttributeError, TypeError)):
            b.min_x = 9.0  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Geometry protocol — properties
# ---------------------------------------------------------------------------


class TestProperties:
    def test_area(self):
        assert BoundingBox(0, 0, 3, 4).area == 12.0

    def test_area_degenerate(self):
        assert BoundingBox(1, 1, 1, 1).area == 0.0

    def test_centroid(self):
        c = BoundingBox(0, 0, 4, 2).centroid
        assert c == Coordinate2D(2.0, 1.0)

    def test_bounds_is_self(self):
        b = BoundingBox(0, 0, 1, 1)
        assert b.bounds is b


# ---------------------------------------------------------------------------
# contains
# ---------------------------------------------------------------------------


class TestContains:
    def test_inner_fully_inside(self):
        outer = BoundingBox(0, 0, 10, 10)
        inner = BoundingBox(2, 2, 8, 8)
        assert outer.contains(inner)
        assert not inner.contains(outer)

    def test_identical_boxes(self):
        b = BoundingBox(0, 0, 5, 5)
        assert b.contains(b)

    def test_edge_touching(self):
        outer = BoundingBox(0, 0, 10, 10)
        edge = BoundingBox(0, 0, 5, 10)
        assert outer.contains(edge)

    def test_disjoint(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(6, 6, 10, 10)
        assert not a.contains(b)

    def test_partial_overlap(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(3, 3, 8, 8)
        assert not a.contains(b)

    def test_degenerate_point_inside(self):
        outer = BoundingBox(0, 0, 10, 10)
        point = BoundingBox.from_point(Coordinate2D(5, 5))
        assert outer.contains(point)

    def test_degenerate_point_on_boundary(self):
        outer = BoundingBox(0, 0, 10, 10)
        point = BoundingBox.from_point(Coordinate2D(0, 0))
        assert outer.contains(point)


# ---------------------------------------------------------------------------
# intersects
# ---------------------------------------------------------------------------


class TestIntersects:
    def test_overlapping(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(3, 3, 8, 8)
        assert a.intersects(b)
        assert b.intersects(a)

    def test_touching_edge(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(5, 0, 10, 5)
        assert a.intersects(b)

    def test_disjoint(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(6, 0, 10, 5)
        assert not a.intersects(b)

    def test_contained(self):
        outer = BoundingBox(0, 0, 10, 10)
        inner = BoundingBox(2, 2, 8, 8)
        assert outer.intersects(inner)


# ---------------------------------------------------------------------------
# touches
# ---------------------------------------------------------------------------


class TestTouches:
    def test_edge_touching(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(5, 0, 10, 5)
        assert a.touches(b)
        assert b.touches(a)

    def test_corner_touching(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(5, 5, 10, 10)
        assert a.touches(b)

    def test_overlapping_not_touching(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(3, 3, 8, 8)
        assert not a.touches(b)

    def test_overlapping_sharing_boundary_not_touching(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(2, 2, 4, 5)
        assert not a.touches(b)

    def test_disjoint_not_touching(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(6, 0, 10, 5)
        assert not a.touches(b)

    def test_contained_sharing_edge_not_touching(self):
        # A box fully inside another is NOT touching, even when it shares an edge.
        outer = BoundingBox(0, 0, 10, 10)
        inner = BoundingBox(
            0, 0, 5, 10
        )  # contained; shares outer's left/top/bottom edge
        assert outer.contains(inner)
        assert not outer.touches(inner)
        assert not inner.touches(outer)


DEGENERATE_TOUCH_CASES = {
    # name: (a, b, touches) - zero extent on an axis makes a segment or a point
    "collinear segments overlapping": ((0, 0, 4, 0), (2, 0, 6, 0), False),
    "collinear segments end to end": ((0, 0, 2, 0), (2, 0, 4, 0), True),
    "segments crossing": ((0, 1, 2, 1), (1, 0, 1, 2), False),
    "segment ending on a segment (T)": ((0, 1, 2, 1), (1, 0, 1, 1), True),
    "segment lying on a box edge": ((0, 0, 4, 4), (1, 0, 3, 0), True),
    "segment crossing a box": ((0, 0, 4, 4), (-1, 2, 5, 2), False),
    "point on a box edge": ((0, 0, 4, 4), (2, 0, 2, 0), True),
    "point at a box corner": ((0, 0, 4, 4), (4, 4, 4, 4), True),
    "point inside a box": ((0, 0, 4, 4), (2, 2, 2, 2), False),
    "same point": ((1, 1, 1, 1), (1, 1, 1, 1), False),
    "point at a segment end": ((0, 0, 2, 0), (2, 0, 2, 0), True),
    "point inside a segment": ((0, 0, 2, 0), (1, 0, 1, 0), False),
}


@pytest.mark.parametrize(
    "a, b, expected",
    DEGENERATE_TOUCH_CASES.values(),
    ids=DEGENERATE_TOUCH_CASES,
)
def test_touches_on_degenerate_boxes(a, b, expected):
    """DE-9IM: touch = common point, disjoint interiors, on every axis."""
    box_a, box_b = BoundingBox(*a), BoundingBox(*b)
    assert box_a.touches(box_b) is expected
    assert box_b.touches(box_a) is expected


# ---------------------------------------------------------------------------
# distance
# ---------------------------------------------------------------------------


class TestDistance:
    def test_overlapping_is_zero(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(3, 3, 8, 8)
        assert a.distance(b) == 0.0

    def test_touching_is_zero(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(5, 0, 10, 5)
        assert a.distance(b) == 0.0

    def test_disjoint_x_axis(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(8, 0, 10, 5)
        assert a.distance(b) == pytest.approx(3.0)

    def test_disjoint_y_axis(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(0, 7, 5, 10)
        assert a.distance(b) == pytest.approx(2.0)

    def test_disjoint_diagonal(self):
        a = BoundingBox(0, 0, 3, 3)
        b = BoundingBox(6, 7, 10, 10)
        # dx=3, dy=4 → 5
        assert a.distance(b) == pytest.approx(5.0)


# ---------------------------------------------------------------------------
# Convenience methods
# ---------------------------------------------------------------------------


class TestConvenience:
    def test_contains_point_inside(self):
        b = BoundingBox(0, 0, 10, 10)
        assert b.contains_point(Coordinate2D(5, 5))

    def test_contains_point_on_boundary(self):
        b = BoundingBox(0, 0, 10, 10)
        assert b.contains_point(Coordinate2D(0, 0))
        assert b.contains_point(Coordinate2D(10, 10))

    def test_contains_point_outside(self):
        b = BoundingBox(0, 0, 10, 10)
        assert not b.contains_point(Coordinate2D(11, 5))

    def test_expand(self):
        b = BoundingBox(2, 2, 8, 8).expand(1)
        assert b == BoundingBox(1, 1, 9, 9)

    def test_union(self):
        a = BoundingBox(0, 0, 5, 5)
        b = BoundingBox(3, 3, 10, 10)
        u = a.union(b)
        assert u == BoundingBox(0, 0, 10, 10)

    def test_from_center(self):
        b = BoundingBox.from_center(Coordinate2D(5, 5), half_w=2, half_h=3)
        assert b == BoundingBox(3, 2, 7, 8)

    def test_from_point(self):
        p = Coordinate2D(4, 7)
        b = BoundingBox.from_point(p)
        assert b.min_x == b.max_x == 4
        assert b.min_y == b.max_y == 7
        assert b.area == 0.0
        assert b.centroid == p


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------


class TestSerialisation:
    def test_to_dict(self):
        b = BoundingBox(1, 2, 3, 4)
        d = b.to_dict()
        assert d["type"] == "bounding_box"
        assert d["min_x"] == 1 and d["max_y"] == 4

    def test_from_dict_round_trip(self):
        b = BoundingBox(1.5, 2.5, 3.5, 4.5)
        assert BoundingBox.from_dict(b.to_dict()) == b

    def test_from_dict_wrong_type(self):
        with pytest.raises(ValueError, match="type"):
            BoundingBox.from_dict({"type": "polygon", "min_x": 0})

    def test_from_dict_missing_key(self):
        with pytest.raises(ValueError):
            BoundingBox.from_dict({"type": "bounding_box", "min_x": 0})


_NON_FINITE = [float("nan"), float("inf"), float("-inf"), 10**400]
_IDS = ["nan", "inf", "-inf", "huge"]
_KEYS = ["min_x", "min_y", "max_x", "max_y"]


class TestNonFinite:
    @pytest.mark.parametrize("bad", _NON_FINITE, ids=_IDS)
    @pytest.mark.parametrize("position", range(4))
    def test_constructor_refuses(self, bad, position):
        """NaN or an infinity in any of the four bounds raises ValueError."""
        bounds = [0.0, 0.0, 1.0, 1.0]
        bounds[position] = bad
        with pytest.raises(ValueError, match="finite"):
            BoundingBox(*bounds)

    @pytest.mark.parametrize("bad", _NON_FINITE)
    @pytest.mark.parametrize("key", _KEYS)
    def test_from_dict_refuses(self, bad, key):
        """from_dict refuses a non-finite bound."""
        payload = BoundingBox(0, 0, 1, 1).to_dict()
        payload[key] = bad
        with pytest.raises(ValueError):
            BoundingBox.from_dict(payload)

    @pytest.mark.parametrize("bad", ["nan", "1e999", "1.5", True, None, [1]])
    @pytest.mark.parametrize("key", _KEYS)
    def test_from_dict_refuses_a_bound_that_is_no_number(self, bad, key):
        """A string or a boolean is refused as a type, never converted."""
        payload = BoundingBox(0, 0, 1, 1).to_dict()
        payload[key] = bad
        with pytest.raises((TypeError, ValueError)) as caught:
            BoundingBox.from_dict(payload)
        if bad is not None:  # None is a missing required field: ValueError
            assert caught.type is TypeError

    @pytest.mark.parametrize("bad", _NON_FINITE[:3], ids=_IDS[:3])
    def test_convenience_constructors_refuse(self, bad):
        """expand, from_center and union cannot build a non-finite box."""
        box = BoundingBox(0, 0, 1, 1)
        with pytest.raises(ValueError):
            box.expand(bad)
        with pytest.raises(ValueError):
            BoundingBox.from_center(Coordinate2D(0, 0), bad, 1)
        with pytest.raises(ValueError):
            BoundingBox.from_center(Coordinate2D(0, 0), 1, bad)

    def test_expand_overflow_is_refused(self):
        """A finite margin that overflows a bound raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            BoundingBox(0, 0, 1e308, 1).expand(1e308)

    def test_from_point_rejects_a_non_finite_point(self):
        """A point cannot be non-finite, so from_point never yields NaN bounds."""
        with pytest.raises(ValueError):
            BoundingBox.from_point(Coordinate2D(float("nan"), 0))

    def test_centroid_of_a_huge_box_is_finite(self):
        """Halving before adding keeps the centre finite across the float range."""
        box = BoundingBox(1e308, -1e308, 1.7e308, 1e308)
        assert box.centroid == Coordinate2D(1.35e308, 0.0)


class TestOverflow:
    def test_area_beyond_float_range_raises(self):
        """An area that overflows raises ValueError instead of returning inf."""
        with pytest.raises(ValueError, match="width"):
            _ = BoundingBox(-1e308, 0, 1e308, 1).area
        with pytest.raises(ValueError, match="area"):
            _ = BoundingBox(0, 0, 1e200, 1e200).area

    def test_area_stays_exact_when_representable(self):
        """A large but representable area is returned unchanged."""
        assert BoundingBox(0, 0, 1e150, 1e150).area == pytest.approx(1e300)

    def test_distance_squares_may_overflow_but_not_the_distance(self):
        """hypot keeps a finite distance whose squares overflow."""
        a = BoundingBox(0, 0, 1, 1)
        b = BoundingBox(1e200, 0, 1e200 + 1, 1)
        assert a.distance(b) == pytest.approx(1e200 - 1, rel=1e-12)

    def test_distance_gap_beyond_float_range_raises(self):
        """A gap whose subtraction overflows raises ValueError."""
        a = BoundingBox(-1.7e308, 0, -1.7e308, 0)
        b = BoundingBox(1.7e308, 0, 1.7e308, 0)
        with pytest.raises(ValueError, match="x gap"):
            a.distance(b)

    def test_distance_beyond_float_range_raises(self):
        """Two gaps that are finite but whose hypot is not raise ValueError."""
        a = BoundingBox(0, 0, 0, 0)
        b = BoundingBox(1.7e308, 1.7e308, 1.7e308, 1.7e308)
        with pytest.raises(ValueError, match="distance"):
            a.distance(b)

    def test_constructors_raise_rather_than_produce_inf(self):
        """expand and from_center refuse an overflowing bound; union cannot."""
        with pytest.raises(ValueError, match="finite"):
            BoundingBox(0, 0, 1.7e308, 1).expand(1.7e308)
        with pytest.raises(ValueError, match="finite"):
            BoundingBox.from_center(Coordinate2D(1.7e308, 0), 1.7e308, 1)
        union = BoundingBox(-1.7e308, 0, 0, 1).union(BoundingBox(0, 0, 1.7e308, 1))
        assert union.min_x == -1.7e308 and union.max_x == 1.7e308


class TestCentroid:
    def test_subnormal_box_keeps_its_centre(self):
        """A box of one subnormal point has that point as centre."""
        box = BoundingBox(5e-324, 5e-324, 5e-324, 5e-324)
        assert box.centroid == Coordinate2D(5e-324, 5e-324)

    def test_box_spanning_the_float_range_has_a_finite_centre(self):
        """The fallback halving keeps the centre of a ±1e308 box finite."""
        box = BoundingBox(-1e308, -1e308, 1e308, 1e308)
        assert box.centroid == Coordinate2D(0.0, 0.0)
        wide = BoundingBox(1e308, 0, 1.7e308, 1)
        assert wide.centroid.x == pytest.approx(1.35e308)
