"""Malformed input and the two best-response paths (PLAN 1.4.2 review).

Every malformed matrix or argument ends in ``ValueError``, never in
``AttributeError`` or ``TypeError``; ``BestResponseCalculator.compute`` and
``NormalFormAnalyzer.best_response`` refuse the same calls with the same
messages, and ``compute`` no longer ranks what cannot be ranked.
"""

import itertools
from types import SimpleNamespace

import pytest

from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.best_response import BestResponseCalculator
from ometeotl_core.game.game_state import PlayerProfile
from ometeotl_core.game.normal_form import NormalFormGame, PayoffVector
from ometeotl_core.game.utility import WeightedSumUtility, compare_frames
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.utility import UtilityFrame


def _player(actor_id: str, strategy_ids) -> PlayerProfile:
    return PlayerProfile(
        actor=Actor(id=actor_id),
        strategies=[
            Strategy(id=sid, actor_id=actor_id, root_node_id="root")
            for sid in strategy_ids
        ],
        utility_function=WeightedSumUtility(
            framework_id="fw", metric_weights={"gain": 1.0}
        ),
    )


def _game(values=None, frame=None) -> NormalFormGame:
    """A 2x2 game: a1 plays x / y, a2 plays u / v; a2's payoff is always 0."""
    values = values or {("x", "u"): 1.0, ("x", "v"): 2.0, ("y", "u"): 3.0}
    players = [_player("a1", ["x", "y"]), _player("a2", ["u", "v"])]
    by_id = {p.actor.id: {s.id: s for s in p.strategies} for p in players}
    vectors = []
    for combo in itertools.product(["x", "y"], ["u", "v"]):
        made = frame(combo) if frame else None
        vectors.append(
            PayoffVector(
                profile={"a1": by_id["a1"][combo[0]], "a2": by_id["a2"][combo[1]]},
                payoffs={
                    "a1": made or _value_frame(values.get(combo, 0.0)),
                    "a2": UtilityFrame(value=0.0, framework_id="fw"),
                },
            )
        )
    return NormalFormGame(id="g", players=players, payoff_vectors=vectors)


def _value_frame(value) -> UtilityFrame:
    return UtilityFrame(value=value, framework_id="fw")


def _corrupted_value_frame(value) -> UtilityFrame:
    """A valid frame, then *value* written over it.

    Construction refuses this value: only a later write can produce it. The
    game layer must still refuse it, and does so on purpose, not as a
    duplicate: ``value`` can be reassigned or its list edited in place, and
    ``metadata["comparison_values"]``, which wins over ``value`` for the
    comparison, is free-form metadata no construction checks.
    """
    frame = _value_frame(0.0)
    frame.value = value
    return frame


def _frame_with(**fields) -> UtilityFrame:
    """A valid frame whose fields are then overwritten, as __post_init__ allows."""
    frame = UtilityFrame(value=1.0, framework_id="fw")
    for name, value in fields.items():
        setattr(frame, name, value)
    return frame


# ---------------------------------------------------------------------------
# Malformed frames and strategies: ValueError, never a crash
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fields",
    [{"metadata": None}, {"metadata": [1]}, {"criteria_labels": 5}],
    ids=["metadata-none", "metadata-list", "labels-int"],
)
def test_a_malformed_frame_is_a_value_error(fields):
    """compare_frames and the analyzer refuse it instead of crashing on it."""
    bad = _frame_with(**fields)
    with pytest.raises(ValueError, match="Cannot compare utility frames"):
        compare_frames(bad, UtilityFrame(value=1.0, framework_id="fw"))
    with pytest.raises(ValueError, match="Cannot compare utility frames"):
        compare_frames(UtilityFrame(value=1.0, framework_id="fw"), bad)

    game = _game(frame=lambda combo: bad if combo == ("y", "v") else None)
    with pytest.raises(ValueError, match=r"Player 'a1'.*'a1': 'y', 'a2': 'v'"):
        NormalFormAnalyzer(game)


def test_something_else_than_a_frame_is_refused_by_compare_frames():
    """The first check of compare_frames: both sides are utility frames."""
    with pytest.raises(ValueError, match="not a UtilityFrame"):
        compare_frames(UtilityFrame(value=1.0, framework_id="fw"), 1.0)


