"""Tests for ometeotl_core.validation.temporal."""

from datetime import datetime, timezone

import pytest

from ometeotl_core.model.actions import Action
from ometeotl_core.validation.base import ValidationContext
from ometeotl_core.validation.temporal import TemporalValidator


def test_temporal_validator_rejects_outside_validity_window():
    """Interaction time outside actor validity should fail."""
    action = Action(
        id="a-1",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
        action_type="move",
    )
    context = ValidationContext(
        metadata={
            "interaction_time": 20,
            "actor_validity": {"actor-1": {"start": 0, "end": 10}},
        }
    )

    result = TemporalValidator().validate(action, context)

    assert result.valid is False
    assert result.errors[0].code == "TEMP-OUTSIDE-VALIDITY"


def test_temporal_validator_skips_without_interaction_time():
    """Temporal validator should be silent when time context is missing."""
    action = Action(
        id="a-2",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
        action_type="move",
    )

    result = TemporalValidator().validate(action, ValidationContext())

    assert result.valid is True
    assert result.summary["total"] == 0


def test_temporal_validator_skips_without_actor_id():
    """Temporal validator should be silent for non actor-based payloads."""
    payload = {"id": "system-action", "space_id": "space-1"}
    context = ValidationContext(metadata={"interaction_time": 5})

    result = TemporalValidator().validate(payload, context)

    assert result.valid is True
    assert result.summary["total"] == 0


def test_temporal_validator_reports_normalization_failure_as_issue():
    """Invalid temporal formats should produce structured errors, not raises."""
    action = Action(
        id="a-3",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
        action_type="move",
    )
    context = ValidationContext(
        metadata={
            "interaction_time": "not-a-time",
            "actor_validity": {"actor-1": {"start": 0, "end": 10}},
        }
    )

    result = TemporalValidator().validate(action, context)

    assert result.valid is False
    assert result.errors[0].code == "TEMP-NORMALIZATION-FAILED"


# ---------------------------------------------------------------------------
# Deterministic normalization of temporal values
# ---------------------------------------------------------------------------


def _action() -> Action:
    return Action(
        id="a-norm",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
        action_type="move",
    )


def test_temporal_normalization_reads_naive_datetimes_as_utc():
    """A naive timestamp means the same instant on every host."""
    validator = TemporalValidator()
    expected = datetime(2026, 1, 1, 12, tzinfo=timezone.utc).timestamp()

    assert validator._normalize_temporal_value("2026-01-01T12:00:00") == expected
    assert validator._normalize_temporal_value("2026-01-01T12:00:00+00:00") == expected
    assert validator._normalize_temporal_value("2026-01-01T13:00:00+01:00") == expected


def test_temporal_normalization_accepts_naive_dates_before_1970():
    """Pre-epoch naive dates must normalize (they crashed on Windows)."""
    value = TemporalValidator()._normalize_temporal_value("1960-01-01T00:00:00")

    assert value == datetime(1960, 1, 1, tzinfo=timezone.utc).timestamp()
    assert value < 0


def test_temporal_validator_compares_naive_validity_with_aware_interaction_time():
    """Mixed naive/aware values compare as the same instant, on any host."""
    context = ValidationContext(
        metadata={
            "interaction_time": "2026-06-01T12:00:00+00:00",
            "actor_validity": {
                "actor-1": {
                    "start": "2026-06-01T12:00:00",
                    "end": "2026-06-01T12:00:00",
                }
            },
        }
    )

    result = TemporalValidator().validate(_action(), context)

    assert result.valid is True
    assert result.issues == []


@pytest.mark.parametrize(
    "interaction_time", ["nan", float("nan"), 10**400, "1e999999x"]
)
def test_temporal_validator_reports_unorderable_times_as_issue(interaction_time):
    """NaN and unconvertible numbers are normalization failures, not passes."""
    context = ValidationContext(
        metadata={
            "interaction_time": interaction_time,
            "actor_validity": {"actor-1": {"start": 0, "end": 10}},
        }
    )

    result = TemporalValidator().validate(_action(), context)

    assert result.valid is False
    assert result.errors[0].code == "TEMP-NORMALIZATION-FAILED"


def test_temporal_validator_keeps_infinite_bounds_as_open_intervals():
    """An infinite bound is still an ordinary, comparable bound."""
    context = ValidationContext(
        metadata={
            "interaction_time": 1_000_000,
            "actor_validity": {"actor-1": {"start": 0, "end": float("inf")}},
        }
    )

    result = TemporalValidator().validate(_action(), context)

    assert result.valid is True
