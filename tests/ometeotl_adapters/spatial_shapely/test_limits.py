"""The ordinate limit: nothing GEOS computes from an accepted input overflows.

GEOS does not check for overflow. Its centroid is ``nan`` from about 1e103 and
its predicates give wrong answers from about 1e110, so the adapter refuses any
ordinate beyond ``MAX_ABS_ORDINATE`` wherever one enters, and the results of
every accepted geometry are finite.
"""

import math
from types import SimpleNamespace

import pytest
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box

from ometeotl_adapters.spatial_shapely import (
    MAX_ABS_ORDINATE,
    SHAPELY_GEOMETRY_TYPE,
    ShapelyGeometry,
    ShapelySpatialBackend,
    ShapelySpatialIndex,
)
from ometeotl_adapters.spatial_shapely._support import finite_result, ordinate_float
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D, Coordinate3D

BACKEND = ShapelySpatialBackend()
LIMIT = MAX_ABS_ORDINATE
JUST_BEYOND = math.nextafter(LIMIT, math.inf)


def _point(x, y):
    return BACKEND.make_point(Coordinate2D(x, y))


def _triangle(size):
    return BACKEND.make_polygon(
        [Coordinate2D(-size, -size), Coordinate2D(size, -size), Coordinate2D(0, size)]
    )


class TestReviewReproductions:
    """The three overflows found in review now fail at construction."""

    def test_huge_triangle_no_longer_has_a_nan_centroid(self):
        """The 1e200 triangle, whose centroid was (nan, nan), is refused."""
        with pytest.raises(ValueError, match="beyond|within"):
            _triangle(1e200)

    def test_huge_box_no_longer_has_an_infinite_area(self):
        """The 1e200 box, whose area was inf, is refused."""
        with pytest.raises(ValueError, match="within"):
            BACKEND.make_bounding_box(-1e200, -1e200, 1e200, 1e200)

    def test_opposite_extremes_no_longer_have_an_infinite_distance(self):
        """A point at 1e308 (distance to the opposite one was inf) is refused."""
        with pytest.raises(ValueError, match="within"):
            _point(-1e308, 0)
        with pytest.raises(ValueError, match="within"):
            _point(1e308, 0)


