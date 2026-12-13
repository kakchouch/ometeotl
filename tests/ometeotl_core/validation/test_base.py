"""Tests for ometeotl_core.validation.base."""

import pytest

from ometeotl_core.model.world import World
from ometeotl_core.validation.base import (
    SEVERITY_ERROR,
    SEVERITY_INFO,
    SEVERITY_WARNING,
    ValidationContext,
    ValidationException,
    ValidationIssue,
    ValidationResult,
    issue_from_mapping,
)


def test_validation_issue_rejects_invalid_severity():
    """ValidationIssue rejects severities outside the contract."""
    with pytest.raises(ValueError, match="severity"):
        ValidationIssue(code="X", severity="fatal", message="bad")


def test_validation_result_summary_and_valid_property():
    """ValidationResult exposes deterministic severity summaries."""
    result = ValidationResult(
        issues=[
            ValidationIssue(
                code="E1",
                severity=SEVERITY_ERROR,
                message="error",
            ),
            ValidationIssue(
                code="W1",
                severity=SEVERITY_WARNING,
                message="warn",
            ),
            ValidationIssue(code="I1", severity=SEVERITY_INFO, message="info"),
        ],
        stage="structural",
    )

    assert result.valid is False
    assert result.summary == {
        SEVERITY_ERROR: 1,
        SEVERITY_WARNING: 1,
        SEVERITY_INFO: 1,
        "total": 3,
    }


def test_validation_exception_carries_result():
    """Strict-mode errors can be surfaced with the original result payload."""
    result = ValidationResult(
        issues=[
            ValidationIssue(
                code="E1",
                severity=SEVERITY_ERROR,
                message="error",
            ),
        ],
        stage="epistemic",
    )

    exc = ValidationException(result)

    assert exc.result is result
    assert "1 error" in str(exc)


def test_issue_from_mapping_defaults_to_error():
    """Mapping conversion defaults severity to error when omitted."""
    issue = issue_from_mapping({"code": "E2", "message": "missing field"})

    assert issue.severity == SEVERITY_ERROR
    assert issue.code == "E2"


class TestForWorld:
    """ValidationContext.for_world: the one builder of a world-aware context."""

    def test_world_and_world_id_follow_the_convention(self):
        """The world goes under metadata['world'] and its id into world_id."""
        world = World(id="world-for-context")
        context = ValidationContext.for_world(world)

        assert context.world_id == "world-for-context"
        assert context.metadata == {"world": world}
        assert (context.stage, context.policy_mode, context.actor_id) == (
            "",
            "lenient",
            "",
        )

    def test_extra_keys_are_copied_and_none_is_left_out(self):
        """None means absent, so a validator's default applies."""
        world = World(id="world-extra")
        context = ValidationContext.for_world(
            world,
            stage="s",
            policy_mode="strict",
            actor_id="actor-1",
            interaction_time=5,
            completeness_level=None,
        )

        assert context.metadata == {"world": world, "interaction_time": 5}
        assert (context.stage, context.policy_mode, context.actor_id) == (
            "s",
            "strict",
            "actor-1",
        )

    def test_the_world_cannot_be_overridden_by_extra_metadata(self):
        """'world' is the positional argument: passing it again is a TypeError."""
        world = World(id="world-fixed")
        with pytest.raises(TypeError):
            ValidationContext.for_world(  # pylint: disable=redundant-keyword-arg
                world, world=World(id="other")
            )
