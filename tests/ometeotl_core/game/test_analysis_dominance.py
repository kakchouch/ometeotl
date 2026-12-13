"""Dominance and iterated elimination on ``NormalFormAnalyzer`` (PLAN 1.4.3).

F-41: strictly and weakly dominated strategies, and their iterated elimination,
read only from each player's preference between two utility frames. The games
and their known answers come from ``_dominance_games``. The F-42 properties
(order of the input) and the comparison with a slow reference are in
``test_analysis_dominance_f42``.
"""

import dataclasses
import inspect
import json
import re

import pytest

import ometeotl_core.game as game_package
from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.dominance import (
    DominatedStrategiesResult,
    DominatedStrategy,
    IteratedEliminationResult,
)
from ometeotl_core.game.normal_form import NormalFormGame
from ometeotl_core.model.strategies import Strategy
from tests.ometeotl_core.game._dominance_games import (
    ALL_SPECS,
    COORDINATION,
    EQUIVALENT,
    MATCHING_PENNIES,
    ONE_PLAYER,
    PRISONERS_DILEMMA,
    SEVERAL_DOMINATORS,
    TEXTBOOK,
    THREE_PLAYERS,
    WEAK_ONLY,
    Spec,
    analyzer_of,
    build_game,
    game_of,
    lexicographic_game,
    make_frame,
    record_of,
    strict_result,
    surviving_of,
    weak_result,
)

# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------


def test_the_result_types_are_exported_from_the_game_package():
    """The results are part of the public game API."""
    for name, cls in {
        "DominatedStrategy": DominatedStrategy,
        "DominatedStrategiesResult": DominatedStrategiesResult,
        "IteratedEliminationResult": IteratedEliminationResult,
    }.items():
        assert getattr(game_package, name) is cls
        assert name in game_package.__all__


def test_the_analysis_methods_return_the_documented_types():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    assert isinstance(analyzer.dominated_strategies("p1"), DominatedStrategiesResult)
    assert isinstance(analyzer.iterated_elimination(), IteratedEliminationResult)
    assert isinstance(
        analyzer.iterated_elimination().eliminations[0], DominatedStrategy
    )


# ---------------------------------------------------------------------------
# Prisoner's dilemma
# ---------------------------------------------------------------------------


def test_in_the_prisoners_dilemma_cooperating_is_strictly_dominated_for_both():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    for actor in ("p1", "p2"):
        result = analyzer.dominated_strategies(actor)
        assert result.actor_id == actor
        assert result.weak is False
        assert result.dominated == (DominatedStrategy(actor, "C", 1, ("D",)),)


@pytest.mark.parametrize("weak", [False, True])
def test_the_prisoners_dilemma_is_solved_in_one_round(weak):
    result = analyzer_of(PRISONERS_DILEMMA).iterated_elimination(weak=weak)
    assert result.weak is weak
    assert result.rounds == 1
    assert record_of(result) == [(1, "p1", "C", ("D",)), (1, "p2", "C", ("D",))]
    assert surviving_of(result) == {"p1": ["D"], "p2": ["D"]}


def test_the_prisoners_dilemma_results_have_an_exact_serialized_form():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    assert analyzer.dominated_strategies("p2", weak=True).to_dict() == {
        "actor_id": "p2",
        "weak": True,
        "dominated": [
            {"actor_id": "p2", "strategy_id": "C", "round": 1, "dominators": ["D"]}
        ],
    }
    assert analyzer.iterated_elimination().to_dict() == {
        "weak": False,
        "rounds": 1,
        "eliminations": [
            {"actor_id": "p1", "strategy_id": "C", "round": 1, "dominators": ["D"]},
            {"actor_id": "p2", "strategy_id": "C", "round": 1, "dominators": ["D"]},
        ],
        "surviving": {"p1": ["D"], "p2": ["D"]},
    }


# ---------------------------------------------------------------------------
# Several rounds
# ---------------------------------------------------------------------------


def test_the_textbook_game_takes_three_rounds_of_strict_elimination():
    result = strict_result(TEXTBOOK)
    assert result.rounds == 3
    assert record_of(result) == [
        (1, "col", "C", ("R",)),
        (2, "row", "D", ("U",)),
        (2, "row", "M", ("U",)),
        (3, "col", "R", ("L",)),
    ]
    assert surviving_of(result) == {"row": ["U"], "col": ["L"]}