class TestEveryEntryPoint:
    """One limit, applied wherever a number enters the adapter."""

    @pytest.mark.parametrize("sign", [1, -1])
    def test_the_constructor_refuses_oversized_shapes(self, sign):
        """Wrapping a Shapely geometry past the limit raises ValueError."""
        far = sign * JUST_BEYOND
        for shape in (
            Point(far, 0),
            Point(0, 0, far),
            LineString([(0, 0), (far, 1)]),
            Polygon([(0, 0), (far, 0), (0, 1)]),
            MultiPolygon([box(0, 0, 1, 1), box(2, 2, far, 3)]),
        ):
            with pytest.raises(ValueError, match="beyond"):
                ShapelyGeometry(shape)

    @pytest.mark.parametrize("sign", [1, -1])
    def test_the_factories_refuse_oversized_numbers(self, sign):
        """Every backend factory refuses an ordinate beyond the limit."""
        far = sign * JUST_BEYOND
        with pytest.raises(ValueError, match="within"):
            BACKEND.make_point(Coordinate2D(far, 0))
        with pytest.raises(ValueError, match="within"):
            BACKEND.make_point_3d(Coordinate3D(0, 0, far))
        with pytest.raises(ValueError, match=r"exterior\[2\]"):
            BACKEND.make_polygon(
                [Coordinate2D(0, 0), Coordinate2D(1, 0), Coordinate2D(far, 1)]
            )
        with pytest.raises(ValueError, match="within"):
            BACKEND.make_bounding_box(min(0, far), 0, max(0, far), 1)

    def test_from_dict_refuses_oversized_positions(self):
        """A payload ordinate past the limit raises ValueError, z included."""
        for geometry_type, coordinates in [
            ("Point", [JUST_BEYOND, 0]),
            ("Point", [0, 0, -JUST_BEYOND]),
            ("LineString", [[0, 0], [1, JUST_BEYOND]]),
            ("Polygon", [[[0, 0], [JUST_BEYOND, 0], [0, 1], [0, 0]]]),
            ("Point", [0, 1e300]),
            ("Point", [0, 10**100]),
        ]:
            payload = {
                "type": SHAPELY_GEOMETRY_TYPE,
                "geometry_type": geometry_type,
                "coordinates": coordinates,
            }
            with pytest.raises(ValueError, match="within"):
                ShapelyGeometry.from_dict(payload)

    def test_bounding_box_operands_are_refused(self):
        """A BoundingBox operand beyond the limit raises ValueError, not inf."""
        unit = BACKEND.make_bounding_box(0, 0, 1, 1)
        huge = BoundingBox(-1e200, -1e200, 1e200, 1e200)
        for predicate in (unit.contains, unit.intersects, unit.touches, unit.distance):
            with pytest.raises(ValueError, match="within"):
                predicate(huge)
        with pytest.raises(ValueError, match="within"):
            ShapelyGeometry.from_bounds(huge)
        with pytest.raises(ValueError, match="within"):
            BACKEND.make_buffer(huge, 1.0)

    def test_index_bounds_and_windows_are_refused(self):
        """The index applies the same limit to entries and to query windows."""
        index = ShapelySpatialIndex()
        huge = BoundingBox(0, 0, JUST_BEYOND, 1)
        with pytest.raises(ValueError, match="within"):
            index.insert("a", huge)
        with pytest.raises(ValueError, match="within"):
            index.query(huge)
        with pytest.raises(ValueError, match="within"):
            index.query_point(Coordinate2D(JUST_BEYOND, 0))
        assert len(index) == 0

    def test_ordinate_float_is_finite_float_plus_the_limit(self):
        """The shared helper accepts the limit itself and nothing beyond."""
        assert ordinate_float(LIMIT, "x") == LIMIT
        assert ordinate_float(-LIMIT, "x") == -LIMIT
        assert ordinate_float(3, "x") == 3.0
        for bad in (JUST_BEYOND, -JUST_BEYOND, float("nan"), math.inf, 10**400):
            with pytest.raises(ValueError):
                ordinate_float(bad, "x")
        with pytest.raises(TypeError):
            ordinate_float("1", "x")


