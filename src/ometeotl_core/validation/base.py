"""Base contracts for the explicit validation layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping, Protocol

from ometeotl_core.model.base import (
    _dict_from_data,
    _require_payload_strings,
    _str_from_data,
)

if TYPE_CHECKING:
    from ometeotl_core.model.world import World

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"

VALID_SEVERITIES: frozenset[str] = frozenset(
    {SEVERITY_ERROR, SEVERITY_WARNING, SEVERITY_INFO}
)


@dataclass(frozen=True)
class ValidationIssue:
    """One diagnostic entry emitted by a validator."""

    code: str
    severity: str
    message: str
    object_id: str = ""
    path: str = ""
    suggestion: str = ""
    context: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # issue_from_mapping reads every one of them as optional.
        _require_payload_strings(
            self,
            optional=("code", "severity", "message", "object_id", "path", "suggestion"),
        )
        if not self.code:
            raise ValueError("ValidationIssue code cannot be empty")
        if self.severity not in VALID_SEVERITIES:
            raise ValueError(
                f"ValidationIssue severity must be one of {sorted(VALID_SEVERITIES)}"
            )
        if not self.message:
            raise ValueError("ValidationIssue message cannot be empty")


@dataclass(frozen=True)
class ValidationContext:
    """Context shared by validation stages."""

    stage: str = ""
    policy_mode: str = "lenient"
    actor_id: str = ""
    world_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def for_world(
        cls,
        world: "World",
        *,
        stage: str = "",
        policy_mode: str = "lenient",
        actor_id: str = "",
        **metadata: Any,
    ) -> "ValidationContext":
        """Build the context the world-aware validators read.

        The one convention for checking an object against a world: the world
        under ``metadata["world"]`` and its id as ``world_id``. Every caller
        that validates against a world (generation pipeline, authority
        handler) builds its context here, so the two cannot drift apart.

        Further *metadata* keys are copied as given; one set to None is left
        out, as if absent. What each validator needs beyond the world:

        - ``SpatialValidator``: nothing (``target_actor_id`` is optional);
        - ``TemporalValidator``: ``interaction_time``, without which it checks
          nothing;
        - ``CompletenessValidator``: ``completeness_level`` (default minimal);
        - ``AdmissibilityValidator``: ``goal``, ``actor`` or ``perception``;
          it does not read the world.
        """
        extra = {key: value for key, value in metadata.items() if value is not None}
        return cls(
            stage=stage,
            policy_mode=policy_mode,
            actor_id=actor_id,
            world_id=world.id,
            metadata={**extra, "world": world},
        )


@dataclass(frozen=True)
class ValidationResult:
    """Structured validation result emitted by one validator or a pipeline."""

    issues: list[ValidationIssue] = field(default_factory=list)
    stage: str = ""
    policy_mode: str = "lenient"
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == SEVERITY_ERROR]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == SEVERITY_WARNING]

    @property
    def infos(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == SEVERITY_INFO]

    @property
    def valid(self) -> bool:
        return len(self.errors) == 0

    @property
    def summary(self) -> dict[str, int]:
        return {
            SEVERITY_ERROR: len(self.errors),
            SEVERITY_WARNING: len(self.warnings),
            SEVERITY_INFO: len(self.infos),
            "total": len(self.issues),
        }

    def merged_with(self, other: "ValidationResult") -> "ValidationResult":
        """Return a deterministic merge of two validation results."""
        merged_issues = list(self.issues) + list(other.issues)
        merged_stage = other.stage or self.stage
        merged_mode = other.policy_mode or self.policy_mode
        merged_metadata = dict(self.metadata)
        merged_metadata.update(other.metadata)
        return ValidationResult(
            issues=merged_issues,
            stage=merged_stage,
            policy_mode=merged_mode,
            metadata=merged_metadata,
        )


class ValidationException(ValueError):
    """Strict-mode exception carrying a structured validation result."""

    def __init__(self, result: ValidationResult):
        super().__init__(
            "Validation failed with "
            f"{result.summary[SEVERITY_ERROR]} error(s) at stage '{result.stage or 'unknown'}'"
        )
        self.result = result


class Validator(Protocol):
    """Protocol implemented by validation stages."""

    @property
    def name(self) -> str:
        """Stable stage name for reporting and diagnostics."""
        ...

    def validate(self, obj: Any, context: ValidationContext) -> ValidationResult:
        """Validate one object with the provided context."""
        ...


def _payload_text(payload: Mapping[str, Any], key: str) -> str:
    """Read an id or a name of a payload under validation; never raises.

    A validator reports what is wrong with a payload as issues: raising would
    escape the pipeline and break the import boundary, which turns a hostile
    payload into a ``ValidationException``. A value that is not a string
    reads as ``""``; the structural stage reports its type
    (``STR-FIELD-TYPE``). The strict reads belong to ``from_dict``.
    """
    value = payload.get(key)
    return value if isinstance(value, str) else ""


def issue_from_mapping(
    data: Mapping[str, Any],
) -> ValidationIssue:
    """Construct a ValidationIssue from mapping data."""
    return ValidationIssue(
        code=_str_from_data(data, "code", ""),
        severity=_str_from_data(data, "severity", SEVERITY_ERROR),
        message=_str_from_data(data, "message", ""),
        object_id=_str_from_data(data, "object_id", ""),
        path=_str_from_data(data, "path", ""),
        suggestion=_str_from_data(data, "suggestion", ""),
        context=_dict_from_data(data, "context"),
    )
