"""Temporal validator enforcing basic coexistence constraints."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Mapping

from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.base import _str_from_data
from ometeotl_core.model.world import World

from .base import (
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    ValidationContext,
    ValidationIssue,
    ValidationResult,
)

#: The validity of an actor that declares none: no bound in time. Absence of
#: a declared constraint is no constraint (P-1); ``{}`` says the same.
_UNBOUNDED_VALIDITY: Mapping[str, Any] = {}


class TemporalValidator:
    """Validate actor coexistence at a given interaction time.

    An actor registered in the world without a ``validity`` attribute exists
    at every time: the check passes, with a ``TEMP-UNBOUNDED`` information so
    the basis of the verdict stays visible. Coexistence cannot be proven
    (``TEMP-NO-VALIDITY``, a warning) when the actor is unknown, is not an
    ``Actor`` (only an actor acts), or its ``validity`` is not a mapping.
    """

    @property
    def name(self) -> str:
        return "temporal"

    def validate(self, obj: Any, context: ValidationContext) -> ValidationResult:
        issues: list[ValidationIssue] = []

        actor_id = ""
        if isinstance(obj, Action):
            actor_id = obj.actor_id
        elif isinstance(obj, Mapping):
            actor_id = _str_from_data(obj, "actor_id", "")

        if not actor_id:
            return ValidationResult(
                issues=[],
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
            )
        interaction_time = context.metadata.get("interaction_time")
        if interaction_time is None:
            return ValidationResult(
                issues=[],
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
            )

        world = context.metadata.get("world")
        validity = self._resolve_validity_for_actor(
            actor_id=actor_id,
            world=world if isinstance(world, World) else None,
            metadata=context.metadata,
        )

        if validity is None:
            return ValidationResult(
                issues=[
                    ValidationIssue(
                        code="TEMP-NO-VALIDITY",
                        severity=SEVERITY_WARNING,
                        message=(
                            "No temporal validity found for actor; coexistence "
                            "cannot be proven"
                        ),
                        object_id=actor_id,
                    )
                ],
                stage=context.stage or self.name,
                policy_mode=context.policy_mode,
            )

        if validity is _UNBOUNDED_VALIDITY:
            issues.append(
                ValidationIssue(
                    code="TEMP-UNBOUNDED",
                    severity=SEVERITY_INFO,
                    message="Actor declares no validity window: it exists at any time",
                    object_id=actor_id,
                )
            )
        start = validity.get("start")
        end = validity.get("end")
        try:
            if not self._is_within_interval(interaction_time, start, end):
                issues.append(
                    ValidationIssue(
                        code="TEMP-OUTSIDE-VALIDITY",
                        severity=SEVERITY_ERROR,
                        message=(
                            f"Interaction time {interaction_time!r} is outside actor "
                            f"validity interval [{start!r}, {end!r}]"
                        ),
                        object_id=actor_id,
                    )
                )
        except ValueError as exc:
            issues.append(
                ValidationIssue(
                    code="TEMP-NORMALIZATION-FAILED",
                    severity=SEVERITY_ERROR,
                    message=f"Temporal normalization failed: {exc}",
                    object_id=actor_id,
                )
            )

        return ValidationResult(
            issues=issues,
            stage=context.stage or self.name,
            policy_mode=context.policy_mode,
        )

    def _resolve_validity_for_actor(
        self,
        *,
        actor_id: str,
        world: World | None,
        metadata: Mapping[str, Any],
    ) -> Mapping[str, Any] | None:
        raw_mapping = metadata.get("actor_validity")
        if isinstance(raw_mapping, Mapping):
            candidate = raw_mapping.get(actor_id)
            if isinstance(candidate, Mapping):
                return candidate

        if world is None:
            return None

        actor = world.model_registry.get(actor_id)
        if actor is None:
            return None

        if not isinstance(actor, Actor):
            # Only an actor acts: another object has no validity to read.
            return None
        if "validity" not in actor.attributes:
            return _UNBOUNDED_VALIDITY
        validity = actor.attributes.get("validity")
        if isinstance(validity, Mapping):
            return validity
        return None

    def _is_within_interval(self, value: Any, start: Any, end: Any) -> bool:
        normalized_value = self._normalize_temporal_value(value)
        normalized_start = self._normalize_temporal_value(start)
        normalized_end = self._normalize_temporal_value(end)

        if normalized_value is None:
            return False

        if normalized_start is not None and normalized_value < normalized_start:
            return False
        if normalized_end is not None and normalized_value > normalized_end:
            return False
        return True

    def _normalize_temporal_value(self, value: Any) -> float | None:
        """Return a comparable number for a timestamp, or raise ``ValueError``.

        A naive ISO datetime is read as UTC. Reading it as local time would
        make the verdict depend on the host timezone, and fails outright for
        dates before 1970 on Windows.
        """
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return self._comparable_number(value)
        if isinstance(value, str):
            try:
                moment = datetime.fromisoformat(value)
            except ValueError:
                return self._comparable_number(value)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return moment.timestamp()
        raise ValueError(f"Unsupported temporal value type: {type(value).__name__}")

    @staticmethod
    def _comparable_number(value: Any) -> float:
        """Convert a numeric timestamp, rejecting what cannot be ordered."""
        try:
            number = float(value)
        except (OverflowError, ValueError) as exc:
            raise ValueError(f"Unsupported temporal value: {value!r}") from exc
        if math.isnan(number):
            # NaN compares false with everything and would pass any interval.
            raise ValueError(f"Unsupported temporal value: {value!r}")
        return number
