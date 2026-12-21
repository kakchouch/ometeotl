"""NetworkXGraph.to_dict / from_dict: round trips, both formats, hostile payloads."""

import copy
import json

import pytest

from ometeotl_adapters.networks_networkx import NetworkXGraph
from ometeotl_core.validation.syntactic import (
    MAX_PAYLOAD_DEPTH,
    parse_serialized_payload,
)
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from tests.ometeotl_adapters.networks_networkx._helpers import MATRIX, pair


@pytest.mark.parametrize("name", sorted(MATRIX))
def test_round_trip(name):
    """from_dict(to_dict()) is equal, and the dict survives JSON."""
    _, graph = pair(name)
    payload = graph.to_dict()
    assert NetworkXGraph.from_dict(payload) == graph
    assert NetworkXGraph.from_dict(json.loads(json.dumps(payload))) == graph


@pytest.mark.parametrize("name", sorted(MATRIX))
def test_adjacency_graph_payload_is_accepted(name):
    """A foundations payload loads into the adapter, and back."""
    reference, graph = pair(name)
    loaded = NetworkXGraph.from_dict(reference.to_dict())
    assert loaded == graph
    assert (
        AdjacencyGraph.from_dict(
            {**loaded.to_dict(), "type": "adjacency_graph"}
        ).to_dict()
        == reference.to_dict()
    )


def test_to_dict_is_deterministic_whatever_the_history():
    """Equal graphs built in different orders give the same dict and text."""
    one, two = NetworkXGraph.create(), NetworkXGraph.create()
    one.add_node("b", {"y": 1, "x": 2})
    one.add_edge("a", "b", 1.0)
    one.add_edge("c", "b", 2.0)
    two.add_edge("b", "c", 2.0)
    two.add_edge("b", "a", 1.0)
    two.add_node("b", {"x": 2, "y": 1})
    assert one == two
    assert json.dumps(one.to_dict()) == json.dumps(two.to_dict())


def test_from_dict_does_not_alias_its_payload():
    """Changing the payload afterwards leaves the graph unchanged."""
    payload = {
        "type": "networkx_graph",
        "directed": False,
        "nodes": {"a": {"pos": [1]}, "b": {}},
        "edges": [["a", "b", 2.0]],
    }
    snapshot = copy.deepcopy(payload)
    graph = NetworkXGraph.from_dict(payload)
    payload["nodes"]["a"]["pos"].append(2)
    payload["edges"].append(["a", "c", 1.0])
    assert graph.to_dict() == snapshot


@pytest.mark.parametrize("kind", [None, "", "graph", "networkx", "shapely_geometry", 1])
def test_unknown_types_are_a_value_error(kind):
    """Only the two graph formats are accepted."""
    with pytest.raises(ValueError):
        NetworkXGraph.from_dict({"type": kind, "nodes": {}, "edges": []})
    with pytest.raises(ValueError):
        NetworkXGraph.from_dict({"nodes": {}, "edges": []})


def _payload(**changes):
    base = {"type": "networkx_graph", "directed": False, "nodes": {}, "edges": []}
    return {**base, **changes}


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        "text",
        3,
        _payload(nodes="a"),
        _payload(edges="ab"),
        _payload(nodes={"a": 5}),
        _payload(nodes={"a": [1]}),
        _payload(nodes={None: {}}),
        _payload(edges=[["a", "b"]]),
        _payload(edges=[["a", "b", 1, 2]]),
        _payload(edges=[None]),
        _payload(edges=["abc"]),
        _payload(edges=[{"a": 1, "b": 2, "c": 3}]),
        _payload(edges=[[None, "b", 1.0]]),
        _payload(edges=[["a", None, 1.0]]),
        _payload(edges=[["a", "b", None]]),
        _payload(edges=[["a", "b", "heavy"]]),
        _payload(edges=[["a", "b", float("nan")]]),
        _payload(edges=[["a", "b", float("inf")]]),
        _payload(edges=[["a", "b", 10**400]]),
        _payload(edges=[["a", "b", [1]]]),
    ],
)
def test_hostile_payloads_raise_only_type_or_value_error(payload):
    """A malformed payload fails with TypeError or ValueError, never another."""
    with pytest.raises((TypeError, ValueError)):
        NetworkXGraph.from_dict(payload)


def test_parsed_text_with_non_finite_numbers_never_reaches_the_graph():
    """The guarded parser refuses NaN and 1e400 before the graph sees them."""
    for text in (
        '{"type": "networkx_graph", "nodes": {}, "edges": [["a", "b", NaN]]}',
        '{"type": "networkx_graph", "nodes": {}, "edges": [["a", "b", 1e400]]}',
    ):
        with pytest.raises(ValueError):
            data, _ = parse_serialized_payload(text, "auto")
            NetworkXGraph.from_dict(data)


def test_self_referencing_payload_is_a_value_error():
    """A payload that contains itself is refused, not followed until it crashes."""
    loop = {}
    loop["me"] = loop
    with pytest.raises(ValueError):
        NetworkXGraph.from_dict(_payload(nodes={"a": loop}))


def test_too_deep_metadata_is_a_value_error():
    """Nesting beyond the payload limit is refused before it can exhaust the stack."""
    deep = {}
    for _ in range(MAX_PAYLOAD_DEPTH + 50):
        deep = {"k": deep}
    with pytest.raises(ValueError):
        NetworkXGraph.from_dict(_payload(nodes={"a": deep}))


def test_shared_containers_expanding_enormously_are_refused():
    """A billion-laughs payload (aliases that expand) is a ValueError."""
    layer = ["x"] * 10
    for _ in range(12):
        layer = [layer] * 10
    with pytest.raises(ValueError):
        NetworkXGraph.from_dict(_payload(nodes={"a": {"k": layer}}))


@pytest.mark.parametrize("bad", ["false", "true", 0, 1, None])
def test_directed_flag_is_read_not_coerced(bad):
    """``"directed": "false"`` must not build a directed graph."""
    with pytest.raises(TypeError, match="'directed' must be a boolean"):
        NetworkXGraph.from_dict(_payload(directed=bad))


@pytest.mark.parametrize("bad", [True, "2.5"], ids=["bool", "str"])
def test_weight_is_read_not_coerced(bad):
    """The import path refuses what add_edge refuses, instead of converting it."""
    with pytest.raises(TypeError, match="real number"):
        NetworkXGraph.from_dict(_payload(edges=[["a", "b", bad]]))


def test_ids_follow_the_project_from_dict_convention():
    """A JSON integer endpoint is refused, as in every from_dict and as the
    constructors refuse it: the two entry points agree."""
    with pytest.raises(TypeError, match="must be a string"):
        NetworkXGraph.from_dict(_payload(edges=[[1, "b", 1.0]]))
    with pytest.raises(TypeError):
        NetworkXGraph().add_edge(1, "b")  # type: ignore[arg-type]
