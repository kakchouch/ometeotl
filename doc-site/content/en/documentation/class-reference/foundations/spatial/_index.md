---
title: "Foundations / Spatial"
description: "Class reference for ometeotl_foundations/spatial — pure-Python spatial specialization layer"
---

Source:
- [src/ometeotl_foundations/spatial/](https://github.com/kakchouch/ometeotl/tree/main/src/ometeotl_foundations/spatial/)

## Purpose

`ometeotl_foundations/spatial/` is the first-order spatial specialization of `ometeotl_core`. It provides concrete geometry types, coordinate value types, structural protocols, and generic containers — all in pure Python with no library dependency. The [Shapely adapter](/ometeotl/documentation/class-reference/adapters/spatial_shapely/) (`ometeotl_adapters/spatial_shapely/`, extra `spatial`) implements the same protocols with exact geometry.

## Layer role in the three-tier architecture

```
ometeotl_core          — abstract model (Space, SpaceRelationGraph, …)
ometeotl_foundations   — first-order specialization (this layer)
ometeotl_adapters      — library-backed implementations (Shapely, NetworkX, …)
```

## Public surface

| File | Exports |
|------|---------|
| `coordinates.py` | `Coordinate2D`, `Coordinate3D`, `GeoCoordinate`, `GridCell` |
| `coordinate_system.py` | `CoordinateKind`, `CoordinateSystem`, `CARTESIAN_2D`, `CARTESIAN_3D`, `WGS84`, `GRID` |
| `geometry.py` | `Geometry` (Protocol) |
| `bounding_box.py` | `BoundingBox` |
| `spatial_index.py` | `SpatialIndex` (Protocol) |
| `spatial_backend.py` | `SpatialBackend` (Protocol) |
| `geometric_space.py` | `GeometricSpace[G]` |
| `spatial_extent.py` | `SpatialExtent[G]` |
| `spatial_map.py` | `SpatialMap[G]` |
| `relation_derivation.py` | `derive_space_relations()` |

## Payload and number rules

Shared by every value type and `from_dict` of this layer:

- `from_dict` raises only `TypeError` (wrong payload or container type) or `ValueError` (missing key, bad value) and never keeps references to the payload's containers. An identifier or name that is `null` is refused, never turned into the string `"None"`.
- Numbers are finite: coordinates, bounding boxes, grid cells and edge weights refuse `NaN` and the infinities at construction, as the core does on import and export.
- A payload field is read, never coerced: a number must be a real number (the string `"1.5"` and `true` are refused with `TypeError`, not converted), a flag a real boolean (`"false"` would otherwise read as `True`), and `CoordinateSystem.srid` an integer.

## Pages in this section

- [Coordinate2D / Coordinate3D / GeoCoordinate / GridCell](/ometeotl/documentation/class-reference/foundations/spatial/coordinates/)
- [CoordinateKind / CoordinateSystem / predefined singletons](/ometeotl/documentation/class-reference/foundations/spatial/coordinate-system/)
- [Geometry Protocol](/ometeotl/documentation/class-reference/foundations/spatial/geometry/)
- [BoundingBox](/ometeotl/documentation/class-reference/foundations/spatial/bounding-box/)
- [SpatialIndex Protocol](/ometeotl/documentation/class-reference/foundations/spatial/spatial-index/)
- [SpatialBackend Protocol](/ometeotl/documentation/class-reference/foundations/spatial/spatial-backend/)
- [GeometricSpace](/ometeotl/documentation/class-reference/foundations/spatial/geometric-space/)
- [SpatialExtent](/ometeotl/documentation/class-reference/foundations/spatial/spatial-extent/)
- [SpatialMap](/ometeotl/documentation/class-reference/foundations/spatial/spatial-map/)
- [derive_space_relations](/ometeotl/documentation/class-reference/foundations/spatial/relation-derivation/)
