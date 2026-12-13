---
title: "ShapelyGeometry"
---

Source:
- [src/ometeotl_adapters/spatial_shapely/shapely_geometry.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_adapters/spatial_shapely/shapely_geometry.py)

Local role:
Immutable value object wrapping one Shapely `Point`, `LineString`, `Polygon` or `MultiPolygon`, implementing the [Geometry protocol](/ometeotl/documentation/class-reference/foundations/spatial/geometry/).

Big-picture role:
The geometry produced by [`ShapelySpatialBackend`](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-backend/). It plugs into `GeometricSpace`, `SpatialExtent`, `SpatialMap` and `derive_space_relations` wherever a `BoundingBox` would, and is exact on non-rectangular shapes.

## Fields and invariants

- `shape` — the wrapped Shapely geometry (Shapely geometries are immutable).
- Every instance is: of one of the four types above; not empty; GEOS-valid (no self-intersecting ring); made of finite ordinates within `MAX_ABS_ORDINATE` (1e75). The constructor raises `TypeError` / `ValueError` otherwise.
- Frozen; safe to share between threads.

## Constructors

- `ShapelyGeometry(shape)` — validates any Shapely geometry.
- `from_bounds(bounds: BoundingBox)` — the exact geometry of a box: `Polygon`, or `LineString` / `Point` for a zero-extent box. The ring is counter-clockwise from the lower-left corner.
- `from_geometry(geometry)` — returns a `ShapelyGeometry` as is, converts a `BoundingBox` exactly, refuses anything else (`TypeError`) rather than approximating it.
- `from_dict(data)` — see Serialisation.

## Geometry protocol

- `area`, `centroid` (`Coordinate2D`), `bounds` (`BoundingBox`) — 2-D; never non-finite (a `ValueError` is raised instead).
- `contains(other)` — closed-set containment, DE-9IM `covers`, as `BoundingBox.contains`.
- `intersects(other)` — DE-9IM: boundary contact counts.
- `touches(other)` — DE-9IM: a common point, disjoint interiors.
- `distance(other)` — 2-D Euclidean; `0.0` when they intersect.
- Operands: a `ShapelyGeometry` or a `BoundingBox` (converted exactly); any other geometry is compared by its `bounds`; a non-geometry raises `TypeError`.

## Serialisation

```python
{"type": "shapely_geometry",
 "geometry_type": "Polygon",
 "coordinates": [[[0.0, 0.0], [5.0, 0.0], [5.0, 5.0], [0.0, 5.0], [0.0, 0.0]]]}
```

- GeoJSON-style nesting; positions `[x, y]` or `[x, y, z]`; rings closed, exterior first; `-0.0` written `0.0`.
- Floats are written in full, so `from_dict(to_dict())` rebuilds the same geometry exactly. No WKT: precision would depend on the GEOS version, and GEOS's text parser never sees third-party input.
- `from_dict` is the `geometry_deserializer` of `GeometricSpace.from_dict` / `SpatialExtent.from_dict`. It reads fields through the `model/base.py` helpers and raises only `TypeError` / `ValueError` (wrong types, booleans or strings as numbers, NaN, infinity, out-of-range ordinates, wrong arity, open ring, mixed 2-D/3-D positions, invalid polygon).
- `to_dict` is a registered audit-artifact surface (`local_lab/artifacts/exports/adapters/spatial_shapely/to_dict/`).

## Value semantics

Equality and hashing follow the canonical serialisation: same type, same vertices in the same order. Two polygons covering the same area from different start vertices are not equal, although every predicate treats them alike.

See also:
- [ShapelySpatialBackend](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-backend/)
- [BoundingBox](/ometeotl/documentation/class-reference/foundations/spatial/bounding-box/)
