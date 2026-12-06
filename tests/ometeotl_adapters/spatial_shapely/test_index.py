"""Tests for ShapelySpatialIndex against the SpatialIndex contract and a linear scan."""

import random

import pytest

from ometeotl_adapters.spatial_shapely import ShapelyGeometry, ShapelySpatialIndex
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_foundations.spatial.spatial_extent import SpatialExtent
from ometeotl_foundations.spatial.spatial_index import SpatialIndex
from ometeotl_foundations.spatial.spatial_map import SpatialMap

NAN = float("nan")
INF = float("inf")


def _index(**entries) -> ShapelySpatialIndex:
    index = ShapelySpatialIndex()
    for object_id, rect in entries.items():
        index.insert(object_id, BoundingBox(*rect))
    return index


class TestContract:
    """Behaviour required by the SpatialIndex protocol."""

    def test_satisfies_the_spatial_index_protocol(self):
        """The index passes the structural SpatialIndex protocol check."""
        assert isinstance(ShapelySpatialIndex(), SpatialIndex)

    def test_an_empty_index_answers_nothing(self):
        """Queries on an empty index return empty lists, whatever the window."""
        index = ShapelySpatialIndex()
        assert index.query(BoundingBox(-1e9, -1e9, 1e9, 1e9)) == []
        assert index.query_point(Coordinate2D(0, 0)) == []
        assert len(index) == 0 and "a" not in index

    def test_query_returns_the_intersecting_ids_sorted(self):
        """Query returns exactly the intersecting ids, in sorted order."""
        index = _index(z=(0, 0, 5, 5), a=(3, 3, 8, 8), m=(20, 20, 30, 30))
        assert index.query(BoundingBox(4, 4, 6, 6)) == ["a", "z"]
        assert index.query(BoundingBox(40, 40, 50, 50)) == []

    def test_boundary_contact_counts_as_intersection(self):
        """Sharing an edge or a corner intersects; a gap, however small, does not."""
        index = _index(a=(0, 0, 5, 5))
        assert index.query(BoundingBox(5, 0, 9, 5)) == ["a"]  # shared edge
        assert index.query(BoundingBox(5, 5, 9, 9)) == ["a"]  # shared corner
        assert index.query(BoundingBox(5.001, 0, 9, 5)) == []

    def test_query_point_includes_the_boundary(self):
        """Points on edges and corners are in the box; points beyond are not."""
        index = _index(a=(0, 0, 5, 5))
        for corner in [(0, 0), (5, 5), (0, 5), (5, 0), (2.5, 0), (5, 2.5)]:
            assert index.query_point(Coordinate2D(*corner)) == ["a"]
        assert index.query_point(Coordinate2D(2, 2)) == ["a"]
        assert index.query_point(Coordinate2D(5.0001, 2)) == []

    def test_degenerate_entries_and_windows_work(self):
        """Point and segment entries and zero-extent windows are found."""
        index = _index(point=(2, 2, 2, 2), segment=(0, 3, 6, 3), box=(0, 0, 1, 1))
        assert index.query(BoundingBox(2, 2, 2, 2)) == ["point"]
        assert index.query(BoundingBox(3, 0, 3, 9)) == ["segment"]
        assert index.query(BoundingBox(1, 1, 1, 1)) == ["box"]
        assert index.query_point(Coordinate2D(2, 2)) == ["point"]
        assert index.query_point(Coordinate2D(6, 3)) == ["segment"]
        assert index.query(BoundingBox(0, 0, 6, 3)) == ["box", "point", "segment"]

    def test_inserting_an_existing_id_replaces_its_bounds(self):
        """Re-inserting an id replaces its bounds and does not duplicate it."""
        index = _index(a=(0, 0, 1, 1))
        index.insert("a", BoundingBox(10, 10, 11, 11))
        assert len(index) == 1
        assert index.query(BoundingBox(0, 0, 1, 1)) == []
        assert index.query(BoundingBox(10, 10, 11, 11)) == ["a"]

    def test_remove_then_insert_moves_an_entry(self):
        """Remove then insert is the documented way to move an entry."""
        index = _index(a=(0, 0, 1, 1))
        index.remove("a")
        index.insert("a", BoundingBox(5, 5, 6, 6))
        assert index.query_point(Coordinate2D(0, 0)) == []
        assert index.query_point(Coordinate2D(5, 5)) == ["a"]

    def test_removing_a_missing_id_is_a_no_op(self):
        """Removing an unknown id changes nothing and raises nothing."""
        index = _index(a=(0, 0, 1, 1))
        index.remove("missing")
        index.remove("missing")
        assert len(index) == 1 and index.query_point(Coordinate2D(0, 0)) == ["a"]
        ShapelySpatialIndex().remove("anything")

    def test_removed_ids_are_not_returned(self):
        """A removed id never appears in later query results."""
        index = _index(a=(0, 0, 1, 1), b=(0, 0, 1, 1))
        index.remove("a")
        assert index.query(BoundingBox(0, 0, 1, 1)) == ["b"]
        index.remove("b")
        assert index.query(BoundingBox(0, 0, 1, 1)) == []
        assert len(index) == 0

    def test_the_stored_bounds_are_not_aliased(self):
        """Mutating a returned id list does not affect later queries."""
        bounds = BoundingBox(0, 0, 1, 1)
        index = ShapelySpatialIndex()
        index.insert("a", bounds)
        result = index.query(BoundingBox(0, 0, 1, 1))
        result.append("injected")
        assert index.query(BoundingBox(0, 0, 1, 1)) == ["a"]

    def test_integer_and_float_bounds_mix(self):
        """Integer and float bounds compare correctly within one index."""
        index = ShapelySpatialIndex()
        index.insert("a", BoundingBox(0, 0, 1, 1))
        index.insert("b", BoundingBox(0.5, 0.5, 1.5, 1.5))
        assert index.query(BoundingBox(1, 1, 1, 1)) == ["a", "b"]


