"""Audit artifacts of NetworkXGraph.to_dict, captured by tests/conftest.py."""

import json

from ometeotl_adapters.networks_networkx import NetworkXGraph
from tests.ometeotl_core._artifact_utils import (
    ADAPTER_SLUG_LIMIT,
    NETWORKX_TO_DICT_LAYER,
    artifact_directory,
    artifact_stem,
)

LABEL = "NetworkXGraph_to_dict"


def _path(nodeid, counter):
    stem = artifact_stem(nodeid, LABEL, counter, max_slug=ADAPTER_SLUG_LIMIT)
    return artifact_directory(NETWORKX_TO_DICT_LAYER) / f"{stem}.json"


def test_to_dict_leaves_an_artifact(request):
    """A to_dict call writes its dict under the adapter layer, and only it does."""
    first, second = _path(request.node.nodeid, 1), _path(request.node.nodeid, 2)
    first.unlink(missing_ok=True)
    second.unlink(missing_ok=True)
    graph = NetworkXGraph.create(directed=True)
    graph.add_node("a", {"pos": [1, 2]})
    graph.add_edge("a", "b", 2.5)
    other = NetworkXGraph.create()

    # Equality, repr, copies and the algorithms read the graph without to_dict,
    # so they must not consume the capture's counter.
    assert graph != other and repr(graph) and graph.edges() == [("a", "b")]
    assert graph.shortest_path("a", "b") == ["a", "b"]
    assert graph.to_networkx().number_of_edges() == 1
    payload = graph.to_dict()

    assert first.is_file()
    assert json.loads(first.read_text(encoding="utf-8")) == payload
    assert not second.exists()


def test_from_dict_and_from_adjacency_do_not_leave_artifacts(request):
    """Only to_dict is an export surface: loading writes nothing."""
    first = _path(request.node.nodeid, 1)
    first.unlink(missing_ok=True)
    graph = NetworkXGraph.create()
    graph.add_edge("a", "b")
    snapshot = graph.to_dict()  # the one export of this test
    first.unlink()
    NetworkXGraph.from_dict(snapshot)
    assert not first.exists()
