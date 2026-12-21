"""Tests for ometeotl_core.game.analysis: NormalFormAnalyzer (F-41, F-42).

Games are built by hand (``_matrix_game``) so that a defect can be written as a
one-line edit of a valid matrix; the games the library builds itself go through
``NormalFormGame.from_game_state``.
"""

import itertools

import pytest

import ometeotl_core.game as game_package
from ometeotl_core.game.analysis import NormalFormAnalyzer
from ometeotl_core.game.best_response import BestResponseCalculator
from ometeotl_core.game.game_state import GameState, PlayerProfile
from ometeotl_core.game.normal_form import (
    IndependentPayoffFunction,
    NormalFormGame,
    PayoffVector,
)
from ometeotl_core.game.utility import WeightedSumUtility, compare_frames
from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.projection import ProjectedPerceptionState
from ometeotl_core.model.strategies import Strategy, StrategyNode, StrategyOutcomeBranch
from ometeotl_core.model.utility import UtilityFrame

# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


def _same_vector(found: PayoffVector, expected: PayoffVector) -> bool:
    """payoff_vector returns the matrix's entry with mappings of its own."""
    return (
        found is not expected
        and found.profile is not expected.profile
        and found.payoffs is not expected.payoffs
        and all(found.profile[a] is s for a, s in expected.profile.items())
        and all(found.payoffs[a] is f for a, f in expected.payoffs.items())
        and found.profile.keys() == expected.profile.keys()
        and found.payoffs.keys() == expected.payoffs.keys()
    )


def _bare(actor_id: str, strategy_id: str) -> Strategy:
    """A strategy without a tree: enough for a hand-built payoff matrix."""
    return Strategy(id=strategy_id, actor_id=actor_id, root_node_id="root")


def _make_player(actor_id: str, strategies: list[Strategy]) -> PlayerProfile:
    utility = WeightedSumUtility(
        framework_id=f"fw-{actor_id}", metric_weights={"gain": 1.0}
    )
    return PlayerProfile(
        actor=Actor(id=actor_id), strategies=strategies, utility_function=utility
    )


def _make_terminal_strategy(strategy_id: str, actor_id: str, gain: float) -> Strategy:
    """A one-node strategy ending in a perception worth ``gain``."""
    action = Action(
        id=f"action-{strategy_id}",
        actor_id=actor_id,
        world_id="world-1",
        space_id="space-1",
        action_type="test",
    )
    perception = Perception(
        id=f"p-{strategy_id}",
        actor_id=actor_id,
        source_id="world-1",
        context={"gain": gain},
    )
    projected = ProjectedPerceptionState(
        source_perception_id="p-source",
        generating_action_id=action.id,
        perception=perception,
    )
    branch = StrategyOutcomeBranch(
        branch_id=f"{strategy_id}:terminal",
        child_node_id=None,
        projected_state=projected,
    )
    node = StrategyNode(
        node_id=f"node-{strategy_id}", action_id=action.id, outcome_branches=[branch]
    )
    return Strategy(
        id=strategy_id, actor_id=actor_id, root_node_id=node.node_id, nodes=[node]
    )


def _scalar(value: float, actor_id: str) -> UtilityFrame:
    return UtilityFrame(value=float(value), framework_id=f"fw-{actor_id}")


def _frame(value, framework: str = "fw", labels=()) -> UtilityFrame:
    return UtilityFrame(
        value=value, framework_id=framework, criteria_labels=list(labels)
    )


def _corrupted_after_construction(frame: UtilityFrame, value) -> UtilityFrame:
    """*frame* with *value* written after construction.

    Construction refuses this value: only a later write can produce it. The
    game layer must still refuse it, and does so on purpose, not as a
    duplicate: ``value`` can be reassigned or its list edited in place, and
    ``metadata["comparison_values"]``, which wins over ``value`` for the
    comparison, is free-form metadata no construction checks.
    """
    frame.value = value
    return frame


def _corrupted_frame(value, framework: str = "fw", labels=()) -> UtilityFrame:
    """A valid frame of the same shape, then *value* written over it (see
    ``_corrupted_after_construction``)."""
    shape = [0.0] * len(value) if isinstance(value, list) else 0.0
    return _corrupted_after_construction(_frame(shape, framework, labels), value)


def _matrix_game(strategy_ids, payoffs, game_id: str = "matrix") -> NormalFormGame:
    """Build a game from the strategy ids of each actor and a frame per player.

    ``payoffs`` maps a tuple of strategy ids (in player order) to the frames of
    the players, in player order. The vectors come in Cartesian-product order of
    ``strategy_ids``.
    """
    players = [
        _make_player(actor_id, [_bare(actor_id, sid) for sid in ids])
        for actor_id, ids in strategy_ids.items()
    ]
    by_id = {p.actor.id: {s.id: s for s in p.strategies} for p in players}
    vectors = []
    for combo in itertools.product(*strategy_ids.values()):
        profile = {
            actor_id: by_id[actor_id][sid]
            for actor_id, sid in zip(strategy_ids, combo, strict=True)
        }
        frames = dict(zip(strategy_ids, payoffs[combo], strict=True))
        vectors.append(PayoffVector(profile=profile, payoffs=frames))
    return NormalFormGame(id=game_id, players=players, payoff_vectors=vectors)