class TestHostileInput:
    """Invalid arguments are refused and leave the index untouched."""

    @pytest.mark.parametrize("object_id", [1, None, b"a", ("a",)])
    def test_an_id_that_is_not_a_string_is_a_type_error(self, object_id):
        """A non-string id raises TypeError on insert."""
        with pytest.raises(TypeError, match="object_id"):
            ShapelySpatialIndex().insert(object_id, BoundingBox(0, 0, 1, 1))

    @pytest.mark.parametrize("bounds", [None, (0, 0, 1, 1), "box", 3])
    def test_bounds_that_are_not_a_bounding_box_are_a_type_error(self, bounds):
        """Insert and query refuse bounds that are not a BoundingBox."""
        index = _index(a=(0, 0, 1, 1))
        with pytest.raises(TypeError, match="BoundingBox"):
            index.insert("b", bounds)
        with pytest.raises(TypeError, match="BoundingBox"):
            index.query(bounds)
        assert len(index) == 1

    @pytest.mark.parametrize("bad", [NAN, INF, -INF])
    def test_non_finite_bounds_are_refused_and_leave_the_index_intact(self, bad):
        """NaN or infinite bounds raise ValueError and change nothing."""
        index = _index(a=(0, 0, 1, 1))
        # BoundingBox accepts -inf only as a minimum and inf only as a maximum.
        positions = {NAN: range(4), INF: (2, 3), -INF: (0, 1)}[bad]
        for position in positions:
            rect = [0, 0, 1, 1]
            rect[position] = bad
            with pytest.raises(ValueError, match="finite"):
                index.insert("b", BoundingBox(*rect))
            with pytest.raises(ValueError, match="finite"):
                index.query(BoundingBox(*rect))
        assert len(index) == 1 and index.query(BoundingBox(0, 0, 1, 1)) == ["a"]

    @pytest.mark.parametrize("bad", [NAN, INF])
    def test_a_non_finite_query_point_is_refused(self, bad):
        """A NaN or infinite query point raises ValueError."""
        with pytest.raises(ValueError, match="finite"):
            _index(a=(0, 0, 1, 1)).query_point(Coordinate2D(bad, 0))

    @pytest.mark.parametrize("point", [None, (0, 0), "0,0"])
    def test_a_query_point_of_the_wrong_type_is_a_type_error(self, point):
        """A tuple or a string in place of a Coordinate2D raises TypeError."""
        with pytest.raises(TypeError, match="Coordinate2D"):
            _index(a=(0, 0, 1, 1)).query_point(point)

    def test_removing_with_an_unhashable_id_does_not_corrupt_the_index(self):
        """An unhashable id raises TypeError and leaves the entries intact."""
        index = _index(a=(0, 0, 1, 1))
        with pytest.raises(TypeError):
            index.remove(["a"])  # type: ignore[arg-type]
        assert index.query(BoundingBox(0, 0, 1, 1)) == ["a"]


