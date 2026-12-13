"""Pure Nash, maxmin and Pareto on ``NormalFormAnalyzer`` (PLAN 1.4.4).

Games with known answers, multi-criteria frames, the shape of ``to_dict``, the
results as values (hash, copy, pickle, immutability) and the errors. The
permutation, reference and cost checks are in ``test_analysis_solutions_f42``.
"""

import copy
import json
import pickle
from dataclasses import FrozenInstanceError

import pytest

from ometeotl_core.game import (
    MaxminResult,
    ParetoResult,
    PureNashResult,
    StrategySecurity,
)
from ometeotl_core.game.analysis import NormalFormAnalyzer
from tests.ometeotl_core.game._dominance_games import (
    COORDINATION,
    MATCHING_PENNIES,
    ONE_PLAYER,
    PRISONERS_DILEMMA,
    TEXTBOOK,
    THREE_PLAYERS,
    Spec,
    analyzer_of,
    lexicographic_game,
)
from tests.ometeotl_core.game._solution_games import (
    STAG_HUNT,
    THREE_PLAYER_COORDINATION,
    TIE_DEVIATION,
    comparison_values_game,
    tied_zero_game,
)

# ---------------------------------------------------------------------------
# Pure Nash equilibria
# ---------------------------------------------------------------------------


def test_the_prisoners_dilemma_has_one_equilibrium_mutual_defection():
    result = analyzer_of(PRISONERS_DILEMMA).pure_nash_equilibria()

    assert result.player_ids == ("p1", "p2")
    assert result.equilibria == (("D", "D"),)


def test_matching_pennies_has_no_pure_equilibrium():
    result = analyzer_of(MATCHING_PENNIES).pure_nash_equilibria()

    assert result.equilibria == ()
    assert result.to_dict() == {"player_ids": ["p1", "p2"], "equilibria": []}


def test_coordination_has_two_equilibria_in_canonical_order():
    result = analyzer_of(COORDINATION).pure_nash_equilibria()

    assert result.equilibria == (("A", "A"), ("B", "B"))


def test_the_stag_hunt_has_the_risky_and_the_safe_equilibrium():
    result = analyzer_of(STAG_HUNT).pure_nash_equilibria()

    assert result.equilibria == (("hare", "hare"), ("stag", "stag"))


def test_an_equilibrium_survives_a_tie_in_a_deviation():
    """p1 is indifferent between T and B against L: neither deviation is strict."""
    result = analyzer_of(TIE_DEVIATION).pure_nash_equilibria()

    assert result.equilibria == (("B", "L"), ("T", "L"))


def test_a_game_where_every_profile_ties_is_all_equilibria():
    analyzer = analyzer_of(
        Spec(
            ids=MATCHING_PENNIES.ids,
            values={key: (0, 0) for key in MATCHING_PENNIES.values},
        )
    )

    assert analyzer.pure_nash_equilibria().equilibria == (
        ("H", "H"),
        ("H", "T"),
        ("T", "H"),
        ("T", "T"),
    )


def test_a_three_player_game_has_its_two_uniform_equilibria():
    result = analyzer_of(THREE_PLAYER_COORDINATION).pure_nash_equilibria()

    assert result.player_ids == ("p1", "p2", "p3")
    assert result.equilibria == (("a", "a", "a"), ("b", "b", "b"))


def test_the_dominance_solvable_three_player_game_has_its_surviving_profile():
    analyzer = analyzer_of(THREE_PLAYERS)

    assert analyzer.pure_nash_equilibria().equilibria == (("a", "x", "l"),)


def test_the_textbook_game_has_the_profile_left_by_elimination():
    analyzer = analyzer_of(TEXTBOOK)

    assert analyzer.pure_nash_equilibria().equilibria == (("U", "L"),)


def test_a_one_player_game_has_the_best_strategies_as_equilibria():
    result = analyzer_of(ONE_PLAYER).pure_nash_equilibria()

    assert result.player_ids == ("solo",)
    assert result.equilibria == (("s1",), ("s2",))