def test_a_strategy_is_dominated_in_the_reduced_game_not_in_the_full_one():
    """Only the elimination of C lets U dominate M and D (and L dominate R)."""
    analyzer = analyzer_of(TEXTBOOK)
    assert not analyzer.dominated_strategies("row").dominated
    assert [d.strategy_id for d in analyzer.dominated_strategies("col").dominated] == [
        "C"
    ]


def test_the_textbook_game_gives_the_same_answer_for_weak_dominance():
    """Nothing there is weakly dominated without being strictly dominated."""
    assert weak_result(TEXTBOOK).eliminations == strict_result(TEXTBOOK).eliminations
    assert weak_result(TEXTBOOK).rounds == 3


def test_eliminations_are_ordered_by_round_then_player_then_strategy_id():
    """The game lists U, M, D; the two removals of round 2 come as D, M."""
    result = strict_result(TEXTBOOK)
    assert [(e.round, e.strategy_id) for e in result.eliminations] == [
        (1, "C"),
        (2, "D"),
        (2, "M"),
        (3, "R"),
    ]


def test_three_players_take_three_rounds():
    result = strict_result(THREE_PLAYERS)
    assert result.rounds == 3
    assert record_of(result) == [
        (1, "p3", "r", ("l",)),
        (2, "p1", "b", ("a",)),
        (3, "p2", "y", ("x",)),
    ]
    assert surviving_of(result) == {"p1": ["a"], "p2": ["x"], "p3": ["l"]}
    assert weak_result(THREE_PLAYERS).eliminations == result.eliminations


def test_in_the_three_player_game_nothing_but_r_is_dominated_in_the_full_game():
    analyzer = analyzer_of(THREE_PLAYERS)
    found = {a: analyzer.dominated_strategies(a).dominated for a in analyzer.player_ids}
    assert not found["p1"]
    assert not found["p2"]
    assert [d.strategy_id for d in found["p3"]] == ["r"]


# ---------------------------------------------------------------------------
# Weak dominance
# ---------------------------------------------------------------------------


def test_strict_dominance_removes_nothing_where_only_weak_dominance_does():
    analyzer = analyzer_of(WEAK_ONLY)
    for actor in ("p1", "p2"):
        assert not analyzer.dominated_strategies(actor).dominated
    strict = analyzer.iterated_elimination()
    assert strict.rounds == 0
    assert not strict.eliminations
    assert surviving_of(strict) == {"p1": ["B", "T"], "p2": ["L", "R"]}


def test_weak_dominance_removes_the_weakly_dominated_strategies():
    analyzer = analyzer_of(WEAK_ONLY)
    assert analyzer.dominated_strategies("p1", weak=True).dominated == (
        DominatedStrategy("p1", "B", 1, ("T",)),
    )
    assert analyzer.dominated_strategies("p2", weak=True).dominated == (
        DominatedStrategy("p2", "R", 1, ("L",)),
    )


def test_weak_elimination_removes_all_players_at_once_not_one_after_the_other():
    """B and R are both dominated at the start: both go in round 1.

    Removing p1's B first would leave L and R tied against T, so R would
    survive: that sequential order ends in ({T}, {L, R}). The specified
    procedure examines both players in the full game and ends in ({T}, {L}).
    """
    result = weak_result(WEAK_ONLY)
    assert result.rounds == 1
    assert record_of(result) == [(1, "p1", "B", ("T",)), (1, "p2", "R", ("L",))]
    assert surviving_of(result) == {"p1": ["T"], "p2": ["L"]}

    after_p1_alone = Spec(
        ids={"p1": ["T"], "p2": ["L", "R"]},
        values={k: v for k, v in WEAK_ONLY.values.items() if k[0] == "T"},
    )
    stalled = weak_result(after_p1_alone)
    assert stalled.rounds == 0  # R is no longer dominated: that order stops there
    assert surviving_of(stalled) == {"p1": ["T"], "p2": ["L", "R"]}
    assert surviving_of(stalled) != surviving_of(result)


