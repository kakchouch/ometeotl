"""Tests for the clock and history of a world (F-39) and schema 1.1 (F-8)."""

import copy
import json
import pickle

import pytest

from ometeotl_core.io import (
    world_from_json,
    world_from_mapping,
    world_from_yaml,
    world_to_json,
    world_to_llm_view,
    world_to_mapping,
    world_to_yaml,
)
from ometeotl_core.model import (
    Action,
    Actor,
    Goal,
    Perception,
    RecordedAction,
    RejectedAction,
    ResolutionOrigin,
    Space,
    Strategy,
    StrategyNode,
    TransitionRecord,
    World,
    WorldHistory,
)
from ometeotl_core.model.base import (
    READABLE_SCHEMA_VERSIONS,
    SUPPORTED_SCHEMA_VERSION,
    _validate_schema_version,
)
from ometeotl_core.validation import ValidationContext
from ometeotl_core.validation.structural import StructuralValidator
from tests.ometeotl_core._artifact_utils import artifact_directory, artifact_stem

TOKEN = "authority-token"


def step_record(step, action_id=None):
    """A record of *step* applying one action (named after the step)."""
    action_id = action_id or f"a{step}"
    return TransitionRecord(
        step,
        applied=(
            RecordedAction(
                Action(id=action_id, actor_id="alice", world_id="w", space_id="s1")
            ),
        ),
    )


def build_world(steps=0):
    """A small world after *steps* recorded steps."""
    world = World(id="w")
    world.add_space(Space(id="s1"))
    world.add_object_to_space(Actor(id="alice"), "s1")
    for step in range(steps):
        world.record_step(step_record(step))
    return world


def as_schema_1_0(value):
    """A payload as schema 1.0 wrote it: every version tag 1.0, no history."""
    if isinstance(value, dict):
        return {
            key: "1.0" if key == "schema_version" else as_schema_1_0(item)
            for key, item in value.items()
            if key != "history"
        }
    if isinstance(value, list):
        return [as_schema_1_0(item) for item in value]
    return value


# ---------------------------------------------------------------------------
# WorldHistory
# ---------------------------------------------------------------------------


def test_a_new_history_starts_at_clock_zero():
    """No step recorded, no bound, nothing dropped."""
    history = WorldHistory()
    assert (history.clock, history.records) == (0, ())
    assert (history.max_records, history.dropped_records) == (None, 0)


def test_recording_a_step_appends_it_and_advances_the_clock():
    """The clock counts the recorded steps; records stay in step order."""
    history = WorldHistory()
    history.record_step(step_record(0))
    history.record_step(step_record(1))
    assert history.clock == 2
    assert [record.step for record in history.records] == [0, 1]


@pytest.mark.parametrize("step", [1, 5])
def test_a_record_for_another_step_is_refused(step):
    """A step cannot be skipped nor recorded ahead of the clock."""
    history = WorldHistory()
    with pytest.raises(ValueError):
        history.record_step(step_record(step))
    assert history.clock == 0


def test_a_past_step_cannot_be_recorded_again():
    """The clock is monotonic: step 0 cannot follow step 0."""
    history = WorldHistory()
    history.record_step(step_record(0))
    with pytest.raises(ValueError):
        history.record_step(step_record(0, "again"))
    assert history.clock == 1


@pytest.mark.parametrize("bad", [None, {"step": 0}, "record", step_record(0).to_dict()])
def test_only_a_transition_record_can_be_recorded(bad):
    """Nothing else advances the clock."""
    history = WorldHistory()
    with pytest.raises(TypeError):
        history.record_step(bad)
    assert history.clock == 0


def test_clock_and_records_cannot_be_edited_directly():
    """Read-only properties; the records are an immutable tuple."""
    history = WorldHistory()
    history.record_step(step_record(0))
    with pytest.raises(AttributeError):
        history.clock = 7
    with pytest.raises(AttributeError):
        history.records.append(step_record(1))
    with pytest.raises(AttributeError):
        history.dropped_records = 0


