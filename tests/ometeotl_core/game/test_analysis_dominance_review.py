"""Dominance results and the analyzer's arguments (PLAN 1.4.3 review).

The elimination result hashes, copies and pickles like the other frozen
results; ``best_response`` refuses malformed arguments with ``ValueError`` on
both paths; every analysis of one analyzer ranks the same snapshot; the
survivor invariant is checked even under ``python -O``; the game layer refuses
a wrongly typed argument with ``ValueError``.
"""

import copy
import pickle

import pytest

from ometeotl_core.game import dominance
from ometeotl_core.game.best_response import BestResponseCalculator
from ometeotl_core.game.game_state import GameState
from ometeotl_core.game.normal_form import IndependentPayoffFunction, NormalFormGame
from tests.ometeotl_core.game._dominance_games import (
    PRISONERS_DILEMMA,
    TEXTBOOK,
    analyzer_of,
    game_of,
    weak_result,
)

# ---------------------------------------------------------------------------
# The elimination result is a value like the others
# ---------------------------------------------------------------------------


def test_the_elimination_result_hashes_by_value():
    first = weak_result(TEXTBOOK)
    second = weak_result(TEXTBOOK)

    assert first == second
    assert hash(first) == hash(second)
    assert len({first, second}) == 1
    assert hash(first) != hash(weak_result(PRISONERS_DILEMMA))


@pytest.mark.parametrize(
    "duplicate",
    [copy.copy, copy.deepcopy, lambda r: pickle.loads(pickle.dumps(r))],
    ids=["copy", "deepcopy", "pickle"],
)
def test_the_elimination_result_copies_and_pickles(duplicate):
    result = weak_result(TEXTBOOK)

    clone = duplicate(result)

    assert clone == result
    assert clone.to_dict() == result.to_dict()
    assert list(clone.surviving) == list(result.surviving)
    with pytest.raises(TypeError):
        clone.surviving["row"] = ()  # still read-only


# ---------------------------------------------------------------------------
# best_response: ValueError for malformed arguments, on both paths
# ---------------------------------------------------------------------------


def _both_paths(spec=PRISONERS_DILEMMA):
    game = game_of(spec)
    analyzer = analyzer_of(spec)
    return [
        analyzer.best_response,
        lambda actor, profile: BestResponseCalculator().compute(actor, profile, game),
    ]


@pytest.mark.parametrize("actor_id", [["p1"], None, 1, {"p1": 1}])
def test_a_non_string_actor_is_a_value_error(actor_id):
    for best_response in _both_paths():
        with pytest.raises(ValueError, match="is not a player in this game"):
            best_response(actor_id, {})


@pytest.mark.parametrize("profile", [None, ["p2"], "p2", 3])
def test_an_opponent_profile_that_is_not_a_mapping_is_a_value_error(profile):
    for best_response in _both_paths():
        with pytest.raises(ValueError, match="opponent_profile must map actor ids"):
            best_response("p1", profile)


# ---------------------------------------------------------------------------
# One snapshot: every analysis ranks the vectors read at construction
# ---------------------------------------------------------------------------


def test_best_response_and_dominance_read_the_same_snapshot():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    against_defect = analyzer.payoff_vector({"p1": "C", "p2": "D"})
    opponent = {"p2": against_defect.profile["p2"]}

    # Edited in place after construction: C would now beat D against D.
    against_defect.payoffs["p1"].metadata["comparison_values"] = [100.0]

    assert analyzer.best_response("p1", opponent).best_strategy.id == "D"
    dominated = analyzer.dominated_strategies("p1").dominated
    assert [item.strategy_id for item in dominated] == ["C"]


# ---------------------------------------------------------------------------
# The survivor invariant does not rest on assert
# ---------------------------------------------------------------------------


def test_a_dominance_that_empties_a_player_raises_instead_of_answering(
    monkeypatch,
):
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    # A broken relation where every strategy dominates every other one.
    monkeypatch.setattr(dominance, "_dominates", lambda *args, **kwargs: True)

    with pytest.raises(RuntimeError, match="removed every strategy of player"):
        analyzer.iterated_elimination(weak=True)


# ---------------------------------------------------------------------------
# One convention for wrongly typed arguments: ValueError
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("weak", ["false", 0, 1, None])
def test_a_non_bool_weak_is_a_value_error_like_max_profiles(weak):
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    with pytest.raises(ValueError, match="weak must be a bool"):
        analyzer.iterated_elimination(weak=weak)
    with pytest.raises(ValueError, match="weak must be a bool"):
        analyzer.dominated_strategies("p1", weak=weak)


def test_a_non_integer_max_profiles_is_a_value_error_like_weak():
    game = game_of(PRISONERS_DILEMMA)
    state = _state_of(game)
    with pytest.raises(ValueError, match="max_profiles must be an integer"):
        NormalFormGame.from_game_state(
            state, IndependentPayoffFunction(), max_profiles=True
        )
    with pytest.raises(ValueError, match="max_profiles must be an integer"):
        NormalFormGame.from_game_state(
            state, IndependentPayoffFunction(), max_profiles="4"
        )


def _state_of(game) -> GameState:
    """A game state with the players of ``game`` (refused before evaluation)."""
    return GameState(id="gs", world_id="world", players=list(game.players))
