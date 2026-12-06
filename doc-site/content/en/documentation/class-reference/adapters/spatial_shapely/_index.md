---
title: "Adapters / Spatial (Shapely)"
description: "Class reference for ometeotl_adapters/spatial_shapely — Shapely-backed Geometry, SpatialBackend and SpatialIndex"
---

Source:
- [src/ometeotl_adapters/spatial_shapely/](https://github.com/kakchouch/ometeotl/tree/main/src/ometeotl_adapters/spatial_shapely/)

## Purpose

Implements the ports of [`ometeotl_foundations.spatial`](/ometeotl/documentation/class-reference/foundations/spatial/) with Shapely: exact geometry for any shape (triangles, L-shapes, buffered discs), while agreeing with [`BoundingBox`](/ometeotl/documentation/class-reference/foundations/spatial/bounding-box/) on every rectangle.

Install with the `spatial` extra: `pip install -e ".[spatial]"`.

## Public surface

| File | Exports |
|------|---------|
| `shapely_geometry.py` | [`ShapelyGeometry`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-geometry/), `SHAPELY_GEOMETRY_TYPE` |
| `shapely_backend.py` | [`ShapelySpatialBackend`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-backend/) |
| `shapely_index.py` | [`ShapelySpatialIndex`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-index/) |
| `_support.py` | `MAX_ABS_ORDINATE` (re-exported); internal number and GEOS-error helpers |

## Semantics shared by the whole adapter

- **Parity with `BoundingBox`.** On rectangles, `intersects`, `touches`, `contains`, `distance`, `area`, `centroid` and `bounds` give the same answer as `BoundingBox`, degenerate boxes included. This is checked on every pair of a 225-box grid (50,625 pairs).
- **`contains` is closed-set containment** (DE-9IM `covers`), as in `BoundingBox`: a segment or a point lying on the boundary is contained. Shapely's own `contains` says False there.
- **Degenerate boxes** are a `LineString` (zero extent on one axis) or a `Point` (on both), never a flat polygon, which Shapely treats as invalid.
- **2-D predicates.** A Z coordinate is kept and serialised; predicates, `distance`, `bounds` and `centroid` ignore it.
- **Bounded, finite numbers.** Every ordinate entering the adapter is finite and within `MAX_ABS_ORDINATE = 1e75`. GEOS overflows much earlier than `float` (a polygon centroid becomes `nan` from about 1e103), so `area`, `centroid` and `distance` are always finite.
- **Errors.** Malformed input raises `TypeError` or `ValueError`; GEOS errors are translated to `ValueError`.
- **Planar.** Shapely computes in the plane: with `WGS84` coordinates, distances and buffers are in degrees.

## Example

```python
from ometeotl_core.model.spaces import Space
from ometeotl_foundations.spatial import GeometricSpace, derive_space_relations
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_adapters.spatial_shapely import ShapelyGeometry, ShapelySpatialBackend

backend = ShapelySpatialBackend()                 # built once, injected
west = GeometricSpace(space=Space(id="west"), geometry=backend.make_bounding_box(0, 0, 5, 5))
east = GeometricSpace(space=Space(id="east"), geometry=backend.make_bounding_box(5, 0, 10, 5))
tri = GeometricSpace(
    space=Space(id="tri"),
    geometry=backend.make_polygon(
        [Coordinate2D(10, 0), Coordinate2D(14, 0), Coordinate2D(12, 3)]
    ),
)

graph = derive_space_relations([west, east, tri])  # west-east, east-tri: adjacent_to

restored = GeometricSpace.from_dict(
    west.to_dict(), geometry_deserializer=ShapelyGeometry.from_dict
)
```
