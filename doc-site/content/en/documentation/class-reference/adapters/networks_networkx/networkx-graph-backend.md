---
title: "NetworkXGraphBackend"
---

Source:
- [src/ometeotl_adapters/networks_networkx/networkx_backend.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_adapters/networks_networkx/networkx_backend.py)

Local role:
Frozen, field-less factory that satisfies the [GraphBackend Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-backend-protocol/) and builds [`NetworkXGraph`](/ometeotl/documentation/class-reference/adapters/networks_networkx/networkx-graph/) values.

Big-picture role:
The object an application builds once and injects into foundations code; foundations never import the adapter.

## Protocol members

- `make_graph(directed=False)` — empty graph; `directed` must be a `bool`.
- `make_from_edges(edges, directed=False)` — from `(source, target, weight)` triples. Nodes come from the edges; a pair listed twice keeps its last weight (an undirected pair is the same in both orders). An item that is not a list or tuple raises `TypeError`, a wrong length `ValueError`, and ids and weights are checked as in `add_edge`. The graph is built whole or not at all.
- `make_from_adjacency(adj)` — `NetworkXGraph.from_adjacency(adj)`; `TypeError` if `adj` is not an `AdjacencyGraph`.

Example:

```python
from ometeotl_foundations.networks import AdjacencyGraph, GraphBackend
from ometeotl_adapters.networks_networkx import NetworkXGraphBackend

backend = NetworkXGraphBackend()
assert isinstance(backend, GraphBackend)

adj = AdjacencyGraph.create()
adj.add_edge("a", "b")
assert backend.make_from_adjacency(adj).neighbors("a") == ["b"]

directed = backend.make_from_edges([("a", "b", 1.0), ("b", "c", 2.0)], directed=True)
assert directed.neighbors("b") == ["c"]
```
