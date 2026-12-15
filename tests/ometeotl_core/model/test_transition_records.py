"""Tests for the records of the world history (F-39): frozen, canonical, strict."""

import copy
import dataclasses
import json
import pickle

import pytest

from ometeotl_core.model import (
    Action,
    RecordedAction,
    RejectedAction,
    ResolutionOrigin,
    TransitionRecord,
)


def action(action_id="a1", **kwargs):
    """A minimal action in world w."""
    return Action(
        id=action_id,
        actor_id=kwargs.pop("actor_id", "alice"),
        world_id="w",
        space_id=kwargs.pop("space_id", "s1"),
        **kwargs,
    )


def payload(action_id="a1"):
    """A minimal action payload, as a file would carry it."""
    return {"id": action_id, "actor_id": "alice", "world_id": "w", "space_id": "s1"}


def sample_record(step=0):
    """A record with a declared, a resolution and a rejected action."""
    return TransitionRecord(
        step,
        applied=(
            RecordedAction(action("a1")),
            RecordedAction(action("r1"), ResolutionOrigin("split", ("b2", "a1"))),
        ),
        rejected=(RejectedAction(action("b2"), "CONFLICT", "over-consumes", {"n": 2}),),
        metadata={"note": "sample"},
    )


# ---------------------------------------------------------------------------
# ResolutionOrigin
# ---------------------------------------------------------------------------


def test_origin_sorts_the_actions_it_resolves():
    """The resolved ids are kept in a canonical order."""
    assert ResolutionOrigin("p", ["b", "a"]).resolves == ("a", "b")


@pytest.mark.parametrize(
    ("policy", "resolves", "error"),
    [
        ("", ("a",), ValueError),
        (None, ("a",), TypeError),
        ("p", (), ValueError),
        ("p", ("a", "a"), ValueError),
        ("p", ("",), ValueError),
        ("p", (1,), TypeError),
        ("p", "ab", TypeError),
        ("p", {"a"}, TypeError),
    ],
)
def test_origin_refuses_malformed_fields(policy, resolves, error):
    """A policy name and at least one distinct action id are required."""
    with pytest.raises(error):
        ResolutionOrigin(policy, resolves)


# ---------------------------------------------------------------------------
# RecordedAction / RejectedAction
# ---------------------------------------------------------------------------


def test_recorded_action_holds_the_canonical_payload():
    """An Action and its payload give the same record."""
    from_action = RecordedAction(action("a1"))
    from_payload = RecordedAction(payload("a1"))
    assert from_action == from_payload
    assert from_action.action_id == "a1"
    assert from_action.to_dict()["action"] == action("a1").to_dict()


def test_recorded_action_rebuilds_the_action():
    """to_action gives back an equal, independent Action."""
    original = action("a1", action_type="move")
    rebuilt = RecordedAction(original).to_action()
    assert rebuilt == original
    assert rebuilt is not original


def test_declared_and_resolution_actions_are_told_apart():
    """An action its actor declared has no origin; a resolution action has one."""
    declared = RecordedAction(action("a1"))
    resolution = RecordedAction(action("r1"), ResolutionOrigin("p", ("a1",)))
    assert (declared.is_resolution, resolution.is_resolution) == (False, True)
    assert declared.to_dict()["origin"] is None
    assert resolution.to_dict()["origin"] == {"policy": "p", "resolves": ["a1"]}


@pytest.mark.parametrize(
    ("bad", "error"),
    [
        ("a1", TypeError),
        (42, TypeError),
        ({"id": "a1"}, ValueError),
        ({**payload(), "resource_effects": "x"}, TypeError),
    ],
)
def test_a_record_only_holds_an_action_the_library_accepts(bad, error):
    """A payload that is no valid action is refused, not stored."""
    with pytest.raises(error):
        RecordedAction(bad)
    with pytest.raises(error):
        RejectedAction(bad, "C", "m")


def test_recorded_action_refuses_an_origin_of_another_type():
    """The origin is a ResolutionOrigin or None."""
    with pytest.raises(TypeError):
        RecordedAction(action(), {"policy": "p", "resolves": ["a1"]})