def test_lexicographic_frames_the_second_criterion_decides():
    """x beats y only on the second criterion, and p2 then answers u."""
    result = NormalFormAnalyzer(lexicographic_game()).pure_nash_equilibria()

    assert result.equilibria == (("x", "u"),)


def test_comparison_values_in_the_metadata_decide_not_the_value():
    result = NormalFormAnalyzer(comparison_values_game()).pure_nash_equilibria()

    # b is best against u (2 > 1) and a against v; p2 is indifferent throughout.
    assert result.equilibria == (("a", "v"), ("b", "u"))


def test_minus_zero_and_zero_are_the_same_payoff_for_an_equilibrium():
    result = NormalFormAnalyzer(tied_zero_game()).pure_nash_equilibria()

    assert result.equilibria == (("a", "u"), ("b", "u"))


# ---------------------------------------------------------------------------
# Maxmin strategies
# ---------------------------------------------------------------------------


def test_the_prisoners_dilemma_maxmin_is_defection_with_the_level_of_dd():
    analyzer = analyzer_of(PRISONERS_DILEMMA)

    for actor, other in (("p1", "p2"), ("p2", "p1")):
        result = analyzer.maxmin_strategies(actor)
        assert result.actor_id == actor
        assert result.opponent_ids == (other,)
        assert result.maxmin_strategies == ("D",)
        assert result.security_level == (1.0,)
        assert [
            (s.strategy_id, s.worst_level, s.worst_against) for s in result.strategies
        ] == [("C", (0.0,), (("D",),)), ("D", (1.0,), (("D",),))]


def test_matching_pennies_every_strategy_is_maxmin():
    result = analyzer_of(MATCHING_PENNIES).maxmin_strategies("p1")

    assert result.maxmin_strategies == ("H", "T")
    assert result.security_level == (-1.0,)
    assert [(s.strategy_id, s.worst_against) for s in result.strategies] == [
        ("H", (("T",),)),
        ("T", (("H",),)),
    ]


def test_the_stag_hunt_maxmin_is_the_safe_strategy():
    result = analyzer_of(STAG_HUNT).maxmin_strategies("hunter")

    assert result.maxmin_strategies == ("hare",)
    assert result.security_level == (2.0,)


def test_all_the_opponent_profiles_that_attain_the_worst_are_listed():
    """In the textbook game U yields 4, 5, 6 (worst 4, against L), M yields
    2, 8, 3 (worst 2, against L) and D yields 3, 9, 2 (worst 2, against R)."""
    result = analyzer_of(TEXTBOOK).maxmin_strategies("row")

    assert result.maxmin_strategies == ("U",)
    assert result.security_level == (4.0,)
    by_id = {s.strategy_id: s for s in result.strategies}
    assert by_id["U"].worst_against == (("L",),)
    assert by_id["M"].worst_level == (2.0,)
    assert by_id["M"].worst_against == (("L",),)
    assert by_id["D"].worst_level == (2.0,)
    assert by_id["D"].worst_against == (("R",),)


def test_opponent_profiles_of_a_three_player_game_follow_the_player_order():
    result = analyzer_of(THREE_PLAYER_COORDINATION).maxmin_strategies("p2")

    assert result.opponent_ids == ("p1", "p3")
    assert result.security_level == (0.0,)
    assert result.maxmin_strategies == ("a", "b")
    by_id = {s.strategy_id: s for s in result.strategies}
    # a gets 0 whenever the others are not both "a"; b whenever not both "b".
    assert by_id["a"].worst_against == (("a", "b"), ("b", "a"), ("b", "b"))
    assert by_id["b"].worst_against == (("a", "a"), ("a", "b"), ("b", "a"))