def test_weak_dominance_includes_strict_dominance():
    for spec in ALL_SPECS.values():
        analyzer = analyzer_of(spec)
        for actor in analyzer.player_ids:
            strict = {
                d.strategy_id: d for d in analyzer.dominated_strategies(actor).dominated
            }
            weak = {
                d.strategy_id: d
                for d in analyzer.dominated_strategies(actor, weak=True).dominated
            }
            assert set(strict) <= set(weak)
            for sid, found in strict.items():
                assert set(found.dominators) <= set(weak[sid].dominators)


# ---------------------------------------------------------------------------
# Nothing to remove
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("weak", [False, True])
@pytest.mark.parametrize("spec", [MATCHING_PENNIES, COORDINATION, EQUIVALENT])
def test_nothing_is_removed_when_no_strategy_is_dominated(spec, weak):
    analyzer = analyzer_of(spec)
    result = analyzer.iterated_elimination(weak=weak)
    assert result.rounds == 0
    assert not result.eliminations
    assert surviving_of(result) == {a: sorted(spec.ids[a]) for a in spec.ids}
    for actor in analyzer.player_ids:
        assert not analyzer.dominated_strategies(actor, weak=weak).dominated


def test_equivalent_strategies_do_not_dominate_each_other():
    """a and b of p1 have identical payoffs: both survive, strict or weak."""
    for weak in (False, True):
        result = analyzer_of(EQUIVALENT).iterated_elimination(weak=weak)
        assert surviving_of(result)["p1"] == ["a", "b"]


def test_a_tie_is_not_a_strict_preference():
    """x ties with y against u and wins against v: weakly, not strictly, dominant."""
    spec = Spec(
        ids={"p1": ["x", "y"], "p2": ["u", "v"]},
        values={
            ("x", "u"): (1, 0),
            ("x", "v"): (2, 0),
            ("y", "u"): (1, 0),
            ("y", "v"): (0, 0),
        },
    )
    analyzer = analyzer_of(spec)
    assert not analyzer.dominated_strategies("p1").dominated
    assert analyzer.dominated_strategies("p1", weak=True).dominated == (
        DominatedStrategy("p1", "y", 1, ("x",)),
    )


def test_the_only_strategy_of_a_player_is_never_dominated():
    spec = Spec(
        ids={"p1": ["only"], "p2": ["u", "v"]},
        values={("only", "u"): (1, 1), ("only", "v"): (0, 1)},
    )
    result = analyzer_of(spec).iterated_elimination(weak=True)
    assert result.rounds == 0
    assert surviving_of(result) == {"p1": ["only"], "p2": ["u", "v"]}


# ---------------------------------------------------------------------------
# Dominators and one-player games
# ---------------------------------------------------------------------------


def test_every_dominator_is_listed_in_ascending_order():
    """a is dominated by b and c, b by c; the game lists c, a, b."""
    analyzer = analyzer_of(SEVERAL_DOMINATORS)
    found = analyzer.dominated_strategies("p1").dominated
    assert [(d.strategy_id, d.dominators) for d in found] == [
        ("a", ("b", "c")),
        ("b", ("c",)),
    ]
    result = analyzer.iterated_elimination()
    assert result.rounds == 1
    assert record_of(result) == [(1, "p1", "a", ("b", "c")), (1, "p1", "b", ("c",))]
    assert surviving_of(result) == {"p1": ["c"], "p2": ["u", "v"]}


def test_a_dominator_removed_in_the_same_round_is_still_listed():
    """b is removed in round 1, yet it is a dominator of a in that round's game."""
    result = strict_result(SEVERAL_DOMINATORS)
    assert "b" in result.eliminations[0].dominators
    assert result.eliminations[1].strategy_id == "b"


def test_a_game_with_one_player_keeps_the_best_strategies():
    analyzer = analyzer_of(ONE_PLAYER)
    assert analyzer.dominated_strategies("solo").dominated == (
        DominatedStrategy("solo", "s0", 1, ("s1", "s2")),
    )
    result = analyzer.iterated_elimination(weak=True)
    assert result.rounds == 1
    assert surviving_of(result) == {"solo": ["s1", "s2"]}


