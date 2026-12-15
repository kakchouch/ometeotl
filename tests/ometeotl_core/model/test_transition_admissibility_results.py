"""Tests for the admissibility result objects of ometeotl_core.model.transition.

Canonical export, roundtrip, derived verdict, constructor checks, hostile
payloads and the audit artifact (F-1, F-37).
"""

import copy
import dataclasses
import json

import pytest

from ometeotl_core.model import (
    ActionAdmissibilityResult,
    AdmissibilityVerdict,
    CoexistenceCheck,
    PrerequisiteResult,
)
from tests.ometeotl_core._artifact_utils import (
    artifact_directory,
    artifact_stem,
)
from tests.ometeotl_core.model._admissibility_worlds import (
    build_world,
    evaluate,
    need,
)

MODEL_TO_DICT_LAYER = "exports/model/to_dict"


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------


def sample_result(world=None):
    """A result with a satisfied, an undetermined and a failed prerequisite."""
    return evaluate(
        world or build_world(),
        need("resource", "wood", 2),
        need("tech", "x"),
        need("capability", "swim"),
    )


def undetermined_result():
    """A result whose overall verdict is None (and carries None values)."""
    return evaluate(build_world(), need("resource", "wood", 2), need("tech", "x"))


def test_result_to_dict_has_a_canonical_shape():
    """The export lists the verdict, the checks and the prerequisites."""
    exported = sample_result().to_dict()
    assert list(exported) == ["action_id", "admissible", "coexistence", "prerequisites"]
    assert exported["admissible"] is False
    assert [c["check"] for c in exported["coexistence"]] == ["temporal", "spatial"]
    assert [p["index"] for p in exported["prerequisites"]] == [0, 1, 2]
    assert [p["satisfied"] for p in exported["prerequisites"]] == [True, None, False]
    assert list(exported["prerequisites"][0]) == [
        "index",
        "prerequisite_type",
        "field_name",
        "satisfied",
        "code",
        "message",
        "details",
    ]
    json.dumps(exported, allow_nan=False)


@pytest.mark.parametrize("make", [sample_result, undetermined_result])
def test_result_roundtrips_through_to_dict_and_from_dict(make):
    """A result survives export and re-import, None included."""
    result = make()
    restored = ActionAdmissibilityResult.from_dict(result.to_dict())
    assert restored == result
    assert restored.to_dict() == result.to_dict()
    assert restored.admissible is result.admissible


def test_result_roundtrips_through_json_text():
    """A JSON text round trip keeps null as None, not as a string or False."""
    result = undetermined_result()
    text = json.dumps(result.to_dict(), sort_keys=True)
    restored = ActionAdmissibilityResult.from_dict(json.loads(text))
    assert restored == result
    assert [p.satisfied for p in restored.prerequisites] == [True, None]
    assert restored.admissible is None


def test_result_to_dict_is_a_copy():
    """Editing an export never edits the result."""
    result = sample_result()
    exported = result.to_dict()
    exported["prerequisites"][0]["details"]["resource_id"] = "changed"
    exported["coexistence"].clear()
    assert result.to_dict()["prerequisites"][0]["details"]["resource_id"] == "wood"
    assert len(result.coexistence) == 2


def test_result_from_dict_does_not_alias_its_payload():
    """Editing the payload after the import does not edit the result."""
    payload = sample_result().to_dict()
    restored = ActionAdmissibilityResult.from_dict(payload)
    payload["prerequisites"][0]["details"]["resource_id"] = "changed"
    payload["coexistence"][0]["details"]["issue_codes"].append("X")
    assert restored.prerequisites[0].details["resource_id"] == "wood"
    assert restored.coexistence[0].details["issue_codes"] == []


def test_results_are_frozen_and_hashable():
    """A result is a value: it cannot be edited and can be used in a set."""
    result = sample_result()
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.action_id = "other"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.prerequisites[0].satisfied = True  # type: ignore[misc]
    assert len({result, sample_result()}) == 1


