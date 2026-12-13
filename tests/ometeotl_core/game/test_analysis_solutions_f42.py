"""F-42, reference checks and cost of Nash, maxmin and Pareto (PLAN 1.4.4).

The same game gives the same answers whatever the order of its strategies, of
its payoff vectors and (listed in the new order) of its players. The ``_ref_*``
functions are independent, slow implementations on frames and ``compare_frames``,
against which the fast code is compared on seeded random games full of ties.
"""

import itertools
import json
import random

import pytest

from ometeotl_core.game import solutions
from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.utility import (
    _compare_vectors,
    _finite_comparison_vector,
    compare_frames,
)
from tests.ometeotl_core.game._dominance_games import (
    ALL_SPECS,
    Spec,
    big_game,
    game_of,
    lexicographic_game,
    random_game,
)
from tests.ometeotl_core.game._solution_games import (
    STAG_HUNT,
    THREE_PLAYER_COORDINATION,
    TIE_DEVIATION,
    tied_zero_game,
)

# ---------------------------------------------------------------------------
# F-42: the order of the input does not matter
# ---------------------------------------------------------------------------

VECTOR_ORDERS = {
    "as given": lambda vectors: vectors,
    "reversed": lambda vectors: vectors[::-1],
    "rotated": lambda vectors: vectors[3:] + vectors[:3],
    "shuffled": lambda vectors: random.Random(7).sample(vectors, len(vectors)),
}

SPECS = {
    **{
        name: ALL_SPECS[name]
        for name in (
            "prisoners dilemma",
            "textbook",
            "matching pennies",
            "coordination",
            "three players",
        )
    },
    "stag hunt": STAG_HUNT,
    "tie deviation": TIE_DEVIATION,
    "three player coordination": THREE_PLAYER_COORDINATION,
}


def _data(game) -> dict:
    """Every answer of a game, as plain data (maxmin per actor)."""
    analyzer = NormalFormAnalyzer(game)
    return {
        "nash": analyzer.pure_nash_equilibria().to_dict(),
        "pareto": analyzer.pareto_optimal_profiles().to_dict(),
        "maxmin": {
            a: analyzer.maxmin_strategies(a).to_dict() for a in analyzer.player_ids
        },
    }


def _text(data) -> str:
    return json.dumps(data)


def _relist(profiles, order) -> list:
    """Profiles ``{actor: strategy}`` re-keyed in a new player order, re-sorted."""
    keyed = [{a: p[a] for a in order if a in p} for p in profiles]
    return sorted(keyed, key=lambda p: tuple(p.values()))


def _in_player_order(spec: Spec, order) -> dict:
    """The answers of ``spec`` re-listed for its players in a new order."""
    base = _data(game_of(spec))
    maxmin = {}
    for actor in order:
        item = base["maxmin"][actor]
        opponents = [a for a in order if a != actor]
        maxmin[actor] = {
            **item,
            "opponent_ids": opponents,
            "strategies": [
                {**s, "worst_against": _relist(s["worst_against"], opponents)}
                for s in item["strategies"]
            ],
        }
    return {
        "nash": {
            "player_ids": list(order),
            "equilibria": _relist(base["nash"]["equilibria"], order),
        },
        "pareto": {
            "player_ids": list(order),
            "optimal_profiles": _relist(base["pareto"]["optimal_profiles"], order),
        },
        "maxmin": maxmin,
    }


@pytest.mark.parametrize("spec", SPECS.values(), ids=SPECS)
def test_the_answers_do_not_depend_on_the_order_of_the_strategies(spec):
    expected = _text(_data(game_of(spec)))
    orders = itertools.product(*(itertools.permutations(v) for v in spec.ids.values()))
    for chosen in orders:
        ids = {a: list(order) for a, order in zip(spec.ids, chosen, strict=True)}
        assert _text(_data(game_of(spec, ids=ids))) == expected


@pytest.mark.parametrize("spec", SPECS.values(), ids=SPECS)
@pytest.mark.parametrize("order", VECTOR_ORDERS.values(), ids=VECTOR_ORDERS)
def test_the_answers_do_not_depend_on_the_order_of_the_payoff_vectors(spec, order):
    expected = _text(_data(game_of(spec)))
    assert _text(_data(game_of(spec, vector_order=order))) == expected