def _scan(entries, window):
    return sorted(i for i, b in entries.items() if b.intersects(window))


def _scan_point(entries, point):
    return sorted(i for i, b in entries.items() if b.contains_point(point))


def _random_box(rng):
    """Boxes on a coarse grid (many boundary contacts), some degenerate."""
    x0, y0 = rng.randint(0, 24), rng.randint(0, 24)
    kind = rng.random()
    width = 0 if kind < 0.1 else rng.randint(0, 6)
    height = 0 if 0.1 <= kind < 0.2 else rng.randint(0, 6)
    if rng.random() < 0.15:
        x0, y0 = x0 + rng.choice([0.1, 0.25, 1 / 3]), y0 + rng.choice([0.1, 0.5])
    return BoundingBox(x0, y0, x0 + width, y0 + height)


class _CountingIndex(ShapelySpatialIndex):
    """Counts how many times the STRtree snapshot is rebuilt."""

    def __init__(self) -> None:
        super().__init__()
        self.builds = 0

    def _rebuild_if_needed(self) -> None:
        before = self._tree
        super()._rebuild_if_needed()
        self.builds += self._tree is not before


class TestEquivalenceWithALinearScan:
    """The index agrees with a brute-force BoundingBox scan after any operation mix."""

    def test_random_interleaved_operations_match_a_brute_force_scan(self):
        """Seeded: inserts, replacements, removals and queries, thousands of times.

        The ids pool is wider than the 32-entry rebuild threshold, so the
        snapshot is rebuilt several times and every query also meets stale,
        replaced and removed entries of the previous snapshot.
        """
        rng = random.Random(20261206)
        index = _CountingIndex()
        entries = {}
        ids = [f"o{n:03d}" for n in range(300)]
        queries = 0
        for _ in range(3000):
            roll = rng.random()
            if roll < 0.35:
                object_id, bounds = rng.choice(ids), _random_box(rng)
                index.insert(object_id, bounds)
                entries[object_id] = bounds
            elif roll < 0.5:
                object_id = rng.choice(ids)
                index.remove(object_id)
                entries.pop(object_id, None)
            elif roll < 0.8:
                window = _random_box(rng)
                assert index.query(window) == _scan(entries, window)
                queries += 1
            else:
                point = Coordinate2D(rng.randint(0, 60) / 2, rng.randint(0, 60) / 2)
                assert index.query_point(point) == _scan_point(entries, point)
                queries += 1
            assert len(index) == len(entries)
        assert queries > 1000
        assert index.builds >= 5  # the snapshot was rebuilt, then reused

    def test_bulk_load_then_queries_matches_a_scan(self):
        """One snapshot built after a bulk load answers every query like a scan."""
        rng = random.Random(7)
        index, entries = ShapelySpatialIndex(), {}
        for n in range(400):
            bounds = _random_box(rng)
            index.insert(f"b{n:03d}", bounds)
            entries[f"b{n:03d}"] = bounds
        for _ in range(300):
            window = _random_box(rng)
            assert index.query(window) == _scan(entries, window)

    def test_moving_one_entry_between_queries_matches_a_scan(self):
        """The simulation-tick workload: remove + insert one entry, then query."""
        rng = random.Random(11)
        index, entries = ShapelySpatialIndex(), {}
        for n in range(200):
            entries[f"m{n:03d}"] = _random_box(rng)
            index.insert(f"m{n:03d}", entries[f"m{n:03d}"])
        window = BoundingBox(0, 0, 30, 30)
        assert index.query(window) == _scan(entries, window)
        for step in range(150):
            object_id = f"m{rng.randrange(200):03d}"
            index.remove(object_id)
            entries[object_id] = _random_box(rng)
            index.insert(object_id, entries[object_id])
            probe = _random_box(rng)
            assert index.query(probe) == _scan(entries, probe), step

    def test_the_snapshot_is_reused_until_enough_entries_changed(self):
        """The tree is rebuilt only once enough entries changed since the last build."""
        rng = random.Random(21)
        index = _CountingIndex()
        for n in range(300):
            index.insert(f"r{n:03d}", _random_box(rng))
        window = BoundingBox(0, 0, 30, 30)
        index.query(window)
        index.query(window)
        assert index.builds == 1  # one build for the bulk load, none for a re-query
        for n in range(20):  # a few moves stay below the rebuild threshold
            index.remove(f"r{n:03d}")
            index.insert(f"r{n:03d}", _random_box(rng))
            index.query(window)
        assert index.builds == 1
        for n in range(40):  # many moves do not
            index.insert(f"r{n + 100:03d}", _random_box(rng))
        index.query(window)
        assert index.builds == 2
        index.query(window)
        assert index.builds == 2

    def test_a_small_index_never_builds_a_tree(self):
        """Few changed entries are scanned directly and no tree is ever built."""
        index = _CountingIndex()
        for n in range(20):
            index.insert(f"t{n:02d}", BoundingBox(n, n, n + 1, n + 1))
        assert index.query(BoundingBox(5, 5, 6, 6)) == ["t04", "t05", "t06"]
        assert index.builds == 0

    def test_emptying_a_built_index_leaves_nothing(self):
        """Removing every entry of a built index empties it, and it stays usable."""
        rng = random.Random(5)
        index = ShapelySpatialIndex()
        for n in range(120):
            index.insert(f"e{n:03d}", _random_box(rng))
        everything = BoundingBox(-1, -1, 100, 100)
        assert len(index.query(everything)) == 120  # builds the snapshot
        for n in range(120):
            index.remove(f"e{n:03d}")
        assert index.query(everything) == []
        index.insert("again", BoundingBox(1, 1, 2, 2))
        assert index.query(everything) == ["again"]

    def test_results_are_the_same_whatever_the_insertion_order(self):
        """Insertion order does not change query results."""
        rng = random.Random(3)
        boxes = {f"s{n:03d}": _random_box(rng) for n in range(80)}
        forward, backward = ShapelySpatialIndex(), ShapelySpatialIndex()
        for object_id in boxes:
            forward.insert(object_id, boxes[object_id])
        for object_id in reversed(list(boxes)):
            backward.insert(object_id, boxes[object_id])
        window = BoundingBox(5, 5, 20, 20)
        assert forward.query(window) == backward.query(window)


