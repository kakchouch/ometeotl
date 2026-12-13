"""Games with known answers and builders shared by the dominance tests (PLAN 1.4.3).

Games are hand-built from a ``Spec`` (strategy ids per player, one tuple of
payoffs per profile) so that every expected answer is a textbook answer or can
be checked by hand.
"""

import itertools
import random
from typing import NamedTuple

from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.game_state import PlayerProfile
from ometeotl_core.game.normal_form import NormalFormGame, PayoffVector
from ometeotl_core.game.utility import WeightedSumUtility
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.utility import UtilityFrame

# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


class Spec(NamedTuple):
    """Strategy ids per player (dict order = player order) and scalar payoffs.

    ``values`` maps a tuple of strategy ids, in the order of ``ids``, to the
    payoff of each player, in the same order.
    """

    ids: dict
    values: dict


def make_frame(value, actor_id, labels=(), metadata=None) -> UtilityFrame:
    return UtilityFrame(
        value=value,
        framework_id=f"fw-{actor_id}",
        criteria_labels=list(labels),
        metadata=dict(metadata or {}),
    )


def _player(actor_id: str, strategy_ids) -> PlayerProfile:
    """A player with one bare strategy per id (no strategy tree is needed)."""
    bare = [
        Strategy(id=sid, actor_id=actor_id, root_node_id="r") for sid in strategy_ids
    ]
    scale = WeightedSumUtility(framework_id=f"fw-{actor_id}", metric_weights={"g": 1.0})
    return PlayerProfile(
        actor=Actor(id=actor_id), strategies=bare, utility_function=scale
    )


def build_game(ids, payoff_of, vector_order=None) -> NormalFormGame:
    """Build a game; ``payoff_of(choice)`` gives the frames of a profile.

    ``ids`` lists the strategy ids of each player, in the order of the game.
    ``choice`` maps each actor to a strategy id; ``vector_order`` reorders the
    list of payoff vectors.
    """
    players = [
        _player(actor_id, strategy_ids) for actor_id, strategy_ids in ids.items()
    ]
    by_id = {p.actor.id: {s.id: s for s in p.strategies} for p in players}
    vectors = []
    for combo in itertools.product(*ids.values()):
        choice = dict(zip(ids, combo, strict=True))
        vectors.append(
            PayoffVector(
                profile={a: by_id[a][sid] for a, sid in choice.items()},
                payoffs=payoff_of(choice),
            )
        )
    if vector_order is not None:
        vectors = vector_order(vectors)
    return NormalFormGame(id="g", players=players, payoff_vectors=vectors)


def game_of(spec: Spec, ids=None, vector_order=None) -> NormalFormGame:
    """The game of a spec; ``ids`` may reorder its players and strategies."""
    canonical = list(spec.ids)

    def payoff_of(choice):
        row = spec.values[tuple(choice[a] for a in canonical)]
        return {a: make_frame(float(v), a) for a, v in zip(canonical, row, strict=True)}

    return build_game(spec.ids if ids is None else ids, payoff_of, vector_order)


def analyzer_of(spec: Spec) -> NormalFormAnalyzer:
    return NormalFormAnalyzer(game_of(spec))


def strict_result(spec: Spec):
    return analyzer_of(spec).iterated_elimination()


def weak_result(spec: Spec):
    return analyzer_of(spec).iterated_elimination(weak=True)


def record_of(result):
    """The eliminations of a result as (round, actor, strategy, dominators)."""
    return [
        (e.round, e.actor_id, e.strategy_id, e.dominators) for e in result.eliminations
    ]


def surviving_of(result) -> dict:
    return {actor: list(ids) for actor, ids in result.surviving.items()}


# ---------------------------------------------------------------------------
# Games with known answers
# ---------------------------------------------------------------------------

PRISONERS_DILEMMA = Spec(
    ids={"p1": ["C", "D"], "p2": ["C", "D"]},
    values={
        ("C", "C"): (3, 3),
        ("C", "D"): (0, 5),
        ("D", "C"): (5, 0),
        ("D", "D"): (1, 1),
    },
)

# row: U, M, D; col: L, C, R. R strictly dominates C; then U dominates M and D;
# then L dominates R. Nothing is weakly dominated that is not strictly so.
TEXTBOOK = Spec(
    ids={"row": ["U", "M", "D"], "col": ["L", "C", "R"]},
    values={
        ("U", "L"): (4, 3),
        ("U", "C"): (5, 1),
        ("U", "R"): (6, 2),
        ("M", "L"): (2, 1),
        ("M", "C"): (8, 4),
        ("M", "R"): (3, 6),
        ("D", "L"): (3, 0),
        ("D", "C"): (9, 6),
        ("D", "R"): (2, 8),
    },
)