def _scalar_matrix_game(strategy_ids, values) -> NormalFormGame:
    """Same as ``_matrix_game`` with one scalar per player: ``values[combo]``."""
    return _matrix_game(
        strategy_ids,
        {
            combo: [_scalar(v, a) for v, a in zip(vals, strategy_ids, strict=True)]
            for combo, vals in values.items()
        },
    )


def _formula_values(ids, formula):
    """Map each profile of the canonical ``ids`` to ``formula(*strategy indices)``."""
    return {
        combo: formula(*(ids[a].index(s) for a, s in zip(ids, combo, strict=True)))
        for combo in itertools.product(*ids.values())
    }


def _redo(game: NormalFormGame, vectors) -> NormalFormGame:
    """The same players with another list of payoff vectors."""
    return NormalFormGame(id="defective", players=game.players, payoff_vectors=vectors)


def _clone(vector: PayoffVector) -> PayoffVector:
    return PayoffVector(profile=dict(vector.profile), payoffs=dict(vector.payoffs))


def _replace(game: NormalFormGame, position: int, vector) -> NormalFormGame:
    vectors = list(game.payoff_vectors)
    vectors[position] = vector
    return _redo(game, vectors)


def _solo_game(frames) -> NormalFormGame:
    """One player a1 whose strategy s<i> is worth ``frames[i]``."""
    ids = {"a1": [f"s{i}" for i in range(len(frames))]}
    return _matrix_game(
        ids, {(sid,): (frame,) for sid, frame in zip(ids["a1"], frames, strict=True)}
    )


def _refuse(game: NormalFormGame, *needles: str) -> str:
    """Assert the analyzer refuses ``game``; the message contains each needle."""
    with pytest.raises(ValueError) as info:
        NormalFormAnalyzer(game)
    message = str(info.value)
    for needle in needles:
        assert needle in message, message
    return message


def _opponent_profiles(game: NormalFormGame, actor_id: str):
    others = [p for p in game.players if p.actor.id != actor_id]
    for combo in itertools.product(*(p.strategies for p in others)):
        yield {p.actor.id: s for p, s in zip(others, combo, strict=True)}


def _strategy_orders(ids):
    """Every way to order each player's strategy list."""
    for orders in itertools.product(*(itertools.permutations(v) for v in ids.values())):
        yield {a: list(order) for a, order in zip(ids, orders, strict=True)}


# A 2x2 game with ties: a1 is indifferent against v, a2 against y.
TIE_IDS = {"a1": ["x", "y"], "a2": ["u", "v"]}
TIE_VALUES = {
    ("x", "u"): (3, 3),
    ("x", "v"): (2, 5),
    ("y", "u"): (5, 1),
    ("y", "v"): (2, 1),
}

# A 3x3 game, with ties for both players.
GRID_IDS = {"a1": ["r1", "r2", "r3"], "a2": ["c1", "c2", "c3"]}
# A 2x3x2 game, with ties.
THREE_IDS = {"a1": ["p", "q"], "a2": ["m", "n", "o"], "a3": ["s", "t"]}
# Lexicographic: a1 compares two criteria, a2 three, in other frameworks.
LEX_IDS = {"a1": ["a", "b", "c"], "a2": ["u", "v"]}


def _tie_game(ids=None) -> NormalFormGame:
    ids = TIE_IDS if ids is None else ids
    return _scalar_matrix_game(ids, TIE_VALUES)


def _grid_game(ids=None) -> NormalFormGame:
    ids = GRID_IDS if ids is None else ids
    values = _formula_values(GRID_IDS, lambda i, j: ((i * j) % 3, (i + j * j) % 3))
    return _scalar_matrix_game(ids, values)


def _three_player_game(ids=None) -> NormalFormGame:
    ids = THREE_IDS if ids is None else ids
    values = _formula_values(
        THREE_IDS,
        lambda i, j, k: ((i + j * k) % 3, (j + i) % 2, (k * (i + 1) + j) % 3),
    )
    return _scalar_matrix_game(ids, values)


def _lexicographic_game(ids=None) -> NormalFormGame:
    ids = LEX_IDS if ids is None else ids

    def frames(i, j):
        return (
            _frame([i % 2, (i * j) % 3], "fw-a1", ["profit", "risk"]),
            _frame(
                [(j + i) % 2, (i + 2 * j) % 3, 1], "fw-a2", ["gain", "cost", "time"]
            ),
        )

    canonical = _formula_values(LEX_IDS, frames)
    return _matrix_game(ids, canonical)