@pytest.mark.parametrize(
    "intruder",
    ["x2", None, SimpleNamespace(id="x2")],
    ids=["str", "none", "duck"],
)
def test_a_player_listing_something_else_than_a_strategy_is_refused(intruder):
    """A mutable strategy list may receive anything after the game was built."""
    game = _game()
    game.players[0].strategies.append(intruder)
    with pytest.raises(ValueError, match=r"Player 'a1': strategies\[2\] is not"):
        NormalFormAnalyzer(game)


def test_a_strategy_id_that_is_not_a_string_is_refused_at_construction():
    """The index and payoff_vector apply one rule: ids are strings."""
    game = _game()
    game.players[0].strategies[0].id = 1  # Strategy accepts any truthy id
    with pytest.raises(ValueError, match="with a string id"):
        NormalFormAnalyzer(game)


# ---------------------------------------------------------------------------
# One validation for both best-response paths
# ---------------------------------------------------------------------------


def _both_paths(game: NormalFormGame, opponent_profile):
    yield lambda: BestResponseCalculator().compute("a1", opponent_profile, game)
    yield lambda: NormalFormAnalyzer(game).best_response("a1", opponent_profile)


def test_a_duck_typed_opponent_strategy_still_works():
    """Anything with a string id names a strategy, as compute always allowed."""
    game = _game()
    for call in _both_paths(game, {"a2": SimpleNamespace(id="v")}):
        assert call().best_strategy.id == "x"


def test_an_unknown_opponent_strategy_gets_the_same_answer_on_both_paths():
    """compute used to say "No payoff vectors found"; both now name the strategy."""
    game = _game()
    stranger = Strategy(id="w", actor_id="a2", root_node_id="root")
    messages = set()
    for call in _both_paths(game, {"a2": stranger}):
        with pytest.raises(ValueError) as info:
            call()
        messages.add(str(info.value))
    assert messages == {"Strategy 'w' is not a strategy of player 'a2'"}


# ---------------------------------------------------------------------------
# compute refuses what it cannot rank
# ---------------------------------------------------------------------------


def test_compute_refuses_a_nan_instead_of_ranking_it_arbitrarily():
    """sorted() leaves a NaN key in place: the answer depended on list order."""
    nan = _corrupted_value_frame(float("nan"))
    game = _game(
        values={("x", "u"): 1.0},
        frame=lambda combo: nan if combo == ("y", "u") else None,
    )
    with pytest.raises(ValueError, match="Cannot rank the responses of actor 'a1'"):
        BestResponseCalculator().compute(
            "a1", {"a2": game.players[1].strategies[0]}, game
        )


def test_compute_refuses_a_profile_repeated_in_the_matrix():
    """all_responses used to list the same strategy twice."""
    game = _game()
    game.payoff_vectors.append(game.payoff_vectors[0])
    with pytest.raises(ValueError, match="more than once"):
        BestResponseCalculator().compute(
            "a1", {"a2": game.players[1].strategies[0]}, game
        )


def test_compute_refuses_frames_of_two_frameworks():
    """Two interpretive frameworks share no preference order."""
    game = _game(
        frame=lambda combo: (
            UtilityFrame(value=9.0, framework_id="other")
            if combo == ("y", "u")
            else None
        )
    )
    with pytest.raises(ValueError, match="different frameworks"):
        BestResponseCalculator().compute(
            "a1", {"a2": game.players[1].strategies[0]}, game
        )


def test_compute_still_answers_an_incomplete_but_rankable_matrix():
    """Its historic tolerance is kept where the answer is well defined."""
    game = _game()
    del game.payoff_vectors[3]  # (y, v) is missing
    u = game.players[1].strategies[0]
    assert (
        BestResponseCalculator().compute("a1", {"a2": u}, game).best_strategy.id == "y"
    )


# ---------------------------------------------------------------------------
# payoff_vector hands out mappings of its own
# ---------------------------------------------------------------------------


def test_replacing_a_payoff_in_a_returned_vector_does_not_reach_the_analyzer():
    """The checks made at construction cannot be bypassed through the accessor."""
    game = _game()
    analyzer = NormalFormAnalyzer(game)
    u = game.players[1].strategies[0]
    before = analyzer.best_response("a1", {"a2": u}).to_dict()

    found = analyzer.payoff_vector({"a1": "x", "a2": "u"})
    found.payoffs["a1"] = UtilityFrame(value=0.0, framework_id="other")
    found.payoffs["a1"].value = float("nan")
    found.profile["a1"] = game.players[0].strategies[1]

    assert analyzer.best_response("a1", {"a2": u}).to_dict() == before
    assert analyzer.payoff_vector({"a1": "x", "a2": "u"}).payoffs["a1"].value == 1.0