@pytest.mark.parametrize("spec", SPECS.values(), ids=SPECS)
def test_a_permutation_of_the_players_re_lists_the_same_answers(spec):
    for players in itertools.permutations(spec.ids):
        permuted = _data(game_of(spec, ids={a: spec.ids[a] for a in players}))
        assert _text(permuted) == _text(_in_player_order(spec, players))


def test_the_lexicographic_game_is_the_same_whatever_the_order_of_its_vectors():
    expected = _text(_data(lexicographic_game()))
    for order in VECTOR_ORDERS.values():
        assert _text(_data(lexicographic_game(vector_order=order))) == expected


def test_the_level_does_not_depend_on_which_zero_the_matrix_held_first():
    """0.0 and -0.0 are one level; the report must not follow the payoff order."""
    for order in VECTOR_ORDERS.values():
        game = tied_zero_game()
        game.payoff_vectors[:] = order(list(game.payoff_vectors))
        result = NormalFormAnalyzer(game).maxmin_strategies("p1")
        assert json.dumps(result.to_dict()) == json.dumps(
            NormalFormAnalyzer(tied_zero_game()).maxmin_strategies("p1").to_dict()
        )
        assert repr(result.security_level) == "(0.0,)"


# ---------------------------------------------------------------------------
# Slow references on frames, against the fast code
# ---------------------------------------------------------------------------


def _profiles(analyzer):
    """Every profile as a tuple of strategy ids, canonical order."""
    return list(
        itertools.product(
            *(sorted(analyzer.strategy_ids(a)) for a in analyzer.player_ids)
        )
    )


def _frame(analyzer, choice, actor):
    return analyzer.payoff_vector(choice).payoffs[actor]


def _ref_nash(game) -> list:
    analyzer = NormalFormAnalyzer(game)
    players = analyzer.player_ids
    found = []
    for combo in _profiles(analyzer):
        choice = dict(zip(players, combo, strict=True))
        strict_gain = any(
            compare_frames(
                _frame(analyzer, {**choice, actor: other}, actor),
                _frame(analyzer, choice, actor),
            )
            > 0
            for actor in players
            for other in analyzer.strategy_ids(actor)
        )
        if not strict_gain:
            found.append(combo)
    return found


def _ref_maxmin(game, actor):
    """Per strategy: (worst frame, opponent profiles attaining it); then the best."""
    analyzer = NormalFormAnalyzer(game)
    players = analyzer.player_ids
    others = [p for p in players if p != actor]
    opponents = list(
        itertools.product(*(sorted(analyzer.strategy_ids(o)) for o in others))
    )
    worst = {}
    for strategy in sorted(analyzer.strategy_ids(actor)):
        frames = [
            _frame(
                analyzer, {**dict(zip(others, o, strict=True)), actor: strategy}, actor
            )
            for o in opponents
        ]
        low = frames[0]
        for frame in frames:
            if compare_frames(frame, low) < 0:
                low = frame
        worst[strategy] = (
            low,
            [
                o
                for o, f in zip(opponents, frames, strict=True)
                if compare_frames(f, low) == 0
            ],
        )
    best = next(iter(worst.values()))[0]
    for low, _ in worst.values():
        if compare_frames(low, best) > 0:
            best = low
    chosen = [s for s, (low, _) in worst.items() if compare_frames(low, best) == 0]
    return best, chosen, worst


def _ref_pareto(game) -> list:
    analyzer = NormalFormAnalyzer(game)
    players = analyzer.player_ids
    profiles = _profiles(analyzer)
    frames = {
        combo: [
            _frame(analyzer, dict(zip(players, combo, strict=True)), a) for a in players
        ]
        for combo in profiles
    }

    def dominates(q, p):
        orders = [
            compare_frames(x, y) for x, y in zip(frames[q], frames[p], strict=True)
        ]
        return min(orders) >= 0 and max(orders) > 0

    return [p for p in profiles if not any(dominates(q, p) for q in profiles)]


