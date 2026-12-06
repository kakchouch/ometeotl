---
title: "ShapelySpatialBackend"
---

Source:
- [src/ometeotl_adapters/spatial_shapely/shapely_backend.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_adapters/spatial_shapely/shapely_backend.py)

Local role:
Frozen factory implementing the [SpatialBackend protocol](/ometeotl/documentation/class-reference/foundations/spatial/spatial-backend/) with Shapely.

Big-picture role:
The one object foundations code receives to build geometries and indexes. The application creates it and injects it; foundations never import the adapter.

## Fields

- `buffer_quad_segs: int = 16` — segments per quarter circle in a buffered corner (Shapely's `quad_segs`). Bounded to 1–1024 (`MAX_BUFFER_QUAD_SEGS`); it lives on the backend because the protocol has no room for it.

## Factory methods

All return [`ShapelyGeometry`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-geometry/) (or the index), and refuse NaN, infinity and ordinates beyond `MAX_ABS_ORDINATE` (1e75) with `ValueError`; a non-number raises `TypeError`.

- `make_point(coord: Coordinate2D)`
- `make_point_3d(coord: Coordinate3D)` — keeps Z (serialised, round-tripped); predicates stay 2-D.
- `make_polygon(exterior: List[Coordinate2D])` — closes the ring if needed (a closing vertex is not duplicated) and keeps vertex order. Fewer than 3 distinct vertices, or an invalid ring (self-intersecting, collapsed), raises `ValueError` with GEOS's reason.
- `make_buffer(geom, distance)` — `geom` is a `ShapelyGeometry` or a `BoundingBox` (converted exactly); anything else is a `TypeError`. `0` returns the geometry itself, a positive distance grows it with round corners, a negative one erodes it (possibly into a `MultiPolygon`). A result that disappears, or one reaching beyond `MAX_ABS_ORDINATE`, raises `ValueError`. The Z of a 3-D point is dropped.
- `make_bounding_box(min_x, min_y, max_x, max_y)` — the exact box geometry (`Polygon`, or `LineString` / `Point` when degenerate); `min > max` raises `ValueError`. Returning the adapter's own type keeps `derive_space_relations` on its exact path.
- `make_index()` — a new, empty [`ShapelySpatialIndex`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-index/).

Example:

```python
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_adapters.spatial_shapely import ShapelySpatialBackend

backend = ShapelySpatialBackend()
harbour = backend.make_point(Coordinate2D(3, 4))
zone = backend.make_buffer(harbour, 2.0)          # disc of radius 2
assert zone.contains(harbour)
segment = backend.make_bounding_box(0, 0, 4, 0)   # a LineString, not a flat polygon
```
