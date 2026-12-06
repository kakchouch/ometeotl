"""Audit artifacts of ShapelyGeometry.to_dict, captured by tests/conftest.py."""

import json

from shapely.geometry import Point, Polygon

from ometeotl_adapters.spatial_shapely import ShapelyGeometry
from tests.ometeotl_core._artifact_utils import (
    ADAPTER_SLUG_LIMIT,
    SHAPELY_TO_DICT_LAYER,
    artifact_directory,
    artifact_stem,
)

LABEL = "ShapelyGeometry_to_dict"


def _path(nodeid, counter):
    stem = artifact_stem(nodeid, LABEL, counter, max_slug=ADAPTER_SLUG_LIMIT)
    return artifact_directory(SHAPELY_TO_DICT_LAYER) / f"{stem}.json"


def test_to_dict_leaves_an_artifact(request):
    """A to_dict call writes its dict under the adapter layer, and only it does."""
    first, second = _path(request.node.nodeid, 1), _path(request.node.nodeid, 2)
    first.unlink(missing_ok=True)
    second.unlink(missing_ok=True)
    triangle = ShapelyGeometry(Polygon([(0, 0), (4, 0), (0, 3)]))
    other = ShapelyGeometry(Point(1, 2))

    # Equality, hashing and repr read the canonical dict without to_dict, so they
    # must not consume the capture's counter.
    assert triangle != other and hash(triangle) != hash(other) and repr(triangle)
    payload = triangle.to_dict()

    assert first.is_file()
    assert json.loads(first.read_text(encoding="utf-8")) == payload
    assert not second.exists()


def test_artifact_names_are_short_and_stable():
    """A long test id is cut and checksummed: deterministic, unique, path-safe."""
    nodeid = "tests/ometeotl_adapters/" + "very_long_name_" * 20 + "::test"
    stem = artifact_stem(nodeid, LABEL, 7, max_slug=ADAPTER_SLUG_LIMIT)
    assert stem == artifact_stem(nodeid, LABEL, 7, max_slug=ADAPTER_SLUG_LIMIT)
    assert len(stem) <= ADAPTER_SLUG_LIMIT + 1 + 8 + 2 + len(LABEL) + 2 + 3
    assert stem.endswith("__shapelygeometry_to_dict__007")
    other = artifact_stem(nodeid + "x", LABEL, 7, max_slug=ADAPTER_SLUG_LIMIT)
    assert other != stem  # the checksum covers the whole slug, not the cut part


def test_layers_without_a_limit_keep_the_whole_test_id():
    """Existing layers are unchanged: the full slug, the label, a 3-digit counter."""
    assert artifact_stem("a/b.py::T::t[x y]", "Space_to_dict", 12) == (
        "a_b_py_t_t_x_y__space_to_dict__012"
    )