class TestFloatNormalisation:
    """Entries are compared as float64 on both paths: the scan and the tree."""

    ENTRY = BoundingBox(2**53 + 1, 0, 2**53 + 1, 1)  # not exact in a float64
    WINDOW = BoundingBox(2**53, 0, 2**53, 1)  # the float64 the entry rounds to

    def test_one_entry_and_forty_answer_alike(self):
        """The 2**53 + 1 case: no tree (1 entry) and a tree (40) must agree."""
        single = _CountingIndex()
        single.insert("e00", self.ENTRY)
        assert single.query(self.WINDOW) == ["e00"]
        assert single.builds == 0  # answered by the scan

        crowd = _CountingIndex()
        for n in range(40):
            crowd.insert(f"e{n:02d}", self.ENTRY)
        everyone = [f"e{n:02d}" for n in range(40)]
        assert crowd.query(self.WINDOW) == everyone
        assert crowd.builds == 1  # answered by the tree

    def test_answers_do_not_change_across_a_rebuild(self):
        """The same query before and after the snapshot is rebuilt gives one answer."""
        index = _CountingIndex()
        for n in range(40):
            index.insert(f"e{n:02d}", self.ENTRY)
        everyone = [f"e{n:02d}" for n in range(40)]
        assert index.query(self.WINDOW) == everyone  # builds the snapshot
        index.insert("e00", self.ENTRY)  # dirty: now answered by the scan
        index.remove("e01")
        expected = [i for i in everyone if i != "e01"]
        assert index.query(self.WINDOW) == expected
        for n in range(40, 80):  # enough changes to force a rebuild
            index.insert(f"e{n:02d}", self.ENTRY)
        assert index.query(self.WINDOW) == expected + [
            f"e{n:02d}" for n in range(40, 80)
        ]
        assert index.builds == 2

    def test_a_window_is_rounded_like_an_entry(self):
        """A window of Python ints and one of floats are the same query."""
        index = ShapelySpatialIndex()
        index.insert("a", BoundingBox(2**53, 0, 2**53 + 1, 1))
        assert index.query(BoundingBox(2**53 + 1, 0, 2**53 + 1, 1)) == ["a"]
        assert index.query(BoundingBox(float(2**53 + 1), 0.0, 2.0**53, 1.0)) == ["a"]
        assert index.query(BoundingBox(2**53 + 2, 0, 2**53 + 4, 1)) == []

    def test_query_point_rounds_the_same_way(self):
        """A point given as 2**53 + 1 finds an entry at float(2**53)."""
        index = ShapelySpatialIndex()
        for n in range(40):
            index.insert(f"p{n:02d}", self.ENTRY)
        assert len(index.query_point(Coordinate2D(2**53, 0.5))) == 40
        assert len(index.query_point(Coordinate2D(2**53 + 1, 0.5))) == 40


