"""Tests for the value types of the objective transition (F-38, P-6, F-1)."""

import json

import pytest

from ometeotl_core.model import (
    Conflict,
    DefaultTransitionTool,
    PolicyDecision,
    PolicyRejection,
    PolicyResolution,
    TransitionFailure,
    TransitionRecord,
    TransitionResult,
)
from tests.ometeotl_core._artifact_utils import artifact_directory, artifact_stem
from tests.ometeotl_core.model._transition_worlds import (
    act,
    build_world,
    consume,
    transfer,
)


def applied_result():
    """A real applied step: a move, a conflict, an inadmissible action."""
    world = build_world()
    return DefaultTransitionTool().apply(
        world,
        [
            act("a-move", effects=[transfer("crate", "s1", "s2")]),
            act("a-fuel", effects=[consume("fuel", 3)]),
            act("b-fuel", "bob", effects=[consume("fuel", 4)]),
            act("x-bad", "carol"),
        ],
    )


def failed_result():
    """A failure, as the tool reports it."""
    return TransitionResult(
        step=3,
        failure=TransitionFailure("STOCK-NEGATIVE", "fuel below zero", {"fuel": -1.0}),
    )


# ---------------------------------------------------------------------------
# TransitionResult / TransitionFailure
# ---------------------------------------------------------------------------


def test_result_holds_a_record_or_a_failure():
    """Exactly one of the two, and the record matches the step."""
    record = TransitionRecord(2)
    failure = TransitionFailure("C", "m")
    assert TransitionResult(2, record=record).applied
    assert not TransitionResult(2, failure=failure).applied
    with pytest.raises(ValueError):
        TransitionResult(2)
    with pytest.raises(ValueError):
        TransitionResult(2, record=record, failure=failure)
    with pytest.raises(ValueError):
        TransitionResult(3, record=record)


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"step": -1, "failure": TransitionFailure("C", "m")}, ValueError),
        ({"step": True, "failure": TransitionFailure("C", "m")}, TypeError),
        ({"step": 0, "record": {"step": 0}}, TypeError),
        ({"step": 0, "failure": "boom"}, TypeError),
    ],
)
def test_result_refuses_malformed_fields(kwargs, error):
    """Step, record and failure are type-checked."""
    with pytest.raises(error):
        TransitionResult(**kwargs)


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("", "m"), ValueError),
        (("C", ""), ValueError),
        (("C", "m", ["x"]), TypeError),
        (("C", "m", {"n": float("nan")}), ValueError),
        (("C", "m", {"s": {1}}), TypeError),
    ],
)
def test_failure_needs_a_reason_and_plain_json(args, error):
    """A failure always says why, in a form every export can write."""
    with pytest.raises(error):
        TransitionFailure(*args)


@pytest.mark.parametrize("make", [applied_result, failed_result])
def test_result_roundtrips(make):
    """from_dict(to_dict()) gives an equal result, through JSON text too."""
    result = make()
    exported = result.to_dict()
    assert list(exported) == ["step", "applied", "record", "failure"]
    assert TransitionResult.from_dict(exported) == result
    assert TransitionResult.from_dict(json.loads(json.dumps(exported))) == result


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"step": 0},
        {"step": 0, "record": None, "failure": None},
        {"step": "0", "failure": {"code": "C", "message": "m"}},
        {"step": 0, "failure": {"code": "C"}},
        {"step": 0, "failure": {"code": "C", "message": "m", "details": []}},
        {"step": 0, "failure": "boom"},
        {"step": 0, "record": {"step": 1}},
        {"step": 0, "applied": True, "failure": {"code": "C", "message": "m"}},
        {"step": 0, "applied": "yes", "record": {"step": 0}},
    ],
)
def test_result_from_dict_refuses_hostile_payloads(bad):
    """Only TypeError or ValueError; a claimed 'applied' must match."""
    with pytest.raises((TypeError, ValueError)):
        TransitionResult.from_dict(bad)


def test_result_llm_view_tells_what_happened():
    """Objective, compact: who did what, what was rejected and why."""
    view = applied_result().to_llm_view()
    assert (view["kind"], view["epistemic_status"], view["applied"]) == (
        "transition_result",
        "certain",
        True,
    )
    record = view["record"]
    assert [entry["action_id"] for entry in record["applied"]] == ["a-move"]
    assert [(entry["action_id"], entry["code"]) for entry in record["rejected"]] == [
        ("a-fuel", "CONFLICT"),
        ("b-fuel", "CONFLICT"),
        ("x-bad", "INADMISSIBLE"),
    ]
    assert record["applied"][0]["resolution"] is None
    assert json.loads(json.dumps(view)) == view


