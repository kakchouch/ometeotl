"""Helpers shared by the NetworkX adapter modules (not public API).

Three rules live here so that every module of the adapter applies them the
same way:

- **Node ids are strings** (``NodeId``), whatever NetworkX would accept: an
  integer or a tuple node would not survive a ``to_dict`` / ``from_dict`` round
  trip, nor sort against the others.
- **Weights are finite real numbers.** ``bool`` is refused (``True`` is not a
  weight), and NaN, the infinities and ints beyond float range are refused as
  everywhere in the project.
- **NetworkX failures are ``ValueError``.** Callers of the foundations
  protocols only know ``ValueError``; no ``NetworkXError`` leaks out.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import networkx as nx  # type: ignore[import-untyped]

from ometeotl_core.model.base import _finite_float
from ometeotl_foundations.networks.graph import NodeId


@contextmanager
def nx_errors_as_value_error(action: str) -> Iterator[None]:
    """Re-raise any NetworkX failure raised in the block as ``ValueError``."""
    try:
        yield
    except nx.NetworkXException as exc:
        raise ValueError(f"{action}: {exc}") from exc


def require_node_id(value: object, name: str) -> NodeId:
    """Return *value* after checking that it is a ``str``.

    Raises:
        TypeError: If *value* is not a string.
    """
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a str, got {type(value).__name__}")
    return value


def require_weight(value: object, name: str) -> float:
    """Return *value* as a float after checking it is a finite real number.

    Raises:
        TypeError: If *value* is a ``bool`` or not a real number.
        ValueError: If *value* is NaN, an infinity or too large for a float.
    """
    return _finite_float(value, name)