def test_a_one_player_game_maxmin_is_the_best_strategies():
    analyzer = analyzer_of(ONE_PLAYER)
    result = analyzer.maxmin_strategies("solo")

    assert result.opponent_ids == ()
    assert result.maxmin_strategies == ("s1", "s2")
    assert result.security_level == (2.0,)
    assert [(s.strategy_id, s.worst_against) for s in result.strategies] == [
        ("s0", ((),)),
        ("s1", ((),)),
        ("s2", ((),)),
    ]
    assert [s.strategy_id for s in result.strategies if s.worst_level == (2.0,)] == [
        "s1",
        "s2",
    ]


def test_maxmin_lexicographic_the_second_criterion_decides():
    """p1: x's worst is (1, 5), y's is (1, 3): x wins on the second criterion."""
    result = NormalFormAnalyzer(lexicographic_game()).maxmin_strategies("p1")

    assert result.maxmin_strategies == ("x",)
    assert result.security_level == (1.0, 5.0)
    by_id = {s.strategy_id: s.worst_level for s in result.strategies}
    assert by_id == {"x": (1.0, 5.0), "y": (1.0, 3.0), "w": (0.0, 100.0)}


def test_maxmin_follows_the_comparison_values_not_the_value():
    result = NormalFormAnalyzer(comparison_values_game()).maxmin_strategies("p1")

    # a: worst of (1, 2) is 1; b: worst of (2, 1) is 1. Both tied at 1.
    assert result.maxmin_strategies == ("a", "b")
    assert result.security_level == (1.0,)


def test_minus_zero_is_reported_as_zero_and_ties_with_it():
    result = NormalFormAnalyzer(tied_zero_game()).maxmin_strategies("p1")

    assert result.maxmin_strategies == ("a", "b")
    assert result.security_level == (0.0,)
    assert "-0.0" not in json.dumps(result.to_dict())
    assert all(s.worst_level == (0.0,) for s in result.strategies)


# ---------------------------------------------------------------------------
# Pareto-optimal profiles
# ---------------------------------------------------------------------------


def test_the_prisoners_dilemma_pareto_set_excludes_mutual_defection():
    result = analyzer_of(PRISONERS_DILEMMA).pareto_optimal_profiles()

    assert result.player_ids == ("p1", "p2")
    assert result.optimal_profiles == (("C", "C"), ("C", "D"), ("D", "C"))


def test_matching_pennies_every_profile_is_pareto_optimal():
    result = analyzer_of(MATCHING_PENNIES).pareto_optimal_profiles()

    assert result.optimal_profiles == (
        ("H", "H"),
        ("H", "T"),
        ("T", "H"),
        ("T", "T"),
    )


def test_coordination_pareto_is_the_better_equilibrium():
    result = analyzer_of(COORDINATION).pareto_optimal_profiles()

    assert result.optimal_profiles == (("A", "A"),)


def test_the_three_player_coordination_pareto_is_the_all_a_profile():
    result = analyzer_of(THREE_PLAYER_COORDINATION).pareto_optimal_profiles()

    assert result.optimal_profiles == (("a", "a", "a"),)


def test_profiles_with_identical_outcomes_are_both_optimal_when_undominated():
    """(T, L) and (B, L) give p1 and p2 the same payoffs: neither dominates."""
    result = analyzer_of(TIE_DEVIATION).pareto_optimal_profiles()

    assert result.optimal_profiles == (("B", "L"), ("T", "L"))


def test_a_profile_equal_to_a_dominated_one_is_dominated_as_well():
    """(T, R) and (B, R) tie with each other but (T, L) beats both."""
    optimal = analyzer_of(TIE_DEVIATION).pareto_optimal_profiles().optimal_profiles

    assert ("T", "R") not in optimal
    assert ("B", "R") not in optimal


def test_a_one_player_game_pareto_is_the_best_strategies():
    result = analyzer_of(ONE_PLAYER).pareto_optimal_profiles()

    assert result.optimal_profiles == (("s1",), ("s2",))


def test_pareto_lexicographic_frames_use_every_criterion_in_order():
    """Hand-checked: yv beats xu, wu, wv, yu on both players; xv holds p1's best."""
    result = NormalFormAnalyzer(lexicographic_game()).pareto_optimal_profiles()

    assert result.optimal_profiles == (("x", "v"), ("y", "v"))


