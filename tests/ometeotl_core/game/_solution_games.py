"""Games with known answers for Nash, maxmin and Pareto (PLAN 1.4.4).

They complete the textbook games of ``_dominance_games`` (prisoner's dilemma,
matching pennies, coordination, three players), whose answers are checked by
hand in the tests.
"""

from tests.ometeotl_core.game._dominance_games import Spec, build_game, make_frame

# p1 is indifferent between T and B against L (and against R): both (T, L) and
# (B, L) stay equilibria, because a tie is not a strictly preferred deviation.
# p2 prefers L whatever p1 does, so no profile with R is an equilibrium.
TIE_DEVIATION = Spec(
    ids={"p1": ["T", "B"], "p2": ["L", "R"]},
    values={
        ("T", "L"): (2, 1),
        ("T", "R"): (0, 0),
        ("B", "L"): (2, 1),
        ("B", "R"): (0, 0),
    },
)

# Three players who all gain by choosing alike: everybody gets 2 when all pick
# "a", 1 when all pick "b" and 0 otherwise. A lone odd player deviates to match
# the other two, so the equilibria are exactly the two uniform profiles.
THREE_PLAYER_COORDINATION = Spec(
    ids={"p1": ["a", "b"], "p2": ["a", "b"], "p3": ["a", "b"]},
    values={
        (x, y, z): (
            ((2, 2, 2) if x == y == z == "a" else (1, 1, 1))
            if x == y == z
            else (0, 0, 0)
        )
        for x in "ab"
        for y in "ab"
        for z in "ab"
    },
)

# Stag hunt: two equilibria, one of them Pareto-optimal, the safe one maxmin.
STAG_HUNT = Spec(
    ids={"hunter": ["stag", "hare"], "mate": ["stag", "hare"]},
    values={
        ("stag", "stag"): (4, 4),
        ("stag", "hare"): (0, 3),
        ("hare", "stag"): (3, 0),
        ("hare", "hare"): (2, 2),
    },
)


def tied_zero_game():
    """p1 has a (payoff 0.0) and b (payoff -0.0) against the only strategy of p2."""
    ids = {"p1": ["a", "b"], "p2": ["u"]}
    zeros = {"a": 0.0, "b": -0.0}

    def payoff_of(choice):
        return {
            "p1": make_frame(zeros[choice["p1"]], "p1"),
            "p2": make_frame(1.0, "p2"),
        }

    return build_game(ids, payoff_of)


def comparison_values_game():
    """The value is a decoy: the ``comparison_values`` metadata decides.

    p1 holds (value, comparison values) a: (9, 1), b: (0, 2) against u, and the
    reverse against v. p2 has one strategy. Ranked on the metadata, b is best
    against u and a is best against v.
    """
    table = {("a", "u"): (9.0, 1.0), ("b", "u"): (0.0, 2.0)}
    table.update({("a", "v"): (0.0, 2.0), ("b", "v"): (9.0, 1.0)})
    ids = {"p1": ["a", "b"], "p2": ["u", "v"]}

    def payoff_of(choice):
        value, decided = table[(choice["p1"], choice["p2"])]
        return {
            "p1": make_frame(value, "p1", metadata={"comparison_values": [decided]}),
            "p2": make_frame(1.0, "p2"),
        }

    return build_game(ids, payoff_of)
