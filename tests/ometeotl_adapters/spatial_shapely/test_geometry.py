"""Tests for ShapelyGeometry: invariants, properties, equality, serialisation."""

import copy
import dataclasses
import json
import pickle
import random
from types import SimpleNamespace

import pytest
from shapely.geometry import (
    GeometryCollection,
    LineString,
    MultiPoint,
    MultiPolygon,
    Point,
    Polygon,
    box,
)

from ometeotl_adapters.spatial_shapely import SHAPELY_GEOMETRY_TYPE, ShapelyGeometry
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_foundations.spatial.geometry import Geometry

TRIANGLE = ShapelyGeometry(Polygon([(0, 0), (4, 0), (0, 3)]))
SQUARE = ShapelyGeometry.from_bounds(BoundingBox(0, 0, 2, 2))
RING_WITH_HOLE = ShapelyGeometry(
    Polygon(
        [(0, 0), (10, 0), (10, 10), (0, 10)],
        [[(2, 2), (2, 4), (4, 4), (4, 2)]],
    )
)
TWO_PARTS = ShapelyGeometry(
    MultiPolygon([box(0, 0, 1, 1), box(5, 5, 6, 6)]),
)


def _box_like(bounds: BoundingBox) -> SimpleNamespace:
    """A geometry that is not Shapely's: compared through its bounds."""
    return SimpleNamespace(bounds=bounds)


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------


class TestInvariants:
    """What a ShapelyGeometry accepts and refuses at construction."""

    def test_satisfies_the_geometry_protocol(self):
        """A ShapelyGeometry passes the structural Geometry protocol check."""
        assert isinstance(SQUARE, Geometry)

    @pytest.mark.parametrize(
        "shape",
        [
            Point(1, 2),
            Point(1, 2, 3),
            LineString([(0, 0), (1, 1)]),
            Polygon([(0, 0), (1, 0), (0, 1)]),
            MultiPolygon([box(0, 0, 1, 1)]),
        ],
        ids=["point", "point 3d", "line", "polygon", "multipolygon"],
    )
    def test_supported_types(self, shape):
        """The four supported Shapely types are wrapped as given, without a copy."""
        assert ShapelyGeometry(shape).shape is shape

    def test_refuses_what_is_not_a_shapely_geometry(self):
        """A string or a BoundingBox raises TypeError at construction."""
        with pytest.raises(TypeError, match="Shapely geometry"):
            ShapelyGeometry("POINT (0 0)")  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            ShapelyGeometry(BoundingBox(0, 0, 1, 1))  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "shape",
        [
            MultiPoint([(0, 0), (1, 1)]),
            GeometryCollection([Point(0, 0)]),
            Polygon([(0, 0), (1, 0), (1, 1)]).exterior,
        ],
        ids=["multipoint", "collection", "linear ring"],
    )
    def test_refuses_unsupported_types(self, shape):
        """MultiPoint, collections and linear rings raise ValueError."""
        with pytest.raises(ValueError, match="Unsupported geometry type"):
            ShapelyGeometry(shape)

    @pytest.mark.parametrize("shape", [Polygon(), Point(), LineString()])
    def test_refuses_empty_geometries(self, shape):
        """An empty polygon, point or line raises ValueError."""
        with pytest.raises(ValueError, match="empty"):
            ShapelyGeometry(shape)

    @pytest.mark.parametrize(
        "shape",
        [
            Point(float("nan"), 0),
            Point(0, float("inf")),
            LineString([(0, 0), (float("inf"), 1)]),
            LineString([(0, 0, 0), (1, 1, float("inf"))]),
        ],
        ids=["nan x", "inf y", "inf in line", "inf z in line"],
    )
    def test_refuses_non_finite_coordinates(self, shape):
        """A NaN or infinite ordinate, Z included, raises ValueError."""
        with pytest.raises(ValueError, match="non-finite"):
            ShapelyGeometry(shape)

    def test_a_nan_z_never_gets_in(self):
        """GEOS older than 3.12 reads a NaN z as "no z": either way no NaN is kept."""
        shape = Point(0, 0, float("nan"))
        try:
            geometry = ShapelyGeometry(shape)
        except ValueError as error:
            assert "non-finite" in str(error)
        else:
            assert geometry.to_dict()["coordinates"] == [0.0, 0.0]

    @pytest.mark.parametrize(
        "ring",
        [
            [(0, 0), (2, 2), (2, 0), (0, 2)],  # bowtie
            [(0, 0), (1, 0), (2, 0)],  # collapsed to a line
            [(0, 0), (0, 0), (0, 0)],  # one point
        ],
        ids=["bowtie", "collapsed", "one point"],
    )
    def test_refuses_invalid_polygons(self, ring):
        """A bowtie, or a ring collapsed to a line or a point, raises ValueError."""
        with pytest.raises(ValueError, match="invalid Polygon"):
            ShapelyGeometry(Polygon(ring))

    def test_refuses_a_flat_polygon(self):
        """A zero-height box polygon is invalid and raises ValueError."""
        with pytest.raises(ValueError, match="invalid Polygon"):
            ShapelyGeometry(box(0, 0, 4, 0))

    def test_refuses_a_degenerate_line(self):
        """A line whose two points coincide is invalid and raises ValueError."""
        with pytest.raises(ValueError, match="invalid LineString"):
            ShapelyGeometry(LineString([(1, 1), (1, 1)]))

    def test_is_immutable(self):
        """Reassigning the wrapped shape raises FrozenInstanceError."""
        with pytest.raises(dataclasses.FrozenInstanceError):
            SQUARE.shape = Point(0, 0)  # type: ignore[misc]

    def test_from_bounds_rejects_non_boxes_and_non_finite_boxes(self):
        """from_bounds raises TypeError for a tuple, ValueError for a NaN bound."""
        with pytest.raises(TypeError):
            ShapelyGeometry.from_bounds((0, 0, 1, 1))  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="finite"):
            ShapelyGeometry.from_bounds(BoundingBox(float("nan"), 0, 1, 1))

    @pytest.mark.parametrize(
        "rect, kind",
        [
            ((0, 0, 2, 2), "Polygon"),
            ((0, 0, 2, 0), "LineString"),
            ((0, 0, 0, 2), "LineString"),
            ((1, 1, 1, 1), "Point"),
        ],
    )
    def test_from_bounds_picks_the_exact_representation(self, rect, kind):
        """from_bounds returns a Polygon, a LineString or a Point by extent."""
        assert ShapelyGeometry.from_bounds(BoundingBox(*rect)).shape.geom_type == kind

    def test_from_geometry_is_exact_or_refuses(self):
        """from_geometry reuses, converts exactly or refuses; it never approximates."""
        assert ShapelyGeometry.from_geometry(SQUARE) is SQUARE
        assert ShapelyGeometry.from_geometry(BoundingBox(0, 0, 2, 2)) == SQUARE
        with pytest.raises(TypeError, match="without approximation"):
            ShapelyGeometry.from_geometry(_box_like(BoundingBox(0, 0, 1, 1)))  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# Properties and predicates on non-rectangular shapes