# ---------------------------------------------------------------------------
# Bounded history: truncation is never silent
# ---------------------------------------------------------------------------


def test_a_bound_drops_the_oldest_records_and_counts_them():
    """The clock keeps counting; the export says how many records went."""
    history = WorldHistory(max_records=2)
    for step in range(5):
        history.record_step(step_record(step))
    assert history.clock == 5
    assert [record.step for record in history.records] == [3, 4]
    assert history.dropped_records == 3
    assert history.to_dict()["dropped_records"] == 3


def test_setting_a_bound_drops_the_excess_at_once():
    """Lowering the bound truncates now; lifting it keeps what is left."""
    history = WorldHistory()
    for step in range(4):
        history.record_step(step_record(step))
    history.set_max_records(1)
    assert [record.step for record in history.records] == [3]
    assert history.dropped_records == 3
    history.set_max_records(None)
    history.record_step(step_record(4))
    assert [record.step for record in history.records] == [3, 4]
    assert history.dropped_records == 3


@pytest.mark.parametrize(
    ("bound", "error"),
    [
        (0, ValueError),
        (-1, ValueError),
        (True, TypeError),
        (1.5, TypeError),
        ("2", TypeError),
    ],
)
def test_a_bound_is_none_or_a_positive_integer(bound, error):
    """A bound of 0 would keep no past at all; it is refused."""
    with pytest.raises(error):
        WorldHistory(max_records=bound)
    with pytest.raises(error):
        WorldHistory().set_max_records(bound)


# ---------------------------------------------------------------------------
# A history is consistent with its clock
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"clock": -1}, ValueError),
        ({"clock": True}, TypeError),
        ({"clock": 1.0}, TypeError),
        ({"clock": "1"}, TypeError),
        ({"dropped_records": -1}, ValueError),
        ({"records": [step_record(0)], "clock": 2}, ValueError),
        ({"records": [step_record(0), step_record(2)], "clock": 3}, ValueError),
        ({"records": [step_record(1), step_record(0)], "clock": 2}, ValueError),
        ({"records": [], "clock": 1, "dropped_records": 2}, ValueError),
        (
            {"records": [step_record(0), step_record(1)], "clock": 2, "max_records": 1},
            ValueError,
        ),
        ({"records": "x"}, TypeError),
        ({"records": [{"step": 0}]}, TypeError),
    ],
)
def test_an_inconsistent_history_cannot_be_built(kwargs, error):
    """Records follow each other, end at clock - 1, fit the clock and the bound."""
    with pytest.raises(error):
        WorldHistory(**kwargs)


def test_every_counted_step_is_kept_or_counted_as_dropped():
    """Records kept after a bound are fine when the drops account for the rest."""
    history = WorldHistory([step_record(7)], clock=8, dropped_records=7)
    history.record_step(step_record(8))
    assert (history.clock, history.dropped_records) == (9, 7)


@pytest.mark.parametrize(
    "payload",
    [
        {"clock": 10, "records": [], "dropped_records": 0},
        {"clock": 8, "records": [step_record(7).to_dict()], "dropped_records": 2},
        {"clock": 3},
    ],
)
def test_a_history_cannot_hide_missing_steps(payload):
    """Deleting records while keeping the clock is refused, not exported as no loss."""
    with pytest.raises(ValueError):
        WorldHistory.from_dict(payload)


# ---------------------------------------------------------------------------
# Serialization of the history
# ---------------------------------------------------------------------------


def test_history_to_dict_has_a_canonical_shape():
    """Clock, bound, dropped count, records."""
    history = WorldHistory(max_records=3)
    history.record_step(step_record(0))
    exported = history.to_dict()
    assert list(exported) == ["clock", "max_records", "dropped_records", "records"]
    assert (exported["clock"], exported["max_records"]) == (1, 3)
    assert exported["records"] == [step_record(0).to_dict()]


def test_history_roundtrips():
    """from_dict(to_dict()) gives an equal history, bound and drops included."""
    history = WorldHistory(max_records=2)
    for step in range(4):
        history.record_step(step_record(step))
    again = WorldHistory.from_dict(json.loads(json.dumps(history.to_dict())))
    assert again == history
    assert again.dropped_records == 2