def _game_state(gains) -> GameState:
    """One player per entry of ``gains``: a strategy per gain, built from a state."""
    players = [
        _make_player(
            f"a{n}",
            [
                _make_terminal_strategy(f"a{n}-s{m}", f"a{n}", g)
                for m, g in enumerate(row)
            ],
        )
        for n, row in enumerate(gains, start=1)
    ]
    return GameState(id="gs", world_id="world-1", players=players)


# ---------------------------------------------------------------------------
# Public surface and accepted games
# ---------------------------------------------------------------------------


def test_is_exported_from_the_game_package():
    """The analyzer is part of the public game API."""
    assert game_package.NormalFormAnalyzer is NormalFormAnalyzer
    assert "NormalFormAnalyzer" in game_package.__all__


@pytest.mark.parametrize(
    "gains",
    [
        [[1.0, 4.0, 2.0]],
        [[3.0, 5.0], [3.0, 5.0]],
        [[1.0, 2.0], [3.0, 1.0, 2.0], [2.0, 2.0]],
    ],
    ids=["1 player", "2 players", "3 players"],
)
def test_accepts_a_game_built_by_from_game_state(gains):
    """A game the library builds is complete: it is accepted and fully indexed."""
    game_state = _game_state(gains)
    game = NormalFormGame.from_game_state(game_state, IndependentPayoffFunction())

    analyzer = NormalFormAnalyzer(game)

    assert analyzer.player_ids == [p.actor.id for p in game_state.players]
    ids = [analyzer.strategy_ids(a) for a in analyzer.player_ids]
    assert ids == [[s.id for s in p.strategies] for p in game_state.players]
    combos = list(itertools.product(*ids))
    assert len(combos) == len(game.payoff_vectors)
    for combo, vector in zip(combos, game.payoff_vectors, strict=True):
        choice = dict(zip(analyzer.player_ids, combo, strict=True))
        assert _same_vector(analyzer.payoff_vector(choice), vector)


def test_the_order_of_the_payoff_vectors_does_not_matter():
    """The index is built from the profiles, not from the list order."""
    game = _grid_game()
    reordered = _redo(game, list(reversed(game.payoff_vectors)))

    expected = _best_responses(NormalFormAnalyzer(game), game)
    assert _best_responses(NormalFormAnalyzer(reordered), reordered) == expected


# ---------------------------------------------------------------------------
# Refusals: strategies of a player
# ---------------------------------------------------------------------------


def test_refuses_a_repeated_strategy_id_within_a_player():
    """A player listing one id twice makes two profiles indistinguishable."""
    game = _tie_game({"a1": ["x", "x"], "a2": ["u", "v"]})

    _refuse(game, "Player 'a1'", "'x'", "more than once")


def test_the_same_strategy_id_in_two_players_is_fine():
    """Strategy ids only have to be unique within one player."""
    ids = {"a1": ["go", "stop"], "a2": ["go", "stop"]}
    values = {combo: (1, 2) for combo in itertools.product(*ids.values())}

    NormalFormAnalyzer(_scalar_matrix_game(ids, values))


def test_refuses_a_player_left_without_strategy():
    """A player emptied after the game was built has no profile to analyse."""
    game = _tie_game()
    game.players[1].strategies.clear()

    _refuse(game, "Player 'a2'", "no strategy")


def test_refuses_players_changed_after_the_game_was_built():
    """The distinct, non-empty players that the game checked once are rechecked."""
    game = _tie_game()
    game.players.append(game.players[0])
    _refuse(game, "distinct actor ids")

    game.players.clear()
    _refuse(game, "at least one player")


# ---------------------------------------------------------------------------
# Refusals: the profiles of the matrix
# ---------------------------------------------------------------------------


def test_refuses_a_missing_profile_and_names_it():
    """A hole in the matrix is reported with the first profile that lacks."""
    game = _tie_game()

    _refuse(
        _redo(game, game.payoff_vectors[:-1]),
        "Missing profile",
        "1 of the 4",
        "{'a1': 'y', 'a2': 'v'}",
    )


def test_a_missing_profile_reports_how_many_and_the_first_in_product_order():
    """Several holes: the count, and the first absent profile in canonical order."""
    game = _tie_game()

    _refuse(
        _redo(game, game.payoff_vectors[2:]),
        "2 of the 4",
        "{'a1': 'x', 'a2': 'u'}",
    )
    _refuse(_redo(game, []), "4 of the 4", "{'a1': 'x', 'a2': 'u'}")


def test_refuses_a_duplicated_profile_and_names_it():
    """The same profile twice: which payoff would be the right one?"""
    game = _tie_game()
    vectors = list(game.payoff_vectors)

    _refuse(
        _redo(game, vectors + [vectors[0]]),
        "Duplicated profile",
        "payoff_vectors[4]",
        "{'a1': 'x', 'a2': 'u'}",
    )