# ---------------------------------------------------------------------------


class TestExactGeometry:
    """Properties and predicates on shapes that are not rectangles."""

    def test_area_centroid_and_bounds_of_a_triangle(self):
        """A triangle's area, centroid and bounds are the exact geometric values."""
        assert TRIANGLE.area == pytest.approx(6.0)
        assert TRIANGLE.centroid == Coordinate2D(pytest.approx(4 / 3), 1.0)
        assert TRIANGLE.bounds == BoundingBox(0, 0, 4, 3)

    def test_area_of_a_polygon_with_a_hole(self):
        """A hole is subtracted from the area."""
        assert RING_WITH_HOLE.area == pytest.approx(100 - 4)

    def test_a_point_in_the_hole_is_not_contained(self):
        """A point in a hole is not contained and lies a hole-edge distance away."""
        hole_point = ShapelyGeometry(Point(3, 3))
        assert not RING_WITH_HOLE.contains(hole_point)
        assert RING_WITH_HOLE.distance(hole_point) == pytest.approx(1.0)
        assert RING_WITH_HOLE.contains(ShapelyGeometry(Point(1, 1)))

    def test_triangle_is_not_its_bounding_box(self):
        """A box in the triangle's bounds but beyond its edge does not intersect it."""
        far_corner = BoundingBox(3, 2, 4, 3)  # inside the bounds, outside the shape
        assert TRIANGLE.bounds.intersects(far_corner)
        assert not TRIANGLE.intersects(far_corner)
        assert TRIANGLE.distance(far_corner) > 0

    def test_triangles_meeting_at_a_vertex_touch(self):
        """Triangles sharing one vertex touch and intersect without containment."""
        other = ShapelyGeometry(Polygon([(4, 0), (8, 0), (8, 5)]))
        assert TRIANGLE.touches(other)
        assert TRIANGLE.intersects(other)
        assert not TRIANGLE.contains(other)

    def test_multipolygon_properties(self):
        """A MultiPolygon sums areas, spans all parts and measures to the nearest."""
        assert TWO_PARTS.area == pytest.approx(2.0)
        assert TWO_PARTS.bounds == BoundingBox(0, 0, 6, 6)
        assert TWO_PARTS.distance(ShapelyGeometry(Point(3, 3))) == pytest.approx(
            2 * 2**0.5
        )

    def test_z_is_ignored_by_every_predicate(self):
        """Points differing only in Z look identical to predicates, bounds, centroid."""
        low, high = ShapelyGeometry(Point(1, 1, 0)), ShapelyGeometry(Point(1, 1, 99))
        assert low.intersects(high) and low.contains(high)
        assert low.distance(high) == 0.0
        assert not low.touches(high)  # identical points: interiors meet
        assert low.centroid == Coordinate2D(1.0, 1.0)
        assert low.bounds == BoundingBox(1, 1, 1, 1)
        assert SQUARE.contains(ShapelyGeometry(Point(1, 1, 7)))