def test_pareto_ignores_the_value_when_comparison_values_are_given():
    result = NormalFormAnalyzer(comparison_values_game()).pareto_optimal_profiles()

    # p1 ranks (a,v) and (b,u) first (2 > 1); p2 is indifferent everywhere.
    assert result.optimal_profiles == (("a", "v"), ("b", "u"))


def test_minus_zero_and_zero_outcomes_do_not_dominate_each_other():
    result = NormalFormAnalyzer(tied_zero_game()).pareto_optimal_profiles()

    assert result.optimal_profiles == (("a", "u"), ("b", "u"))


# ---------------------------------------------------------------------------
# to_dict: exact structures
# ---------------------------------------------------------------------------


def test_the_nash_result_as_data():
    result = analyzer_of(COORDINATION).pure_nash_equilibria()

    assert result.to_dict() == {
        "player_ids": ["p1", "p2"],
        "equilibria": [{"p1": "A", "p2": "A"}, {"p1": "B", "p2": "B"}],
    }


def test_the_maxmin_result_as_data():
    result = analyzer_of(PRISONERS_DILEMMA).maxmin_strategies("p2")

    assert result.to_dict() == {
        "actor_id": "p2",
        "opponent_ids": ["p1"],
        "security_level": [1.0],
        "maxmin_strategies": ["D"],
        "strategies": [
            {
                "strategy_id": "C",
                "worst_level": [0.0],
                "worst_against": [{"p1": "D"}],
            },
            {
                "strategy_id": "D",
                "worst_level": [1.0],
                "worst_against": [{"p1": "D"}],
            },
        ],
    }


def test_the_maxmin_result_of_a_one_player_game_as_data():
    result = analyzer_of(ONE_PLAYER).maxmin_strategies("solo")

    assert result.to_dict()["strategies"][0] == {
        "strategy_id": "s0",
        "worst_level": [1.0],
        "worst_against": [{}],
    }


def test_the_pareto_result_as_data():
    result = analyzer_of(PRISONERS_DILEMMA).pareto_optimal_profiles()

    assert result.to_dict() == {
        "player_ids": ["p1", "p2"],
        "optimal_profiles": [
            {"p1": "C", "p2": "C"},
            {"p1": "C", "p2": "D"},
            {"p1": "D", "p2": "C"},
        ],
    }


def test_a_multi_criteria_level_is_a_list_of_floats():
    data = NormalFormAnalyzer(lexicographic_game()).maxmin_strategies("p1").to_dict()

    assert data["security_level"] == [1.0, 5.0]
    assert all(isinstance(v, float) for v in data["security_level"])


def test_players_are_listed_in_the_order_of_the_game_not_alphabetically():
    spec = Spec(ids={"zed": ["T", "H"], "ann": ["T", "H"]}, values=COORD_VALUES)
    analyzer = analyzer_of(spec)

    assert list(analyzer.pure_nash_equilibria().to_dict()["equilibria"][0]) == [
        "zed",
        "ann",
    ]
    assert analyzer.pareto_optimal_profiles().to_dict()["player_ids"] == ["zed", "ann"]
    assert analyzer.maxmin_strategies("ann").to_dict()["opponent_ids"] == ["zed"]


COORD_VALUES = {
    ("T", "T"): (2, 2),
    ("T", "H"): (0, 0),
    ("H", "T"): (0, 0),
    ("H", "H"): (1, 1),
}


def test_the_dicts_are_plain_json_data():
    analyzer = analyzer_of(THREE_PLAYER_COORDINATION)
    for data in (
        analyzer.pure_nash_equilibria().to_dict(),
        analyzer.maxmin_strategies("p1").to_dict(),
        analyzer.pareto_optimal_profiles().to_dict(),
    ):
        assert json.loads(json.dumps(data, allow_nan=False)) == data


