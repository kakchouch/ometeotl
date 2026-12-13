"""Tests for ShapelySpatialBackend: the SpatialBackend factory."""

import dataclasses
import math
from types import SimpleNamespace

import pytest

from ometeotl_adapters.spatial_shapely import (
    MAX_ABS_ORDINATE,
    ShapelyGeometry,
    ShapelySpatialBackend,
    ShapelySpatialIndex,
)
from ometeotl_adapters.spatial_shapely.shapely_backend import MAX_BUFFER_QUAD_SEGS
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D, Coordinate3D
from ometeotl_foundations.spatial.geometry import Geometry
from ometeotl_foundations.spatial.spatial_backend import SpatialBackend
from ometeotl_foundations.spatial.spatial_index import SpatialIndex

BACKEND = ShapelySpatialBackend()
NAN = float("nan")
INF = float("inf")


def _ring(*points):
    return [Coordinate2D(x, y) for x, y in points]


def _unchecked(cls, **fields):
    """Build a coordinate without its own validation.

    ``Coordinate2D`` and ``Coordinate3D`` refuse non-finite numbers, so a
    hostile coordinate (a subclass, an unpickled object) has to be forged to
    check that the backend defends itself.
    """
    obj = object.__new__(cls)
    for name, value in fields.items():
        object.__setattr__(obj, name, value)
    return obj


class TestProtocol:
    """The backend and what it builds satisfy the foundations protocols."""

    def test_satisfies_spatial_backend(self):
        """The backend passes the structural SpatialBackend check."""
        assert isinstance(BACKEND, SpatialBackend)

    def test_every_factory_returns_a_geometry(self):
        """Each factory yields a ShapelyGeometry that satisfies Geometry."""
        made = [
            BACKEND.make_point(Coordinate2D(1, 2)),
            BACKEND.make_point_3d(Coordinate3D(1, 2, 3)),
            BACKEND.make_polygon(_ring((0, 0), (1, 0), (0, 1))),
            BACKEND.make_buffer(BACKEND.make_point(Coordinate2D(0, 0)), 1),
            BACKEND.make_bounding_box(0, 0, 1, 1),
        ]
        assert all(isinstance(g, Geometry) for g in made)
        assert all(isinstance(g, ShapelyGeometry) for g in made)

    def test_make_index_returns_an_empty_independent_index(self):
        """Each index starts empty and shares no state with another."""
        first, second = BACKEND.make_index(), BACKEND.make_index()
        assert isinstance(first, SpatialIndex)
        assert isinstance(first, ShapelySpatialIndex)
        assert first is not second
        first.insert("a", BoundingBox(0, 0, 1, 1))
        assert len(first) == 1 and len(second) == 0

    def test_is_a_frozen_value(self):
        """Backend settings cannot be reassigned; equal settings compare equal."""
        with pytest.raises(dataclasses.FrozenInstanceError):
            BACKEND.buffer_quad_segs = 3  # type: ignore[misc]
        assert ShapelySpatialBackend() == BACKEND
        assert ShapelySpatialBackend(buffer_quad_segs=4) != BACKEND


