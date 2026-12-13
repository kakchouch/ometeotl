"""Networks adapter: NetworkX-backed graphs.

Implements the ports of ``ometeotl_foundations.networks`` with NetworkX:

- :class:`NetworkXGraphBackend` is a ``GraphBackend``: a factory of graphs;
- :class:`NetworkXGraph` is the ``Graph`` it produces, with the exact
  semantics of the pure-Python reference ``AdjacencyGraph`` (so the two are
  interchangeable under ``NetworkSpace``), plus ``shortest_path``,
  ``shortest_path_length``, ``connected_components`` and ``to_networkx()``, an
  independent NetworkX copy for any other algorithm.

NetworkX is an optional extra (``pip install "ometeotl[networks]"``) and is
imported nowhere but here. **Libraries are injected, not imported**: foundations
code receives a backend instance and never imports this package::

    from ometeotl_adapters.networks_networkx import (
        NetworkXGraph,
        NetworkXGraphBackend,
    )

    backend = NetworkXGraphBackend()          # the composition root builds it
    roads = backend.make_from_edges([("a", "b", 2.0), ("b", "c", 1.5)])
    space = NetworkSpace(space=Space(id="roads"), graph=roads)
    restored = NetworkSpace.from_dict(
        space.to_dict(), graph_deserializer=NetworkXGraph.from_dict
    )

Everything that crosses the boundary is validated: node ids are strings,
weights are finite real numbers, and NetworkX errors surface as ``ValueError``.
"""

try:
    import networkx  # type: ignore[import-untyped]  # noqa: F401
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError(
        "ometeotl_adapters.networks_networkx needs NetworkX: "
        'pip install "ometeotl[networks]"'
    ) from exc

from .networkx_backend import NetworkXGraphBackend
from .networkx_graph import NETWORKX_GRAPH_TYPE, NetworkXGraph

__all__ = [
    "NETWORKX_GRAPH_TYPE",
    "NetworkXGraph",
    "NetworkXGraphBackend",
]