@pytest.mark.parametrize("spec", ALL_SPECS.values(), ids=ALL_SPECS)
@pytest.mark.parametrize("weak", [False, True])
def test_the_single_step_is_the_first_round_of_the_elimination(spec, weak):
    analyzer = analyzer_of(spec)
    first_round = analyzer.iterated_elimination(weak=weak).eliminations
    for actor in analyzer.player_ids:
        single = analyzer.dominated_strategies(actor, weak=weak)
        assert all(d.round == 1 for d in single.dominated)
        assert single.dominated == tuple(
            e for e in first_round if e.actor_id == actor and e.round == 1
        )


# ---------------------------------------------------------------------------
# Several criteria and comparison values
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("weak", [False, True])
def test_the_second_criterion_decides_when_the_first_ties(weak):
    """x and y tie on profit everywhere: x dominates y on risk alone; p2 as well.

    The first criterion of w is worse than x's and y's, and its second is far
    better: lexicographic order does not let it compensate.
    """
    result = NormalFormAnalyzer(lexicographic_game()).iterated_elimination(weak=weak)
    assert result.rounds == 2
    assert record_of(result) == [
        (1, "p1", "w", ("x", "y")),
        (1, "p1", "y", ("x",)),
        (2, "p2", "v", ("u",)),
    ]
    assert surviving_of(result) == {"p1": ["x"], "p2": ["u"]}


def test_p2_dominance_in_the_lexicographic_game_needs_the_reduction():
    """v beats u when p1 plays y, so u dominates v only once y is gone."""
    analyzer = NormalFormAnalyzer(lexicographic_game())
    assert not analyzer.dominated_strategies("p2").dominated


def _metadata_game(use_comparison_values: bool) -> NormalFormGame:
    """The displayed value says y beats x; the comparison values say x beats y."""
    shown = {"x": 0.0, "y": 100.0}
    compared = {("x", "u"): 2.0, ("x", "v"): [3.0], ("y", "u"): [1.0], ("y", "v"): 1.0}

    def payoff_of(choice):
        s1, s2 = choice["p1"], choice["p2"]
        metadata = (
            {"comparison_values": compared[(s1, s2)]} if use_comparison_values else {}
        )
        return {
            "p1": make_frame(shown[s1], "p1", metadata=metadata),
            "p2": make_frame(1.0 if s2 == "u" else 0.0, "p2"),
        }

    return build_game({"p1": ["x", "y"], "p2": ["u", "v"]}, payoff_of)


def test_dominance_follows_the_comparison_values_not_the_displayed_value():
    """A comparison_values entry may be a list or a lone number."""
    analyzer = NormalFormAnalyzer(_metadata_game(use_comparison_values=True))
    assert analyzer.dominated_strategies("p1").dominated == (
        DominatedStrategy("p1", "y", 1, ("x",)),
    )
    plain = NormalFormAnalyzer(_metadata_game(use_comparison_values=False))
    assert plain.dominated_strategies("p1").dominated == (
        DominatedStrategy("p1", "x", 1, ("y",)),
    )


def test_negative_zero_is_as_good_as_zero():
    """x ties with y at 0.0 vs -0.0, then wins: weakly dominant, not strictly."""
    values = {("x", "u"): 0.0, ("x", "v"): 1.0, ("y", "u"): -0.0, ("y", "v"): 0.0}
    game = build_game(
        {"p1": ["x", "y"], "p2": ["u", "v"]},
        lambda c: {
            "p1": make_frame(values[(c["p1"], c["p2"])], "p1"),
            "p2": make_frame(0.0, "p2"),
        },
    )
    analyzer = NormalFormAnalyzer(game)
    assert not analyzer.dominated_strategies("p1").dominated
    assert analyzer.dominated_strategies("p1", weak=True).dominated == (
        DominatedStrategy("p1", "y", 1, ("x",)),
    )


# ---------------------------------------------------------------------------
# The results: plain, frozen, independent
# ---------------------------------------------------------------------------


def _assert_plain(data):
    """Only str, int, bool, list and dict, and nothing a JSON round trip changes."""
    if isinstance(data, dict):
        assert all(isinstance(k, str) for k in data)
        for value in data.values():
            _assert_plain(value)
    elif isinstance(data, list):
        for value in data:
            _assert_plain(value)
    else:
        assert type(data) in (str, int, bool)


