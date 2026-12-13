---
title: "ShapelySpatialIndex"
---

Source:
- [src/ometeotl_adapters/spatial_shapely/shapely_index.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_adapters/spatial_shapely/shapely_index.py)

Local role:
Mutable [SpatialIndex](/ometeotl/documentation/class-reference/foundations/spatial/spatial-index/) over axis-aligned bounding boxes, backed by Shapely's `STRtree`.

Big-picture role:
Replaces the O(n) scans of `SpatialMap` where many objects are queried often: about 8 µs per query on 5,000 boxes, against about 400 µs for the linear scan.

## Protocol members

- `insert(object_id, bounds)` — registers the id; **inserting an existing id replaces its bounds**, as `SpatialMap.set_extent` does.
- `remove(object_id)` — no-op for an unknown id.
- `query(bounds)` — sorted ids whose bounds intersect `bounds`; boundary contact counts, as `BoundingBox.intersects`.
- `query_point(point)` — sorted ids whose bounds contain `point`, the boundary included.
- Extras: `len(index)`, `object_id in index`.

Input checks: ids are `str` (`TypeError` otherwise), bounds are `BoundingBox` with finite ordinates within `MAX_ABS_ORDINATE` (`ValueError` otherwise). A rejected call leaves the index unchanged. Bounds are stored converted to floats, so a query gives the same answer whether or not the tree has been rebuilt.

## Design

`STRtree` cannot be modified after it is built. The index keeps:

- the live entries (the source of truth);
- a tree snapshot of the entries at the last rebuild;
- the set of ids changed since then.

A query asks the tree, drops the changed ids, and scans those still live. The tree is rebuilt lazily, at the next query, once more than `max(32, √n)` entries changed: a simulation tick that moves one entry then queries stays cheap, and a bulk load followed by queries builds the tree once. An index of 32 entries or fewer never builds a tree.

**Not thread-safe:** a query may rebuild the snapshot, so reads mutate the index too. Guard it with a lock to share it.

Example:

```python
from ometeotl_foundations.spatial.bounding_box import BoundingBox
from ometeotl_foundations.spatial.coordinates import Coordinate2D
from ometeotl_adapters.spatial_shapely import ShapelySpatialBackend

index = ShapelySpatialBackend().make_index()
index.insert("a", BoundingBox(0, 0, 5, 5))
index.insert("b", BoundingBox(5, 0, 10, 5))
assert index.query(BoundingBox(4, 1, 6, 2)) == ["a", "b"]
assert index.query_point(Coordinate2D(5, 3)) == ["a", "b"]   # shared edge
index.insert("a", BoundingBox(20, 20, 21, 21))               # replaces
```
