"""Shapely geometries inside the foundations: relation derivation and round trips.

The layout tests run ``derive_space_relations`` twice, once on BoundingBox
spaces and once on backend-made spaces, and require the same relation graph.
The non-rectangular tests are where Shapely is exact and BoundingBox is not.
"""

import json
import random

import pytest

from ometeotl_adapters.spatial_shapely import ShapelyGeometry, ShapelySpatialBackend
from ometeotl_core.model.spaces import Space
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinate_system import WGS84
from ometeotl_foundations.spatial.coordinates import Coordinate2D, Coordinate3D
from ometeotl_foundations.spatial.geometric_space import GeometricSpace
from ometeotl_foundations.spatial.relation_derivation import derive_space_relations
from ometeotl_foundations.spatial.spatial_extent import SpatialExtent
from ometeotl_foundations.spatial.spatial_map import SpatialMap
from tests.ometeotl_adapters.spatial_shapely._helpers import (
    geometric_space,
    relations,
)

BACKEND = ShapelySpatialBackend()

# id: (min_x, min_y, max_x, max_y) - a small country with every kind of contact
LAYOUT = {
    "country": (0, 0, 100, 100),
    "city": (10, 10, 40, 40),  # inside country
    "harbor": (30, 30, 60, 60),  # overlaps city, inside country
    "park": (40, 10, 50, 30),  # shares an edge with city and with harbor
    "airport": (60, 10, 80, 30),  # meets harbor at a corner only
    "lake": (100, 0, 120, 50),  # shares country's east edge
    "village": (102, 60, 110, 70),  # 2 away from country
    "island": (200, 200, 300, 300),  # alone
    "path": (0, 0, 100, 0),  # a segment on country's south edge
    "well": (50, 50, 50, 50),  # a point inside harbor
}


def _both(layout):
    boxes = [geometric_space(name, BoundingBox(*rect)) for name, rect in layout.items()]
    shapes = [
        geometric_space(name, BACKEND.make_bounding_box(*rect))
        for name, rect in layout.items()
    ]
    return boxes, shapes


class TestRectangleLayouts:
    """Backend rectangles derive the same relation graph as BoundingBox ones."""

    def test_the_layout_is_derived_as_expected(self):
        """The country layout yields the expected containment, overlap, adjacency."""
        _, shapes = _both(LAYOUT)
        found = relations(derive_space_relations(shapes, adjacency_tolerance=2.5))
        for expected in [
            ("country", "city", "contains_space"),
            ("country", "harbor", "contains_space"),
            ("country", "path", "contains_space"),
            ("country", "well", "contains_space"),
            ("harbor", "well", "contains_space"),
            ("city", "harbor", "intersects_with"),
            ("city", "park", "adjacent_to"),
            ("harbor", "park", "adjacent_to"),
            ("airport", "harbor", "adjacent_to"),
            ("country", "lake", "adjacent_to"),
            ("country", "village", "adjacent_to"),  # within the tolerance
        ]:
            assert expected in found, expected
        assert not any("island" in relation for relation in found)

    @pytest.mark.parametrize("tolerance", [0.0, 2.5])
    def test_same_graph_as_bounding_boxes(self, tolerance):
        """The graph equals the BoundingBox graph at zero and positive tolerance."""
        boxes, shapes = _both(LAYOUT)
        assert relations(
            derive_space_relations(shapes, adjacency_tolerance=tolerance)
        ) == relations(derive_space_relations(boxes, adjacency_tolerance=tolerance))

    @pytest.mark.parametrize(
        "flags",
        [
            {"derive_containment": False},
            {"derive_intersection": False},
            {"derive_adjacency": False},
        ],
        ids=["no contain", "no intersect", "no adjacent"],
    )
    def test_same_graph_with_each_relation_switched_off(self, flags):
        """Switching off one relation kind keeps the two graphs equal."""
        boxes, shapes = _both(LAYOUT)
        assert relations(
            derive_space_relations(shapes, adjacency_tolerance=2.5, **flags)
        ) == relations(derive_space_relations(boxes, adjacency_tolerance=2.5, **flags))

    def test_same_graph_on_random_layouts(self):
        """Seeded random layouts, degenerate boxes included, give equal graphs."""
        rng = random.Random(808)
        for _ in range(15):
            layout = {}
            for n in range(25):
                x, y = rng.randint(0, 14), rng.randint(0, 14)
                layout[f"s{n:02d}"] = (
                    x,
                    y,
                    x + rng.choice([0, 1, 2, 3, 5]),
                    y + rng.choice([0, 1, 2, 3, 5]),
                )
            boxes, shapes = _both(layout)
            for tolerance in (0.0, 1.0):
                assert relations(
                    derive_space_relations(shapes, adjacency_tolerance=tolerance)
                ) == relations(
                    derive_space_relations(boxes, adjacency_tolerance=tolerance)
                ), layout