def test_a_duplicate_is_refused_even_when_the_count_is_right():
    """Four vectors for four profiles is not enough: one profile appears twice."""
    game = _tie_game()
    vectors = list(game.payoff_vectors)

    _refuse(
        _redo(game, vectors[:3] + [vectors[0]]),
        "Duplicated profile",
        "payoff_vectors[3]",
    )


def test_refuses_a_profile_with_an_unknown_strategy():
    """A strategy that is not one of the player's strategies, by id."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[1])
    bad.profile["a2"] = _bare("a2", "ghost")

    _refuse(_replace(game, 1, bad), "payoff_vectors[1]", "'a2'", "'ghost'")


def test_a_strategy_of_another_player_is_not_one_of_the_players_strategies():
    """Strategies are matched by id within the player they are given to."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[0])
    bad.profile["a1"] = bad.profile["a2"]  # id 'u' is a2's, not a1's

    _refuse(_replace(game, 0, bad), "payoff_vectors[0]", "'a1'", "'u'")


def test_refuses_a_profile_missing_a_player():
    """Every profile must say what each player does."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[2])
    del bad.profile["a2"]

    _refuse(_replace(game, 2, bad), "payoff_vectors[2]", "no strategy", "['a2']")


def test_refuses_a_profile_with_an_extra_actor():
    """An actor that is not a player cannot appear in a profile."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[2])
    bad.profile["a3"] = _bare("a3", "z")

    _refuse(_replace(game, 2, bad), "payoff_vectors[2]", "['a3']", "not players")


# ---------------------------------------------------------------------------
# Refusals: the payoffs of a vector
# ---------------------------------------------------------------------------


def test_refuses_payoffs_missing_a_player():
    """A missing payoff: the profile is named, with the player."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[3])
    del bad.payoffs["a2"]

    _refuse(
        _replace(game, 3, bad),
        "payoff_vectors[3]",
        "{'a1': 'y', 'a2': 'v'}",
        "missing payoff",
        "['a2']",
    )


def test_refuses_payoffs_with_an_extra_actor():
    """A frame for an actor that is not a player is refused, not ignored."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[1])
    bad.payoffs["a3"] = _scalar(0, "a3")

    _refuse(_replace(game, 1, bad), "payoff_vectors[1]", "['a3']", "not players")


@pytest.mark.parametrize(
    ("make_vector", "needle"),
    [
        (lambda pv: "not a vector", "str, not a PayoffVector"),
        (lambda pv: PayoffVector(profile=None, payoffs=pv.payoffs), "no profile"),
        (
            lambda pv: PayoffVector(profile={"a1": "x", "a2": "u"}, payoffs=pv.payoffs),
            "str, not a Strategy",
        ),
        (lambda pv: PayoffVector(profile=pv.profile, payoffs=None), "no payoffs"),
        (
            lambda pv: PayoffVector(
                profile=pv.profile, payoffs={"a1": None, "a2": pv.payoffs["a2"]}
            ),
            "NoneType, not a UtilityFrame",
        ),
    ],
    ids=["not a vector", "no profile", "id for strategy", "no payoffs", "None frame"],
)
def test_a_malformed_entry_is_a_value_error_not_a_crash(make_vector, needle):
    """Whatever the entry holds, the diagnosis is a ValueError naming the entry."""
    game = _tie_game()

    _refuse(
        _replace(game, 0, make_vector(game.payoff_vectors[0])),
        "payoff_vectors[0]",
        needle,
    )


# ---------------------------------------------------------------------------
# Refusals: utilities a player cannot compare
# ---------------------------------------------------------------------------


def test_refuses_frames_of_a_player_from_different_frameworks():
    """One player, two frameworks: the comparison would be meaningless."""
    game = _tie_game()
    bad = _clone(game.payoff_vectors[3])
    bad.payoffs["a2"] = _frame(1.0, "another-framework")

    message = _refuse(
        _replace(game, 3, bad), "Player 'a2'", "{'a1': 'y', 'a2': 'v'}", "frameworks"
    )
    assert "Player 'a1'" not in message


def test_refuses_conflicting_criteria_labels():
    """Two labelled frames that name their criteria differently."""
    game = _solo_game(
        [_frame([1, 2], labels=["x", "y"]), _frame([1, 2], labels=["y", "x"])]
    )

    _refuse(game, "Player 'a1'", "{'a1': 's1'}", "{'a1': 's0'}", "different criteria")


def test_conflicting_labels_are_found_when_the_first_frame_has_none():
    """Comparing with the first frame alone would let these two pass."""
    game = _solo_game(
        [
            _frame([1, 2]),
            _frame([1, 2], labels=["x", "y"]),
            _frame([1, 2], labels=["y", "x"]),
        ]
    )

    message = _refuse(game, "Player 'a1'", "different criteria")
    assert "{'a1': 's2'}" in message  # the later, conflicting frame is the one named