def test_admissible_is_derived_from_the_checks():
    """False beats None beats True, over coexistence and prerequisites together."""

    def check(name, satisfied):
        return CoexistenceCheck(check=name, satisfied=satisfied, code="C", message="m")

    def prerequisite(index, satisfied):
        return PrerequisiteResult(
            index=index,
            prerequisite_type="t",
            field_name="f",
            satisfied=satisfied,
            code="C",
            message="m",
        )

    def admissible(temporal, spatial, *prerequisites):
        return ActionAdmissibilityResult(
            "a",
            (check("temporal", temporal), check("spatial", spatial)),
            tuple(prerequisite(i, s) for i, s in enumerate(prerequisites)),
        ).admissible

    assert admissible(True, True) is True
    assert admissible(True, True, True, True) is True
    assert admissible(None, True) is None
    assert admissible(True, True, True, None) is None
    assert admissible(True, False) is False
    assert admissible(None, None, None, False) is False


def test_result_constructor_normalizes_lists_to_tuples():
    """Lists are accepted and stored as tuples."""
    base = sample_result()
    result = ActionAdmissibilityResult(
        "a1", list(base.coexistence), list(base.prerequisites)
    )
    assert isinstance(result.coexistence, tuple)
    assert isinstance(result.prerequisites, tuple)


def test_a_result_without_its_coexistence_checks_cannot_exist():
    """An empty or partial result must never read as admissible."""
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("a", ())
    spatial = sample_result().coexistence[1]
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("a", (spatial,))
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("a", (spatial, spatial))


def test_a_result_needs_its_prerequisites_in_declaration_order():
    """Prerequisite results are indexed 0..n-1 in order."""
    base = sample_result()
    first, second, third = base.prerequisites
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("a", base.coexistence, (second, first, third))
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("a", base.coexistence, (first, third))


def test_result_constructor_refuses_wrong_types():
    """Wrong element types and empty ids fail with TypeError / ValueError."""
    base = sample_result()
    with pytest.raises(TypeError):
        ActionAdmissibilityResult("a", ({"check": "temporal"}, base.coexistence[1]))
    with pytest.raises(TypeError):
        ActionAdmissibilityResult("a", base.coexistence, ({"index": 0},))
    with pytest.raises(TypeError):
        ActionAdmissibilityResult("a", 5)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        ActionAdmissibilityResult(7, base.coexistence)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ActionAdmissibilityResult("", base.coexistence)


@pytest.mark.parametrize(
    "arguments, error",
    [
        ((True, "", "m"), ValueError),
        ((True, "C", ""), ValueError),
        ((True, 5, "m"), TypeError),
        ((True, "C", None), TypeError),
        (("yes", "C", "m"), TypeError),
        ((1, "C", "m"), TypeError),
        ((0, "C", "m"), TypeError),
    ],
)
def test_verdict_refuses_malformed_arguments(arguments, error):
    """A verdict has a tri-state (not a truthy value), a code and a message."""
    with pytest.raises(error):
        AdmissibilityVerdict(*arguments)


def test_verdict_details_must_be_a_mapping_and_are_copied():
    """Details are a JSON-like mapping the verdict owns."""
    with pytest.raises(TypeError):
        AdmissibilityVerdict(True, "C", "m", ["x"])  # type: ignore[arg-type]
    source = {"inner": {"n": 1}}
    verdict = AdmissibilityVerdict(None, "C", "m", source)
    source["inner"]["n"] = 2
    assert verdict.details == {"inner": {"n": 1}}
    looping = {}
    looping["self"] = looping
    with pytest.raises(ValueError):
        AdmissibilityVerdict(None, "C", "m", looping)


@pytest.mark.parametrize("details", [["tampered"], "text", 0, True])
def test_verdict_from_dict_refuses_details_that_are_not_a_mapping(details):
    """Import is as strict as the constructor: no silent replacement by {}."""
    payload = {"satisfied": True, "code": "c", "message": "m", "details": details}
    with pytest.raises(TypeError):
        AdmissibilityVerdict.from_dict(payload)


@pytest.mark.parametrize(
    "details", [{"n": float("nan")}, {"s": {1}}, {"k": [object()]}, {2: "x"}]
)
def test_verdict_refuses_details_that_cannot_export(details):
    """Construction and import both refuse details that are not plain JSON."""
    with pytest.raises((TypeError, ValueError)):
        AdmissibilityVerdict(True, "c", "m", details)


def test_verdict_keeps_none_through_a_roundtrip():
    """An undetermined verdict stays undetermined."""
    verdict = AdmissibilityVerdict(None, "C", "m", {"k": [1, 2]})
    assert AdmissibilityVerdict.from_dict(verdict.to_dict()) == verdict
    assert verdict.to_dict()["satisfied"] is None