def _triangle(*points):
    return BACKEND.make_polygon([Coordinate2D(x, y) for x, y in points])


def _pair(first, second, **options):
    graph = derive_space_relations(
        [geometric_space("a", first), geometric_space("b", second)], **options
    )
    return relations(graph)


class TestNonRectangularShapes:
    """Where BoundingBox approximates by bounds and Shapely stays exact."""

    def test_two_triangles_halving_a_square_are_adjacent(self):
        """Triangles with equal bounds are adjacent, not contained as bounds say."""
        lower = _triangle((0, 0), (4, 0), (0, 4))
        upper = _triangle((4, 0), (4, 4), (0, 4))
        assert lower.bounds == upper.bounds  # BoundingBox cannot tell them apart
        assert _pair(lower, upper) == [("a", "b", "adjacent_to")]
        assert _pair(lower.bounds, upper.bounds) == [("a", "b", "contains_space")]

    def test_triangles_meeting_at_a_vertex_are_adjacent(self):
        """A vertex contact is adjacency where bounds would claim containment."""
        big = _triangle((0, 0), (4, 0), (0, 4))
        small = _triangle((4, 0), (4, 3), (3, 3))  # shares the vertex (4, 0)
        assert big.bounds.contains(small.bounds)
        assert _pair(big, small) == [("a", "b", "adjacent_to")]
        assert _pair(big.bounds, small.bounds) == [("a", "b", "contains_space")]

    def test_overlapping_triangles_intersect_and_disjoint_ones_do_not(self):
        """Real overlap intersects; shapes with merely overlapping bounds do not."""
        base = _triangle((0, 0), (6, 0), (0, 6))
        crossing = _triangle((2, 2), (8, 2), (2, 8))  # overlaps near the hypotenuse
        beyond = _triangle((5, 5), (9, 5), (5, 9))  # bounds overlap, shapes do not
        assert _pair(base, crossing) == [("a", "b", "intersects_with")]
        assert base.bounds.intersects(beyond.bounds)
        assert _pair(base, beyond) == []
        assert _pair(base.bounds, beyond.bounds) == [("a", "b", "intersects_with")]

    def test_a_square_in_the_notch_of_an_l_shape_is_not_contained(self):
        """A square in an L's notch is adjacent, though the L's bounds contain it."""
        l_shape = _triangle((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        in_the_corner = BACKEND.make_bounding_box(2, 2, 4, 4)
        assert _pair(l_shape, in_the_corner) == [("a", "b", "adjacent_to")]
        assert _pair(l_shape.bounds, in_the_corner.bounds) == [
            ("a", "b", "contains_space")
        ]

    def test_a_gap_in_the_notch_is_measured_exactly(self):
        """The 0.5 gap to the notch walls is honoured by adjacency_tolerance."""
        l_shape = _triangle((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        floating = BACKEND.make_bounding_box(2.5, 2.5, 3.5, 3.5)
        assert _pair(l_shape, floating) == []
        assert _pair(l_shape, floating, adjacency_tolerance=0.4) == []
        assert _pair(l_shape, floating, adjacency_tolerance=0.5) == [
            ("a", "b", "adjacent_to")
        ]

    def test_a_disc_does_not_reach_the_corner_of_its_bounds(self):
        """A box at a disc's bounding corner is unrelated, adjacent within 0.2."""
        disc = BACKEND.make_buffer(BACKEND.make_point(Coordinate2D(0, 0)), 1.0)
        corner = BACKEND.make_bounding_box(0.8, 0.8, 2, 2)
        assert disc.bounds.intersects(corner.bounds)
        assert _pair(disc, corner) == []
        assert _pair(disc, corner, adjacency_tolerance=0.2) == [
            ("a", "b", "adjacent_to")
        ]

    def test_a_hole_is_not_part_of_the_space(self):
        """A space lying in a polygon's hole is not contained by it."""
        ring = ShapelyGeometry.from_dict(
            {
                "type": "shapely_geometry",
                "geometry_type": "Polygon",
                "coordinates": [
                    [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
                    [[3, 3], [3, 7], [7, 7], [7, 3], [3, 3]],
                ],
            }
        )
        inside_hole = BACKEND.make_bounding_box(4, 4, 6, 6)
        assert _pair(ring, inside_hole) == []
        assert _pair(ring.bounds, inside_hole.bounds) == [("a", "b", "contains_space")]

    def test_mixed_geometry_types_fall_back_to_bounds(self):
        """The foundations compare unlike types by bounds, whatever the adapter."""
        l_shape = _triangle((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        assert _pair(l_shape, BoundingBox(2, 2, 4, 4)) == [("a", "b", "contains_space")]


class TestSpaces:
    """Backend geometries inside GeometricSpace, SpatialExtent and SpatialMap."""

    def test_space_json_round_trip(self):
        """A GeometricSpace survives JSON and from_dict with the injected parser."""
        space = GeometricSpace(
            space=Space(id="tri"),
            geometry=_triangle((0, 0), (4, 0), (0, 3)),
            coordinate_system=WGS84,
            metadata={"source": "survey"},
        )
        payload = json.loads(json.dumps(space.to_dict(), allow_nan=False))
        restored = GeometricSpace.from_dict(payload, ShapelyGeometry.from_dict)
        assert restored.geometry == space.geometry
        assert restored.coordinate_system == WGS84
        assert restored.metadata == {"source": "survey"}
        assert restored.to_dict() == space.to_dict()

    def test_extent_json_round_trip(self):
        """A SpatialExtent holding a 3-D point survives JSON and from_dict."""
        extent = SpatialExtent(
            space_id="room",
            geometry=BACKEND.make_point_3d(Coordinate3D(1, 2, 3)),
        )
        payload = json.loads(json.dumps(extent.to_dict(), allow_nan=False))
        restored = SpatialExtent.from_dict(payload, ShapelyGeometry.from_dict)
        assert restored == extent

    def test_box_payload_is_refused(self):
        """A bounding_box payload raises ValueError in the Shapely deserialiser."""
        extent = SpatialExtent(space_id="room", geometry=BoundingBox(0, 0, 1, 1))
        with pytest.raises(ValueError, match="Expected type"):
            SpatialExtent.from_dict(extent.to_dict(), ShapelyGeometry.from_dict)

    def test_a_spatial_map_of_backend_geometries_is_exact(self):
        """Point lookups see an L-shape's notch, edges and vertices exactly."""
        extents: SpatialMap = SpatialMap()
        l_shape = _triangle((0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4))
        extents.set_extent("l", SpatialExtent("ref", l_shape))
        extents.set_extent(
            "sq", SpatialExtent("ref", BACKEND.make_bounding_box(0, 0, 4, 4))
        )
        notch = Coordinate2D(3, 3)
        assert extents.ids_containing_point(notch) == ["sq"]  # not "l": exact
        assert extents.ids_containing_point(Coordinate2D(4, 2)) == ["l", "sq"]  # edge
        assert extents.ids_containing_point(Coordinate2D(2, 2)) == ["l", "sq"]  # vertex
        assert extents.ids_intersecting(BoundingBox(3, 3, 3.5, 3.5)) == ["sq"]
        assert extents.ids_intersecting(BoundingBox(1, 1, 3, 3)) == ["l", "sq"]
