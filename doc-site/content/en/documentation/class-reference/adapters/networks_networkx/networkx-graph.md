---
title: "NetworkXGraph"
---

Source:
- [src/ometeotl_adapters/networks_networkx/networkx_graph.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_adapters/networks_networkx/networkx_graph.py)

Local role:
Mutable graph backed by a private `networkx.Graph` (undirected) or `networkx.DiGraph` (directed) that satisfies the [Graph Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-protocol/) with the semantics of [`AdjacencyGraph`](/ometeotl/documentation/class-reference/foundations/networks/adjacency-graph/).

Big-picture role:
The graph type of `NetworkSpace[NetworkXGraph]`. Where `AdjacencyGraph` stops at structure, it adds shortest paths and components, and hands out a `networkx` copy for everything else.

## Constructors

- `NetworkXGraph(directed=False)` / `NetworkXGraph.create(directed=False)` — empty graph; `directed` must be a `bool` (`TypeError`).
- `NetworkXGraph.from_adjacency(adj)` — copy of an `AdjacencyGraph`, metadata and weights included.
- `NetworkXGraph.from_networkx(graph)` — validated copy of a `networkx.Graph` / `DiGraph` (subclasses accepted). Node attributes become metadata; the edge attribute `weight` (default `1.0`) is kept and **every other edge attribute is dropped**. Multigraphs are refused (`TypeError`).
- `NetworkXGraph.from_dict(data)` — see Serialisation.

## Graph Protocol

`is_directed`, `node_count`, `edge_count`, `nodes()`, `edges()`, `has_node`, `has_edge`, `neighbors`, `degree`, `to_dict`, with `AdjacencyGraph`'s answers:

- `nodes()` and `edges()` are sorted; an undirected edge appears once as `(min, max)`, a self-loop once.
- `degree` is the number of distinct neighbours (out-neighbours when directed): an undirected self-loop counts once, unlike NetworkX's own `degree`.
- `neighbors` / `degree` of an unknown node are `[]` / `0`.

## Mutation

Same API as `AdjacencyGraph`: `add_node(node_id, metadata=None)`, `remove_node`, `add_edge(source, target, weight=1.0)`, `remove_edge`, `get_edge_weight`, `get_node_metadata`.

- Metadata given to `add_node` **replaces** the previous metadata (NetworkX would merge it); `None` keeps it.
- Ids must be `str`; weights finite real numbers, stored as `float` (`bool` and strings raise `TypeError`, `NaN` and infinities `ValueError`); metadata a mapping without non-finite numbers or self-reference (`ValueError`). A refused call changes nothing.
- Metadata is deep-copied on the way in and on the way out.

## Algorithms

- `shortest_path(source, target, weighted=True) -> Optional[List[NodeId]]`
- `shortest_path_length(source, target, weighted=True) -> Optional[float]` — the hop count (as a float) when `weighted=False`
- `connected_components() -> List[List[NodeId]]` — weakly connected when directed; each component sorted, the list sorted

Rules:

- No path → `None`. An unknown source or target → `ValueError`.
- Dijkstra without negative weights, Bellman-Ford with them. A negative cycle reachable from the source raises `ValueError` whatever the target, `source == target` included. In an undirected graph any negative edge is such a cycle.
- A length that would overflow to infinity raises `ValueError`.
- The algorithms run on a copy built in sorted order, so equal graphs give equal answers, ties included. The copy is cached and rebuilt after a mutation: repeated queries on an unchanged graph do not re-sort it.

## Escape hatch

`to_networkx()` returns an independent `networkx` graph, nodes then edges inserted in sorted order, with the metadata as node attributes and `weight` as edge attribute. Editing it never touches the `NetworkXGraph`.

## Serialisation

- `to_dict()` — `AdjacencyGraph`'s format with `"type": "networkx_graph"`; metadata keys sorted at every depth, so equal graphs serialise to the same text.
- `@classmethod from_dict(data)` — accepts `"networkx_graph"` and `"adjacency_graph"` payloads. The payload passes `check_payload_shape` first, then `AdjacencyGraph.from_dict`'s validation: `directed` must be a boolean, weights real numbers (a string or a boolean is refused, not converted). As in every `from_dict` of the project, an id must be a string and is never converted: the JSON endpoint `1` is refused, as the constructors refuse it. Raises `TypeError` or `ValueError` only.

## Equality

By content: directedness, nodes with their metadata, edges with their weights. Instances are mutable and unhashable. `copy.deepcopy` gives an independent graph.

See also:
- [NetworkXGraphBackend](/ometeotl/documentation/class-reference/adapters/networks_networkx/networkx-graph-backend/)
- [NetworkSpace](/ometeotl/documentation/class-reference/foundations/networks/network-space/)