def test_an_absent_history_is_a_fresh_one():
    """None and an empty mapping both give clock 0 and no records."""
    assert WorldHistory.from_dict(None) == WorldHistory()
    assert WorldHistory.from_dict({}) == WorldHistory()


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "history",
        {"clock": None},
        {"clock": "3"},
        {"clock": 2.0},
        {"clock": 1, "records": [{"step": 1}]},
        {"clock": 1, "records": {"0": {}}},
        {"clock": 0, "max_records": 0},
        {"clock": 0, "dropped_records": None},
        {"clock": 1, "dropped_records": 5},
    ],
)
def test_history_from_dict_refuses_hostile_payloads(bad):
    """Only TypeError or ValueError, and never a history that disagrees with itself."""
    with pytest.raises((TypeError, ValueError)):
        WorldHistory.from_dict(bad)


# ---------------------------------------------------------------------------
# World: clock, record_step, set_history_limit
# ---------------------------------------------------------------------------


def test_a_world_starts_at_clock_zero():
    """A new world has no recorded step."""
    world = build_world()
    assert world.clock == 0
    assert world.history == WorldHistory()


def test_a_world_records_its_steps():
    """record_step goes through the history; the world reads its clock."""
    world = build_world(steps=3)
    assert world.clock == 3
    assert [record.step for record in world.history.records] == [0, 1, 2]


def test_a_world_bounds_its_history():
    """set_history_limit drops the oldest records and counts them."""
    world = build_world(steps=3)
    world.set_history_limit(1)
    assert world.history.max_records == 1
    assert world.history.dropped_records == 2


def test_history_takes_part_in_world_equality():
    """Two worlds with different pasts are different worlds."""
    assert build_world(steps=1) != build_world(steps=0)
    assert build_world(steps=2) == build_world(steps=2)


def test_a_world_copy_keeps_its_history():
    """deepcopy keeps clock and records; the records themselves pickle."""
    world = build_world(steps=2)
    assert copy.deepcopy(world) == world
    assert copy.deepcopy(world).clock == 2
    records = world.history.records
    assert pickle.loads(pickle.dumps(records)) == records


# ---------------------------------------------------------------------------
# Authority mode
# ---------------------------------------------------------------------------


@pytest.fixture(name="locked")
def locked_fixture():
    """A world with one step, in authority mode."""
    world = build_world(steps=1)
    world.enable_authority_mode(TOKEN)
    return world


def test_recording_a_step_needs_the_token_in_authority_mode(locked):
    """Through the world or the store, without the token, nothing changes."""
    with pytest.raises(PermissionError):
        locked.record_step(step_record(1))
    with pytest.raises(PermissionError):
        locked.history.record_step(step_record(1))
    with pytest.raises(PermissionError):
        locked.record_step(step_record(1), authority_token="wrong")
    assert locked.clock == 1
    locked.record_step(step_record(1), authority_token=TOKEN)
    assert locked.clock == 2


def test_bounding_the_history_needs_the_token_in_authority_mode(locked):
    """Dropping records is a change to the past: guarded too."""
    with pytest.raises(PermissionError):
        locked.set_history_limit(1)
    with pytest.raises(PermissionError):
        locked.history.set_max_records(1)
    assert locked.history.max_records is None
    locked.set_history_limit(1, authority_token=TOKEN)
    assert locked.history.max_records == 1


def test_a_copy_of_a_locked_world_is_locked_too(locked):
    """The copied history answers to the copied world, still in authority mode."""
    clone = copy.deepcopy(locked)
    with pytest.raises(PermissionError):
        clone.record_step(step_record(1))
    clone.record_step(step_record(1), authority_token=TOKEN)
    assert (clone.clock, locked.clock) == (2, 1)


def test_a_wrong_record_is_refused_after_the_token_check(locked):
    """Without the token the caller learns nothing about the record."""
    with pytest.raises(PermissionError):
        locked.record_step("not a record")