@pytest.mark.parametrize(
    ("code", "message", "details", "error"),
    [
        ("", "m", {}, ValueError),
        ("C", "", {}, ValueError),
        (None, "m", {}, TypeError),
        ("C", "m", [], TypeError),
        ("C", "m", {"n": float("nan")}, ValueError),
        ("C", "m", {"s": {1}}, TypeError),
    ],
)
def test_rejected_action_needs_a_reason_and_plain_json_details(
    code, message, details, error
):
    """A rejection always says why, and what it keeps can be exported."""
    with pytest.raises(error):
        RejectedAction(action(), code, message, details)


# ---------------------------------------------------------------------------
# TransitionRecord
# ---------------------------------------------------------------------------


def test_record_lists_what_the_step_did():
    """Applied (declared then resolution) and rejected actions, with the step."""
    record = sample_record(3)
    assert record.step == 3
    assert [entry.action_id for entry in record.applied] == ["a1", "r1"]
    assert [entry.action_id for entry in record.rejected] == ["b2"]


def test_record_to_dict_has_a_canonical_shape():
    """The export lists the step, the actions and the metadata."""
    exported = sample_record().to_dict()
    assert list(exported) == ["step", "applied", "rejected", "metadata"]
    assert exported["applied"][1]["origin"] == {
        "policy": "split",
        "resolves": ["a1", "b2"],
    }
    assert exported["rejected"][0]["details"] == {"n": 2}
    assert json.loads(json.dumps(exported, allow_nan=False)) == exported


def test_record_roundtrips():
    """from_dict(to_dict()) gives an equal record."""
    record = sample_record()
    assert TransitionRecord.from_dict(record.to_dict()) == record
    assert TransitionRecord.from_dict(json.loads(json.dumps(record.to_dict()))) == (
        record
    )


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"step": -1}, ValueError),
        ({"step": True}, TypeError),
        ({"step": 1.0}, TypeError),
        ({"step": "1"}, TypeError),
        ({"step": 0, "applied": "x"}, TypeError),
        ({"step": 0, "applied": (action(),)}, TypeError),
        ({"step": 0, "rejected": (RecordedAction(action()),)}, TypeError),
        ({"step": 0, "metadata": ["x"]}, TypeError),
        ({"step": 0, "metadata": {"x": float("inf")}}, ValueError),
    ],
)
def test_record_refuses_malformed_fields(kwargs, error):
    """Step, entries and metadata are checked when the record is built."""
    with pytest.raises(error):
        TransitionRecord(**kwargs)


def test_an_action_appears_once_in_a_record():
    """The same id cannot be both applied and rejected, nor applied twice."""
    with pytest.raises(ValueError):
        TransitionRecord(
            0,
            applied=(RecordedAction(action("a1")),),
            rejected=(RejectedAction(action("a1"), "C", "m"),),
        )
    with pytest.raises(ValueError):
        TransitionRecord(
            0, applied=(RecordedAction(action("a1")), RecordedAction(action("a1")))
        )


# ---------------------------------------------------------------------------
# The past cannot be edited (A-8)
# ---------------------------------------------------------------------------


def test_records_are_frozen():
    """No field of a record or of its entries can be reassigned."""
    record = sample_record()
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.step = 9
    with pytest.raises(dataclasses.FrozenInstanceError):
        record.applied[0].origin = None
    with pytest.raises(AttributeError):
        record.applied.append(RecordedAction(action("x")))


def test_recorded_payloads_cannot_be_edited_in_place():
    """The action payload, the details and the metadata are read-only."""
    record = sample_record()
    with pytest.raises(TypeError):
        record.applied[0].action["id"] = "forged"
    with pytest.raises(TypeError):
        record.rejected[0].details["n"] = 3
    with pytest.raises(TypeError):
        record.metadata["note"] = "forged"
    with pytest.raises(AttributeError):
        record.applied[0].action["resource_effects"].append({})


def test_a_record_does_not_alias_what_it_was_built_from():
    """Editing the action or the details afterwards leaves the record alone."""
    source = action("a1")
    details = {"nested": {"n": 1}}
    record = TransitionRecord(
        0,
        applied=(RecordedAction(source),),
        rejected=(RejectedAction(action("b1"), "C", "m", details),),
    )
    source.action_type = "changed"
    details["nested"]["n"] = 2
    assert record.applied[0].action["action_type"] == "generic"
    assert record.rejected[0].details["nested"]["n"] == 1