class TestPoints:
    """Point factories: coordinates, 3-D handling and input validation."""

    def test_make_point(self):
        """A 2-D point reports its coordinates, zero area and degenerate bounds."""
        point = BACKEND.make_point(Coordinate2D(1.5, -2.0))
        assert point.shape.geom_type == "Point"
        assert point.area == 0.0
        assert point.centroid == Coordinate2D(1.5, -2.0)
        assert point.bounds == BoundingBox(1.5, -2.0, 1.5, -2.0)

    def test_a_point_agrees_with_a_degenerate_box(self):
        """A point equals the zero-extent box there and sits inside a larger box."""
        point = BACKEND.make_point(Coordinate2D(5, 5))
        assert point == BACKEND.make_bounding_box(5, 5, 5, 5)
        assert BACKEND.make_bounding_box(0, 0, 10, 10).contains(point)

    @pytest.mark.parametrize("bad", [NAN, INF, -INF])
    def test_make_point_refuses_non_finite_coordinates(self, bad):
        """A NaN or infinite x or y raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            BACKEND.make_point(_unchecked(Coordinate2D, x=bad, y=0))
        with pytest.raises(ValueError, match="finite"):
            BACKEND.make_point(_unchecked(Coordinate2D, x=0, y=bad))

    @pytest.mark.parametrize(
        "bad", [(1, 2), "1,2", None, Coordinate3D(1, 2, 3), Coordinate2D("1", 2)]
    )
    def test_make_point_refuses_wrong_types(self, bad):
        """Anything but a Coordinate2D raises TypeError, a 3-D one included."""
        with pytest.raises(TypeError):
            BACKEND.make_point(bad)  # type: ignore[arg-type]

    def test_make_point_3d_keeps_z_but_every_predicate_is_2d(self):
        """Z is serialised but never reaches predicates, bounds or centroid."""
        low = BACKEND.make_point_3d(Coordinate3D(1, 2, 0))
        high = BACKEND.make_point_3d(Coordinate3D(1, 2, 500))
        assert low.to_dict()["coordinates"] == [1.0, 2.0, 0.0]
        assert high.to_dict()["coordinates"] == [1.0, 2.0, 500.0]
        assert low != high
        assert low.intersects(high) and low.contains(high)
        assert low.distance(high) == 0.0
        assert low.centroid == Coordinate2D(1.0, 2.0)
        assert low.bounds == BoundingBox(1, 2, 1, 2)
        assert BACKEND.make_bounding_box(0, 0, 5, 5).contains(high)

    def test_make_point_3d_round_trips_through_the_deserialiser(self):
        """A 3-D point rebuilt by from_dict equals the original, Z included."""
        point = BACKEND.make_point_3d(Coordinate3D(1, 2, 3.5))
        assert ShapelyGeometry.from_dict(point.to_dict()) == point

    @pytest.mark.parametrize("bad", [NAN, INF])
    def test_make_point_3d_refuses_non_finite_z(self, bad):
        """A NaN or infinite Z raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            BACKEND.make_point_3d(_unchecked(Coordinate3D, x=0, y=0, z=bad))

    def test_make_point_3d_refuses_a_2d_coordinate(self):
        """A Coordinate2D given to make_point_3d raises TypeError."""
        with pytest.raises(TypeError):
            BACKEND.make_point_3d(Coordinate2D(1, 2))  # type: ignore[arg-type]


