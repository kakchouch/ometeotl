"""Hostile payloads must fail with TypeError or ValueError, never anything else.

Every foundations ``from_dict`` reads data that comes from a file, a command or
a model response (CLAUDE.md, "Data produced by a third party is hostile by
default"). Each case starts from a valid payload, then replaces or removes
every entry at every depth: whatever the outcome, only ``TypeError`` and
``ValueError`` may escape.
"""

from __future__ import annotations

import copy
from typing import Any, Callable, Iterator

import pytest

from ometeotl_core.model.spaces import Space
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from ometeotl_foundations.networks.adjacency_network_space import AdjacencyNetworkSpace
from ometeotl_foundations.networks.graph_kind import UNDIRECTED_SIMPLE, GraphSpec
from ometeotl_foundations.networks.network_extent import NetworkExtent
from ometeotl_foundations.networks.network_space import NetworkSpace
from ometeotl_foundations.networks.relation_graph_adapter import (
    SpaceRelationGraphAdapter,
)
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinate_system import WGS84, CoordinateSystem
from ometeotl_foundations.spatial.geometric_space import GeometricSpace
from ometeotl_foundations.spatial.spatial_extent import SpatialExtent

_BOX = BoundingBox(0, 0, 4, 4)


def _adjacency_graph() -> AdjacencyGraph:
    graph = AdjacencyGraph.create()
    graph.add_node("a", {"tag": {"deep": 1}})
    graph.add_edge("a", "b", 2.5)
    return graph


def _adjacency_network() -> AdjacencyNetworkSpace:
    net = AdjacencyNetworkSpace(space=Space(id="net"), metadata={"m": {"k": 1}})
    net.add_node("iso")
    net.add_connection("a", "b")
    net.add_connection("a", "c", "contains_space")
    return net


def _adapter() -> SpaceRelationGraphAdapter:
    return _adjacency_network().as_graph("adjacent_to")


# name -> (valid payload, from_dict callable)
CASES: dict[str, tuple[dict, Callable[[Any], Any]]] = {
    "box": (_BOX.to_dict(), BoundingBox.from_dict),
    "crs": (WGS84.to_dict(), CoordinateSystem.from_dict),
    "geom_space": (
        GeometricSpace(Space(id="s"), _BOX, metadata={"m": {"k": 1}}).to_dict(),
        lambda d: GeometricSpace.from_dict(d, BoundingBox.from_dict),
    ),
    "extent": (
        SpatialExtent("s", _BOX, metadata={"m": {"k": 1}}).to_dict(),
        lambda d: SpatialExtent.from_dict(d, BoundingBox.from_dict),
    ),
    "graph_spec": (UNDIRECTED_SIMPLE.to_dict(), GraphSpec.from_dict),
    "adj_graph": (_adjacency_graph().to_dict(), AdjacencyGraph.from_dict),
    "adj_net": (_adjacency_network().to_dict(), AdjacencyNetworkSpace.from_dict),
    "net_space": (
        NetworkSpace(
            Space(id="n"), _adjacency_graph(), metadata={"m": {"k": 1}}
        ).to_dict(),
        lambda d: NetworkSpace.from_dict(d, AdjacencyGraph.from_dict),
    ),
    "net_extent": (
        NetworkExtent("n", "a", {"m": {"k": 1}}).to_dict(),
        NetworkExtent.from_dict,
    ),
    "rel_adapter": (_adapter().to_dict(), SpaceRelationGraphAdapter.from_dict),
}

_NOT_MAPPINGS = [None, 5, 1.5, "text", True, [], [1, 2], ("a",), {1, 2}]
_HOSTILE_VALUES = [None, 5, -1, 1.5, "x", "", True, [], [1], ["a", "b"], {}, {"k": 1}]


def _paths(node: Any, prefix: tuple = ()) -> Iterator[tuple]:
    """Yield the path of every entry of a nested dict / list payload."""
    if isinstance(node, dict):
        items: Any = node.items()
    elif isinstance(node, list):
        items = enumerate(node)
    else:
        return
    for key, child in items:
        yield (*prefix, key)
        yield from _paths(child, (*prefix, key))


def _parent(payload: Any, path: tuple) -> Any:
    for key in path[:-1]:
        payload = payload[key]
    return payload


def _attempt(from_dict: Callable[[Any], Any], payload: Any) -> None:
    """Call *from_dict*; a TypeError or ValueError is the expected refusal."""
    try:
        from_dict(payload)
    except (TypeError, ValueError):
        pass


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("bad", _NOT_MAPPINGS, ids=repr)
def test_non_mapping_payload_is_refused(name, bad):
    """A payload that is not a mapping raises TypeError or ValueError only."""
    from_dict = CASES[name][1]
    with pytest.raises((TypeError, ValueError)):
        from_dict(bad)