# ---------------------------------------------------------------------------
# The results are values
# ---------------------------------------------------------------------------

RESULTS = {
    "nash": lambda a: a.pure_nash_equilibria(),
    "maxmin": lambda a: a.maxmin_strategies(a.player_ids[0]),
    "pareto": lambda a: a.pareto_optimal_profiles(),
}


@pytest.mark.parametrize("make", RESULTS.values(), ids=RESULTS)
def test_a_result_hashes_by_value(make):
    first = make(analyzer_of(PRISONERS_DILEMMA))
    second = make(analyzer_of(PRISONERS_DILEMMA))
    other = make(analyzer_of(COORDINATION))

    assert first == second
    assert hash(first) == hash(second)
    assert len({first, second}) == 1
    assert first != other


@pytest.mark.parametrize(
    "duplicate",
    [copy.copy, copy.deepcopy, lambda r: pickle.loads(pickle.dumps(r))],
    ids=["copy", "deepcopy", "pickle"],
)
@pytest.mark.parametrize("make", RESULTS.values(), ids=RESULTS)
def test_a_result_copies_and_pickles(make, duplicate):
    result = make(analyzer_of(TEXTBOOK))

    clone = duplicate(result)

    assert clone == result
    assert type(clone) is type(result)
    assert hash(clone) == hash(result)
    assert clone.to_dict() == result.to_dict()


@pytest.mark.parametrize("make", RESULTS.values(), ids=RESULTS)
def test_a_result_is_immutable(make):
    result = make(analyzer_of(PRISONERS_DILEMMA))

    with pytest.raises(FrozenInstanceError):
        result.player_ids = ()  # type: ignore[misc]
    for value in vars(result).values():
        assert isinstance(value, (tuple, str))  # no list or dict left to edit


def test_the_strategy_security_is_a_value_too():
    item = analyzer_of(PRISONERS_DILEMMA).maxmin_strategies("p1").strategies[0]

    assert isinstance(item, StrategySecurity)
    assert hash(item) == hash(pickle.loads(pickle.dumps(item)))
    assert copy.deepcopy(item) == item
    with pytest.raises(FrozenInstanceError):
        item.strategy_id = "x"  # type: ignore[misc]


def test_the_results_are_the_public_names_of_the_game_package():
    analyzer = analyzer_of(PRISONERS_DILEMMA)

    assert isinstance(analyzer.pure_nash_equilibria(), PureNashResult)
    assert isinstance(analyzer.maxmin_strategies("p1"), MaxminResult)
    assert isinstance(analyzer.pareto_optimal_profiles(), ParetoResult)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("actor_id", ["nobody", "", None, 1, ["p1"], {"p1": 1}])
def test_maxmin_of_an_unknown_or_non_string_actor_is_a_value_error(actor_id):
    analyzer = analyzer_of(PRISONERS_DILEMMA)

    with pytest.raises(ValueError, match="is not a player in this game") as raised:
        analyzer.maxmin_strategies(actor_id)

    # The same refusal as strategy_ids: one message for one mistake.
    with pytest.raises(ValueError) as expected:
        analyzer.strategy_ids(actor_id)
    assert str(raised.value) == str(expected.value)


# ---------------------------------------------------------------------------
# One snapshot
# ---------------------------------------------------------------------------


def test_the_three_analyses_read_the_snapshot_taken_at_construction():
    analyzer = analyzer_of(PRISONERS_DILEMMA)
    before = [
        analyzer.pure_nash_equilibria(),
        analyzer.maxmin_strategies("p1"),
        analyzer.pareto_optimal_profiles(),
    ]
    vector = analyzer.payoff_vector({"p1": "D", "p2": "D"})

    # Edited in place after construction: DD would now be the best for p1.
    vector.payoffs["p1"].metadata["comparison_values"] = [100.0]

    assert [
        analyzer.pure_nash_equilibria(),
        analyzer.maxmin_strategies("p1"),
        analyzer.pareto_optimal_profiles(),
    ] == before
