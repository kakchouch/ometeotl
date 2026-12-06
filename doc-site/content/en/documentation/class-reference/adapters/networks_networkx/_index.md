---
title: "Adapters / Networks (NetworkX)"
description: "Class reference for ometeotl_adapters/networks_networkx — NetworkX-backed Graph and GraphBackend"
---

Source:
- [src/ometeotl_adapters/networks_networkx/](https://github.com/kakchouch/ometeotl/tree/main/src/ometeotl_adapters/networks_networkx/)

## Purpose

Implements the ports of [`ometeotl_foundations.networks`](/ometeotl/documentation/class-reference/foundations/networks/) with NetworkX. The adapter answers every `Graph` query exactly as [`AdjacencyGraph`](/ometeotl/documentation/class-reference/foundations/networks/adjacency-graph/) does, and adds what the foundations layer leaves to adapters on purpose: shortest paths, connected components, and an independent `networkx` copy for any other algorithm.

Install with the `networks` extra: `pip install -e ".[networks]"`.

## Public surface

| File | Exports |
|------|---------|
| `networkx_graph.py` | [`NetworkXGraph`](/ometeotl/documentation/class-reference/adapters/networks_networkx/networkx-graph/), `NETWORKX_GRAPH_TYPE` (`"networkx_graph"`) |
| `networkx_backend.py` | [`NetworkXGraphBackend`](/ometeotl/documentation/class-reference/adapters/networks_networkx/networkx-graph-backend/) |
| `_support.py` | internal id, weight and NetworkX-error helpers |

## Semantics shared by the whole adapter

- **Parity with `AdjacencyGraph`.** Where NetworkX differs, the reference wins: an undirected self-loop counts **once** in `degree` (NetworkX counts it twice), and `neighbors` / `degree` of an unknown node are `[]` / `0` (NetworkX raises). Every `Graph` method is compared with `AdjacencyGraph` on a matrix of graphs (empty, isolated nodes, self-loops, directed, negative and integer weights, metadata).
- **Same serialised format.** `to_dict` writes `AdjacencyGraph`'s format with `"type": "networkx_graph"`; `from_dict` accepts both types, so a foundations payload loads into the adapter.
- **No aliasing.** The `networkx` graph inside is never handed out, and nothing passed in is stored by reference.
- **Deterministic algorithms (F-1).** Two graphs with equal content return the same path, ties included, whatever order their nodes and edges were added in: the algorithms run on a copy built in sorted order.
- **Strict inputs.** Node ids are `str`, weights finite real numbers (`bool` and strings refused), metadata a mapping that passes the same shape check as an imported payload (no `NaN`, no self-reference, bounded depth). Every graph that can be built can be exported and imported again.
- **Errors.** `TypeError` or `ValueError` only; no `NetworkXError` escapes.
- **Not thread-safe.** The algorithms cache their sorted copy, so a query may write to the graph.

## Example

```python
import networkx as nx

from ometeotl_core.model.spaces import Space
from ometeotl_foundations.networks import NetworkSpace, derive_space_relations_from_network
from ometeotl_adapters.networks_networkx import NetworkXGraph, NetworkXGraphBackend

backend = NetworkXGraphBackend()                       # built once, injected
roads = backend.make_from_edges(
    [("port", "market", 2.0), ("market", "fort", 1.0), ("port", "fort", 5.0)]
)
assert roads.shortest_path("port", "fort") == ["port", "market", "fort"]
assert roads.shortest_path_length("port", "fort") == 3.0
assert roads.shortest_path("port", "fort", weighted=False) == ["port", "fort"]

island = NetworkSpace(space=Space(id="island"), graph=roads)
relations = derive_space_relations_from_network(island)   # 3 adjacent_to relations

restored = NetworkSpace.from_dict(island.to_dict(), graph_deserializer=NetworkXGraph.from_dict)
assert restored.graph == roads

# Any other NetworkX algorithm, on an independent copy
centrality = nx.betweenness_centrality(roads.to_networkx(), weight="weight")
assert centrality["market"] == 1.0
```