class TestAtTheLimit:
    """Geometries made of ordinates equal to the limit work, with finite results."""

    def test_worst_case_triangle_has_a_finite_centroid_and_area(self):
        """A triangle spanning the whole range: centroid ~ L**3 inside GEOS."""
        triangle = _triangle(LIMIT)
        assert math.isfinite(triangle.area)
        assert triangle.area == pytest.approx(2 * LIMIT * 2 * LIMIT / 2)
        assert triangle.centroid.x == pytest.approx(0.0, abs=LIMIT * 1e-12)
        assert triangle.centroid.y == pytest.approx(-LIMIT / 3, rel=1e-12)

    def test_the_widest_box_has_a_finite_area_and_centroid(self):
        """A box from -L to L on both axes: area 4 L**2."""
        widest = BACKEND.make_bounding_box(-LIMIT, -LIMIT, LIMIT, LIMIT)
        assert widest.area == pytest.approx(4 * LIMIT**2)
        assert widest.centroid == Coordinate2D(0.0, 0.0)
        assert widest.bounds == BoundingBox(-LIMIT, -LIMIT, LIMIT, LIMIT)

    def test_distance_between_opposite_corners_is_finite(self):
        """The longest distance the limit allows is 2 L sqrt(2), and finite."""
        low, high = _point(-LIMIT, -LIMIT), _point(LIMIT, LIMIT)
        assert low.distance(high) == pytest.approx(2 * LIMIT * math.sqrt(2))
        assert BACKEND.make_bounding_box(-LIMIT, -LIMIT, -LIMIT, -LIMIT).distance(
            high
        ) == pytest.approx(2 * LIMIT * math.sqrt(2))
        assert _point(-LIMIT, 0).distance(_point(LIMIT, 0)) == 2 * LIMIT
        # Nearest point of the triangle's slanted edge to the far corner.
        assert _triangle(LIMIT).distance(_point(LIMIT, LIMIT)) == pytest.approx(
            LIMIT * math.sqrt(0.8)
        )

    def test_many_vertices_at_the_limit_stay_finite(self):
        """A 5000-vertex star at full radius: no overflow while summing terms."""
        ring = [
            Coordinate2D(
                LIMIT * (0.2 if k % 2 else 1.0) * math.cos(2 * math.pi * k / 5000),
                LIMIT * (0.2 if k % 2 else 1.0) * math.sin(2 * math.pi * k / 5000),
            )
            for k in range(5000)
        ]
        star = BACKEND.make_polygon(ring)
        assert math.isfinite(star.area) and star.area > 0
        assert all(math.isfinite(v) for v in (star.centroid.x, star.centroid.y))

    def test_a_far_corner_box_keeps_its_centroid(self):
        """All ordinates near +L: the centroid is as large as the limit."""
        corner = BACKEND.make_bounding_box(LIMIT * 0.999, LIMIT * 0.999, LIMIT, LIMIT)
        assert corner.centroid.x == pytest.approx(LIMIT * 0.9995)
        assert corner.centroid.y == pytest.approx(LIMIT * 0.9995)

    def test_the_limit_itself_is_accepted_everywhere(self):
        """Exactly +/-L passes every entry point and round-trips exactly."""
        three_d = BACKEND.make_point_3d(Coordinate3D(LIMIT, -LIMIT, LIMIT))
        assert ShapelyGeometry.from_dict(three_d.to_dict()) == three_d
        widest = BACKEND.make_bounding_box(-LIMIT, -LIMIT, LIMIT, LIMIT)
        assert ShapelyGeometry.from_dict(widest.to_dict()) == widest
        assert widest.contains(BoundingBox(-LIMIT, -LIMIT, LIMIT, LIMIT))
        index = ShapelySpatialIndex()
        index.insert("a", BoundingBox(-LIMIT, -LIMIT, LIMIT, LIMIT))
        assert index.query_point(Coordinate2D(LIMIT, -LIMIT)) == ["a"]

    def test_predicates_at_the_limit_agree_with_bounding_box(self):
        """Predicates on rectangles of the widest range equal BoundingBox's."""
        scale = LIMIT / 4
        rects = [
            (-scale, -scale, scale, scale),
            (scale, -scale, 2 * scale, scale),
            (0, 0, 3 * scale, 3 * scale),
            (-4 * scale, 0, -4 * scale, 0),
            (-scale, scale, scale, scale),
        ]
        for a in rects:
            for b in rects:
                box_a, box_b = BoundingBox(*a), BoundingBox(*b)
                shape_a, shape_b = (
                    ShapelyGeometry.from_bounds(r) for r in (box_a, box_b)
                )
                for name in ("intersects", "touches", "contains"):
                    assert getattr(shape_a, name)(shape_b) is getattr(box_a, name)(
                        box_b
                    )
                assert shape_a.distance(shape_b) == pytest.approx(box_a.distance(box_b))


class TestDefenceInDepth:
    """A non-finite result raises ValueError, whatever GEOS did."""

    def test_finite_result_passes_numbers_and_refuses_the_rest(self):
        """The helper returns finite values and raises ValueError otherwise."""
        assert finite_result(1.5, "area") == 1.5
        for bad in (float("nan"), math.inf, -math.inf):
            with pytest.raises(ValueError, match="overflowed"):
                finite_result(bad, "area")

    def test_area_centroid_and_distance_never_return_a_non_finite_value(self):
        """If GEOS ever returned nan or inf, the properties raise ValueError."""
        geometry = ShapelyGeometry(Point(0, 0))
        broken = SimpleNamespace(
            area=math.inf,
            centroid=SimpleNamespace(x=float("nan"), y=0.0),
            distance=lambda other: math.inf,
        )
        object.__setattr__(geometry, "shape", broken)
        with pytest.raises(ValueError, match="area"):
            _ = geometry.area
        with pytest.raises(ValueError, match="centroid"):
            _ = geometry.centroid
        with pytest.raises(ValueError, match="distance"):
            geometry.distance(BoundingBox(0, 0, 1, 1))
