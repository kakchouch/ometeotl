---
title: "Foundations / Networks"
description: "Class reference for ometeotl_foundations/networks — pure-Python graph-theory specialization layer"
---

Source:
- [src/ometeotl_foundations/networks/](https://github.com/kakchouch/ometeotl/tree/main/src/ometeotl_foundations/networks/)

## Purpose

`ometeotl_foundations/networks/` is the first-order graph-theory specialization of `ometeotl_core`. It provides a `Graph` Protocol, graph vocabulary types, a pure-Python mutable graph primitive, a `SpaceRelationGraph`-backed adapter, and generic typed network containers — all in pure Python with no library dependency. The NetworkX-backed adapter ([`ometeotl_adapters/networks_networkx/`](/ometeotl/documentation/class-reference/adapters/networks_networkx/)) implements the same protocols and adds shortest paths and components.

## Layer role in the three-tier architecture

```
ometeotl_core          — abstract model (Space, SpaceRelationGraph, …)
ometeotl_foundations   — first-order specialization (this layer)
ometeotl_adapters      — library-backed implementations (NetworkX, …)
```

## Consistency guarantee

`AdjacencyNetworkSpace._relations: SpaceRelationGraph` IS the topology — the single canonical source of truth. `add_connection()` delegates to `SpaceRelationGraph.add_relation()`, which enforces all algebraic constraints defined in `ometeotl_core` (symmetric canonicalization, antisymmetry, no self-loops, deduplication). There is no separate graph object that can drift out of sync.

## Adapter extension model

The adapter extension pattern mirrors the spatial layer exactly:

| Spatial | Networks |
|---------|----------|
| `Geometry` Protocol | `Graph` Protocol |
| `SpatialBackend` Protocol | `GraphBackend` Protocol |
| `GeometricSpace[G]` | `NetworkSpace[G]` |
| `BoundingBox` | `AdjacencyGraph` |
| Shapely adapter | NetworkX adapter |

The NetworkX adapter wraps `networkx.Graph` in a [`NetworkXGraph`](/ometeotl/documentation/class-reference/adapters/networks_networkx/networkx-graph/) class that satisfies `Graph`. `derive_space_relations_from_network(NetworkSpace[NetworkXGraph])` works unchanged — the foundations layer never needs to know about NetworkX.

## Public surface

| File | Exports |
|------|---------|
| `graph_kind.py` | `GraphKind`, `GraphSpec`, `UNDIRECTED_SIMPLE`, `DIRECTED_SIMPLE`, `UNDIRECTED_WEIGHTED`, `DIRECTED_WEIGHTED` |
| `graph.py` | `Graph` (Protocol), `NodeId` |
| `graph_backend.py` | `GraphBackend` (Protocol) |
| `adjacency_graph.py` | `AdjacencyGraph` |
| `relation_graph_adapter.py` | `SpaceRelationGraphAdapter` |
| `network_space.py` | `NetworkSpace[G]` |
| `adjacency_network_space.py` | `AdjacencyNetworkSpace` |
| `network_extent.py` | `NetworkExtent` |
| `network_map.py` | `NetworkMap` |
| `relation_derivation.py` | `derive_space_relations_from_network()` |
| `spatial_bridge.py` | `build_proximity_network()` *(explicit import only — not in `__init__.py`)* |

## Payload and number rules

Shared by every value type and `from_dict` of this layer:

- `from_dict` raises only `TypeError` (wrong payload or container type) or `ValueError` (missing key, bad value) and never keeps references to the payload's containers. An identifier or name that is `null` is refused, never turned into the string `"None"`.
- Numbers are finite: coordinates, bounding boxes, grid cells and edge weights refuse `NaN` and the infinities at construction, as the core does on import and export.
- A payload field is read, never coerced: a number must be a real number (the string `"1.5"` and `true` are refused with `TypeError`, not converted), a flag a real boolean (`"false"` would otherwise read as `True`), and `CoordinateSystem.srid` an integer.

## Pages in this section

- [GraphKind / GraphSpec / predefined singletons](/ometeotl/documentation/class-reference/foundations/networks/graph-kind/)
- [Graph Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-protocol/)
- [GraphBackend Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-backend-protocol/)
- [AdjacencyGraph](/ometeotl/documentation/class-reference/foundations/networks/adjacency-graph/)
- [SpaceRelationGraphAdapter](/ometeotl/documentation/class-reference/foundations/networks/relation-graph-adapter/)
- [NetworkSpace](/ometeotl/documentation/class-reference/foundations/networks/network-space/)
- [AdjacencyNetworkSpace](/ometeotl/documentation/class-reference/foundations/networks/adjacency-network-space/)
- [NetworkExtent](/ometeotl/documentation/class-reference/foundations/networks/network-extent/)
- [NetworkMap](/ometeotl/documentation/class-reference/foundations/networks/network-map/)
- [derive_space_relations_from_network](/ometeotl/documentation/class-reference/foundations/networks/relation-derivation/)
