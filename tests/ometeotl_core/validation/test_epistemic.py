"""Tests for ometeotl_core.validation.epistemic."""

from ometeotl_core.validation.base import ValidationContext
from ometeotl_core.validation.epistemic import EpistemicValidator


def test_epistemic_validator_accepts_valid_statuses():
    """Known statuses should pass epistemic validation."""
    payload = {
        "perceived_spaces": [
            {"epistemic_status": "certain"},
            {"epistemic_status": "projected"},
        ]
    }

    result = EpistemicValidator().validate(payload, ValidationContext())

    assert result.valid is True


def test_epistemic_validator_rejects_invalid_status():
    """Unknown epistemic statuses should produce errors."""
    payload = {"epistemic_status": "omniscient"}

    result = EpistemicValidator().validate(payload, ValidationContext())

    assert result.valid is False
    assert result.errors[0].code == "EPI-INVALID-STATUS"


# ---------------------------------------------------------------------------
# Robustness of the mapping scan
# ---------------------------------------------------------------------------


def test_epistemic_validator_scans_nesting_beyond_the_recursion_limit():
    """A very deep payload is scanned to the bottom without RecursionError."""
    root: dict = {}
    cursor = root
    for _ in range(5_000):
        cursor["n"] = {}
        cursor = cursor["n"]
    cursor["epistemic_status"] = "not-a-status"

    result = EpistemicValidator().validate(root, ValidationContext())

    assert result.valid is False
    assert [issue.code for issue in result.errors] == ["EPI-INVALID-STATUS"]
    assert result.errors[0].path.endswith(".epistemic_status")


def test_epistemic_validator_terminates_on_self_referencing_payload():
    """A payload that contains itself is scanned once, then the scan stops."""
    loop: dict = {"epistemic_status": "wrong"}
    loop["again"] = loop
    loop["items"] = [loop, {"epistemic_status": "certain"}]

    result = EpistemicValidator().validate(loop, ValidationContext())

    assert [issue.code for issue in result.errors] == ["EPI-INVALID-STATUS"]
    assert result.errors[0].path == "epistemic_status"


def test_epistemic_validator_reports_issues_in_document_order():
    """Paths are reported depth-first, in the order of the payload."""
    payload = {
        "first": {"epistemic_status": "bad-1"},
        "items": [
            {"epistemic_status": "bad-2"},
            {"nested": {"epistemic_status": "bad-3"}},
        ],
        "last": {"epistemic_status": "bad-4"},
    }

    result = EpistemicValidator().validate(payload, ValidationContext())

    assert [issue.path for issue in result.errors] == [
        "first.epistemic_status",
        "items[0].epistemic_status",
        "items[1].nested.epistemic_status",
        "last.epistemic_status",
    ]