def test_coexistence_check_refuses_an_unknown_check_name():
    """Only the temporal and spatial checks exist."""
    with pytest.raises(ValueError):
        CoexistenceCheck(check="weather", satisfied=True, code="C", message="m")
    with pytest.raises(TypeError):
        CoexistenceCheck(check=None, satisfied=True, code="C", message="m")


@pytest.mark.parametrize(
    "index, error",
    [(True, TypeError), ("0", TypeError), (1.5, TypeError), (-1, ValueError)],
)
def test_prerequisite_result_refuses_a_malformed_index(index, error):
    """A position is a non-negative integer, and a bool is not one."""
    with pytest.raises(error):
        PrerequisiteResult(
            index=index,
            prerequisite_type="t",
            field_name="f",
            satisfied=True,
            code="C",
            message="m",
        )


# ---------------------------------------------------------------------------
# from_dict on hostile payloads
# ---------------------------------------------------------------------------


def _nested(depth):
    """A dict nested *depth* levels deep."""
    root = {}
    node = root
    for _ in range(depth):
        node["a"] = {}
        node = node["a"]
    return root


def _set(*path_and_value):
    """A mutation that sets the value at the path (the last item is the value)."""
    *path, value = path_and_value

    def mutate(payload):
        node = payload
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value

    return mutate


def _drop(*path):
    """A mutation that removes the key at the path."""

    def mutate(payload):
        node = payload
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]

    return mutate


def _swap_coexistence(payload):
    """Swap the order of the two coexistence checks."""
    payload["coexistence"].reverse()


# Exported once at import (collection), so the many cases below leave no
# artifact of their own: the capture records what a test body exports.
GOOD_PAYLOAD = sample_result().to_dict()

HOSTILE = {
    "action_id missing": (_drop("action_id"), ValueError),
    "action_id null": (_set("action_id", None), ValueError),
    "action_id empty": (_set("action_id", ""), ValueError),
    "coexistence missing": (_drop("coexistence"), ValueError),
    "coexistence empty": (_set("coexistence", []), ValueError),
    "coexistence string": (_set("coexistence", "temporal"), TypeError),
    "coexistence mapping": (_set("coexistence", {"temporal": {}}), TypeError),
    "coexistence entry scalar": (_set("coexistence", [5, 6]), TypeError),
    "coexistence entry null": (_set("coexistence", 0, None), TypeError),
    "coexistence one only": (_set("coexistence", [{}]), (TypeError, ValueError)),
    "coexistence swapped": (_swap_coexistence, ValueError),
    "check name unknown": (_set("coexistence", 0, "check", "weather"), ValueError),
    "check name missing": (_drop("coexistence", 0, "check"), ValueError),
    "check name null": (_set("coexistence", 0, "check", None), ValueError),
    "check satisfied string": (_set("coexistence", 0, "satisfied", "true"), TypeError),
    "check satisfied number": (_set("coexistence", 0, "satisfied", 1), TypeError),
    "check satisfied missing": (_drop("coexistence", 0, "satisfied"), ValueError),
    "check code missing": (_drop("coexistence", 0, "code"), ValueError),
    "check code empty": (_set("coexistence", 0, "code", ""), ValueError),
    "check code null": (_set("coexistence", 0, "code", None), ValueError),
    "check message empty": (_set("coexistence", 0, "message", ""), ValueError),
    "check message missing": (_drop("coexistence", 0, "message"), ValueError),
    "check details too deep": (
        _set("coexistence", 0, "details", _nested(150)),
        ValueError,
    ),
    "prerequisites string": (_set("prerequisites", "x"), TypeError),
    "prerequisites mapping": (_set("prerequisites", {"0": {}}), TypeError),
    "prerequisite null": (_set("prerequisites", 0, None), TypeError),
    "prerequisite index bool": (_set("prerequisites", 0, "index", True), TypeError),
    "prerequisite index string": (_set("prerequisites", 0, "index", "0"), TypeError),
    "prerequisite index float": (_set("prerequisites", 0, "index", 0.0), TypeError),
    "prerequisite index negative": (_set("prerequisites", 0, "index", -1), ValueError),
    "prerequisite index gap": (_set("prerequisites", 1, "index", 5), ValueError),
    "prerequisite index missing": (_drop("prerequisites", 0, "index"), ValueError),
    "prerequisite type missing": (
        _drop("prerequisites", 0, "prerequisite_type"),
        ValueError,
    ),
    "prerequisite type null": (
        _set("prerequisites", 0, "prerequisite_type", None),
        ValueError,
    ),
    "prerequisite field missing": (_drop("prerequisites", 0, "field_name"), ValueError),
    "prerequisite satisfied string": (
        _set("prerequisites", 0, "satisfied", "false"),
        TypeError,
    ),
    "prerequisite satisfied zero": (
        _set("prerequisites", 0, "satisfied", 0),
        TypeError,
    ),
    "prerequisite satisfied list": (
        _set("prerequisites", 0, "satisfied", []),
        TypeError,
    ),
    "prerequisite details too deep": (
        _set("prerequisites", 0, "details", _nested(150)),
        ValueError,
    ),
    "admissible contradicts checks": (_set("admissible", True), ValueError),
    "admissible none contradicts": (_set("admissible", None), ValueError),
    "admissible string": (_set("admissible", "false"), TypeError),
    "admissible number": (_set("admissible", 0), TypeError),
}