def test_a_frame_without_labels_is_compatible_with_labelled_frames():
    """Labels are only compared between frames that both have some."""
    game = _solo_game(
        [
            _frame([1, 2]),
            _frame([1, 3], labels=["x", "y"]),
            _frame([2, 0]),
            _frame([0, 9], labels=["x", "y"]),
        ]
    )

    NormalFormAnalyzer(game)


def test_refuses_comparison_vectors_of_different_lengths():
    """A silent tuple comparison of [1, 2] and [1] is not a preference."""
    game = _solo_game([_frame([1.0, 2.0]), _frame([1.0])])

    _refuse(game, "Player 'a1'", "{'a1': 's1'}", "same length")


@pytest.mark.parametrize(
    "bad_value",
    [float("nan"), float("inf"), -float("inf"), "high", True, None],
    ids=["nan", "inf", "-inf", "string", "bool", "None"],
)
def test_refuses_a_value_that_is_not_a_finite_real_number(bad_value):
    """NaN and friends have no place in an order."""
    game = _solo_game([_frame(1.0), _frame(2.0), _corrupted_frame([bad_value])])

    _refuse(game, "Player 'a1'", "{'a1': 's2'}", "cannot be compared")


def test_refuses_a_bad_value_in_the_reference_frame_as_its_own_defect():
    """The reference frame's defect is reported at its profile, not at another's."""
    labelled_nan = _corrupted_frame([float("nan"), 1.0], labels=["x", "y"])
    # The reference is the first labelled frame, here the second of the player.
    game = _solo_game([_frame([0.0, 1.0]), labelled_nan, _frame([2.0, 3.0])])

    message = _refuse(game, "Player 'a1'", "{'a1': 's1'}", "not a usable utility")
    assert "{'a1': 's0'}" not in message
    assert "{'a1': 's2'}" not in message


def test_the_comparison_vector_is_what_is_checked():
    """A displayed value that is fine does not hide a bad comparison value."""
    good = UtilityFrame(value=1.0, framework_id="fw")
    bad = UtilityFrame(
        value=1.0, framework_id="fw", metadata={"comparison_values": [float("nan")]}
    )

    _refuse(_solo_game([good, bad]), "Player 'a1'", "{'a1': 's1'}")


def test_frames_of_different_players_may_use_different_frameworks():
    """Frames of different players are never compared with each other."""
    game = _lexicographic_game()
    frameworks = {
        actor_id: {pv.payoffs[actor_id].framework_id for pv in game.payoff_vectors}
        for actor_id in ("a1", "a2")
    }
    assert frameworks == {"a1": {"fw-a1"}, "a2": {"fw-a2"}}
    lengths = {len(pv.payoffs["a2"].value) for pv in game.payoff_vectors}
    assert lengths == {3}

    analyzer = NormalFormAnalyzer(game)

    assert analyzer.best_response("a1", {"a2": game.players[1].strategies[0]})
    assert analyzer.best_response("a2", {"a1": game.players[0].strategies[0]})


# ---------------------------------------------------------------------------
# Snapshot
# ---------------------------------------------------------------------------


def _best_responses(analyzer: NormalFormAnalyzer, game: NormalFormGame) -> dict:
    """Every best response of every player, as to_dict, keyed by its question."""
    answers = {}
    for player in game.players:
        for opponents in _opponent_profiles(game, player.actor.id):
            question = (
                player.actor.id,
                tuple(sorted((a, s.id) for a, s in opponents.items())),
            )
            answers[question] = analyzer.best_response(
                player.actor.id, opponents
            ).to_dict()
    return answers


def test_the_analyzer_is_a_snapshot_of_the_payoff_vectors():
    """Changing game.payoff_vectors afterwards neither breaks nor changes it."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)
    expected = _best_responses(analyzer, game)
    original = list(game.payoff_vectors)

    # A vector the analyzer would refuse is appended: nothing happens.
    game.payoff_vectors.append(
        PayoffVector(profile={"a1": _bare("a1", "ghost")}, payoffs={})
    )
    assert _best_responses(analyzer, game) == expected
    assert _same_vector(analyzer.payoff_vector({"a1": "x", "a2": "u"}), original[0])
    with pytest.raises(ValueError):
        NormalFormAnalyzer(game)  # a new analyzer sees the damaged matrix

    # The list is emptied, then replaced: the analyzer does not read it any more.
    game.payoff_vectors.clear()
    assert _best_responses(analyzer, game) == expected
    game.payoff_vectors = original[:1]
    assert _best_responses(analyzer, game) == expected
    assert _same_vector(analyzer.payoff_vector({"a1": "y", "a2": "v"}), original[3])


def test_the_analyzer_is_a_snapshot_of_the_players():
    """Players and their strategy lists are read once, too."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)
    x, y = game.players[0].strategies
    u, v = game.players[1].strategies
    expected_a1 = analyzer.best_response("a1", {"a2": v}).to_dict()
    expected_a2 = analyzer.best_response("a2", {"a1": y}).to_dict()

    game.players[0].strategies.append(_bare("a1", "z"))
    game.players[1].strategies.reverse()
    game.players.reverse()

    assert analyzer.player_ids == ["a1", "a2"]
    assert analyzer.strategy_ids("a1") == ["x", "y"]
    assert analyzer.strategy_ids("a2") == ["u", "v"]
    assert analyzer.best_response("a1", {"a2": v}).to_dict() == expected_a1
    assert analyzer.best_response("a2", {"a1": y}).to_dict() == expected_a2
    assert _same_vector(
        analyzer.payoff_vector({"a1": x.id, "a2": u.id}), game.payoff_vectors[0]
    )
    with pytest.raises(ValueError):
        analyzer.payoff_vector({"a1": "z", "a2": "u"})


