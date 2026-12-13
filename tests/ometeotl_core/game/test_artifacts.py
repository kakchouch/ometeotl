"""Audit artifacts of the game layer's to_dict, captured by tests/conftest.py."""

import json

import pytest

from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.model.actors import Actor
from tests.ometeotl_core._artifact_utils import (
    GAME_TO_DICT_LAYER,
    SLUG_LIMIT,
    artifact_directory,
    artifact_stem,
    fallback_stem,
)
from tests.ometeotl_core.game._dominance_games import (
    PRISONERS_DILEMMA,
    export_of,
    game_of,
)

MODEL_TO_DICT_LAYER = "exports/model/to_dict"

SURFACES = (
    "BestResponseResult",
    "DominatedStrategiesResult",
    "IteratedEliminationResult",
    "MaxminResult",
    "NormalFormGame",
    "ParetoResult",
    "PayoffVector",
    "PureNashResult",
)
LONG_ID = "long_parametrized_id_" * 2


def _fresh(nodeid, label, layer=GAME_TO_DICT_LAYER):
    """Delete and return the paths a previous run left for this test and label."""
    # The stem ends in "__<counter>", whatever the counter's number of digits.
    prefix = artifact_stem(nodeid, label, 0).rsplit("__", 1)[0] + "__"
    directory = artifact_directory(layer)
    for path in directory.glob(f"{prefix}*.json"):
        path.unlink()
    return directory, prefix


def _counter(path):
    """Return the counter of an artifact file: ``...__0007.json`` -> 7."""
    return int(path.stem.rsplit("__", 1)[1])


def _written(directory, prefix):
    """Return the artifacts written since ``_fresh``, in counter order.

    Sorted on the counter as a number: past 999 it has four digits, and
    ``__1000`` would sort before ``__999`` as text.
    """
    return sorted(directory.glob(f"{prefix}*.json"), key=_counter)


@pytest.fixture(name="pd")
def pd_fixture():
    """The prisoner's dilemma game and its analyzer, built outside the capture.

    Fixtures run outside ``pytest_runtest_call``, so building them records
    nothing: only the ``to_dict`` calls a test makes leave artifacts.
    """
    game = game_of(PRISONERS_DILEMMA)
    return game, NormalFormAnalyzer(game)


def _surfaces(game, analyzer):
    opponent = game.players[1].strategies[0]
    return {
        "NormalFormGame": lambda: game.to_dict(),
        "PayoffVector": lambda: analyzer.payoff_vector(
            {"p1": "C", "p2": "D"}
        ).to_dict(),
        "BestResponseResult": lambda: analyzer.best_response(
            "p1", {"p2": opponent}
        ).to_dict(),
        "DominatedStrategiesResult": lambda: analyzer.dominated_strategies(
            "p1"
        ).to_dict(),
        "IteratedEliminationResult": lambda: analyzer.iterated_elimination().to_dict(),
        "PureNashResult": lambda: analyzer.pure_nash_equilibria().to_dict(),
        "MaxminResult": lambda: analyzer.maxmin_strategies("p1").to_dict(),
        "ParetoResult": lambda: analyzer.pareto_optimal_profiles().to_dict(),
    }


@pytest.mark.parametrize("label", SURFACES)
def test_to_dict_leaves_a_game_artifact(request, pd, label):
    """Each game result's to_dict writes its exact dict under exports/game/to_dict."""
    directory, prefix = _fresh(request.node.nodeid, f"{label}_to_dict")
    payload = _surfaces(*pd)[label]()

    files = _written(directory, prefix)
    # One artifact: the export the test asked for, not its nested to_dict calls.
    assert len(files) == 1, label
    assert json.loads(files[0].read_text(encoding="utf-8")) == payload
    assert len(files[0].name) < 160


def test_dominated_strategy_has_its_own_artifact(request, pd):
    """A DominatedStrategy exported on its own is captured as well."""
    result = pd[1].iterated_elimination()
    directory, prefix = _fresh(request.node.nodeid, "DominatedStrategy_to_dict")
    payload = result.eliminations[0].to_dict()
    files = _written(directory, prefix)
    assert [json.loads(p.read_text(encoding="utf-8")) for p in files] == [payload]


def test_artifact_names_are_stable_across_runs(request, pd):
    """The name is the test id, the label and a per-test counter, nothing else."""
    label = "ParetoResult_to_dict"
    directory, prefix = _fresh(request.node.nodeid, label)
    pd[1].pareto_optimal_profiles().to_dict()
    pd[1].pareto_optimal_profiles().to_dict()
    names = [p.name for p in _written(directory, prefix)]
    assert names == [
        f"{artifact_stem(request.node.nodeid, label, n)}.json" for n in (1, 2)
    ]