@pytest.mark.parametrize("name", sorted(HOSTILE))
def test_from_dict_refuses_hostile_payloads_with_type_or_value_error(name):
    """Whatever is wrong, from_dict raises TypeError or ValueError, nothing else."""
    mutate, error = HOSTILE[name]
    payload = copy.deepcopy(GOOD_PAYLOAD)
    mutate(payload)
    with pytest.raises(error):
        ActionAdmissibilityResult.from_dict(payload)


@pytest.mark.parametrize("payload", [None, [], "x", 5, [("action_id", "a")]])
def test_from_dict_refuses_a_payload_that_is_not_a_mapping(payload):
    """A list or a scalar where an object is expected is a TypeError."""
    with pytest.raises(TypeError):
        ActionAdmissibilityResult.from_dict(payload)
    with pytest.raises(TypeError):
        AdmissibilityVerdict.from_dict(payload)
    with pytest.raises(TypeError):
        CoexistenceCheck.from_dict(payload)
    with pytest.raises(TypeError):
        PrerequisiteResult.from_dict(payload)


def test_from_dict_accepts_a_payload_that_leaves_admissible_out():
    """``admissible`` is derived: a payload may omit it."""
    payload = sample_result().to_dict()
    del payload["admissible"]
    assert ActionAdmissibilityResult.from_dict(payload) == sample_result()


def test_from_dict_accepts_a_consistent_admissible_claim():
    """A stated verdict that agrees with the checks is fine, None included."""
    payload = undetermined_result().to_dict()
    assert payload["admissible"] is None
    assert ActionAdmissibilityResult.from_dict(payload) == undetermined_result()


def test_a_payload_cannot_claim_admissibility_over_a_failed_check():
    """A hand-edited ``admissible: true`` over a failed check is refused."""
    payload = sample_result().to_dict()
    assert payload["prerequisites"][2]["satisfied"] is False
    payload["admissible"] = True
    with pytest.raises(ValueError, match="admissible"):
        ActionAdmissibilityResult.from_dict(payload)


def test_a_payload_with_forged_satisfied_cannot_turn_none_into_true():
    """``satisfied`` must be a real boolean or null, as exported."""
    payload = undetermined_result().to_dict()
    payload["prerequisites"][1]["satisfied"] = "true"
    with pytest.raises(TypeError):
        ActionAdmissibilityResult.from_dict(payload)


# ---------------------------------------------------------------------------
# Audit artifact (tests/conftest.py)
# ---------------------------------------------------------------------------


def test_to_dict_leaves_an_audit_artifact(request):
    """The result's to_dict is captured under exports/model/to_dict."""
    label = "ActionAdmissibilityResult_to_dict"
    directory = artifact_directory(MODEL_TO_DICT_LAYER)
    stem = artifact_stem(request.node.nodeid, label, 1)
    path = directory / f"{stem}.json"
    path.unlink(missing_ok=True)

    payload = sample_result().to_dict()

    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8")) == payload
    assert payload["admissible"] is False