def _vector(frame):
    return _finite_comparison_vector(frame, "a payoff")


RANDOM_SEEDS = range(150)


def test_nash_matches_the_reference_on_random_games():
    nonempty = 0
    for seed in RANDOM_SEEDS:
        game = random_game(seed)
        found = NormalFormAnalyzer(game).pure_nash_equilibria().equilibria
        assert list(found) == _ref_nash(game), f"seed {seed}"
        nonempty += bool(found)
    assert nonempty >= 50  # the random games do have equilibria, and some do not


def test_maxmin_matches_the_reference_on_random_games():
    for seed in RANDOM_SEEDS:
        game = random_game(seed)
        analyzer = NormalFormAnalyzer(game)
        for actor in analyzer.player_ids:
            best, chosen, worst = _ref_maxmin(game, actor)
            result = analyzer.maxmin_strategies(actor)
            where = f"seed {seed}, {actor}"
            assert result.security_level == _vector(best), where
            assert list(result.maxmin_strategies) == chosen, where
            assert [s.strategy_id for s in result.strategies] == list(worst), where
            for item in result.strategies:
                low, against = worst[item.strategy_id]
                assert item.worst_level == _vector(low), where
                assert list(item.worst_against) == against, where


def test_pareto_matches_the_reference_on_random_games():
    pruned = 0
    for seed in RANDOM_SEEDS:
        game = random_game(seed)
        found = NormalFormAnalyzer(game).pareto_optimal_profiles().optimal_profiles
        assert list(found) == _ref_pareto(game), f"seed {seed}"
        assert found, f"seed {seed}: a finite game has an optimal profile"
        pruned += len(found) < len(_profiles(NormalFormAnalyzer(game)))
    assert pruned >= 30  # some games do have dominated profiles


# ---------------------------------------------------------------------------
# Theorems and consistency with the other analyses
# ---------------------------------------------------------------------------


def test_every_equilibrium_survives_iterated_strict_elimination():
    """A known theorem: a strictly dominated strategy is never a best response."""
    checked = 0
    for seed in RANDOM_SEEDS:
        analyzer = NormalFormAnalyzer(random_game(seed))
        survivors = analyzer.iterated_elimination().surviving
        for profile in analyzer.pure_nash_equilibria().equilibria:
            checked += 1
            for actor, strategy in zip(analyzer.player_ids, profile, strict=True):
                assert strategy in survivors[actor], f"seed {seed}"
    assert checked >= 50


def test_each_equilibrium_strategy_is_a_top_tied_best_response():
    for seed in RANDOM_SEEDS:
        game = random_game(seed)
        analyzer = NormalFormAnalyzer(game)
        strategies = {p.actor.id: {s.id: s for s in p.strategies} for p in game.players}
        for profile in analyzer.pure_nash_equilibria().equilibria:
            choice = dict(zip(analyzer.player_ids, profile, strict=True))
            for actor in analyzer.player_ids:
                opponents = {
                    o: strategies[o][s] for o, s in choice.items() if o != actor
                }
                response = analyzer.best_response(actor, opponents)
                top = [
                    s.id
                    for s, utility in response.all_responses
                    if compare_frames(utility, response.best_utility) == 0
                ]
                assert choice[actor] in top, f"seed {seed}"


def test_a_profile_that_is_not_an_equilibrium_has_a_strict_deviation():
    """The converse: outside the answer, some player strictly gains by moving."""
    for seed in range(60):
        game = random_game(seed)
        analyzer = NormalFormAnalyzer(game)
        found = set(analyzer.pure_nash_equilibria().equilibria)
        for combo in _profiles(analyzer):
            if combo in found:
                continue
            choice = dict(zip(analyzer.player_ids, combo, strict=True))
            assert any(
                compare_frames(
                    _frame(analyzer, {**choice, a: s}, a), _frame(analyzer, choice, a)
                )
                > 0
                for a in analyzer.player_ids
                for s in analyzer.strategy_ids(a)
            ), f"seed {seed}"


