"""Canonical export helpers for the IO layer."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]

from ometeotl_core.model.base import JsonMap, _deep_plain_copy
from ometeotl_core.model.world import World

_NON_FINITE_EXPORT_MESSAGE = (
    "Cannot export a world holding a non-finite number (NaN or Infinity): "
    "JSON has no representation for it and NaN breaks round-trip equality"
)


class _FiniteSafeDumper(yaml.SafeDumper):
    """Safe YAML dumper that refuses NaN and the infinities.

    YAML could write them (``.nan``, ``.inf``), but the same world would then
    fail to export as JSON and be refused on re-import: both formats accept
    exactly the same data.
    """


def _represent_finite_float(dumper: yaml.SafeDumper, value: float) -> Any:
    if not math.isfinite(value):
        raise ValueError(_NON_FINITE_EXPORT_MESSAGE)
    return dumper.represent_float(value)


_FiniteSafeDumper.add_representer(float, _represent_finite_float)


def world_to_mapping(world: World) -> JsonMap:
    """Return the canonical mapping payload for a world."""
    return cast(JsonMap, _deep_plain_copy(world.to_dict()))


def world_to_json(world: World, *, indent: int = 2) -> str:
    """Serialize a world to deterministic JSON text.

    Raises:
        ValueError: If the world holds NaN or an infinity.
    """
    try:
        return json.dumps(
            world_to_mapping(world),
            indent=indent,
            sort_keys=True,
            allow_nan=False,
        )
    except ValueError as exc:
        if "Out of range float" not in str(exc):
            raise
        raise ValueError(_NON_FINITE_EXPORT_MESSAGE) from exc


def world_to_yaml(world: World) -> str:
    """Serialize a world to deterministic YAML text.

    Raises:
        ValueError: If the world holds NaN or an infinity.
    """
    return str(
        yaml.dump(
            world_to_mapping(world),
            Dumper=_FiniteSafeDumper,
            allow_unicode=False,
            sort_keys=True,
        )
    )


def write_world_json(world: World, path: str | Path, *, indent: int = 2) -> Path:
    """Write a deterministic JSON export for a world."""
    output_path = Path(path)
    output_path.write_text(world_to_json(world, indent=indent), encoding="utf-8")
    return output_path


def write_world_yaml(world: World, path: str | Path) -> Path:
    """Write a deterministic YAML export for a world."""
    output_path = Path(path)
    output_path.write_text(world_to_yaml(world), encoding="utf-8")
    return output_path
