"""Helpers for writing local test artifacts under local_lab.

Artifacts are intentionally written outside tracked source folders to keep
audit snapshots accessible without polluting the repository history.
"""

from __future__ import annotations

import json
import re
import zlib
from pathlib import Path
from typing import Any, Optional

SHAPELY_TO_DICT_LAYER = "exports/adapters/spatial_shapely/to_dict"
"""Artifact layer of ``ShapelyGeometry.to_dict`` (an adapter export surface)."""

NETWORKX_TO_DICT_LAYER = "exports/adapters/networks_networkx/to_dict"
"""Artifact layer of ``NetworkXGraph.to_dict`` (an adapter export surface)."""

ADAPTER_SLUG_LIMIT = 60
"""Longest test-id slug kept whole in an adapter artifact name.

A longer slug is cut and followed by a checksum of the full slug, so the name
stays unique, deterministic and short enough for Windows' 260-character path
limit however long the test id is."""


def slug(value: str) -> str:
    """Return *value* as a lower-case file-name fragment."""
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", value).strip("_").lower()


def artifact_stem(
    nodeid: str, label: str, counter: int, *, max_slug: Optional[int] = None
) -> str:
    """Return the stable file stem of the *counter*-th artifact of a test.

    ``<test id>__<label>__<counter>``. With *max_slug*, a test-id slug longer
    than that is cut to *max_slug* characters plus ``_`` and the CRC-32 of the
    whole slug (8 hex digits).
    """
    test_slug = slug(nodeid)
    if max_slug is not None and len(test_slug) > max_slug:
        checksum = f"{zlib.crc32(test_slug.encode('utf-8')):08x}"
        test_slug = f"{test_slug[:max_slug]}_{checksum}"
    return f"{test_slug}__{slug(label)}__{counter:03d}"


def artifact_directory(layer: str) -> Path:
    """Return the folder of *layer* under ``local_lab/artifacts`` (not created)."""
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / "local_lab" / "artifacts" / layer


def write_text_artifact(
    *,
    layer: str,
    name: str,
    content: str,
    extension: str,
) -> Path:
    """Write one text artifact under local_lab/artifacts/<layer>/.

    The output filename is stable and is overwritten on each run to avoid
    data accumulation.
    """
    artifact_dir = artifact_directory(layer)
    artifact_dir.mkdir(parents=True, exist_ok=True)

    normalized_extension = extension.lstrip(".")
    artifact_path = artifact_dir / f"{name}.{normalized_extension}"
    artifact_path.write_text(content, encoding="utf-8")
    return artifact_path


def write_json_artifact(*, layer: str, name: str, payload: Any) -> Path:
    """Write one JSON artifact under local_lab/artifacts/<layer>/.

    The output filename is stable and is overwritten on each run to avoid
    data accumulation.
    """
    return write_text_artifact(
        layer=layer,
        name=name,
        content=json.dumps(payload, indent=2, sort_keys=True) + "\n",
        extension="json",
    )
