"""Helpers shared by the Shapely adapter modules (not public API).

Three rules live here so that every module of the adapter applies them the
same way:

- **Numbers are finite.** NaN and the infinities are refused wherever a
  coordinate, a distance or a bound enters the adapter (the project refuses
  them in every export and import: ``NaN`` has no JSON form and breaks
  equality).
- **Ordinates are bounded** by :data:`MAX_ABS_ORDINATE`, so that nothing GEOS
  computes from an accepted input can overflow.
- **GEOS failures are ``ValueError``.** Shapely reports a topology problem, a
  malformed ring or a parse failure as a ``ShapelyError``; callers of the
  foundations protocols only know ``ValueError``.
"""

from __future__ import annotations

import math
import numbers
from contextlib import contextmanager
from typing import Iterator

from shapely.errors import ShapelyError  # type: ignore[import-untyped]

MAX_ABS_ORDINATE = 1e75
"""Largest absolute value of any x, y or z the adapter accepts.

GEOS works in float64 without overflow checks, so past some magnitude it
returns ``nan`` or ``inf`` (or, for predicates, a wrong answer) instead of
failing. Measured with Shapely 2.2 / GEOS 3.14 on triangles, squares, a
2000-vertex star, multipolygons and lines spanning the whole range:

- the centroid is the first to break: it multiplies two extents by an ordinate,
  so it is ``nan`` from about 1e103 (``L**3`` overflows);
- from about 1e110, ``touches`` / ``covers`` / ``intersects`` give different
  answers than the same shapes scaled down by an exact power of two;
- areas (``L**2``), distances and buffers are still finite at 1e150.

``1e75`` is 28 orders of magnitude below the first failure, and keeps the
fourth power of an ordinate (``1e300``, the degree of GEOS's line-intersection
formulas) finite with room for a hundred million vertices: area, centroid,
distance, buffer and every predicate are finite and exact for any geometry the
adapter accepts. Nothing physical comes near it (the observable universe is
about 1e27 metres across). One limit, shared by the constructor, the backend
factories, ``from_dict``, ``BoundingBox`` operands and the index bounds.
"""


@contextmanager
def geos_errors_as_value_error(action: str) -> Iterator[None]:
    """Re-raise any Shapely/GEOS failure raised in the block as ``ValueError``."""
    try:
        yield
    except ShapelyError as exc:
        raise ValueError(f"{action}: {exc}") from exc


def finite_float(value: object, name: str) -> float:
    """Return *value* as a float after checking that it is a finite real number.

    Args:
        value: The candidate number. ``bool`` is refused: ``True`` is not a
            coordinate.
        name: What the number is, for the error message.

    Raises:
        TypeError: If *value* is not a real number.
        ValueError: If *value* is NaN, an infinity or too large for a float.
    """
    value_type = type(value)
    if value_type is not float and value_type is not int:
        # Slow path: numpy scalars, Fraction... and everything that is no number.
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            raise TypeError(f"{name} must be a real number, got {value_type.__name__}")
    try:
        number = float(value)  # type: ignore[arg-type]
    except OverflowError as exc:
        raise ValueError(f"{name} is too large for a float") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite (no NaN or Infinity), got {number}")
    return number


def ordinate_float(value: object, name: str) -> float:
    """Return *value* as a float after checking it can be an x, y or z.

    Like :func:`finite_float`, and the magnitude must not exceed
    :data:`MAX_ABS_ORDINATE`.

    Raises:
        TypeError: If *value* is not a real number.
        ValueError: If *value* is NaN, infinite or beyond the limit.
    """
    number = finite_float(value, name)
    if abs(number) > MAX_ABS_ORDINATE:
        raise ValueError(
            f"{name} must lie within +/-{MAX_ABS_ORDINATE:g}, got {number:g}"
        )
    return number


def finite_result(value: float, name: str) -> float:
    """Return a computed *value*, refusing NaN and infinity.

    Defence in depth behind :data:`MAX_ABS_ORDINATE`: a GEOS result that is not
    finite means an overflow, and a ``nan`` must never reach a caller.

    Raises:
        ValueError: If *value* is NaN or infinite.
    """
    if not math.isfinite(value):
        raise ValueError(f"{name} is not finite ({value}): the computation overflowed")
    return value
