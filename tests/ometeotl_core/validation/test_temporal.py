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


def _world_with(actor):
    """A world holding *actor* in space s."""
    from ometeotl_core.model import Space, World

    world = World(id="w")
    world.add_space(Space(id="s"))
    world.add_object_to_space(actor, "s")
    return world


def test_an_actor_without_validity_exists_at_any_time():
    """No declared validity is no bound: passes, with a TEMP-UNBOUNDED info."""
    from ometeotl_core.model import Actor

    world = _world_with(Actor(id="bob"))
    action = Action(id="a", actor_id="bob", world_id="w", space_id="s")
    for time in (0, -5, 10**9, "2026-01-01T00:00:00Z"):
        result = TemporalValidator().validate(
            action, ValidationContext.for_world(world, interaction_time=time)
        )
        assert result.valid
        assert [(i.code, i.severity) for i in result.issues] == [
            ("TEMP-UNBOUNDED", "info")
        ]


@pytest.mark.parametrize("validity", ["always", ["0", "1"], 3])
def test_a_validity_that_is_no_mapping_cannot_prove_coexistence(validity):
    """Declared but malformed: a warning, never a pass."""
    from ometeotl_core.model import Actor

    bob = Actor(id="bob")
    bob.attributes["validity"] = validity
    world = _world_with(bob)
    action = Action(id="a", actor_id="bob", world_id="w", space_id="s")
    result = TemporalValidator().validate(
        action, ValidationContext.for_world(world, interaction_time=1)
    )
    assert [issue.code for issue in result.issues] == ["TEMP-NO-VALIDITY"]


def test_an_unknown_actor_cannot_prove_coexistence():
    """An actor the world does not hold has no validity to read."""
    from ometeotl_core.model import Actor

    world = _world_with(Actor(id="bob"))
    action = Action(id="a", actor_id="ghost", world_id="w", space_id="s")
    result = TemporalValidator().validate(
        action, ValidationContext.for_world(world, interaction_time=1)
    )
    assert [issue.code for issue in result.issues] == ["TEMP-NO-VALIDITY"]


def test_an_object_that_is_no_actor_cannot_prove_coexistence():
    """Only an actor acts: a resource without validity is not unbounded."""
    from ometeotl_core.model import Resource

    world = _world_with(Resource(id="crate"))
    action = Action(id="a", actor_id="crate", world_id="w", space_id="s")
    result = TemporalValidator().validate(
        action, ValidationContext.for_world(world, interaction_time=1)
    )
    assert [issue.code for issue in result.issues] == ["TEMP-NO-VALIDITY"]


def test_temporal_validator_skips_an_actor_id_that_is_not_a_string():
    """A payload is reported on, never a cause of a raw TypeError."""
    result = TemporalValidator().validate(
        {"id": "x", "actor_id": 3},
        ValidationContext(metadata={"interaction_time": 5}),
    )
    assert result.valid is True
