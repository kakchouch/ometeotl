"""Canonical import helpers for the IO layer."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    MODE_STRICT,
    SEVERITY_ERROR,
    StructuralValidator,
    SyntacticValidator,
    UnsafePayloadError,
    ValidationContext,
    ValidationException,
    ValidationIssue,
    ValidationPipeline,
    ValidationResult,
    check_payload_shape,
    parse_serialized_payload,
)

SUPPORTED_WORLD_INPUT_FORMATS: frozenset[str] = frozenset({"json", "yaml", "auto"})

# What a structurally wrong payload can raise while a world is rebuilt from
# it. Imported data is third-party data: all of these are reported as one
# well-defined ValidationException, never as a raw internal error.
_RECONSTRUCTION_ERRORS = (
    AttributeError,
    LookupError,
    RecursionError,
    TypeError,
    ValueError,
)


@dataclass(frozen=True)
class WorldImportResult:
    """Result bundle returned by world import helpers."""

    world: World
    validation: ValidationResult
    payload: dict[str, Any]
    parsed_format: str


def world_from_mapping(
    payload: Mapping[str, Any],
    *,
    validation_pipeline: ValidationPipeline | None = None,
    mode: str = MODE_STRICT,
    stage_modes: Mapping[str, str] | None = None,
    raise_on_error: bool = True,
) -> WorldImportResult:
    """Validate and reconstruct a world from a canonical mapping payload.

    Raises:
        ValidationException: If validation fails (with ``raise_on_error``) or
            the payload cannot be reconstructed into a world.
        ValueError: If the mapping is not a plain tree (self-referencing,
            nested too deeply, or expanded by shared references).
    """
    native_payload = dict(payload)
    check_payload_shape(native_payload)
    return _import_world(
        serialized_payload=native_payload,
        parsed_payload=native_payload,
        source_format="native",
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def world_from_json(
    payload: str | bytes,
    *,
    validation_pipeline: ValidationPipeline | None = None,
    mode: str = MODE_STRICT,
    stage_modes: Mapping[str, str] | None = None,
    raise_on_error: bool = True,
) -> WorldImportResult:
    """Validate and reconstruct a world from JSON text."""
    return _world_from_serialized(
        payload,
        format_hint="json",
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def world_from_yaml(
    payload: str | bytes,
    *,
    validation_pipeline: ValidationPipeline | None = None,
    mode: str = MODE_STRICT,
    stage_modes: Mapping[str, str] | None = None,
    raise_on_error: bool = True,
) -> WorldImportResult:
    """Validate and reconstruct a world from YAML text."""
    return _world_from_serialized(
        payload,
        format_hint="yaml",
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def read_world_json(
    path: str | Path,
    *,
    validation_pipeline: ValidationPipeline | None = None,
    mode: str = MODE_STRICT,
    stage_modes: Mapping[str, str] | None = None,
    raise_on_error: bool = True,
) -> WorldImportResult:
    """Read, validate, and reconstruct a world from a JSON file."""
    return world_from_json(
        Path(path).read_text(encoding="utf-8"),
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def read_world_yaml(
    path: str | Path,
    *,
    validation_pipeline: ValidationPipeline | None = None,
    mode: str = MODE_STRICT,
    stage_modes: Mapping[str, str] | None = None,
    raise_on_error: bool = True,
) -> WorldImportResult:
    """Read, validate, and reconstruct a world from a YAML file."""
    return world_from_yaml(
        Path(path).read_text(encoding="utf-8"),
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def _world_from_serialized(
    payload: str | bytes,
    *,
    format_hint: str,
    validation_pipeline: ValidationPipeline | None,
    mode: str,
    stage_modes: Mapping[str, str] | None,
    raise_on_error: bool,
) -> WorldImportResult:
    raw_text = _coerce_text(payload)
    parsed_payload, parsed_format = _parse_world_payload(raw_text, format_hint)
    return _import_world(
        serialized_payload=raw_text,
        parsed_payload=parsed_payload,
        source_format=parsed_format,
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
        raise_on_error=raise_on_error,
    )


def _import_world(
    *,
    serialized_payload: str | Mapping[str, Any],
    parsed_payload: dict[str, Any],
    source_format: str,
    validation_pipeline: ValidationPipeline | None,
    mode: str,
    stage_modes: Mapping[str, str] | None,
    raise_on_error: bool,
) -> WorldImportResult:
    """Validate a parsed payload, then rebuild the world it describes."""
    validation = _validate_world_payload(
        serialized_payload=serialized_payload,
        parsed_payload=parsed_payload,
        source_format=source_format,
        validation_pipeline=validation_pipeline,
        mode=mode,
        stage_modes=stage_modes,
    )
    if raise_on_error and not validation.valid:
        raise ValidationException(validation)
    return WorldImportResult(
        world=_reconstruct_world(parsed_payload, validation),
        validation=validation,
        payload=parsed_payload,
        parsed_format=source_format,
    )


def _reconstruct_world(
    payload: Mapping[str, Any],
    validation: ValidationResult,
) -> World:
    """Rebuild a world, reporting any failure as a ValidationException.

    Validation stages only check the top-level object: a nested entry of the
    wrong type is discovered here. It is raised even when the caller asked not
    to raise on validation errors, because there is then no world to return.
    """
    try:
        return World.from_dict(payload)
    except _RECONSTRUCTION_ERRORS as exc:
        failure = ValidationResult(
            issues=[
                ValidationIssue(
                    code="IO-RECONSTRUCTION-FAILED",
                    severity=SEVERITY_ERROR,
                    message=f"World payload could not be reconstructed: {exc}",
                    suggestion=(
                        "Export a world with world_to_json/world_to_yaml to see "
                        "the canonical structure"
                    ),
                    context={"error_type": type(exc).__name__},
                )
            ],
            stage="reconstruction",
            policy_mode=validation.policy_mode,
        )
        raise ValidationException(validation.merged_with(failure)) from exc


def _validate_world_payload(
    *,
    serialized_payload: str | Mapping[str, Any],
    parsed_payload: Mapping[str, Any],
    source_format: str,
    validation_pipeline: ValidationPipeline | None,
    mode: str,
    stage_modes: Mapping[str, str] | None,
) -> ValidationResult:
    validators = (
        validation_pipeline
        or ValidationPipeline(
            validators=[
                SyntacticValidator(),
                StructuralValidator(),
            ]
        )
    ).validators
    issues = []
    executed_validators: list[str] = []
    effective_stage_modes: dict[str, str] = {}

    # Reject unsupported mode names once, whichever stages end up running.
    ValidationPipeline([]).validate(parsed_payload, mode=mode, stage_modes=stage_modes)

    for validator in validators:
        # Syntactic validation requires serialized text; skip it for native mappings.
        if source_format == "native" and isinstance(validator, SyntacticValidator):
            continue

        executed_validators.append(validator.name)
        effective_mode = stage_modes.get(validator.name, mode) if stage_modes else mode
        effective_stage_modes[validator.name] = effective_mode

        if type(validator) is SyntacticValidator:
            # The text was parsed a moment ago by the very parser the stock
            # syntactic stage uses (see _parse_world_payload). Running the
            # stage would parse it a second time, which is most of the cost of
            # a YAML import, to reach a verdict already known: no issue.
            continue

        stage_pipeline = ValidationPipeline([validator])
        stage_target: str | Mapping[str, Any]
        if isinstance(validator, SyntacticValidator):
            stage_target = serialized_payload
        else:
            stage_target = parsed_payload

        # Always pass raise_on_error=False so every stage runs and aggregates its
        # issues. The callers (world_from_mapping / _world_from_serialized) decide
        # whether to raise based on the final combined result.
        stage_result = stage_pipeline.validate(
            stage_target,
            mode=mode,
            context=ValidationContext(metadata={"format": source_format}),
            stage_modes=stage_modes,
            raise_on_error=False,
        )
        issues.extend(stage_result.issues)

    return ValidationResult(
        issues=issues,
        stage=(executed_validators[-1] if executed_validators else ""),
        policy_mode=mode,
        metadata={
            "executed_validators": executed_validators,
            "effective_stage_modes": effective_stage_modes,
            "source_format": source_format,
        },
    )


def _coerce_text(payload: str | bytes) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, bytes):
        try:
            return payload.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("Serialized world payload must be UTF-8 text") from exc
    raise ValueError("Serialized world payload must be str or bytes")


def _parse_world_payload(
    payload: str,
    format_hint: str,
) -> tuple[dict[str, Any], str]:
    """Parse world text through the shared safe parser; require a mapping.

    In ``auto`` mode a JSON document that is not a mapping still gets its
    chance as YAML, so the two formats are tried one at a time here. A
    document whose content is refused (``UnsafePayloadError``) does not: it
    parsed, and YAML would only re-read it differently.
    """
    normalized_format = str(format_hint).lower()
    if normalized_format not in SUPPORTED_WORLD_INPUT_FORMATS:
        raise ValueError(f"Unsupported world input format: {format_hint}")

    if normalized_format != "auto":
        return _parse_world_mapping(payload, normalized_format), normalized_format

    errors: list[str] = []
    for candidate in ("json", "yaml"):
        try:
            return _parse_world_mapping(payload, candidate), candidate
        except UnsafePayloadError:
            raise
        except ValueError as exc:
            errors.append(f"{candidate}={exc}")
    raise ValueError("Cannot parse world payload as JSON or YAML: " + "; ".join(errors))


def _parse_world_mapping(payload: str, payload_format: str) -> dict[str, Any]:
    parsed, _ = parse_serialized_payload(payload, payload_format)
    if not isinstance(parsed, Mapping):
        raise ValueError(
            f"World {payload_format} payload must decode to a mapping, got "
            f"{type(parsed).__name__}"
        )
    return dict(parsed)