@pytest.mark.parametrize("spec", ALL_SPECS.values(), ids=ALL_SPECS)
def test_every_result_serializes_to_plain_json_data(spec):
    analyzer = analyzer_of(spec)
    produced = [analyzer.iterated_elimination(weak=w).to_dict() for w in (False, True)]
    produced += [
        analyzer.dominated_strategies(a, weak=w).to_dict()
        for a in analyzer.player_ids
        for w in (False, True)
    ]
    for data in produced:
        _assert_plain(data)
        assert json.loads(json.dumps(data)) == data


def test_results_are_frozen():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    elimination = analyzer.iterated_elimination()
    single = analyzer.dominated_strategies("p1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        elimination.rounds = 5
    with pytest.raises(dataclasses.FrozenInstanceError):
        elimination.eliminations = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        elimination.eliminations[0].round = 9
    with pytest.raises(dataclasses.FrozenInstanceError):
        single.dominated[0].dominators = ()
    with pytest.raises(dataclasses.FrozenInstanceError):
        single.weak = True
    with pytest.raises(TypeError):
        elimination.surviving["p1"] = ("C",)
    assert isinstance(elimination.eliminations, tuple)
    assert isinstance(single.dominated, tuple)
    assert all(isinstance(ids, tuple) for ids in elimination.surviving.values())


def test_a_result_does_not_keep_the_dict_it_was_given():
    survivors = {"a": ["y", "x"]}
    result = IteratedEliminationResult(
        weak=False, rounds=0, eliminations=(), surviving=survivors
    )
    survivors["a"].append("z")
    survivors["b"] = ["w"]
    assert dict(result.surviving) == {"a": ("y", "x")}
    assert result.to_dict()["surviving"] == {"a": ["y", "x"]}


def test_to_dict_returns_data_the_caller_may_edit():
    result = strict_result(PRISONERS_DILEMMA)
    first = result.to_dict()
    first["eliminations"][0]["dominators"].append("junk")
    first["surviving"]["p1"].append("junk")
    first["rounds"] = 99
    assert result.to_dict() != first
    assert result.to_dict() == strict_result(PRISONERS_DILEMMA).to_dict()
    assert result.eliminations[0].dominators == ("D",)


def test_equal_games_give_equal_results():
    assert strict_result(TEXTBOOK) == strict_result(TEXTBOOK)
    assert weak_result(TEXTBOOK) != strict_result(WEAK_ONLY)
    analyzer = analyzer_of(TEXTBOOK)
    assert analyzer.iterated_elimination() == analyzer.iterated_elimination()
    assert analyzer.dominated_strategies("col") == analyzer.dominated_strategies("col")


def test_the_analyzer_is_not_changed_by_an_analysis_nor_by_the_game_afterwards():
    game = game_of(TEXTBOOK)
    analyzer = NormalFormAnalyzer(game)
    before = analyzer.iterated_elimination(weak=True).to_dict()
    game.payoff_vectors.clear()
    game.players[0].strategies.append(
        Strategy(id="X", actor_id="row", root_node_id="r")
    )
    assert analyzer.iterated_elimination(weak=True).to_dict() == before
    assert analyzer.strategy_ids("row") == ["U", "M", "D"]


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("actor", ["nobody", "", None, 5, ["p1"]])
def test_an_actor_that_is_not_a_player_is_a_value_error(actor):
    """The same message as strategy_ids, whatever the type of the argument."""
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    message = f"Actor '{actor}' is not a player in this game"
    with pytest.raises(ValueError, match=re.escape(message)):
        analyzer.dominated_strategies(actor)
    with pytest.raises(ValueError, match=re.escape(message)):
        analyzer.dominated_strategies(actor, weak=True)
    with pytest.raises(ValueError, match=re.escape(message)):
        analyzer.strategy_ids(actor)


@pytest.mark.parametrize("weak", [1, 0, "true", "", None, 1.0, [True]])
def test_weak_must_be_a_bool(weak):
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    with pytest.raises(ValueError, match="weak must be a bool"):
        analyzer.dominated_strategies("p1", weak=weak)
    with pytest.raises(ValueError, match="weak must be a bool"):
        analyzer.iterated_elimination(weak=weak)


def test_weak_is_keyword_only():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    for method in (analyzer.dominated_strategies, analyzer.iterated_elimination):
        weak = inspect.signature(method).parameters["weak"]
        assert weak.kind is inspect.Parameter.KEYWORD_ONLY
        assert weak.default is False