# ---------------------------------------------------------------------------
# Accessors
# ---------------------------------------------------------------------------


def test_player_ids_follow_the_order_of_the_game_not_the_alphabet():
    """Players are listed in game order; the list is a copy."""
    ids = {"b": ["b1"], "a": ["a1", "a2"], "c": ["c1"]}
    values = {combo: (0, 0, 0) for combo in itertools.product(*ids.values())}
    analyzer = NormalFormAnalyzer(_scalar_matrix_game(ids, values))

    assert analyzer.player_ids == ["b", "a", "c"]
    analyzer.player_ids.append("intruder")
    assert analyzer.player_ids == ["b", "a", "c"]


def test_strategy_ids_follow_the_order_of_the_player_not_the_alphabet():
    """A player's strategies are listed in that player's order; the list is a copy."""
    ids = {"a1": ["z", "a", "m"], "a2": ["k"]}
    values = {combo: (0, 0) for combo in itertools.product(*ids.values())}
    analyzer = NormalFormAnalyzer(_scalar_matrix_game(ids, values))

    assert analyzer.strategy_ids("a1") == ["z", "a", "m"]
    analyzer.strategy_ids("a1").append("intruder")
    assert analyzer.strategy_ids("a1") == ["z", "a", "m"]
    assert analyzer.strategy_ids("a2") == ["k"]


def test_strategy_ids_of_an_unknown_actor_is_a_value_error():
    """No answer for an actor that does not play."""
    analyzer = NormalFormAnalyzer(_tie_game())

    with pytest.raises(ValueError, match="'ghost' is not a player"):
        analyzer.strategy_ids("ghost")


def test_payoff_vector_looks_up_every_profile():
    """Each choice of strategy ids gives the matrix's own vector for it."""
    game = _three_player_game()
    analyzer = NormalFormAnalyzer(game)

    for vector in game.payoff_vectors:
        choice = {actor_id: s.id for actor_id, s in vector.profile.items()}
        assert _same_vector(analyzer.payoff_vector(choice), vector)


