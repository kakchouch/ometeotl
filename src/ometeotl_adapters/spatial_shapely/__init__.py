"""Spatial adapter: Shapely-backed geometries and spatial index.

Implements the ports of ``ometeotl_foundations.spatial`` with Shapely:

- :class:`ShapelySpatialBackend` is a ``SpatialBackend``: a factory of points,
  polygons, buffers, bounding boxes and indexes;
- :class:`ShapelyGeometry` is the ``Geometry`` it produces, exact on every
  shape and in agreement with ``BoundingBox`` on rectangles;
- :class:`ShapelySpatialIndex` is a mutable ``SpatialIndex`` over an STRtree.

Shapely is an optional extra (``pip install "ometeotl[spatial]"``) and is
imported nowhere but here. **Libraries are injected, not imported**: foundations
code receives a backend instance and never imports this package::

    from ometeotl_adapters.spatial_shapely import (
        ShapelyGeometry,
        ShapelySpatialBackend,
    )

    backend = ShapelySpatialBackend()          # the composition root builds it
    footprint = backend.make_bounding_box(0, 0, 10, 10)
    space = GeometricSpace(space=Space(id="room"), geometry=footprint)
    restored = GeometricSpace.from_dict(
        space.to_dict(), geometry_deserializer=ShapelyGeometry.from_dict
    )

Everything that crosses the boundary is validated: Shapely and GEOS errors
surface as ``ValueError``, and NaN, the infinities and any ordinate beyond
``+/-MAX_ABS_ORDINATE`` (1e75, past which GEOS overflows) are refused.
"""

try:
    import shapely  # type: ignore[import-untyped]  # noqa: F401
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError(
        "ometeotl_adapters.spatial_shapely needs Shapely: "
        'pip install "ometeotl[spatial]"'
    ) from exc

from ._support import MAX_ABS_ORDINATE
from .shapely_backend import ShapelySpatialBackend
from .shapely_geometry import SHAPELY_GEOMETRY_TYPE, ShapelyGeometry
from .shapely_index import ShapelySpatialIndex

__all__ = [
    "MAX_ABS_ORDINATE",
    "SHAPELY_GEOMETRY_TYPE",
    "ShapelyGeometry",
    "ShapelySpatialBackend",
    "ShapelySpatialIndex",
]