# ---------------------------------------------------------------------------
# World serialization and import
# ---------------------------------------------------------------------------


def test_world_to_dict_carries_the_history():
    """The export has a history block with clock, bound, drops and records."""
    exported = build_world(steps=2).to_dict()
    assert exported["schema_version"] == SUPPORTED_SCHEMA_VERSION == "1.1"
    assert exported["history"]["clock"] == 2
    assert [record["step"] for record in exported["history"]["records"]] == [0, 1]


@pytest.mark.parametrize(
    ("dump", "load"),
    [(world_to_json, world_from_json), (world_to_yaml, world_from_yaml)],
)
def test_world_roundtrips_with_its_history(dump, load):
    """JSON and YAML keep the clock, the records, the bound and the drops."""
    world = build_world(steps=3)
    world.history.record_step(
        TransitionRecord(
            3,
            applied=(
                RecordedAction(
                    Action(id="r", actor_id="alice", world_id="w", space_id="s1"),
                    ResolutionOrigin("policy", ("x",)),
                ),
            ),
            rejected=(
                RejectedAction(
                    Action(id="x", actor_id="alice", world_id="w", space_id="s1"),
                    "CONFLICT",
                    "rejected",
                    {"with": ["y"]},
                ),
            ),
        )
    )
    world.set_history_limit(2)
    again = load(dump(world)).world
    assert again == world
    assert (again.clock, again.history.dropped_records) == (4, 2)


def test_world_without_history_roundtrips():
    """An empty history also survives the trip."""
    world = build_world()
    assert world_from_json(world_to_json(world)).world == world


@pytest.mark.parametrize("load", ["mapping", "json"])
def test_a_schema_1_0_world_imports_with_clock_zero(load):
    """A file written before the clock existed reads as an empty history (F-39)."""
    old = as_schema_1_0(world_to_mapping(build_world()))
    assert "history" not in old
    if load == "mapping":
        imported = world_from_mapping(old).world
    else:
        imported = world_from_json(json.dumps(old)).world
    assert imported.clock == 0
    assert imported.history == WorldHistory()
    assert imported.schema_version == SUPPORTED_SCHEMA_VERSION
    assert world_to_mapping(imported)["schema_version"] == "1.1"


def test_a_schema_1_0_world_is_otherwise_unchanged():
    """Migration only adds defaults: everything else reads back as written."""
    world = build_world()
    imported = world_from_mapping(as_schema_1_0(world_to_mapping(world))).world
    assert imported == world


@pytest.mark.parametrize("version", ["2.0", "0.9", "1.2", "x"])
def test_an_unknown_schema_version_is_still_refused(version):
    """Only the versions an import can read are accepted (F-8)."""
    payload = world_to_mapping(build_world())
    payload["schema_version"] = version
    with pytest.raises(ValueError):
        World.from_dict(payload)
    with pytest.raises(ValueError):
        _validate_schema_version(version)


def test_readable_versions_migrate_to_the_current_one():
    """1.0 and 1.1 both read; both give 1.1."""
    assert READABLE_SCHEMA_VERSIONS == ("1.0", "1.1")
    for version in READABLE_SCHEMA_VERSIONS:
        assert _validate_schema_version(version) == SUPPORTED_SCHEMA_VERSION


@pytest.mark.parametrize(
    ("version", "accepted"), [("1.0", True), ("1.1", True), ("2.0", False)]
)
def test_structural_validation_reads_the_same_versions(version, accepted):
    """The validator and the importer agree on what can be read."""
    payload = {
        "id": "w",
        "object_type": "world",
        "schema_version": version,
        "attributes": {},
        "relations": {},
        "state": {},
        "context": {},
        "provenance": {},
    }
    result = StructuralValidator().validate(payload, ValidationContext())
    codes = [issue.code for issue in result.issues]
    assert ("STR-SCHEMA-VERSION" not in codes) is accepted