def test_payoff_vector_does_not_depend_on_the_order_of_the_choice():
    """A mapping, not a sequence: the order of its keys is irrelevant."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)

    assert _same_vector(
        analyzer.payoff_vector({"a2": "v", "a1": "x"}), game.payoff_vectors[1]
    )


@pytest.mark.parametrize(
    ("choice", "message"),
    [
        (
            {"a1": "x", "a2": "u", "ghost": "x"},
            "names ['ghost'], which are not players",
        ),
        ({"a1": "x", "ghost": "u"}, "names ['ghost'], which are not players"),
        ({"a1": "x"}, "has no strategy for the players ['a2']"),
        ({}, "has no strategy for the players ['a1', 'a2']"),
        ({"a1": "x", "a2": "ghost"}, "player 'a2' the strategy 'ghost', which is not"),
        ({"a1": "u", "a2": "u"}, "player 'a1' the strategy 'u', which is not"),
        ({"a1": ["x"], "a2": "u"}, "player 'a1' the strategy ['x'], which is not"),
        (
            {"a1": _bare("a1", "x"), "a2": "u"},
            "gives player 'a1' the strategy Strategy",
        ),
    ],
    ids=[
        "extra actor",
        "unknown actor",
        "missing actor",
        "empty",
        "unknown strategy",
        "strategy of another player",
        "unhashable id",
        "strategy object for id",
    ],
)
def test_payoff_vector_refuses_a_choice_that_is_not_a_profile(choice, message):
    """Unknown or extra actor, missing actor, unknown strategy: ValueError."""
    analyzer = NormalFormAnalyzer(_tie_game())

    with pytest.raises(ValueError) as info:
        analyzer.payoff_vector(choice)
    assert message in str(info.value)


# ---------------------------------------------------------------------------
# Best response on the index
# ---------------------------------------------------------------------------


def _assert_parity(game: NormalFormGame) -> tuple[int, int]:
    """The analyzer answers exactly what BestResponseCalculator answers.

    Checked for every player against every profile of its opponents. Returns
    how many questions were asked and how many had two responses of equal
    utility, so that a test can show it did not pass vacuously.
    """
    analyzer = NormalFormAnalyzer(game)
    calculator = BestResponseCalculator()
    asked = ties = 0
    for player in game.players:
        actor_id = player.actor.id
        for opponents in _opponent_profiles(game, actor_id):
            expected = calculator.compute(actor_id, opponents, game)
            actual = analyzer.best_response(actor_id, opponents)

            assert actual.to_dict() == expected.to_dict()
            assert actual.best_strategy is expected.best_strategy
            assert actual.best_utility is expected.best_utility
            assert [s.id for s, _ in actual.all_responses] == [
                s.id for s, _ in expected.all_responses
            ]
            assert all(
                a[0] is e[0] and a[1] is e[1]
                for a, e in zip(
                    actual.all_responses, expected.all_responses, strict=True
                )
            )
            assert actual.opponent_profile == dict(opponents)
            asked += 1
            frames = [frame for _, frame in actual.all_responses]
            ties += any(
                compare_frames(a, b) == 0 for a, b in itertools.pairwise(frames)
            )
    return asked, ties


def test_best_response_matches_the_calculator_on_a_2x2_game_with_ties():
    """Ties are broken by ascending strategy id, as the calculator does."""
    game = _tie_game()

    asked, ties = _assert_parity(game)

    assert asked == 4
    assert ties == 2  # a1 against v, a2 against y
    analyzer = NormalFormAnalyzer(game)
    against_v = analyzer.best_response("a1", {"a2": game.players[1].strategies[1]})
    assert against_v.best_strategy.id == "x"
    assert [s.id for s, _ in against_v.all_responses] == ["x", "y"]
    against_y = analyzer.best_response("a2", {"a1": game.players[0].strategies[1]})
    assert against_y.best_strategy.id == "u"
    against_u = analyzer.best_response("a1", {"a2": game.players[1].strategies[0]})
    assert [s.id for s, _ in against_u.all_responses] == ["y", "x"]


def test_best_response_matches_the_calculator_on_a_3x3_game():
    """Parity over the six questions of a 3x3 matrix."""
    asked, ties = _assert_parity(_grid_game())

    assert asked == 6
    assert ties >= 1


def test_best_response_matches_the_calculator_on_a_three_player_game():
    """The k profiles of the focal player are found among the opponents' choices."""
    asked, ties = _assert_parity(_three_player_game())

    assert asked == 6 + 4 + 6  # a1: 3x2, a2: 2x2, a3: 2x3 opponent profiles
    assert ties >= 1


def test_best_response_matches_the_calculator_on_one_player():
    """No opponent: the focal player's strategies ranked, empty opponent profile."""
    game = _scalar_matrix_game(
        {"a1": ["b", "a", "c"]},
        {("a",): (2,), ("b",): (5,), ("c",): (2,)},
    )

    assert _assert_parity(game) == (1, 1)
    best = NormalFormAnalyzer(game).best_response("a1", {})
    assert [s.id for s, _ in best.all_responses] == ["b", "a", "c"]


def test_best_response_matches_the_calculator_on_lexicographic_frames():
    """Multi-criteria frames: the first criterion decides, then the next."""
    asked, ties = _assert_parity(_lexicographic_game())

    assert asked == 5
    assert ties >= 1


def test_the_second_criterion_decides_when_the_first_ties():
    """Lexicographic order by hand: [1, 5] < [1, 7], and [0, 99] is last."""
    ids = {"a1": ["a", "b", "c"], "a2": ["u"]}
    labels = ["first", "second"]
    frames = {
        ("a", "u"): (_frame([1, 5], "fw-a1", labels), _scalar(0, "a2")),
        ("b", "u"): (_frame([1, 7], "fw-a1", labels), _scalar(0, "a2")),
        ("c", "u"): (_frame([0, 99], "fw-a1", labels), _scalar(0, "a2")),
    }
    game = _matrix_game(ids, frames)

    response = NormalFormAnalyzer(game).best_response("a1", {"a2": _bare("a2", "u")})

    assert [s.id for s, _ in response.all_responses] == ["b", "a", "c"]
    assert response.best_utility.value == [1, 7]
    assert _assert_parity(game) == (4, 0)  # 1 + 3 questions


def test_best_response_follows_the_comparison_values_not_the_displayed_value():
    """A frame is ranked on its comparison vector, as everywhere in the layer."""
    ids = {"a1": ["a", "b"], "a2": ["u"]}
    low = UtilityFrame(
        value=100.0, framework_id="fw-a1", metadata={"comparison_values": [1.0]}
    )
    high = UtilityFrame(
        value=0.0, framework_id="fw-a1", metadata={"comparison_values": [2.0]}
    )
    game = _matrix_game(
        ids,
        {("a", "u"): (low, _scalar(0, "a2")), ("b", "u"): (high, _scalar(0, "a2"))},
    )

    response = NormalFormAnalyzer(game).best_response("a1", {"a2": _bare("a2", "u")})

    assert response.best_strategy.id == "b"
    assert _assert_parity(game) == (3, 0)  # 1 + 2 questions