# T weakly dominates B (better against L, tied against R); L weakly dominates R
# (better against B, tied against T). No strict dominance at all.
WEAK_ONLY = Spec(
    ids={"p1": ["T", "B"], "p2": ["L", "R"]},
    values={
        ("T", "L"): (1, 0),
        ("T", "R"): (0, 0),
        ("B", "L"): (0, 1),
        ("B", "R"): (0, 0),
    },
)

# a and b are the same strategy for p1 (identical payoffs against everything).
EQUIVALENT = Spec(
    ids={"p1": ["a", "b"], "p2": ["u", "v"]},
    values={
        ("a", "u"): (1, 2),
        ("a", "v"): (0, 1),
        ("b", "u"): (1, 0),
        ("b", "v"): (0, 1),
    },
)

MATCHING_PENNIES = Spec(
    ids={"p1": ["T", "H"], "p2": ["T", "H"]},
    values={
        ("H", "H"): (1, -1),
        ("H", "T"): (-1, 1),
        ("T", "H"): (-1, 1),
        ("T", "T"): (1, -1),
    },
)

COORDINATION = Spec(
    ids={"p1": ["A", "B"], "p2": ["A", "B"]},
    values={
        ("A", "A"): (2, 2),
        ("A", "B"): (0, 0),
        ("B", "A"): (0, 0),
        ("B", "B"): (1, 1),
    },
)

# c beats b beats a, whatever p2 does; p2 is indifferent. Not in alphabetical order.
SEVERAL_DOMINATORS = Spec(
    ids={"p1": ["c", "a", "b"], "p2": ["u", "v"]},
    values={(s, o): (n, 0) for n, s in enumerate("abc") for o in "uv"},
)

ONE_PLAYER = Spec(
    ids={"solo": ["s0", "s1", "s2"]},
    values={("s0",): (1,), ("s1",): (2,), ("s2",): (2,)},
)


def _three_player_values() -> dict:
    """r is dominated for p3; then b for p1; then y for p2: three rounds."""
    values = {}
    for a1, a2, a3 in itertools.product("ab", "xy", "lr"):
        u3 = 2 if a3 == "l" else 1
        u1 = (3 if a1 == "a" else 2) if a3 == "l" else (0 if a1 == "a" else 1)
        u2 = (
            (5 if a2 == "x" else 4)
            if (a1, a3) == ("a", "l")
            else (0 if a2 == "x" else 1)
        )
        values[(a1, a2, a3)] = (u1, u2, u3)
    return values


THREE_PLAYERS = Spec(
    ids={"p1": ["a", "b"], "p2": ["x", "y"], "p3": ["l", "r"]},
    values=_three_player_values(),
)

ALL_SPECS = {
    "prisoners dilemma": PRISONERS_DILEMMA,
    "textbook": TEXTBOOK,
    "weak only": WEAK_ONLY,
    "equivalent": EQUIVALENT,
    "matching pennies": MATCHING_PENNIES,
    "coordination": COORDINATION,
    "several dominators": SEVERAL_DOMINATORS,
    "one player": ONE_PLAYER,
    "three players": THREE_PLAYERS,
}


def lexicographic_game(vector_order=None) -> NormalFormGame:
    """p1 compares (profit, risk), p2 (gain, cost): the second criterion decides."""
    table = {
        ("x", "u"): ([1, 5], [1, 1]),
        ("x", "v"): ([2, 0], [1, 0]),
        ("y", "u"): ([1, 3], [0, 0]),
        ("y", "v"): ([2, -1], [5, 5]),
        ("w", "u"): ([0, 100], [1, 1]),
        ("w", "v"): ([1, 100], [1, 1]),
    }
    labels = {"p1": ("profit", "risk"), "p2": ("gain", "cost")}

    def payoff_of(choice):
        row = table[(choice["p1"], choice["p2"])]
        return {
            a: make_frame([float(v) for v in values], a, labels[a])
            for a, values in zip(("p1", "p2"), row, strict=True)
        }

    ids = {"p1": ["x", "y", "w"], "p2": ["u", "v"]}
    return build_game(ids, payoff_of, vector_order)


def random_game(seed: int) -> NormalFormGame:
    """Small seeded games full of ties: scalars, vectors or comparison values."""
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


def big_game(payoff) -> NormalFormGame:
    """Four players, six strategies each: 1296 profiles."""
    ids = {f"a{i}": [f"s{j}" for j in range(6)] for i in range(4)}

    def payoff_of(choice):
        picks = [int(choice[a][1:]) for a in ids]
        return {a: make_frame(float(payoff(i, picks)), a) for i, a in enumerate(ids)}

    return build_game(ids, payoff_of)


def export_of(exportable):
    """Return ``exportable.to_dict()``: an export requested from a test helper."""
    return exportable.to_dict()
