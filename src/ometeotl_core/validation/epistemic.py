"""Epistemic validator for explicit perception-status consistency."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from ometeotl_core.model.perception import (
    VALID_EPISTEMIC_STATUSES,
    Perception,
)

from .base import (
    SEVERITY_ERROR,
    ValidationContext,
    ValidationIssue,
    ValidationResult,
)


class EpistemicValidator:
    """Validate epistemic statuses in perception-like structures."""

    @property
    def name(self) -> str:
        return "epistemic"

    def validate(self, obj: Any, context: ValidationContext) -> ValidationResult:
        issues: list[ValidationIssue] = []

        if isinstance(obj, Perception):
            self._validate_perception_instance(obj, issues)
        elif isinstance(obj, Mapping):
            self._scan_mapping(obj, issues, path="")
        else:
            issues.append(
                ValidationIssue(
                    code="EPI-UNSUPPORTED-TYPE",
                    severity=SEVERITY_ERROR,
                    message=(
                        "Epistemic validation expects Perception or mapping payload"
                    ),
                    context={"input_type": type(obj).__name__},
                )
            )

        return ValidationResult(
            issues=issues,
            stage=context.stage or self.name,
            policy_mode=context.policy_mode,
        )

    def _validate_perception_instance(
        self,
        perception: Perception,
        issues: list[ValidationIssue],
    ) -> None:
        for pm in perception.perceived_memberships:
            self._validate_status(
                pm.epistemic_status,
                issues,
                object_id=perception.id,
                path="perceived_memberships",
            )
        for ps in perception.perceived_spaces.values():
            self._validate_status(
                ps.epistemic_status,
                issues,
                object_id=perception.id,
                path="perceived_spaces",
            )
        for pr in perception.perceived_relations:
            self._validate_status(
                pr.epistemic_status,
                issues,
                object_id=perception.id,
                path="perceived_relations",
            )
        for pcl in perception.perceived_component_links:
            self._validate_status(
                pcl.epistemic_status,
                issues,
                object_id=perception.id,
                path="perceived_component_links",
            )

    def _scan_mapping(
        self,
        value: Mapping[str, Any],
        issues: list[ValidationIssue],
        path: str,
    ) -> None:
        """Check every ``epistemic_status`` found in a payload, depth-first.

        The walk is iterative and visits each mapping object once, so a
        deeply nested, shared or self-referencing payload cannot exhaust the
        stack or loop forever.
        """
        pending: list[tuple[Mapping[str, Any], str]] = [(value, path)]
        seen: set[int] = set()
        while pending:
            current, current_path = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))

            if "epistemic_status" in current:
                self._validate_status(
                    current.get("epistemic_status"),
                    issues,
                    path=(
                        f"{current_path}.epistemic_status"
                        if current_path
                        else "epistemic_status"
                    ),
                )

            children: list[tuple[Mapping[str, Any], str]] = []
            for key, nested in current.items():
                child_path = f"{current_path}.{key}" if current_path else str(key)
                if isinstance(nested, Mapping):
                    children.append((nested, child_path))
                elif isinstance(nested, Sequence) and not isinstance(
                    nested, (str, bytes)
                ):
                    children.extend(
                        (item, f"{child_path}[{index}]")
                        for index, item in enumerate(nested)
                        if isinstance(item, Mapping)
                    )
            # Reversed so that mappings are popped in document order.
            pending.extend(reversed(children))

    def _validate_status(
        self,
        status: Any,
        issues: list[ValidationIssue],
        *,
        object_id: str = "",
        path: str = "",
    ) -> None:
        if str(status) not in VALID_EPISTEMIC_STATUSES:
            issues.append(
                ValidationIssue(
                    code="EPI-INVALID-STATUS",
                    severity=SEVERITY_ERROR,
                    message=(
                        f"Invalid epistemic status '{status}'. Allowed statuses: "
                        f"{sorted(VALID_EPISTEMIC_STATUSES)}"
                    ),
                    object_id=object_id,
                    path=path,
                )
            )
