"""Syntactic validation and safe parsing of raw JSON/YAML payloads.

This module owns the single implementation of "turn third-party text into
plain Python data". The IO importers and the syntactic validation stage both
go through :func:`parse_serialized_payload`, so a hardening applied here
protects every entry point.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import yaml  # type: ignore[import-untyped]

from .base import (
    SEVERITY_ERROR,
    SEVERITY_INFO,
    ValidationContext,
    ValidationIssue,
    ValidationResult,
)

SUPPORTED_PAYLOAD_FORMATS: frozenset[str] = frozenset({"json", "yaml", "auto"})

# Deepest container nesting accepted in a payload. Canonical exports stay far
# below it; the limit keeps every recursive consumer (copy, canonicalization,
# reconstruction, export) well inside the interpreter's recursion limit.
MAX_PAYLOAD_DEPTH = 100

# Largest number of nodes that expanding shared containers (YAML aliases) may
# add to a payload. A payload without shared containers is never limited by
# this: its size is bounded by the text it came from.
MAX_ALIAS_EXPANSION_NODES = 1_000_000

_TIMESTAMP_TAG = "tag:yaml.org,2002:timestamp"


class _JsonCompatibleYamlLoader(yaml.SafeLoader):
    """Safe YAML loader that keeps date-like scalars as plain strings.

    The stock loader turns ``2024-01-01`` into a ``datetime.date``: a value
    JSON cannot represent (a world imported from YAML then fails to export as
    JSON) and whose construction raises a bare ``ValueError`` on an impossible
    date. Without that implicit rule YAML and JSON inputs yield the same data.
    """


_JsonCompatibleYamlLoader.yaml_implicit_resolvers = {
    first_character: [
        (tag, pattern) for tag, pattern in resolvers if tag != _TIMESTAMP_TAG
    ]
    for first_character, resolvers in yaml.SafeLoader.yaml_implicit_resolvers.items()
}


# Scalars a parsed payload is mostly made of: recognized by exact type, without
# paying for an abstract-base-class check on every leaf.
_LEAF_TYPES = frozenset({str, int, float, bool, type(None)})


def _is_container(value: Any) -> bool:
    value_type = type(value)
    if value_type in _LEAF_TYPES:
        return False
    return (
        value_type is dict
        or value_type is list
        or isinstance(value, (Mapping, list, tuple))
    )


def check_payload_shape(
    payload: Any,
    *,
    max_depth: int = MAX_PAYLOAD_DEPTH,
    max_alias_expansion_nodes: int = MAX_ALIAS_EXPANSION_NODES,
) -> None:
    """Reject payload structures that are unsafe to traverse, copy or export.

    Parsed third-party data is not always a tree. YAML aliases produce shared
    containers (a few hundred bytes can expand to tens of millions of nodes
    once copied) and even self-referencing ones; any source can nest far
    deeper than recursive code survives. This check walks the payload
    iteratively, visiting each distinct container once, and refuses:

    - a container that contains itself, directly or not;
    - nesting deeper than *max_depth*;
    - shared containers whose expansion would add more than
      *max_alias_expansion_nodes* nodes to the payload.

    Raises:
        ValueError: If the payload has one of these shapes.
    """
    if not _is_container(payload):
        return

    # id(container) -> (node count once expanded, nesting height).
    measured: dict[int, tuple[int, int]] = {}
    on_current_path: set[int] = set()
    distinct_nodes = 0

    # Each container is pushed once to be entered, then once more, together
    # with its container children and leaf count, to be measured on the way
    # out when all its children are known.
    stack: list[tuple[Any, list[Any] | None, int]] = [(payload, None, 0)]
    while stack:
        node, container_children, leaves = stack.pop()
        node_id = id(node)

        if container_children is not None:
            expanded_nodes, height = 1 + leaves, 1
            for child in container_children:
                child_nodes, child_height = measured[id(child)]
                expanded_nodes += child_nodes
                if child_height >= height:
                    height = child_height + 1
            if height > max_depth:
                raise ValueError(f"Payload is nested deeper than {max_depth} levels")
            on_current_path.discard(node_id)
            measured[node_id] = (expanded_nodes, height)
            distinct_nodes += 1 + leaves
            continue

        if node_id in measured:
            continue  # shared container, already measured
        if node_id in on_current_path:
            raise ValueError("Payload contains a self-referencing structure")
        on_current_path.add(node_id)
        children = node.values() if isinstance(node, Mapping) else node
        container_children = [
            child
            for child in children
            if type(child) not in _LEAF_TYPES and _is_container(child)
        ]
        stack.append(
            (node, container_children, len(children) - len(container_children))
        )
        stack.extend((child, None, 0) for child in container_children)

    expanded_nodes, _ = measured[id(payload)]
    if expanded_nodes - distinct_nodes > max_alias_expansion_nodes:
        raise ValueError(
            "Shared references expand the payload by more than "
            f"{max_alias_expansion_nodes} nodes"
        )


def _check_tree_depth(payload: Any, max_depth: int = MAX_PAYLOAD_DEPTH) -> None:
    """Apply the depth rule of ``check_payload_shape`` to a plain tree.

    ``json.loads`` builds a fresh dict or list for every container: nothing is
    shared and nothing can contain itself, so excessive nesting is the only
    unsafe shape left. Checking that alone costs a fraction of the full walk.
    """
    if type(payload) is not dict and type(payload) is not list:
        return
    stack: list[tuple[Any, int]] = [(payload, 1)]
    while stack:
        node, depth = stack.pop()
        if depth > max_depth:
            raise ValueError(f"Payload is nested deeper than {max_depth} levels")
        child_depth = depth + 1
        for child in node.values() if type(node) is dict else node:
            child_type = type(child)
            if child_type is dict or child_type is list:
                stack.append((child, child_depth))


def _parse_json(payload: str) -> Any:
    try:
        parsed = json.loads(payload)
    except RecursionError as exc:
        raise ValueError("JSON payload is nested too deeply to parse") from exc
    except (TypeError, ValueError) as exc:
        raise ValueError(str(exc)) from exc
    _check_tree_depth(parsed)
    return parsed


def _parse_yaml(payload: str) -> Any:
    try:
        # The loader is a SafeLoader subclass: no arbitrary object construction.
        parsed = yaml.load(payload, Loader=_JsonCompatibleYamlLoader)  # nosec B506
    except RecursionError as exc:
        raise ValueError("YAML payload is nested too deeply to parse") from exc
    except (yaml.YAMLError, TypeError, ValueError, OverflowError) as exc:
        # PyYAML constructors raise bare ValueError/OverflowError on some
        # scalars (oversized integers, explicit timestamps out of range).
        raise ValueError(str(exc)) from exc
    # YAML aliases can share containers or make one contain itself.
    check_payload_shape(parsed)
    return parsed


_PARSERS = {"json": _parse_json, "yaml": _parse_yaml}


def parse_serialized_payload(
    payload: str, format_hint: str = "auto"
) -> tuple[Any, str]:
    """Parse JSON or YAML text into plain Python data, safely.

    ``format_hint`` is ``"json"``, ``"yaml"`` or ``"auto"`` (JSON first, then
    YAML). The parsed data is a plain tree within the limits enforced by
    :func:`check_payload_shape`.

    Returns:
        ``(parsed, parsed_format)`` where ``parsed_format`` is ``"json"`` or
        ``"yaml"``.

    Raises:
        ValueError: For an unsupported hint, a syntax error, or an unsafe
            structure. No other exception type escapes, whatever the text.
    """
    normalized_format = str(format_hint).lower()
    if normalized_format not in SUPPORTED_PAYLOAD_FORMATS:
        raise ValueError(f"unsupported format hint '{format_hint}'")

    if normalized_format != "auto":
        return _PARSERS[normalized_format](payload), normalized_format

    errors: list[str] = []
    for candidate in ("json", "yaml"):
        try:
            parsed = _PARSERS[candidate](payload)
        except ValueError as exc:
            errors.append(f"{candidate}={exc}")
            continue
        return parsed, candidate
    raise ValueError("; ".join(errors))


class SyntacticValidator:
    """Validate syntax of serialized payloads before structural checks."""

    @property
    def name(self) -> str:
        return "syntactic"

    def validate(self, obj: Any, context: ValidationContext) -> ValidationResult:
        issues: list[ValidationIssue] = []

        if isinstance(obj, (Mapping, list)):
            metadata: dict[str, Any] = {"input_kind": "native"}
            try:
                check_payload_shape(obj)
            except ValueError as exc:
                issues.append(
                    ValidationIssue(
                        code="SYN-UNSAFE-STRUCTURE",
                        severity=SEVERITY_ERROR,
                        message=f"Payload structure is unsafe to process: {exc}",
                        suggestion=(
                            "Provide a plain tree of mappings and lists without "
                            "shared or self-referencing containers"
                        ),
                    )
                )
            else:
                issues.append(
                    ValidationIssue(
                        code="SYN-INFO-NATIVE-PAYLOAD",
                        severity=SEVERITY_INFO,
                        message="Payload is already a native Python structure",
                    )
                )
            return ValidationResult(
                issues=issues,
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
                metadata=metadata,
            )

        raw_text = self._coerce_text(obj)
        if raw_text is None:
            issues.append(
                ValidationIssue(
                    code="SYN-UNSUPPORTED-INPUT",
                    severity=SEVERITY_ERROR,
                    message=(
                        "Syntactic validation expects a JSON/YAML string, bytes, "
                        "dict, or list"
                    ),
                    suggestion="Provide a serialized JSON/YAML payload",
                    context={"input_type": type(obj).__name__},
                )
            )
            return ValidationResult(
                issues=issues,
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
                metadata={"input_kind": type(obj).__name__},
            )

        requested_format = str(context.metadata.get("format") or "auto").lower()
        try:
            parsed, fmt = parse_serialized_payload(raw_text, requested_format)
        except ValueError as parse_error:
            issues.append(
                ValidationIssue(
                    code="SYN-PARSE-FAILED",
                    severity=SEVERITY_ERROR,
                    message=f"Cannot parse payload as {requested_format}: {parse_error}",
                    suggestion="Ensure payload is valid JSON or YAML syntax",
                )
            )
            return ValidationResult(
                issues=issues,
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
                metadata={"requested_format": requested_format},
            )

        if not isinstance(parsed, (Mapping, list)):
            issues.append(
                ValidationIssue(
                    code="SYN-PARSED-SCALAR",
                    severity=SEVERITY_INFO,
                    message="Payload parsed successfully but produced a scalar value",
                    context={"parsed_type": type(parsed).__name__},
                )
            )

        return ValidationResult(
            issues=issues,
            stage=context.stage or self.name,
            policy_mode=context.policy_mode,
            metadata={
                "requested_format": requested_format,
                "parsed_format": fmt,
                "parsed_type": type(parsed).__name__,
            },
        )

    def _coerce_text(self, obj: Any) -> str | None:
        if isinstance(obj, str):
            return obj
        if isinstance(obj, bytes):
            try:
                return obj.decode("utf-8")
            except UnicodeDecodeError:
                return None
        return None