def test_best_response_matches_the_calculator_on_a_game_from_a_game_state():
    """The same parity on a matrix the library evaluated itself."""
    game = NormalFormGame.from_game_state(
        _game_state([[3.0, 5.0], [3.0, 5.0, 5.0]]), IndependentPayoffFunction()
    )

    asked, ties = _assert_parity(game)

    assert asked == 2 + 3
    assert ties >= 1  # a2's last two strategies are tied against anything


def test_best_response_matches_strategies_by_id_not_by_identity():
    """A different object with the same id names the same opponent strategy."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)

    same = analyzer.best_response("a1", {"a2": game.players[1].strategies[0]})
    other = analyzer.best_response("a1", {"a2": _bare("a2", "u")})

    assert other.to_dict() == same.to_dict()
    assert BestResponseCalculator().compute(
        "a1", {"a2": _bare("a2", "u")}, game
    ).to_dict() == (other.to_dict())


@pytest.mark.parametrize(
    ("make_game", "ids"),
    [
        (_tie_game, TIE_IDS),
        (_grid_game, GRID_IDS),
        (_three_player_game, THREE_IDS),
        (_lexicographic_game, LEX_IDS),
    ],
    ids=["2x2 with ties", "3x3", "3 players", "lexicographic"],
)
def test_best_response_is_the_same_whatever_the_order_of_the_strategies(make_game, ids):
    """F-42 over every permutation of every player's strategies."""
    reference = make_game()
    expected = _best_responses(NormalFormAnalyzer(reference), reference)

    orders = list(_strategy_orders(ids))
    assert len(orders) > 1
    for order in orders:
        permuted = make_game(order)
        assert _best_responses(NormalFormAnalyzer(permuted), permuted) == expected


@pytest.mark.parametrize(
    ("actor_id", "opponents"),
    [
        ("ghost", {}),
        ("a1", {"a1": "self"}),
        ("a1", {"ghost": "own"}),
        ("a1", {}),
    ],
    ids=["focal not a player", "focal in opponents", "unknown opponent", "missing"],
)
def test_best_response_refuses_what_the_calculator_refuses(actor_id, opponents):
    """Same validation, same messages: the check is one shared helper."""
    game = _tie_game()
    profile = {aid: _bare(aid, sid) for aid, sid in opponents.items()}

    with pytest.raises(ValueError) as expected:
        BestResponseCalculator().compute(actor_id, profile, game)
    with pytest.raises(ValueError) as actual:
        NormalFormAnalyzer(game).best_response(actor_id, profile)

    assert str(actual.value) == str(expected.value)


def test_best_response_refuses_an_opponent_strategy_that_is_not_the_opponents():
    """An id the opponent does not have is named, not silently unmatched."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)

    with pytest.raises(ValueError) as info:
        analyzer.best_response("a1", {"a2": _bare("a2", "ghost")})
    assert "'ghost'" in str(info.value)
    assert "'a2'" in str(info.value)
    with pytest.raises(ValueError):
        analyzer.best_response("a1", {"a2": _bare("a2", "x")})  # a1's id, not a2's


def test_best_response_does_not_read_the_game_after_construction():
    """The k profiles come from the index: an emptied game still answers."""
    game = _tie_game()
    analyzer = NormalFormAnalyzer(game)
    opponents = {"a2": game.players[1].strategies[0]}
    expected = BestResponseCalculator().compute("a1", opponents, game).to_dict()

    game.payoff_vectors.clear()

    assert analyzer.best_response("a1", opponents).to_dict() == expected
    with pytest.raises(ValueError, match="No payoff vectors found"):
        BestResponseCalculator().compute("a1", opponents, game)


# ---------------------------------------------------------------------------
# The calculator keeps its scan: it still answers on an incomplete game
# ---------------------------------------------------------------------------


def test_the_calculator_still_works_on_an_incomplete_game_the_analyzer_refuses():
    """BestResponseCalculator is unchanged: it scans what the matrix holds."""
    game = _tie_game()
    incomplete = _redo(game, game.payoff_vectors[:-1])  # (y, v) is missing
    opponents_u = {"a2": game.players[1].strategies[0]}
    opponents_v = {"a2": game.players[1].strategies[1]}

    _refuse(incomplete, "Missing profile", "{'a1': 'y', 'a2': 'v'}")

    calculator = BestResponseCalculator()
    complete_answer = calculator.compute("a1", opponents_u, game)
    assert calculator.compute("a1", opponents_u, incomplete).to_dict() == (
        complete_answer.to_dict()
    )
    # Against v only (x, v) is left: the calculator answers with what it finds.
    partial = calculator.compute("a1", opponents_v, incomplete)
    assert [s.id for s, _ in partial.all_responses] == ["x"]
    assert partial.best_strategy.id == "x"
