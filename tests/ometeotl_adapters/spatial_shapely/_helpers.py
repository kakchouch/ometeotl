"""Small builders shared by the Shapely adapter tests."""

from typing import List, Tuple

from ometeotl_core.model.spaces import Space
from ometeotl_foundations.spatial.geometric_space import GeometricSpace

Rect = Tuple[float, float, float, float]


def geometric_space(space_id: str, geometry: object) -> GeometricSpace:
    """Return a GeometricSpace of *geometry* under the id *space_id*."""
    return GeometricSpace(space=Space(id=space_id), geometry=geometry)


def relations(graph) -> List[Tuple[str, str, str]]:
    """Return a graph's relations as sorted ``(source, target, type)`` tuples."""
    return sorted(
        (r.source_space_id, r.target_space_id, r.relation_type) for r in graph.relations
    )