class TestPolygons:
    """make_polygon: ring closing, vertex order, exactness and invalid rings."""

    def test_an_open_ring_is_closed(self):
        """An open ring is closed by repeating its first vertex in the output."""
        triangle = BACKEND.make_polygon(_ring((0, 0), (4, 0), (0, 3)))
        assert triangle.area == pytest.approx(6.0)
        coordinates = triangle.to_dict()["coordinates"][0]
        assert coordinates[0] == coordinates[-1] == [0.0, 0.0]
        assert len(coordinates) == 4

    def test_a_closed_ring_gives_the_same_polygon(self):
        """A ring that is already closed gets no duplicate closing vertex."""
        open_ring = BACKEND.make_polygon(_ring((0, 0), (4, 0), (0, 3)))
        closed_ring = BACKEND.make_polygon(_ring((0, 0), (4, 0), (0, 3), (0, 0)))
        assert closed_ring == open_ring

    def test_the_vertex_order_is_kept(self):
        """Vertices are stored as given: a clockwise ring is not reoriented."""
        clockwise = BACKEND.make_polygon(_ring((0, 0), (0, 3), (4, 0)))
        assert clockwise.to_dict()["coordinates"][0][:3] == [
            [0.0, 0.0],
            [0.0, 3.0],
            [4.0, 0.0],
        ]
        assert clockwise.area == pytest.approx(6.0)

    def test_a_concave_polygon_is_exact(self):
        """An L-shape keeps its notch: area, containment and distance are exact."""
        l_shape = BACKEND.make_polygon(
            _ring((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        )
        assert l_shape.area == pytest.approx(12.0)
        assert l_shape.bounds == BoundingBox(0, 0, 4, 4)
        notch = BACKEND.make_bounding_box(2.5, 2.5, 3.5, 3.5)
        assert l_shape.bounds.contains(notch.bounds)
        assert not l_shape.contains(notch)
        assert l_shape.distance(notch) == pytest.approx(0.5)

    def test_a_rectangle_polygon_equals_the_bounding_box_geometry(self):
        """A rectangular ring is the same value as make_bounding_box on its bounds."""
        ring = _ring((0, 0), (4, 0), (4, 3), (0, 3))
        assert BACKEND.make_polygon(ring) == BACKEND.make_bounding_box(0, 0, 4, 3)

    @pytest.mark.parametrize(
        "points",
        [
            [],
            [(0, 0)],
            [(0, 0), (1, 1)],
            [(0, 0), (1, 1), (0, 0)],  # closed back on itself: 2 distinct vertices
            [(0, 0), (0, 0), (0, 0)],
        ],
        ids=["empty", "one", "two", "back and forth", "repeated"],
    )
    def test_fewer_than_three_distinct_vertices_is_refused(self, points):
        """Fewer than three distinct vertices raise a ValueError saying so."""
        with pytest.raises(ValueError, match="3 distinct vertices"):
            BACKEND.make_polygon(_ring(*points))

    @pytest.mark.parametrize(
        "points",
        [
            [(0, 0), (2, 2), (2, 0), (0, 2)],  # bowtie
            [(0, 0), (1, 0), (2, 0)],  # collinear
            [(0, 0), (4, 0), (4, 4), (0, 4), (2, -2)],  # edge crosses the shape
        ],
        ids=["bowtie", "collinear", "crossing"],
    )
    def test_an_invalid_ring_is_refused(self, points):
        """Bowtie, collinear and edge-crossing rings raise ValueError."""
        with pytest.raises(ValueError, match="invalid Polygon"):
            BACKEND.make_polygon(_ring(*points))

    @pytest.mark.parametrize("bad", [NAN, INF])
    def test_a_non_finite_vertex_is_refused(self, bad):
        """A NaN or infinite vertex raises ValueError naming its index."""
        with pytest.raises(ValueError, match=r"exterior\[1\]"):
            BACKEND.make_polygon(
                [
                    Coordinate2D(0, 0),
                    _unchecked(Coordinate2D, x=bad, y=0),
                    Coordinate2D(0, 1),
                ]
            )

    def test_a_vertex_of_the_wrong_type_is_refused(self):
        """Tuples or 3-D coordinates in place of Coordinate2D raise TypeError."""
        with pytest.raises(TypeError, match=r"exterior\[0\]"):
            BACKEND.make_polygon([(0, 0), (1, 0), (0, 1)])  # type: ignore[list-item]
        with pytest.raises(TypeError):
            BACKEND.make_polygon([Coordinate3D(0, 0, 0)] * 3)  # type: ignore[list-item]

    def test_it_accepts_any_iterable_of_coordinates(self):
        """A tuple of coordinates builds the same polygon as a list."""
        ring = _ring((0, 0), (4, 0), (0, 3))
        assert BACKEND.make_polygon(tuple(ring)) == BACKEND.make_polygon(ring)  # type: ignore[arg-type]


class TestBuffers:
    """make_buffer: growth, erosion, refusals and resolution."""

    def test_a_point_buffer_is_a_disc(self):
        """A buffered point is a disc of the right extent and about pi r^2 area."""
        disc = BACKEND.make_buffer(BACKEND.make_point(Coordinate2D(1, 1)), 2.0)
        assert disc.bounds == BoundingBox(-1, -1, 3, 3)
        assert disc.area == pytest.approx(math.pi * 4, rel=0.01)
        assert disc.contains(BACKEND.make_point(Coordinate2D(1, 1)))
        assert not disc.contains(BACKEND.make_point(Coordinate2D(2.9, 2.9)))

    def test_a_line_buffer_is_a_capsule(self):
        """A buffered segment is a capsule: a rectangle plus two half discs."""
        capsule = BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 4, 0), 1.0)
        assert capsule.bounds == BoundingBox(-1, -1, 5, 1)
        assert capsule.area == pytest.approx(8 + math.pi, rel=0.01)

    def test_a_polygon_grows_with_round_corners(self):
        """A buffered square has round corners, so its corner stays uncovered."""
        grown = BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 4, 4), 1.0)
        assert grown.bounds == BoundingBox(-1, -1, 5, 5)
        assert grown.area == pytest.approx(16 + 16 + math.pi, rel=0.01)
        assert not grown.contains(BACKEND.make_point(Coordinate2D(-0.9, -0.9)))

    def test_a_negative_distance_shrinks_a_polygon(self):
        """A negative distance erodes a square inwards by that amount."""
        shrunk = BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 10, 10), -2.0)
        assert shrunk.bounds == BoundingBox(2, 2, 8, 8)
        assert shrunk.area == pytest.approx(36.0)

    def test_zero_returns_the_geometry_itself(self):
        """A distance of 0 returns the very same object, even for a point."""
        point = BACKEND.make_point(Coordinate2D(1, 1))
        assert BACKEND.make_buffer(point, 0) is point
        assert BACKEND.make_buffer(point, -0.0) is point

    def test_a_bounding_box_is_converted_exactly(self):
        """A BoundingBox buffers like its exact geometry, at zero or any distance."""
        grown = BACKEND.make_buffer(BoundingBox(0, 0, 4, 4), 1.0)
        assert grown == BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 4, 4), 1.0)
        assert BACKEND.make_buffer(BoundingBox(0, 0, 4, 4), 0) == (
            BACKEND.make_bounding_box(0, 0, 4, 4)
        )

    @pytest.mark.parametrize("distance", [-1.0, -0.001])
    def test_eroding_a_point_or_a_line_is_refused(self, distance):
        """Points and lines have no interior: eroding them raises ValueError."""
        for geometry in (
            BACKEND.make_point(Coordinate2D(0, 0)),
            BACKEND.make_bounding_box(0, 0, 4, 0),
        ):
            with pytest.raises(ValueError, match="leaves nothing"):
                BACKEND.make_buffer(geometry, distance)

    def test_eroding_a_polygon_beyond_its_inner_radius_is_refused(self):
        """Eroding past the inner radius raises ValueError, not an empty shape."""
        with pytest.raises(ValueError, match="leaves nothing"):
            BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 10, 10), -5.0)
        with pytest.raises(ValueError, match="leaves nothing"):
            BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 10, 10), -50.0)

    @pytest.mark.parametrize("bad", [NAN, INF, -INF])
    def test_a_non_finite_distance_is_refused(self, bad):
        """A NaN or infinite distance raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 1, 1), bad)

    @pytest.mark.parametrize("bad", ["1", None, True, [1]])
    def test_a_distance_that_is_no_number_is_a_type_error(self, bad):
        """A string, None, bool or list as distance raises TypeError."""
        with pytest.raises(TypeError):
            BACKEND.make_buffer(BACKEND.make_bounding_box(0, 0, 1, 1), bad)

    @pytest.mark.parametrize(
        "distance", [1e200, 1.7e308, math.nextafter(MAX_ABS_ORDINATE, math.inf)]
    )
    def test_a_buffer_reaching_beyond_the_ordinate_limit_is_refused(self, distance):
        """A buffer reaching past the shared ordinate limit raises ValueError."""
        with pytest.raises(ValueError, match="reaches beyond"):
            BACKEND.make_buffer(BACKEND.make_point(Coordinate2D(0, 0)), distance)
        with pytest.raises(ValueError, match="reaches beyond"):
            BACKEND.make_buffer(BACKEND.make_point(Coordinate2D(0, 0)), -distance)

    def test_the_reach_counts_the_distance_from_the_origin_too(self):
        """A far geometry plus its distance must stay within the limit."""
        far = BACKEND.make_point(Coordinate2D(MAX_ABS_ORDINATE / 2, 0))
        assert BACKEND.make_buffer(far, MAX_ABS_ORDINATE / 2).area > 0
        with pytest.raises(ValueError, match="reaches beyond"):
            BACKEND.make_buffer(far, MAX_ABS_ORDINATE)

    def test_buffers_at_the_ordinate_limit_are_finite(self):
        """Discs, capsules and grown boxes reaching exactly the limit stay finite."""
        half = MAX_ABS_ORDINATE / 2
        cases = [
            (BACKEND.make_point(Coordinate2D(0, 0)), MAX_ABS_ORDINATE),
            (BACKEND.make_bounding_box(-half, -half, half, half), half),
            (BACKEND.make_bounding_box(-half, 0, half, 0), half),
            (
                BACKEND.make_polygon(_ring((-half, -half), (half, -half), (0, half))),
                half,
            ),
        ]
        for geometry, distance in cases:
            grown = BACKEND.make_buffer(geometry, distance)
            assert math.isfinite(grown.area) and grown.area > 0
            assert all(math.isfinite(v) for v in dataclasses.astuple(grown.centroid))
            assert abs(grown.bounds.max_x) <= MAX_ABS_ORDINATE
            assert abs(grown.bounds.min_y) <= MAX_ABS_ORDINATE

    def test_eroding_a_geometry_at_the_limit_works(self):
        """A shrinking buffer needs the same reach rule, and stays finite."""
        big = BACKEND.make_bounding_box(-1e74, -1e74, 1e74, 1e74)
        shrunk = BACKEND.make_buffer(big, -1e74 / 2)
        assert shrunk.bounds == BoundingBox(-5e73, -5e73, 5e73, 5e73)

    def test_a_geometry_far_from_the_origin_still_buffers(self):
        """Large but sane coordinates buffer exactly; the overflow guard stays out."""
        far = BACKEND.make_point(Coordinate2D(1e9, -1e9))
        assert BACKEND.make_buffer(far, 5.0).bounds == BoundingBox(
            1e9 - 5, -1e9 - 5, 1e9 + 5, -1e9 + 5
        )

    @pytest.mark.parametrize("bad", [None, "box", (0, 0, 1, 1), object()])
    def test_a_non_geometry_is_a_type_error(self, bad):
        """Anything that is not a geometry raises TypeError."""
        with pytest.raises(TypeError):
            BACKEND.make_buffer(bad, 1.0)  # type: ignore[arg-type]

    def test_a_geometry_with_no_exact_conversion_is_refused(self):
        """A bounds-only geometry raises TypeError instead of buffering its bounds."""
        box_like = SimpleNamespace(bounds=BoundingBox(0, 0, 1, 1))
        with pytest.raises(TypeError, match="without approximation"):
            BACKEND.make_buffer(box_like, 1.0)  # type: ignore[arg-type]

    def test_eroding_a_dumbbell_leaves_a_multipolygon_that_round_trips(self):
        """Erosion that splits a shape gives a MultiPolygon that serialises exactly."""
        dumbbell = BACKEND.make_polygon(
            _ring(
                (0, 0), (4, 0), (4, 1.8), (6, 1.8), (6, 0), (10, 0),
                (10, 4), (6, 4), (6, 2.2), (4, 2.2), (4, 4), (0, 4),
            )
        )  # fmt: skip
        parts = BACKEND.make_buffer(dumbbell, -0.5)
        assert parts.shape.geom_type == "MultiPolygon"
        assert ShapelyGeometry.from_dict(parts.to_dict()) == parts

    def test_the_buffer_is_deterministic(self):
        """The same buffer twice gives equal values and identical dicts."""
        point = BACKEND.make_point(Coordinate2D(0, 0))
        assert BACKEND.make_buffer(point, 3) == BACKEND.make_buffer(point, 3)
        assert BACKEND.make_buffer(point, 3).to_dict() == (
            BACKEND.make_buffer(point, 3).to_dict()
        )


class TestBufferResolution:
    """buffer_quad_segs: the backend setting that sizes round buffer corners."""

    def test_quad_segs_sets_the_resolution(self):
        """buffer_quad_segs sets the vertices per quarter circle of a buffer."""
        point = BACKEND.make_point(Coordinate2D(0, 0))
        coarse = ShapelySpatialBackend(buffer_quad_segs=2).make_buffer(point, 1)
        fine = ShapelySpatialBackend(buffer_quad_segs=32).make_buffer(point, 1)
        assert len(coarse.shape.exterior.coords) == 9
        assert len(fine.shape.exterior.coords) == 129
        assert fine.area > coarse.area

    @pytest.mark.parametrize("bad", [0, -1])
    def test_quad_segs_must_be_positive(self, bad):
        """A zero or negative buffer_quad_segs raises ValueError."""
        with pytest.raises(ValueError, match="buffer_quad_segs"):
            ShapelySpatialBackend(buffer_quad_segs=bad)

    @pytest.mark.parametrize("bad", [MAX_BUFFER_QUAD_SEGS + 1, 10**7, 2**63])
    def test_quad_segs_has_an_upper_bound(self, bad):
        """Above MAX_BUFFER_QUAD_SEGS a backend cannot be built: no huge buffers."""
        with pytest.raises(ValueError, match="between 1 and 1024"):
            ShapelySpatialBackend(buffer_quad_segs=bad)

    def test_the_largest_quad_segs_still_buffers(self):
        """1024 segments per quarter circle is accepted and makes 4096-gon discs."""
        backend = ShapelySpatialBackend(buffer_quad_segs=MAX_BUFFER_QUAD_SEGS)
        disc = backend.make_buffer(backend.make_point(Coordinate2D(0, 0)), 1.0)
        assert len(disc.shape.exterior.coords) == 4 * MAX_BUFFER_QUAD_SEGS + 1

    @pytest.mark.parametrize("bad", [2.0, "8", True, None])
    def test_quad_segs_must_be_an_int(self, bad):
        """A float, string, bool or None buffer_quad_segs raises TypeError."""
        with pytest.raises(TypeError, match="buffer_quad_segs"):
            ShapelySpatialBackend(buffer_quad_segs=bad)  # type: ignore[arg-type]


class TestBoundingBoxes:
    """make_bounding_box: exact representation, canonical ring and validation."""

    @pytest.mark.parametrize(
        "rect, kind",
        [
            ((0, 0, 4, 3), "Polygon"),
            ((0, 0, 4, 0), "LineString"),
            ((2, 0, 2, 5), "LineString"),
            ((1, 1, 1, 1), "Point"),
        ],
    )
    def test_the_representation_follows_the_extent(self, rect, kind):
        """The extent on each axis picks a Polygon, a LineString or a Point."""
        assert BACKEND.make_bounding_box(*rect).shape.geom_type == kind

    def test_it_is_the_exact_geometry_of_the_box(self):
        """Area, centroid and bounds match the box; from_bounds gives an equal value."""
        geometry = BACKEND.make_bounding_box(1, 2, 4, 6)
        assert geometry.bounds == BoundingBox(1, 2, 4, 6)
        assert geometry.area == 12.0
        assert geometry.centroid == Coordinate2D(2.5, 4.0)
        assert geometry == ShapelyGeometry.from_bounds(BoundingBox(1, 2, 4, 6))

    def test_the_ring_is_canonical(self):
        """The ring starts at the lower-left corner and runs counter-clockwise."""
        ring = BACKEND.make_bounding_box(0, 0, 2, 1).to_dict()["coordinates"][0]
        assert ring == [[0.0, 0.0], [2.0, 0.0], [2.0, 1.0], [0.0, 1.0], [0.0, 0.0]]

    def test_equal_boxes_are_equal_values(self):
        """Equal bounds, int or float, compare equal; different bounds do not."""
        assert BACKEND.make_bounding_box(0, 0, 1, 1) == BACKEND.make_bounding_box(
            0.0, 0.0, 1.0, 1.0
        )
        assert BACKEND.make_bounding_box(0, 0, 1, 1) != BACKEND.make_bounding_box(
            0, 0, 1, 2
        )

    def test_min_greater_than_max_is_refused(self):
        """An inverted box raises ValueError naming the offending axis."""
        with pytest.raises(ValueError, match="min_x"):
            BACKEND.make_bounding_box(2, 0, 1, 1)
        with pytest.raises(ValueError, match="min_y"):
            BACKEND.make_bounding_box(0, 2, 1, 1)

    @pytest.mark.parametrize("bad", [NAN, INF, -INF])
    def test_a_non_finite_bound_is_refused(self, bad):
        """NaN or infinity in any of the four bounds raises ValueError."""
        for position in range(4):
            bounds = [0.0, 0.0, 1.0, 1.0]
            bounds[position] = bad
            with pytest.raises(ValueError):
                BACKEND.make_bounding_box(*bounds)

    def test_a_bound_that_is_no_number_is_a_type_error(self):
        """A string bound raises TypeError."""
        with pytest.raises(TypeError):
            BACKEND.make_bounding_box("0", 0, 1, 1)  # type: ignore[arg-type]