def test_failure_llm_view_states_the_failure():
    """A failed step shows its code and no record."""
    view = failed_result().to_llm_view()
    assert view["record"] is None
    assert view["failure"]["code"] == "STOCK-NEGATIVE"


# ---------------------------------------------------------------------------
# Conflict and policy decisions
# ---------------------------------------------------------------------------


def test_conflict_sorts_its_actions_and_roundtrips():
    """Canonical action order; to_dict / from_dict agree."""
    conflict = Conflict("X", ["b", "a"], "overlap", {"n": 1})
    assert conflict.action_ids == ("a", "b")
    assert Conflict.from_dict(conflict.to_dict()) == conflict


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("", ("a",), "m"), ValueError),
        (("X", (), "m"), ValueError),
        (("X", ("a", "a"), "m"), ValueError),
        (("X", "ab", "m"), TypeError),
        (("X", ("a",), ""), ValueError),
        (("X", ("a",), "m", {"n": float("inf")}), ValueError),
    ],
)
def test_conflict_refuses_malformed_fields(args, error):
    """A conflict names at least one action, each once, and explains itself."""
    with pytest.raises(error):
        Conflict(*args)


@pytest.mark.parametrize(
    "bad",
    [[], {"code": "X"}, {"code": "X", "action_ids": "a", "message": "m"}],
)
def test_conflict_from_dict_refuses_hostile_payloads(bad):
    """Only TypeError or ValueError."""
    with pytest.raises((TypeError, ValueError)):
        Conflict.from_dict(bad)


def test_policy_decision_is_checked():
    """Entries of the right type, no action rejected or added twice."""
    with pytest.raises(TypeError):
        PolicyDecision(rejected=("a",))
    with pytest.raises(TypeError):
        PolicyDecision(resolutions=[act("a")])
    with pytest.raises(ValueError):
        PolicyDecision(
            rejected=(PolicyRejection("a", "C", "m"), PolicyRejection("a", "C", "m"))
        )
    with pytest.raises(ValueError):
        PolicyDecision(
            resolutions=(
                PolicyResolution(act("z"), ("a",)),
                PolicyResolution(act("z"), ("b",)),
            )
        )
    with pytest.raises(TypeError):
        PolicyResolution({"id": "z"}, ("a",))
    with pytest.raises(ValueError):
        PolicyResolution(act("z"), ())


# ---------------------------------------------------------------------------
# Audit artifacts (tests/conftest.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "layer", "label"),
    [
        ("to_dict", "exports/model/to_dict", "TransitionResult_to_dict"),
        ("to_llm_view", "exports/model/to_llm_view", "TransitionResult_to_llm_view"),
    ],
)
def test_result_exports_leave_audit_artifacts(request, method, layer, label):
    """Both exports of a result are captured by the central capture."""
    directory = artifact_directory(layer)
    stem = artifact_stem(request.node.nodeid, label, 1)
    path = directory / f"{stem}.json"
    path.unlink(missing_ok=True)

    payload = getattr(applied_result(), method)()

    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8")) == payload


# ---------------------------------------------------------------------------
# Policy decisions export (P-6)
# ---------------------------------------------------------------------------


def sample_decision():
    """A decision with a rejection and a resolution."""
    return PolicyDecision(
        rejected=(PolicyRejection("b", "LOST", "came later", {"n": 1}),),
        resolutions=(PolicyResolution(act("z"), ("b", "a")),),
    )


def test_policy_decision_roundtrips():
    """to_dict / from_dict agree, through JSON text too."""
    decision = sample_decision()
    exported = decision.to_dict()
    assert list(exported) == ["rejected", "resolutions"]
    assert exported["resolutions"][0]["resolves"] == ["a", "b"]
    assert PolicyDecision.from_dict(exported) == decision
    assert PolicyDecision.from_dict(json.loads(json.dumps(exported))) == decision


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {"rejected": {"a": 1}},
        {"rejected": [{"action_id": "a", "code": "C"}]},
        {"rejected": [{"action_id": "a", "code": "C", "message": "m", "details": []}]},
        {"resolutions": [{"resolves": ["a"]}]},
        {"resolutions": [{"action": {"id": "z"}, "resolves": ["a"]}]},
        {"resolutions": [{"action": act("z").to_dict(), "resolves": []}]},
    ],
)
def test_policy_decision_from_dict_refuses_hostile_payloads(bad):
    """Only TypeError or ValueError."""
    with pytest.raises((TypeError, ValueError)):
        PolicyDecision.from_dict(bad)