def test_maxmin_with_no_opponent_is_the_best_response_set():
    checked = 0
    for seed in RANDOM_SEEDS:
        game = random_game(seed)
        if len(game.players) != 1:
            continue
        analyzer = NormalFormAnalyzer(game)
        actor = analyzer.player_ids[0]
        assert analyzer.maxmin_strategies(actor).maxmin_strategies == tuple(
            s[0] for s in analyzer.pure_nash_equilibria().equilibria
        )
        checked += 1
    # Guard: the test asserts nothing if random_game stops making 1-player games.
    assert checked >= 20


# ---------------------------------------------------------------------------
# Cost: counted, never timed
# ---------------------------------------------------------------------------


def _encoded(i, picks):
    """Player i's payoff: its own pick is the most significant digit.

    All 1296 payoffs of a player are distinct. Every player prefers a higher own
    pick whatever the others do, so the one equilibrium (s5 for all) also
    dominates every other profile.
    """
    return sum(pick * 6 ** ((3 - (j - i) % 4)) for j, pick in enumerate(picks))


PROFILES = 6**4


def _count_vector_comparisons(monkeypatch):
    calls = []

    def counting(a, b):
        calls.append(None)
        return _compare_vectors(a, b)

    monkeypatch.setattr(solutions, "_compare_vectors", counting)
    return calls


def test_the_three_analyses_of_a_1296_profile_game_sort_each_player_once(monkeypatch):
    analyzer = NormalFormAnalyzer(big_game(_encoded))
    calls = _count_vector_comparisons(monkeypatch)

    nash = analyzer.pure_nash_equilibria()
    after_nash = len(calls)
    pareto = analyzer.pareto_optimal_profiles()
    after_pareto = len(calls) - after_nash
    maxmin = analyzer.maxmin_strategies("a0")
    after_maxmin = len(calls) - after_nash - after_pareto

    assert nash.equilibria == ((("s5",) * 4),)
    assert pareto.optimal_profiles == ((("s5",) * 4),)
    assert maxmin.maxmin_strategies == ("s5",)
    # A sort of d distinct vectors costs about d * log2(d); P * P would be 1.7M.
    per_player = PROFILES * 11
    assert after_nash <= 4 * per_player
    # Each player is ranked once per analyzer: the later analyses reuse it.
    assert after_pareto == 0
    assert after_maxmin == 0
    assert after_nash < PROFILES**2 // 20


def test_pareto_tests_each_profile_against_the_front_only(monkeypatch):
    analyzer = NormalFormAnalyzer(big_game(_encoded))
    tests = []
    original = solutions._pareto_dominates  # pylint: disable=protected-access

    def counting(better, worse):
        tests.append(None)
        return original(better, worse)

    monkeypatch.setattr(solutions, "_pareto_dominates", counting)

    result = analyzer.pareto_optimal_profiles()

    assert len(result.optimal_profiles) == 1
    # One front member (the all-s5 profile): one test per other profile.
    assert len(tests) == PROFILES - 1


def test_a_game_of_equal_outcomes_is_one_front_entry_whatever_its_size(monkeypatch):
    """1296 profiles with the same outcome: all optimal, and 1295 tests, not P^2."""
    analyzer = NormalFormAnalyzer(big_game(lambda i, picks: 0))
    tests = []
    original = solutions._pareto_dominates  # pylint: disable=protected-access

    def counting(better, worse):
        tests.append(None)
        return original(better, worse)

    monkeypatch.setattr(solutions, "_pareto_dominates", counting)
    calls = _count_vector_comparisons(monkeypatch)

    result = analyzer.pareto_optimal_profiles()

    assert len(result.optimal_profiles) == PROFILES
    assert len(tests) <= PROFILES
    assert len(calls) == 0  # a single distinct vector per player: nothing to sort


def test_nash_and_maxmin_of_a_game_of_ties_rank_without_comparing_every_pair(
    monkeypatch,
):
    analyzer = NormalFormAnalyzer(big_game(lambda i, picks: 0))
    calls = _count_vector_comparisons(monkeypatch)

    assert len(analyzer.pure_nash_equilibria().equilibria) == PROFILES
    result = analyzer.maxmin_strategies("a1")

    assert len(result.maxmin_strategies) == 6
    assert len(calls) == 0