class TestOperands:
    """How predicates read the other operand: exact, by bounds, or refused."""

    def test_a_bounding_box_operand_is_converted_exactly(self):
        """A BoundingBox operand is exact: edge segments, touching and distance."""
        outer = ShapelyGeometry.from_bounds(BoundingBox(0, 0, 10, 10))
        assert outer.contains(BoundingBox(0, 0, 10, 0))  # a segment on the edge
        assert outer.touches(BoundingBox(10, 0, 12, 4))
        assert outer.distance(BoundingBox(13, 0, 14, 4)) == pytest.approx(3.0)
        assert TRIANGLE.contains(BoundingBox(1, 0, 2, 0))
        assert not TRIANGLE.intersects(BoundingBox(3, 2, 4, 3))

    def test_another_geometry_is_compared_through_its_bounds(self):
        """An operand that is no Shapely geometry or box counts as its bounds."""
        beyond_hypotenuse = _box_like(BoundingBox(3, 2, 4, 3))
        straddling = _box_like(BoundingBox(1, 1, 3, 2))
        assert TRIANGLE.intersects(beyond_hypotenuse) is False
        assert TRIANGLE.intersects(straddling) is True
        assert TRIANGLE.contains(straddling) is False
        assert SQUARE.contains(_box_like(BoundingBox(0, 0, 1, 1))) is True
        assert SQUARE.distance(_box_like(BoundingBox(5, 0, 6, 1))) == 3.0

    @pytest.mark.parametrize("other", [None, 3, "box", (0, 0, 1, 1), object()])
    def test_a_non_geometry_operand_is_a_type_error(self, other):
        """None, numbers, strings and tuples raise TypeError in every predicate."""
        for predicate in (SQUARE.contains, SQUARE.intersects, SQUARE.touches):
            with pytest.raises(TypeError, match="Expected a geometry"):
                predicate(other)
        with pytest.raises(TypeError):
            SQUARE.distance(other)

    def test_non_finite_bounding_box_operand_is_refused(self):
        """A BoundingBox operand holding NaN raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            SQUARE.intersects(BoundingBox(float("nan"), 0, 1, 1))


# ---------------------------------------------------------------------------
# Equality and hashing
# ---------------------------------------------------------------------------


class TestValueSemantics:
    """Equality, hashing, copying and repr of the value object."""

    def test_equal_geometries_have_equal_hashes(self):
        """Equal geometries hash alike and collapse in a set."""
        twin = ShapelyGeometry(Polygon([(0, 0), (4, 0), (0, 3)]))
        assert twin == TRIANGLE
        assert hash(twin) == hash(TRIANGLE)
        assert len({TRIANGLE, twin, SQUARE}) == 2

    def test_negative_zero_is_zero(self):
        """-0.0 and 0.0 give equal values, equal hashes and identical dicts."""
        a, b = ShapelyGeometry(Point(0.0, 1)), ShapelyGeometry(Point(-0.0, 1))
        assert a == b
        assert hash(a) == hash(b)
        assert a.to_dict() == b.to_dict()
        assert str(b.to_dict()["coordinates"][0]) == "0.0"

    def test_same_area_from_another_start_vertex_is_a_different_value(self):
        """A rotated ring is another value yet topologically the same shape."""
        rotated = ShapelyGeometry(Polygon([(4, 0), (0, 3), (0, 0)]))
        assert rotated != TRIANGLE
        assert rotated.shape.equals(TRIANGLE.shape)  # topologically the same
        assert not rotated.touches(TRIANGLE)
        assert rotated.contains(TRIANGLE) and TRIANGLE.contains(rotated)

    def test_z_distinguishes_points(self):
        """Points differing in Z, or with and without Z, are different values."""
        assert ShapelyGeometry(Point(1, 1, 2)) != ShapelyGeometry(Point(1, 1, 3))
        assert ShapelyGeometry(Point(1, 1, 2)) != ShapelyGeometry(Point(1, 1))

    def test_not_equal_to_other_types(self):
        """A geometry never equals a BoundingBox, its dict or a string."""
        assert SQUARE != BoundingBox(0, 0, 2, 2)
        assert SQUARE != SQUARE.to_dict()
        assert SQUARE != "square"

    def test_survives_copy_and_pickle(self):
        """Deep copies and pickle round trips give equal geometries."""
        assert copy.deepcopy(RING_WITH_HOLE) == RING_WITH_HOLE
        assert pickle.loads(pickle.dumps(TWO_PARTS)) == TWO_PARTS

    def test_repr_is_short_and_names_the_type(self):
        """The repr names the type and bounds, never the full coordinate list."""
        text = repr(RING_WITH_HOLE)
        assert text.startswith("ShapelyGeometry(Polygon")
        assert "POLYGON" not in text


# ---------------------------------------------------------------------------
# Serialisation
# ---------------------------------------------------------------------------

ROUND_TRIP = {
    "point": Point(1.5, -2.25),
    "point 3d": Point(1, 2, 3.5),
    "line": LineString([(0, 0), (1, 1), (2, 0)]),
    "line 3d": LineString([(0, 0, 1), (1, 1, 2)]),
    "polygon": Polygon([(0, 0), (4, 0), (0, 3)]),
    "polygon hole": RING_WITH_HOLE.shape,
    "multipolygon": TWO_PARTS.shape,
    "awkward floats": Polygon([(0.1, 1 / 3), (1e70, 5e-324), (-1e-300, 2**53 + 2.0)]),
}


class TestSerialisation:
    """The canonical to_dict / from_dict form."""

    def test_canonical_form_of_a_square(self):
        """A square serialises to the documented keys, key order and closed ring."""
        assert SQUARE.to_dict() == {
            "type": SHAPELY_GEOMETRY_TYPE,
            "geometry_type": "Polygon",
            "coordinates": [
                [[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0], [0.0, 0.0]]
            ],
        }
        assert list(SQUARE.to_dict()) == ["type", "geometry_type", "coordinates"]

    def test_canonical_form_of_points_and_lines(self):
        """Points are flat positions, lines are position lists, and Z is kept."""
        point = ShapelyGeometry(Point(1, 2)).to_dict()
        assert point["coordinates"] == [1.0, 2.0]
        point_3d = ShapelyGeometry(Point(1, 2, 3)).to_dict()
        assert point_3d["coordinates"] == [1.0, 2.0, 3.0]
        line = ShapelyGeometry(LineString([(0, 0), (1, 2)])).to_dict()
        assert line["coordinates"] == [[0.0, 0.0], [1.0, 2.0]]

    def test_multipolygon_nests_polygons_and_holes_follow_the_exterior(self):
        """Coordinates nest like GeoJSON: exterior then holes, one entry per part."""
        coordinates = RING_WITH_HOLE.to_dict()["coordinates"]
        assert len(coordinates) == 2  # exterior, then one hole
        assert len(coordinates[0]) == 5 and len(coordinates[1]) == 5
        parts = TWO_PARTS.to_dict()["coordinates"]
        assert len(parts) == 2 and len(parts[0]) == 1

    @pytest.mark.parametrize("shape", ROUND_TRIP.values(), ids=list(ROUND_TRIP))
    def test_round_trip_is_exact(self, shape):
        """JSON then from_dict restores an equal geometry, down to the WKB bytes."""
        geometry = ShapelyGeometry(shape)
        payload = json.loads(json.dumps(geometry.to_dict(), allow_nan=False))
        restored = ShapelyGeometry.from_dict(payload)
        assert restored == geometry
        assert restored.shape.wkb == geometry.shape.wkb
        assert restored.to_dict() == geometry.to_dict()

    def test_serialisation_is_deterministic(self):
        """Repeated serialisation and a round trip give identical JSON text."""
        text = json.dumps(RING_WITH_HOLE.to_dict(), sort_keys=True)
        assert json.dumps(RING_WITH_HOLE.to_dict(), sort_keys=True) == text
        assert json.dumps(
            ShapelyGeometry.from_dict(RING_WITH_HOLE.to_dict()).to_dict()
        ) == json.dumps(RING_WITH_HOLE.to_dict())

    def test_to_dict_shares_nothing_with_the_geometry(self):
        """Mutating a returned dict changes neither the geometry nor later dicts."""
        payload = SQUARE.to_dict()
        payload["coordinates"][0][0][0] = 99.0
        payload["geometry_type"] = "Point"
        assert SQUARE.to_dict()["coordinates"][0][0] == [0.0, 0.0]
        assert SQUARE.bounds == BoundingBox(0, 0, 2, 2)

    def test_from_dict_never_keeps_the_payload(self):
        """Mutating the payload after from_dict leaves the geometry unchanged."""
        payload = SQUARE.to_dict()
        restored = ShapelyGeometry.from_dict(payload)
        payload["coordinates"][0][1][0] = 50.0
        assert restored == SQUARE

    def test_from_dict_ignores_extra_keys(self):
        """Unknown payload keys are ignored, as BoundingBox.from_dict does."""
        payload = {**SQUARE.to_dict(), "note": "ignored"}
        assert ShapelyGeometry.from_dict(payload) == SQUARE

    def test_from_dict_accepts_tuples(self):
        """Tuples are accepted in place of lists in the coordinates."""
        payload = {
            "type": SHAPELY_GEOMETRY_TYPE,
            "geometry_type": "LineString",
            "coordinates": ((0, 0), (1, 1)),
        }
        assert ShapelyGeometry.from_dict(payload).shape.geom_type == "LineString"


def _payload(geometry_type, coordinates):
    return {
        "type": SHAPELY_GEOMETRY_TYPE,
        "geometry_type": geometry_type,
        "coordinates": coordinates,
    }


CLOSED = [[0, 0], [4, 0], [4, 4], [0, 4], [0, 0]]


class TestHostilePayloads:
    """from_dict treats its payload as hostile: only TypeError or ValueError."""

    @pytest.mark.parametrize("payload", [None, [], "polygon", 3, [SQUARE.to_dict()]])
    def test_a_non_mapping_is_a_type_error(self, payload):
        """None, lists, strings and numbers raise TypeError."""
        with pytest.raises(TypeError):
            ShapelyGeometry.from_dict(payload)  # type: ignore[arg-type]

    @pytest.mark.parametrize(
        "kind", [None, "bounding_box", "", 3, ["shapely_geometry"]]
    )
    def test_a_foreign_discriminator_is_a_value_error(self, kind):
        """A wrong or non-string type tag raises ValueError."""
        with pytest.raises(ValueError, match="Expected type"):
            ShapelyGeometry.from_dict({**SQUARE.to_dict(), "type": kind})

    @pytest.mark.parametrize(
        "geometry_type",
        [
            None,
            "",
            "Circle",
            "polygon",
            "MultiPoint",
            "GeometryCollection",
            7,
            ["Point"],
            {},
        ],
    )
    def test_an_unknown_geometry_type_is_a_value_error(self, geometry_type):
        """An unsupported, mistyped or unhashable geometry_type raises ValueError."""
        with pytest.raises(ValueError, match="Unsupported geometry_type"):
            ShapelyGeometry.from_dict(_payload(geometry_type, [0, 0]))

    @pytest.mark.parametrize(
        "geometry_type, coordinates",
        [
            ("Point", 5),
            ("Point", "0 0"),
            ("Point", {"x": 0, "y": 0}),
            ("Point", [[0, 0], [1, 1]]),
            ("Point", [0, "1"]),
            ("Point", [True, 0]),
            ("Point", [None, 0]),
            ("LineString", [0, 0]),
            ("LineString", [[0, 0], 5]),
            ("Polygon", [5]),
            ("Polygon", [[5, 6, 7, 8]]),
            ("MultiPolygon", [5]),
        ],
    )
    def test_a_wrong_type_is_a_type_error(self, geometry_type, coordinates):
        """Coordinates of the wrong nesting or element type raise TypeError."""
        with pytest.raises(TypeError):
            ShapelyGeometry.from_dict(_payload(geometry_type, coordinates))

    @pytest.mark.parametrize(
        "geometry_type, coordinates",
        [
            ("Point", None),
            ("Point", []),
            ("Point", [1]),
            ("Point", [[0, 0]]),
            ("Point", [1, 2, 3, 4]),
            ("Point", [float("nan"), 0]),
            ("Point", [0, float("inf")]),
            ("Point", [0, -float("inf")]),
            ("Point", [0, 10**400]),
            ("LineString", []),
            ("LineString", [[0, 0]]),
            ("LineString", [[0, 0], [1]]),
            ("LineString", [[0, 0], [1, 1, 1]]),
            ("LineString", [[1, 1], [1, 1]]),
            ("Polygon", []),
            ("Polygon", [[]]),
            ("Polygon", [[[0, 0], [1, 0], [0, 0]]]),
            ("Polygon", [[[0, 0], [4, 0], [4, 4], [0, 4]]]),  # open ring
            ("Polygon", [[[0, 0], [4, 4], [4, 0], [0, 4], [0, 0]]]),  # bowtie
            ("Polygon", [[[0, 0], [1, 0], [2, 0], [0, 0]]]),  # collapsed
            ("Polygon", [CLOSED, [[1, 1], [2, 1], [1, 1]]]),  # hole too short
            (
                "Polygon",
                [CLOSED, [[1, 1, 9], [2, 1, 9], [2, 2, 9], [1, 1, 9]]],
            ),  # 2D + 3D
            ("MultiPolygon", []),
            ("MultiPolygon", [[]]),
            ("Polygon", CLOSED),  # a ring where a polygon is expected
            ("MultiPolygon", [CLOSED]),
        ],
    )
    def test_a_malformed_geometry_is_a_value_error(self, geometry_type, coordinates):
        """Wrong arity, NaN, open rings and invalid shapes raise ValueError."""
        with pytest.raises(ValueError):
            ShapelyGeometry.from_dict(_payload(geometry_type, coordinates))

    def test_a_hole_outside_the_shell_is_refused(self):
        """A hole lying outside its shell makes an invalid polygon."""
        outside = [[10, 10], [12, 10], [12, 12], [10, 12], [10, 10]]
        with pytest.raises(ValueError, match="invalid Polygon"):
            ShapelyGeometry.from_dict(_payload("Polygon", [CLOSED, outside]))

    def test_overlapping_parts_of_a_multipolygon_are_refused(self):
        """Overlapping parts make an invalid MultiPolygon."""
        shifted = [[2, 2], [6, 2], [6, 6], [2, 6], [2, 2]]
        with pytest.raises(ValueError, match="invalid MultiPolygon"):
            ShapelyGeometry.from_dict(_payload("MultiPolygon", [[CLOSED], [shifted]]))

    def test_mixed_dimensions_are_refused_before_building(self):
        """2-D and 3-D positions in one geometry are refused before GEOS sees them."""
        with pytest.raises(ValueError, match="2-D or all be 3-D"):
            ShapelyGeometry.from_dict(_payload("LineString", [[0, 0], [1, 1, 1]]))

    def test_nothing_but_type_or_value_error_escapes(self):
        """Fuzz: mutate a valid payload at random; only TypeError/ValueError."""
        rng = random.Random(1234)
        junk = [None, "x", [], {}, True, -1, 10**400, float("nan"), float("inf"), [[]]]

        def mutate(node):
            if isinstance(node, list) and node and rng.random() < 0.7:
                copy_ = list(node)
                index = rng.randrange(len(copy_))
                copy_[index] = mutate(copy_[index])
                return copy_
            return rng.choice(junk)

        for geometry in (SQUARE, TRIANGLE, RING_WITH_HOLE, TWO_PARTS):
            valid = geometry.to_dict()  # once: every to_dict call leaves an artifact
            for _ in range(150):
                payload = dict(valid)  # mutate() copies along its path, not valid
                if rng.random() < 0.15:
                    payload[rng.choice(["type", "geometry_type"])] = rng.choice(junk)
                else:
                    payload["coordinates"] = mutate(payload["coordinates"])
                try:
                    ShapelyGeometry.from_dict(payload)
                except (TypeError, ValueError):
                    pass

    def test_usable_as_the_injected_deserialiser(self):
        """from_dict works as a bare callable, the way GeometricSpace injects it."""
        restored = ShapelyGeometry.from_dict(TRIANGLE.to_dict())
        assert restored == TRIANGLE