def test_exports_are_plain_and_independent():
    """to_dict gives plain dicts and lists, and editing them changes nothing."""
    record = sample_record()
    exported = record.to_dict()
    assert type(exported["applied"][0]["action"]) is dict
    assert type(exported["applied"][0]["action"]["resource_effects"]) is list
    exported["applied"][0]["action"]["id"] = "forged"
    assert record.applied[0].action_id == "a1"


def test_records_survive_copy_and_pickle():
    """Immutable: copies share the value, pickles rebuild an equal one."""
    record = sample_record()
    assert copy.copy(record) is record
    assert copy.deepcopy(record) is record
    assert pickle.loads(pickle.dumps(record)) == record
    origin = record.applied[1].origin
    assert pickle.loads(pickle.dumps(origin)) == origin


# ---------------------------------------------------------------------------
# Hostile payloads
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        "record",
        {},
        {"step": None},
        {"step": "0"},
        {"step": 0, "applied": {"a": 1}},
        {"step": 0, "applied": [{"origin": None}]},
        {"step": 0, "applied": [{"action": "a1"}]},
        {"step": 0, "applied": [{"action": payload(), "origin": "p"}]},
        {"step": 0, "applied": [{"action": payload(), "origin": {"policy": "p"}}]},
        {"step": 0, "rejected": [{"action": payload(), "code": "C"}]},
        {
            "step": 0,
            "rejected": [
                {"action": payload(), "code": "C", "message": "m", "details": ["x"]}
            ],
        },
        {"step": 0, "metadata": "x"},
        {"step": 0, "metadata": []},
        {
            "step": 0,
            "rejected": [
                {"action": payload(), "code": "C", "message": "m", "details": []}
            ],
        },
        {"step": 0, "metadata": {"x": float("nan")}},
    ],
)
def test_record_from_dict_refuses_hostile_payloads(bad):
    """Only TypeError or ValueError, never a record built from bad data."""
    with pytest.raises((TypeError, ValueError)):
        TransitionRecord.from_dict(bad)


def test_record_from_dict_does_not_alias_its_payload():
    """The payload can be edited after import without reaching the record."""
    data = sample_record().to_dict()
    record = TransitionRecord.from_dict(data)
    data["applied"][0]["action"]["id"] = "forged"
    data["metadata"]["note"] = "forged"
    assert record.applied[0].action_id == "a1"
    assert record.metadata["note"] == "sample"


# ---------------------------------------------------------------------------
# A record can be rebuilt from another record's frozen fields
# ---------------------------------------------------------------------------


def nested_action(action_id="n1"):
    """An action whose payload nests mappings (attributes, metadata)."""
    built = action(action_id, resource_effects=[])
    built.attributes["profile"] = {"speed": {"max": 3}}
    return built


def test_a_recorded_action_can_be_rebuilt_with_another_origin():
    """dataclasses.replace reuses the frozen payload as it is."""
    recorded = RecordedAction(nested_action())
    replaced = dataclasses.replace(recorded, origin=ResolutionOrigin("p", ["b"]))
    assert replaced.action == recorded.action
    assert replaced.is_resolution


def test_an_applied_action_can_become_a_rejected_one():
    """The frozen payload of a recorded action builds a rejection (2.4 needs it)."""
    recorded = RecordedAction(nested_action())
    rejected = RejectedAction(recorded.action, "C", "m", recorded.action["attributes"])
    assert rejected.action == recorded.action
    assert rejected.details["profile"]["speed"]["max"] == 3


def test_record_metadata_can_come_from_another_record():
    """Nested frozen metadata is thawed, copied and frozen again."""
    first = TransitionRecord(0, metadata={"a": {"b": [1, {"c": 2}]}})
    second = TransitionRecord(1, metadata=first.metadata)
    assert second.metadata == first.metadata
    assert second.to_dict()["metadata"] == {"a": {"b": [1, {"c": 2}]}}


def test_records_say_they_are_not_hashable():
    """Their payloads are mappings: hash() raises at once, not halfway."""
    for value in (
        RecordedAction(action()),
        RejectedAction(action(), "C", "m"),
        TransitionRecord(0),
    ):
        assert type(value).__hash__ is None
        with pytest.raises(TypeError):
            hash(value)
    assert hash(ResolutionOrigin("p", ("a",))) == hash(ResolutionOrigin("p", ("a",)))
