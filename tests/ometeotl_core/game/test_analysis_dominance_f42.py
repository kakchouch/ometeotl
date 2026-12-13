"""F-42 and the reference check for dominance on ``NormalFormAnalyzer`` (PLAN 1.4.3).

The same game gives the same result whatever the order of its strategies, of
its payoff vectors and (listed in the new order) of its players. ``_reference``
is an independent, slow implementation of the procedure on frames and
``compare_frames``, against which the fast one is compared on random games.
"""

import itertools
import json
import random

import pytest

from ometeotl_core.game import dominance
from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.game_state import GameState, PlayerProfile
from ometeotl_core.game.normal_form import (
    IndependentPayoffFunction,
    NormalFormGame,
)
from ometeotl_core.game.utility import (
    WeightedSumUtility,
    _compare_vectors,
    compare_frames,
)
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.projection import ProjectedPerceptionState
from ometeotl_core.model.strategies import Strategy, StrategyNode, StrategyOutcomeBranch
from tests.ometeotl_core.game._dominance_games import (
    ALL_SPECS,
    MATCHING_PENNIES,
    PRISONERS_DILEMMA,
    Spec,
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
# F-42: the order of the input does not matter
# ---------------------------------------------------------------------------

VECTOR_ORDERS = {
    "as given": lambda vectors: vectors,
    "reversed": lambda vectors: vectors[::-1],
    "rotated": lambda vectors: vectors[3:] + vectors[:3],
    "shuffled": lambda vectors: random.Random(7).sample(vectors, len(vectors)),
}


def _answers(game: NormalFormGame) -> dict:
    """Every dominance answer of a game, as canonical JSON text."""
    analyzer = NormalFormAnalyzer(game)
    return {
        "iterated": {
            weak: json.dumps(analyzer.iterated_elimination(weak=weak).to_dict())
            for weak in (False, True)
        },
        "single": {
            f"{actor}/{weak}": json.dumps(
                analyzer.dominated_strategies(actor, weak=weak).to_dict()
            )
            for actor in analyzer.player_ids
            for weak in (False, True)
        },
    }


def _in_player_order(spec: Spec, order) -> dict:
    """The answers of ``spec`` re-listed for its players in a new order."""
    base = {
        weak: json.loads(answer)
        for weak, answer in _answers(game_of(spec))["iterated"].items()
    }
    position = {actor: i for i, actor in enumerate(order)}
    return {
        weak: json.dumps(
            {
                **result,
                "eliminations": sorted(
                    result["eliminations"],
                    key=lambda e: (
                        e["round"],
                        position[e["actor_id"]],
                        e["strategy_id"],
                    ),
                ),
                "surviving": {a: result["surviving"][a] for a in order},
            }
        )
        for weak, result in base.items()
    }


F42_SPECS = {
    name: ALL_SPECS[name]
    for name in (
        "prisoners dilemma",
        "textbook",
        "weak only",
        "several dominators",
        "three players",
    )
}


@pytest.mark.parametrize("spec", F42_SPECS.values(), ids=F42_SPECS)
def test_the_result_does_not_depend_on_the_order_of_the_strategies(spec):
    expected = _answers(game_of(spec))
    orders = itertools.product(*(itertools.permutations(v) for v in spec.ids.values()))
    for chosen in orders:
        ids = {a: list(order) for a, order in zip(spec.ids, chosen, strict=True)}
        assert _answers(game_of(spec, ids=ids)) == expected


@pytest.mark.parametrize("spec", F42_SPECS.values(), ids=F42_SPECS)
@pytest.mark.parametrize("order", VECTOR_ORDERS.values(), ids=VECTOR_ORDERS)
def test_the_result_does_not_depend_on_the_order_of_the_payoff_vectors(spec, order):
    assert _answers(game_of(spec, vector_order=order)) == _answers(game_of(spec))


@pytest.mark.parametrize("spec", F42_SPECS.values(), ids=F42_SPECS)
def test_a_permutation_of_the_players_re_lists_the_same_answers(spec):
    """Same eliminations, in the order of the new players; same survivors."""
    base = _answers(game_of(spec))
    for players in itertools.permutations(spec.ids):
        permuted = _answers(game_of(spec, ids={a: spec.ids[a] for a in players}))
        assert permuted["single"] == base["single"]
        assert permuted["iterated"] == _in_player_order(spec, players)


def test_the_lexicographic_game_is_the_same_whatever_the_order_of_its_vectors():
    expected = NormalFormAnalyzer(lexicographic_game()).iterated_elimination().to_dict()
    for order in VECTOR_ORDERS.values():
        game = lexicographic_game(vector_order=order)
        assert NormalFormAnalyzer(game).iterated_elimination().to_dict() == expected


def test_survivors_are_ascending_by_id_and_players_follow_the_game():
    """The game lists the players zed, ann and the strategies T, H."""
    spec = Spec(
        ids={"zed": ["T", "H"], "ann": ["T", "H"]}, values=MATCHING_PENNIES.values
    )
    result = weak_result(spec)
    assert list(result.surviving) == ["zed", "ann"]
    assert result.surviving["zed"] == ("H", "T")
    assert list(result.to_dict()["surviving"]) == ["zed", "ann"]

    dilemma = Spec(
        ids={"zed": ["D", "C"], "ann": ["C", "D"]}, values=PRISONERS_DILEMMA.values
    )
    assert [e.actor_id for e in strict_result(dilemma).eliminations] == ["zed", "ann"]


# ---------------------------------------------------------------------------
# A slow reference on frames, against the fast procedure
# ---------------------------------------------------------------------------


def _reference(game: NormalFormGame, weak: bool):
    """The procedure of F-42 written the slow way: frames and ``compare_frames``."""
    analyzer = NormalFormAnalyzer(game)
    players = analyzer.player_ids
    alive = {a: sorted(analyzer.strategy_ids(a)) for a in players}

    def dominators(actor, strategy):
        others = [p for p in players if p != actor]
        found = []
        for rival in alive[actor]:
            if rival == strategy:
                continue
            verdicts = []
            for combo in itertools.product(*(alive[o] for o in others)):
                rest = dict(zip(others, combo, strict=True))
                better = analyzer.payoff_vector({**rest, actor: rival}).payoffs[actor]
                worse = analyzer.payoff_vector({**rest, actor: strategy}).payoffs[actor]
                verdicts.append(compare_frames(better, worse))
            if (
                (min(verdicts) >= 0 and max(verdicts) > 0)
                if weak
                else min(verdicts) > 0
            ):
                found.append(rival)
        return tuple(found)

    eliminations = []
    rounds = 0
    while True:
        removed = {
            a: {s: d for s in alive[a] if (d := dominators(a, s))} for a in players
        }
        if not any(removed.values()):
            return rounds, eliminations, alive
        rounds += 1
        for actor in players:
            eliminations += [
                (rounds, actor, s, d) for s, d in sorted(removed[actor].items())
            ]
            alive[actor] = [s for s in alive[actor] if s not in removed[actor]]


def _random_game(seed: int) -> NormalFormGame:
    """Small games full of ties: scalars, vectors or comparison values."""
    rng = random.Random(seed)
    ids = {
        f"a{i}": [f"s{j}" for j in range(rng.randint(1, 4))]
        for i in range(rng.randint(1, 3))
    }
    kind = rng.choice(["scalar", "vector", "comparison values"])
    width = {a: rng.randint(1, 3) if kind != "scalar" else 1 for a in ids}

    def frame(actor):
        numbers = [rng.choice((0.0, -0.0, 1.0, 2.0)) for _ in range(width[actor])]
        if kind == "scalar":
            return make_frame(numbers[0], actor)
        if kind == "vector":
            return make_frame(numbers, actor, [f"c{i}" for i in range(width[actor])])
        return make_frame(
            float(rng.randint(0, 9)), actor, metadata={"comparison_values": numbers}
        )

    return build_game(ids, lambda choice: {a: frame(a) for a in ids})


RANDOM_SEEDS = range(150)


@pytest.mark.parametrize("weak", [False, True])
def test_the_fast_procedure_matches_the_reference_on_random_games(weak):
    deep = 0
    for seed in RANDOM_SEEDS:
        game = _random_game(seed)
        rounds, eliminations, alive = _reference(game, weak)
        result = NormalFormAnalyzer(game).iterated_elimination(weak=weak)
        assert (result.rounds, record_of(result), surviving_of(result)) == (
            rounds,
            eliminations,
            alive,
        ), f"seed {seed}"
        deep += rounds >= 2
    assert deep >= 5  # the random games do exercise several rounds


@pytest.mark.parametrize("weak", [False, True])
def test_every_player_keeps_at_least_one_strategy(weak):
    for seed in RANDOM_SEEDS:
        game = _random_game(seed)
        result = NormalFormAnalyzer(game).iterated_elimination(weak=weak)
        assert list(result.surviving) == [p.actor.id for p in game.players], seed
        for player in game.players:
            kept = result.surviving[player.actor.id]
            assert kept, f"seed {seed}: {player.actor.id} lost every strategy"
            assert list(kept) == sorted(kept)
            assert set(kept) <= {s.id for s in player.strategies}


def test_strict_and_weak_single_steps_follow_the_reference_on_random_games():
    for seed in RANDOM_SEEDS:
        game = _random_game(seed)
        analyzer = NormalFormAnalyzer(game)
        for weak in (False, True):
            first_round = [e for e in _reference(game, weak)[1] if e[0] == 1]
            for actor in analyzer.player_ids:
                found = analyzer.dominated_strategies(actor, weak=weak).dominated
                expected = [e[1:] for e in first_round if e[1] == actor]
                assert [
                    (d.actor_id, d.strategy_id, d.dominators) for d in found
                ] == expected


@pytest.mark.parametrize("seed", range(40))
def test_the_cached_comparison_vectors_order_like_compare_frames(seed):
    """What the analyzer compares is what compare_frames compares (-0.0 included)."""
    game = _random_game(seed)
    analyzer = NormalFormAnalyzer(game)
    players = analyzer.player_ids
    comparison = analyzer._comparison  # pylint: disable=protected-access
    keys = list(comparison[players[0]])
    for actor in players:
        cached = comparison[actor]
        assert all(isinstance(v, tuple) for v in cached.values())
        for a, b in itertools.product(keys, repeat=2):
            frame_a = analyzer.payoff_vector(dict(zip(players, a, strict=True)))
            frame_b = analyzer.payoff_vector(dict(zip(players, b, strict=True)))
            frame_a, frame_b = frame_a.payoffs[actor], frame_b.payoffs[actor]
            assert _compare_vectors(cached[a], cached[b]) == compare_frames(
                frame_a, frame_b
            )


def test_compare_vectors_is_the_order_of_compare_frames():
    assert _compare_vectors((0.0,), (-0.0,)) == 0
    assert _compare_vectors((1.0, 0.0), (1.0, -0.0)) == 0
    assert _compare_vectors((1.0, 0.0), (0.0, 9.0)) == 1
    assert _compare_vectors((0.0, 9.0), (1.0, 0.0)) == -1
    with pytest.raises(ValueError, match="same length"):
        _compare_vectors((1.0,), (1.0, 2.0))


# ---------------------------------------------------------------------------
# A game the library built itself
# ---------------------------------------------------------------------------


def _terminal_strategy(strategy_id: str, actor_id: str, gain: float) -> Strategy:
    """A one-node strategy whose only outcome is a perception worth ``gain``."""
    state = ProjectedPerceptionState(
        source_perception_id="source",
        generating_action_id="act",
        perception=Perception(
            id=f"seen-{strategy_id}",
            actor_id=actor_id,
            source_id="w",
            context={"gain": gain},
        ),
    )
    outcome = StrategyOutcomeBranch(
        branch_id=f"end-{strategy_id}", child_node_id=None, projected_state=state
    )
    root = StrategyNode(
        node_id=f"root-{strategy_id}", action_id="act", outcome_branches=[outcome]
    )
    return Strategy(
        id=strategy_id, actor_id=actor_id, root_node_id=root.node_id, nodes=[root]
    )


def test_dominance_on_a_game_built_by_from_game_state():
    """With an independent payoff, each player's best strategy dominates the others."""
    gains = [[1.0, 4.0, 2.0], [3.0, 3.0]]
    players = [
        PlayerProfile(
            actor=Actor(id=f"a{n}"),
            strategies=[
                _terminal_strategy(f"a{n}-s{m}", f"a{n}", g) for m, g in enumerate(row)
            ],
            utility_function=WeightedSumUtility(
                framework_id=f"fw-a{n}", metric_weights={"gain": 1.0}
            ),
        )
        for n, row in enumerate(gains, start=1)
    ]
    state = GameState(id="gs", world_id="world-1", players=players)
    game = NormalFormGame.from_game_state(state, IndependentPayoffFunction())

    result = NormalFormAnalyzer(game).iterated_elimination()

    assert result.rounds == 1
    assert record_of(result) == [
        (1, "a1", "a1-s0", ("a1-s1", "a1-s2")),
        (1, "a1", "a1-s2", ("a1-s1",)),
    ]
    assert surviving_of(result) == {"a1": ["a1-s1"], "a2": ["a2-s0", "a2-s1"]}


# ---------------------------------------------------------------------------
# Cost
# ---------------------------------------------------------------------------


def _big_game(payoff) -> NormalFormGame:
    """Four players, six strategies each: 1296 profiles."""
    ids = {f"a{i}": [f"s{j}" for j in range(6)] for i in range(4)}

    def payoff_of(choice):
        picks = [int(choice[a][1:]) for a in ids]
        return {a: make_frame(float(payoff(i, picks)), a) for i, a in enumerate(ids)}

    return build_game(ids, payoff_of)


@pytest.mark.parametrize(
    "payoff, rounds, left",
    [
        (lambda i, picks: 0, 0, 6),  # all tied: every pair is compared on every row
        (lambda i, picks: picks[i], 1, 1),  # the highest index dominates the rest
        (lambda i, picks: min(picks[i], picks[(i + 1) % 4]), 1, 1),  # weak only
    ],
    ids=["all tied", "own index", "min of two"],
)
def test_weak_elimination_of_a_1296_profile_game_stays_within_its_cost(
    payoff, rounds, left, monkeypatch
):
    """Each examining round costs at most n * k(k-1) * k^(n-1) vector comparisons.

    Counted, not timed: a wall-clock bound fails on a loaded machine for no
    regression, while a count catches a cost that grows the wrong way.
    """
    calls = []

    def counting(a, b):
        calls.append(None)
        return _compare_vectors(a, b)

    analyzer = NormalFormAnalyzer(_big_game(payoff))
    monkeypatch.setattr(dominance, "_compare_vectors", counting)
    result = analyzer.iterated_elimination(weak=True)

    per_round = 4 * (6 * 5) * 6**3  # players * ordered pairs * opponent profiles
    # rounds that removed something, plus the last one, which removed nothing
    assert len(calls) <= (result.rounds + 1) * per_round
    assert result.rounds == rounds
    assert all(len(ids) == left for ids in result.surviving.values())