class TestSpatialMapParity:
    """The index must answer what SpatialMap's linear scan answers."""

    def _map_and_index(self):
        rng = random.Random(99)
        spatial_map: SpatialMap = SpatialMap()
        index = ShapelySpatialIndex()
        for n in range(150):
            bounds = _random_box(rng)
            spatial_map.set_extent(
                f"x{n:03d}", SpatialExtent(space_id="ref", geometry=bounds)
            )
            index.insert(f"x{n:03d}", bounds)
        return spatial_map, index, rng

    def test_ids_intersecting_equals_query(self):
        """SpatialMap.ids_intersecting and the index query return identical lists."""
        spatial_map, index, rng = self._map_and_index()
        for _ in range(100):
            window = _random_box(rng)
            assert index.query(window) == spatial_map.ids_intersecting(window)

    def test_ids_containing_point_equals_query_point(self):
        """ids_containing_point and query_point return identical lists."""
        spatial_map, index, rng = self._map_and_index()
        for _ in range(100):
            point = Coordinate2D(rng.randint(0, 60) / 2, rng.randint(0, 60) / 2)
            assert index.query_point(point) == spatial_map.ids_containing_point(point)

    def test_a_map_of_shapely_geometries_answers_like_one_of_boxes(self):
        """A SpatialMap of ShapelyGeometry rectangles answers like one of boxes."""
        rng = random.Random(41)
        boxes: SpatialMap = SpatialMap()
        shapes: SpatialMap = SpatialMap()
        for n in range(100):
            bounds = _random_box(rng)
            boxes.set_extent(f"g{n:03d}", SpatialExtent("ref", bounds))
            shapes.set_extent(
                f"g{n:03d}", SpatialExtent("ref", ShapelyGeometry.from_bounds(bounds))
            )
        for _ in range(100):
            window = _random_box(rng)
            point = Coordinate2D(rng.randint(0, 60) / 2, rng.randint(0, 60) / 2)
            assert shapes.ids_intersecting(window) == boxes.ids_intersecting(window)
            assert shapes.ids_containing_point(point) == boxes.ids_containing_point(
                point
            )
