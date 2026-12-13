"""Pareto on two players, one ranking per analyzer, profile keys (1.4.4 review).

A two-player game takes an O(P log P) sweep whatever its outcomes (a
constant-sum game, where every profile is optimal, included) and agrees with
the general front; each player is ranked once per analyzer, whichever analysis
asks first; the profile keys are built by one set of helpers.
"""

import random

import pytest

from ometeotl_core.game import NormalFormAnalyzer, solutions
from ometeotl_core.game._profiles import (
    opponent_profiles,
    profile_dict,
    with_strategy,
    without_player,
)
from ometeotl_core.game.utility import _compare_vectors
from tests.ometeotl_core.game._dominance_games import (
    PRISONERS_DILEMMA,
    analyzer_of,
    build_game,
    make_frame,
    random_game,
)

# pylint: disable=protected-access


def _two_player_game(payoff, size=36):
    """``size`` x ``size`` strategies; ``payoff(rng)`` gives (a's, b's) values."""
    ids = {"a": [f"s{j}" for j in range(size)], "b": [f"t{j}" for j in range(size)]}
    rng = random.Random(7)

    def payoff_of(_choice):
        first, second = payoff(rng)
        return {"a": make_frame(first, "a"), "b": make_frame(second, "b")}

    return build_game(ids, payoff_of)


def _zero_sum(rng):
    value = rng.random()
    return value, -value


def _general_front(analyzer):
    """The profiles the general (any number of players) front finds."""
    tables = analyzer._rank_tables()
    outcomes = {key: tuple(ranks[key] for ranks in tables) for key in tables[0]}
    return tuple(sorted(solutions._pareto_front(outcomes)))


# ---------------------------------------------------------------------------
# Pareto with two players
# ---------------------------------------------------------------------------


def test_a_constant_sum_game_is_swept_without_pairwise_tests(monkeypatch):
    """Zero-sum, 1296 profiles, all optimal: no pair is ever tested."""
    analyzer = NormalFormAnalyzer(_two_player_game(_zero_sum))
    tests = []
    monkeypatch.setattr(
        solutions, "_pareto_dominates", lambda *args: tests.append(args) or False
    )

    result = analyzer.pareto_optimal_profiles()

    assert len(result.optimal_profiles) == 36 * 36  # every profile is optimal
    assert not tests  # the sweep never tests a pair


@pytest.mark.parametrize(
    "payoff",
    [
        _zero_sum,
        lambda rng: (rng.random(), rng.random()),
        lambda rng: (rng.randint(0, 3), rng.randint(0, 3)),  # many ties
        lambda rng: (rng.randint(0, 2), 0),  # the second player indifferent
        lambda rng: (0, 0),  # every outcome equal
    ],
    ids=["zero-sum", "random", "ties", "one indifferent", "all equal"],
)
def test_the_two_player_sweep_finds_the_general_front(payoff):
    """The sweep and the general front agree on shaped two-player games."""
    analyzer = NormalFormAnalyzer(_two_player_game(payoff, size=12))

    assert analyzer.pareto_optimal_profiles().optimal_profiles == _general_front(
        analyzer
    )


def test_the_two_player_sweep_agrees_on_random_games():
    """The sweep and the general front agree on random two-player games."""
    checked = 0
    for seed in range(300):
        analyzer = NormalFormAnalyzer(random_game(seed))
        if len(analyzer.player_ids) != 2:
            continue
        assert analyzer.pareto_optimal_profiles().optimal_profiles == (
            _general_front(analyzer)
        ), seed
        checked += 1
    assert checked >= 50


# ---------------------------------------------------------------------------
# One ranking per player and analyzer
# ---------------------------------------------------------------------------


def _ranked_players(monkeypatch):
    ranked = []
    original = solutions.rank_vectors

    def counting(vectors):
        ranked.append(vectors)
        return original(vectors)

    monkeypatch.setattr("ometeotl_core.game.analysis.rank_vectors", counting)
    return ranked


def test_each_player_is_ranked_once_whatever_the_analyses_asked(monkeypatch):
    """Repeated analyses rank each player once, on first use."""
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    ranked = _ranked_players(monkeypatch)

    analyzer.maxmin_strategies("p2")
    assert len(ranked) == 1  # only the player asked for
    for _ in range(3):
        analyzer.pure_nash_equilibria()
        analyzer.pareto_optimal_profiles()
        analyzer.maxmin_strategies("p1")
        analyzer.maxmin_strategies("p2")

    assert len(ranked) == 2  # p2 once, then p1 once


def test_the_kept_ranking_gives_the_same_answers_as_a_fresh_one():
    """A kept ranking answers as a fresh analyzer does, in any call order."""
    for seed in range(40):
        game = random_game(seed)
        warm = NormalFormAnalyzer(game)
        first = (warm.pure_nash_equilibria(), warm.pareto_optimal_profiles())
        again = (warm.pure_nash_equilibria(), warm.pareto_optimal_profiles())
        fresh = NormalFormAnalyzer(game)
        # The other order: Pareto ranks first, Nash reuses its rankings.
        fresh_pareto = fresh.pareto_optimal_profiles()
        fresh_nash = fresh.pure_nash_equilibria()
        assert first == again == (fresh_nash, fresh_pareto)


def test_ranking_compares_vectors_only_through_the_layer_ordering(monkeypatch):
    """Ranking goes through _compare_vectors, the one ordering."""
    calls = []

    def counting(a, b):
        calls.append(None)
        return _compare_vectors(a, b)

    monkeypatch.setattr(solutions, "_compare_vectors", counting)
    analyzer_of(PRISONERS_DILEMMA).pure_nash_equilibria()

    assert calls  # the one ordering of the game layer was used


# ---------------------------------------------------------------------------
# Profile keys
# ---------------------------------------------------------------------------


def test_profile_keys_split_and_rebuild_around_any_position():
    """without_player and with_strategy are inverse at every position."""
    key = ("a", "b", "c")
    for position in range(3):
        opponents = without_player(key, position)
        assert len(opponents) == 2
        assert with_strategy(opponents, position, key[position]) == key


def test_opponent_profiles_skip_the_player_and_keep_the_list_order():
    """Opponent profiles leave the player out and follow the lists."""
    lists = [["x", "y"], ["u"], ["p", "q"]]

    assert opponent_profiles(lists, 1) == [
        ("x", "p"),
        ("x", "q"),
        ("y", "p"),
        ("y", "q"),
    ]
    assert opponent_profiles([["solo"]], 0) == [()]


def test_profile_dict_follows_the_player_order_and_refuses_a_length_mismatch():
    """profile_dict keeps player order; a length mismatch raises."""
    assert list(profile_dict(["b", "a"], ("x", "y")).items()) == [
        ("b", "x"),
        ("a", "y"),
    ]
    with pytest.raises(ValueError):
        profile_dict(["a"], ("x", "y"))