@pytest.mark.parametrize("name", CASES)
def test_valid_payload_is_accepted(name):
    """The unmutated payload builds an object (the mutations start from it)."""
    payload, from_dict = CASES[name]
    from_dict(copy.deepcopy(payload))


@pytest.mark.parametrize("name", CASES)
def test_missing_entry_at_any_depth(name):
    """Removing any entry yields success or TypeError / ValueError only."""
    payload, from_dict = CASES[name]
    for path in _paths(payload):
        mutated = copy.deepcopy(payload)
        parent = _parent(mutated, path)
        if isinstance(parent, dict):
            del parent[path[-1]]
        else:
            parent.pop(path[-1])
        _attempt(from_dict, mutated)


@pytest.mark.parametrize("name", CASES)
def test_hostile_value_at_any_depth(name):
    """Replacing any entry by a wrong-typed value never raises another error."""
    payload, from_dict = CASES[name]
    for path in _paths(payload):
        for bad in _HOSTILE_VALUES:
            mutated = copy.deepcopy(payload)
            _parent(mutated, path)[path[-1]] = copy.deepcopy(bad)
            _attempt(from_dict, mutated)


@pytest.mark.parametrize("name", ["geom_space", "extent", "net_space", "net_extent"])
def test_metadata_is_not_aliased(name):
    """Editing the payload's nested metadata after the call leaves the object alone."""
    payload, from_dict = CASES[name]
    payload = copy.deepcopy(payload)
    built = from_dict(payload)
    payload["metadata"]["m"]["k"] = "changed"
    assert built.metadata == {"m": {"k": 1}}


def test_adjacency_network_metadata_is_not_aliased():
    """AdjacencyNetworkSpace.from_dict copies nested metadata too."""
    payload = copy.deepcopy(CASES["adj_net"][0])
    built = AdjacencyNetworkSpace.from_dict(payload)
    payload["metadata"]["m"]["k"] = "changed"
    assert built.metadata == {"m": {"k": 1}}


def test_adjacency_graph_node_metadata_is_not_aliased():
    """AdjacencyGraph.from_dict copies nested node metadata."""
    payload = copy.deepcopy(CASES["adj_graph"][0])
    built = AdjacencyGraph.from_dict(payload)
    payload["nodes"]["a"]["tag"]["deep"] = "changed"
    assert built.get_node_metadata("a") == {"tag": {"deep": 1}}


# (case, path to an identifier or name) that must never become the string "None"
_ID_PATHS = [
    ("box", ("min_x",)),
    ("crs", ("name",)),
    ("crs", ("unit",)),
    ("graph_spec", ("name",)),
    ("geom_space", ("coordinate_system", "name")),
    ("extent", ("space_id",)),
    ("net_extent", ("network_id",)),
    ("net_extent", ("node_id",)),
    ("adj_graph", ("nodes", "a")),
    ("adj_graph", ("edges", 0, 0)),
    ("adj_graph", ("edges", 0, 1)),
    ("adj_net", ("node_ids", 0)),
    ("rel_adapter", ("relation_type",)),
    ("rel_adapter", ("edges", 0, 0)),
    ("rel_adapter", ("edges", 0, 1)),
    ("rel_adapter", ("node_ids", 0)),
]


@pytest.mark.parametrize(("name", "path"), _ID_PATHS, ids=lambda v: str(v))
def test_null_identifier_is_refused(name, path):
    """An explicit null in an id or name field raises instead of becoming 'None'."""
    payload, from_dict = CASES[name]
    mutated = copy.deepcopy(payload)
    parent = _parent(mutated, path)
    if path[-1] == "a" and path[0] == "nodes":
        # a null key cannot be written in JSON; forge it in a native mapping
        parent[None] = parent.pop("a")
    else:
        parent[path[-1]] = None
    with pytest.raises((TypeError, ValueError)):
        from_dict(mutated)


def test_adjacency_graph_edge_must_have_exactly_three_items():
    """Short, long and mapping-shaped edges are all refused."""
    for edge in (["a", "b"], ["a", "b", 1.0, "extra"], {0: "a", 1: "b", 2: 1.0}, "abc"):
        payload = {"type": "adjacency_graph", "edges": [edge]}
        with pytest.raises(ValueError, match="source, target, weight"):
            AdjacencyGraph.from_dict(payload)


def test_adapter_unknown_relation_type_is_refused_without_edges():
    """An unknown relation_type raises even when the payload has no edge."""
    payload = {"type": "relation_graph_adapter", "relation_type": "friend_of"}
    with pytest.raises(ValueError, match="unknown relation type"):
        SpaceRelationGraphAdapter.from_dict(payload)