@pytest.mark.parametrize(
    "history",
    [
        [],
        "x",
        {"clock": "1"},
        {"clock": 0, "records": [{"step": 3}]},
    ],
)
def test_a_world_with_a_hostile_history_is_refused(history):
    """World.from_dict raises TypeError or ValueError; the importer rejects it."""
    payload = world_to_mapping(build_world())
    payload["history"] = history
    with pytest.raises((TypeError, ValueError)):
        World.from_dict(payload)
    with pytest.raises(Exception) as caught:
        world_from_json(json.dumps(payload))
    assert type(caught.value).__name__ in {
        "ValidationException",
        "TypeError",
        "ValueError",
    }


# ---------------------------------------------------------------------------
# LLM view (P-6)
# ---------------------------------------------------------------------------


def test_world_llm_view_states_the_time():
    """The view shows the clock and how much of the past is kept."""
    world = build_world(steps=3)
    world.set_history_limit(2)
    view = world_to_llm_view(world)
    assert view["time"] == {
        "clock": 3,
        "recorded_steps": 2,
        "dropped_records": 1,
        "max_records": 2,
    }


# ---------------------------------------------------------------------------
# Audit artifact (tests/conftest.py)
# ---------------------------------------------------------------------------


def test_history_to_dict_leaves_an_audit_artifact(request):
    """WorldHistory.to_dict is captured under exports/model/to_dict."""
    directory = artifact_directory("exports/model/to_dict")
    stem = artifact_stem(request.node.nodeid, "WorldHistory_to_dict", 1)
    path = directory / f"{stem}.json"
    path.unlink(missing_ok=True)

    payload = build_world(steps=2).history.to_dict()

    assert path.is_file()
    assert json.loads(path.read_text(encoding="utf-8")) == payload


# ---------------------------------------------------------------------------
# Objects built in code are current too (F-8)
# ---------------------------------------------------------------------------


def test_an_object_built_as_1_0_is_migrated_at_construction():
    """It validates and exports as 1.1, never 1.0 next to 1.1-only fields."""
    world = World(id="w", schema_version="1.0")
    assert world.schema_version == SUPPORTED_SCHEMA_VERSION
    exported = world.to_dict()
    assert (exported["schema_version"], "history" in exported) == ("1.1", True)
    issues = StructuralValidator().validate(world, ValidationContext()).issues
    assert "STR-SCHEMA-VERSION" not in [issue.code for issue in issues]


@pytest.mark.parametrize(
    "build",
    [
        lambda version: World(id="w", schema_version=version),
        lambda version: Actor(id="a", schema_version=version),
        lambda version: Action(
            id="x",
            actor_id="a",
            world_id="w",
            space_id="s",
            schema_version=version,
        ),
        lambda version: Perception(
            id="p", actor_id="a", source_id="w", schema_version=version
        ),
    ],
)
def test_construction_reads_the_same_versions_as_import(build):
    """1.0 migrates; an unknown version is refused when built, as when read."""
    assert build("1.0").schema_version == SUPPORTED_SCHEMA_VERSION
    with pytest.raises(ValueError):
        build("2.0")


def test_goal_and_strategy_join_the_post_init_chain():
    """They used to skip ModelObject.__post_init__; now they migrate too."""
    goal = Goal(id="g", actor_id="a", schema_version="1.0")
    strategy = Strategy(
        id="s",
        actor_id="a",
        root_node_id="n",
        nodes=[StrategyNode(node_id="n", action_id="x", source_perception_id="p")],
        schema_version="1.0",
    )
    assert goal.schema_version == strategy.schema_version == SUPPORTED_SCHEMA_VERSION


def test_world_llm_view_lists_relations_in_a_stable_order():
    """Two equal worlds give the same view, whatever the insertion order (F-1)."""
    first, second = build_world(), build_world()
    first.relations["b"] = ["x"]
    first.relations["a"] = ["y"]
    second.relations["a"] = ["y"]
    second.relations["b"] = ["x"]
    views = [world_to_llm_view(world) for world in (first, second)]
    assert json.dumps(views[0]) == json.dumps(views[1])
    assert list(views[0]["reality"]["relations"]) == ["a", "b"]