@pytest.mark.parametrize("long_id", [LONG_ID])
def test_long_parametrized_ids_are_cut_and_checksummed(request, pd, long_id):
    """A long test id gives a short, checksummed name that still holds the dict."""
    label = "NormalFormGame_to_dict"
    nodeid = request.node.nodeid
    assert len(nodeid) > SLUG_LIMIT
    directory, prefix = _fresh(nodeid, label)
    payload = pd[0].to_dict()

    [path] = _written(directory, prefix)
    stem = artifact_stem(nodeid, label, 0)
    assert path.name.startswith(stem[:-3])
    assert len(path.name.split("__")[0]) == SLUG_LIMIT + 1 + 8
    assert json.loads(path.read_text(encoding="utf-8")) == payload


def test_model_surface_is_unchanged(request):
    """A model to_dict still lands under exports/model/to_dict, not the game layer."""
    label = "Actor_to_dict"
    stem = artifact_stem(request.node.nodeid, label, 1)
    model_file = artifact_directory(MODEL_TO_DICT_LAYER) / f"{stem}.json"
    model_file.unlink(missing_ok=True)
    game_dir, prefix = _fresh(request.node.nodeid, label)

    payload = Actor("a1", "Actor 1").to_dict()

    assert json.loads(model_file.read_text(encoding="utf-8")) == payload
    assert not _written(game_dir, prefix)


@pytest.mark.parametrize("variant", [LONG_ID])
def test_a_model_artifact_under_a_long_test_id_is_cut_like_the_others(request, variant):
    """Model artifacts follow the one slug rule: cut, checksummed, findable."""
    nodeid = request.node.nodeid
    assert variant in nodeid and len(nodeid) > SLUG_LIMIT
    stem = artifact_stem(nodeid, "Actor_to_dict", 1)
    model_file = artifact_directory(MODEL_TO_DICT_LAYER) / f"{stem}.json"
    model_file.unlink(missing_ok=True)

    payload = Actor("a1", "Actor 1").to_dict()

    assert json.loads(model_file.read_text(encoding="utf-8")) == payload
    assert len(stem.split("__")[0]) == SLUG_LIMIT + 1 + 8


def test_a_failing_artifact_write_never_reaches_the_test(monkeypatch):
    """The write and its fallback both fail: to_dict still returns its result."""
    calls = []

    def failing_write(**kwargs):
        calls.append(kwargs["name"])
        raise OSError("path too long")

    # The capture's own module namespace: the wrapper looks the writer up there.
    capture_globals = Actor.to_dict.__globals__
    monkeypatch.setitem(capture_globals, "write_json_artifact", failing_write)

    data = Actor(id="actor-1").to_dict()

    assert data["id"] == "actor-1"
    assert len(calls) == 2  # the write, then its fallback
    # The fallback name is short: it must not fail as a too-long path did.
    assert calls[1] == fallback_stem(calls[0])
    assert len(calls[1]) == 8 + len("_fallback")


def test_counters_past_999_are_ordered_as_numbers(tmp_path):
    """__1000 comes after __999, which a sort on the file name gets wrong."""
    for counter in (998, 999, 1000, 1001):
        (tmp_path / f"t__label__{counter:03d}.json").write_text("{}")

    assert [_counter(p) for p in _written(tmp_path, "t__label__")] == [
        998,
        999,
        1000,
        1001,
    ]


def test_nested_and_internal_to_dict_calls_leave_no_artifact(request):
    """Only the export the test asks for is recorded, not the library's own calls.

    ``from_game_state`` without a game id fingerprints every payload vector
    through ``to_dict``, and ``NormalFormGame.to_dict`` nests the vectors' and
    frames' ``to_dict``: none of them is an export the test asked for.
    """
    nodeid = request.node.nodeid
    vectors_dir, vectors = _fresh(nodeid, "PayoffVector_to_dict")
    frames_dir, frames = _fresh(nodeid, "UtilityFrame_to_dict", MODEL_TO_DICT_LAYER)
    games_dir, games = _fresh(nodeid, "NormalFormGame_to_dict")

    game = game_of(PRISONERS_DILEMMA)  # an id derived from the content
    payload = game.to_dict()

    assert not _written(vectors_dir, vectors)
    assert not _written(frames_dir, frames)
    assert [
        json.loads(p.read_text(encoding="utf-8")) for p in _written(games_dir, games)
    ] == [payload]


def test_a_helper_under_tests_counts_as_test_code(request):
    """A to_dict called from a helper module under tests/ is still recorded."""
    directory, prefix = _fresh(request.node.nodeid, "PayoffVector_to_dict")
    analyzer = NormalFormAnalyzer(game_of(PRISONERS_DILEMMA))

    payload = export_of(analyzer.payoff_vector({"p1": "C", "p2": "C"}))

    [path] = _written(directory, prefix)
    assert json.loads(path.read_text(encoding="utf-8")) == payload
