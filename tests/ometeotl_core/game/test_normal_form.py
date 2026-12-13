"""Tests for ometeotl_core.game.normal_form."""

import copy

import pytest

from ometeotl_core.game import normal_form as normal_form_module
from ometeotl_core.game.game_state import GameState, PlayerProfile
from ometeotl_core.game.normal_form import (
    IndependentPayoffFunction,
    NormalFormGame,
    PayoffFunction,
)
from ometeotl_core.game.utility import WeightedSumUtility
from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.projection import ProjectedPerceptionState
from ometeotl_core.model.strategies import Strategy, StrategyNode, StrategyOutcomeBranch
from ometeotl_core.model.utility import UtilityFrame, UtilityFunction


def _make_terminal_strategy(strategy_id: str, actor_id: str, gain: float) -> Strategy:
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
        label="terminal",
        child_node_id=None,
        projected_state=projected,
    )
    node = StrategyNode(
        node_id=f"node-{strategy_id}",
        action_id=action.id,
        outcome_branches=[branch],
    )
    return Strategy(
        id=strategy_id,
        actor_id=actor_id,
        root_node_id=node.node_id,
        nodes=[node],
    )


def _make_player(actor_id: str, strategies: list[Strategy]) -> PlayerProfile:
    actor = Actor(id=actor_id)
    utility = WeightedSumUtility(
        framework_id=f"fw-{actor_id}", metric_weights={"gain": 1.0}
    )
    return PlayerProfile(actor=actor, strategies=strategies, utility_function=utility)


def _make_two_player_game_state() -> GameState:
    """2 players × 2 strategies each → 4 payoff profiles."""
    p1 = _make_player(
        "actor-1",
        [
            _make_terminal_strategy("a1-cooperate", "actor-1", gain=3.0),
            _make_terminal_strategy("a1-defect", "actor-1", gain=5.0),
        ],
    )
    p2 = _make_player(
        "actor-2",
        [
            _make_terminal_strategy("a2-cooperate", "actor-2", gain=3.0),
            _make_terminal_strategy("a2-defect", "actor-2", gain=5.0),
        ],
    )
    return GameState(id="gs-1", world_id="world-1", players=[p1, p2])


class TestIndependentPayoffFunction:
    def test_evaluates_each_player_independently(self):
        gs = _make_two_player_game_state()
        fn = IndependentPayoffFunction()

        profile = {
            "actor-1": gs.players[0].strategies[0],
            "actor-2": gs.players[1].strategies[1],
        }
        payoffs = fn.evaluate(profile, gs.players, {})

        assert set(payoffs.keys()) == {"actor-1", "actor-2"}
        assert payoffs["actor-1"].value == pytest.approx(3.0)
        assert payoffs["actor-2"].value == pytest.approx(5.0)

    def test_raises_for_unknown_actor_in_profile(self):
        gs = _make_two_player_game_state()
        fn = IndependentPayoffFunction()

        bad_strategy = _make_terminal_strategy("ghost-s", "ghost", gain=1.0)
        profile = {
            "actor-1": gs.players[0].strategies[0],
            "ghost": bad_strategy,
        }
        with pytest.raises(ValueError, match="not present in players"):
            fn.evaluate(profile, gs.players, {})


class TestNormalFormGame:
    def test_from_game_state_produces_correct_number_of_vectors(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        # 2 players × 2 strategies = 4 profiles
        assert len(game.payoff_vectors) == 4

    def test_from_game_state_single_player(self):
        p1 = _make_player(
            "actor-1",
            [
                _make_terminal_strategy("s1", "actor-1", gain=1.0),
                _make_terminal_strategy("s2", "actor-1", gain=2.0),
            ],
        )
        gs = GameState(id="gs-solo", world_id="world-1", players=[p1])
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        assert len(game.payoff_vectors) == 2

    def test_payoffs_for_profile_returns_correct_vector(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        target_profile = {
            "actor-1": gs.players[0].strategies[0],
            "actor-2": gs.players[1].strategies[1],
        }
        pv = game.payoffs_for_profile(target_profile)

        assert pv is not None
        assert pv.payoffs["actor-1"].value == pytest.approx(3.0)
        assert pv.payoffs["actor-2"].value == pytest.approx(5.0)

    def test_payoffs_for_profile_returns_none_for_unknown_profile(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        ghost_strategy = _make_terminal_strategy("ghost", "actor-1", gain=99.0)
        missing_profile = {
            "actor-1": ghost_strategy,
            "actor-2": gs.players[1].strategies[0],
        }
        assert game.payoffs_for_profile(missing_profile) is None

    def test_all_payoff_vectors_have_both_player_payoffs(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        for pv in game.payoff_vectors:
            assert "actor-1" in pv.payoffs
            assert "actor-2" in pv.payoffs

    def test_to_dict_structure(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(
            gs, IndependentPayoffFunction(), game_id="game-test"
        )
        d = game.to_dict()

        assert d["id"] == "game-test"
        assert set(d["player_ids"]) == {"actor-1", "actor-2"}
        assert len(d["payoff_vectors"]) == 4

    def test_rejects_empty_id(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        with pytest.raises(ValueError, match="id cannot be empty"):
            NormalFormGame(
                id="", players=game.players, payoff_vectors=game.payoff_vectors
            )

    def test_rejects_duplicate_player_ids(self):
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())
        dup_players = [game.players[0], game.players[0]]

        with pytest.raises(ValueError, match="distinct actor ids"):
            NormalFormGame(
                id="game-dup", players=dup_players, payoff_vectors=game.payoff_vectors
            )


class TestDefaultGameId:
    def test_default_id_is_reproducible(self):
        """Two builds of the same game without a game_id serialize identically."""
        first = NormalFormGame.from_game_state(
            _make_two_player_game_state(), IndependentPayoffFunction()
        )
        second = NormalFormGame.from_game_state(
            _make_two_player_game_state(), IndependentPayoffFunction()
        )

        assert first.id == second.id
        assert first.id.startswith("game-")
        assert first.to_dict() == second.to_dict()

    def test_default_id_depends_on_payoffs(self):
        """A different payoff matrix over the same players gets another id."""
        base = _make_two_player_game_state()
        other = GameState(
            id="gs-1",
            world_id="world-1",
            players=[
                _make_player(
                    "actor-1",
                    [_make_terminal_strategy("a1-cooperate", "actor-1", gain=9.0)],
                ),
                base.players[1],
            ],
        )
        fn = IndependentPayoffFunction()

        assert (
            NormalFormGame.from_game_state(base, fn).id
            != NormalFormGame.from_game_state(other, fn).id
        )

    @pytest.mark.parametrize(
        "origin", [{"id": "gs-2"}, {"world_id": "world-2"}], ids=["state", "world"]
    )
    def test_default_id_depends_on_the_game_state_identity(self, origin):
        """Equal matrices from another game state or world get another id."""
        base = _make_two_player_game_state()
        fields = {"id": base.id, "world_id": base.world_id, **origin}
        other = GameState(players=list(base.players), **fields)
        fn = IndependentPayoffFunction()

        first = NormalFormGame.from_game_state(base, fn)
        second = NormalFormGame.from_game_state(other, fn)

        assert first.to_dict()["payoff_vectors"] == second.to_dict()["payoff_vectors"]
        assert first.id != second.id

    def test_explicit_id_is_kept(self):
        """A caller-supplied game_id still wins over the derived one."""
        game = NormalFormGame.from_game_state(
            _make_two_player_game_state(), IndependentPayoffFunction(), game_id="g-1"
        )

        assert game.id == "g-1"


class _SetMetadataPayoff(IndependentPayoffFunction):
    """Payoff whose frames carry a set: no canonical JSON form."""

    def evaluate(self, profile, players, context):
        """Evaluate as usual, then attach a non-JSON value to every frame."""
        frames = super().evaluate(profile, players, context)
        for frame in frames.values():
            frame.metadata["seen"] = {1, 2}
        return frames


class TestNonJsonFrames:
    def test_falls_back_to_a_random_id(self):
        """Frames JSON cannot represent give a unique uuid id, not an error."""
        first = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _SetMetadataPayoff()
        )
        second = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _SetMetadataPayoff()
        )

        assert not first.id.startswith("game-")
        assert len(first.id) == 36
        assert first.id != second.id

    def test_explicit_id_still_wins(self):
        """A named game never needs the content id, JSON-serializable or not."""
        game = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _SetMetadataPayoff(), game_id="g-set"
        )

        assert game.id == "g-set"


class _DeepMetadataPayoff(IndependentPayoffFunction):
    """Payoff whose frames carry metadata nested beyond the recursion limit."""

    def evaluate(self, profile, players, context):
        """Evaluate as usual, then attach a very deep mapping to every frame."""
        frames = super().evaluate(profile, players, context)
        for frame in frames.values():
            deep: dict = {}
            for _ in range(3000):
                deep = {"k": deep}
            frame.metadata["deep"] = deep
        return frames


class TestTooDeepFrames:
    def test_falls_back_to_a_random_id(self):
        """Frames too deep to canonicalize give a uuid id, not a RecursionError."""
        game = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _DeepMetadataPayoff()
        )

        assert not game.id.startswith("game-")
        assert len(game.id) == 36


class _CountingUtility(UtilityFunction):
    """Delegates to WeightedSumUtility and counts every evaluation."""

    def __init__(self, actor_id: str, calls: list) -> None:
        self._inner = WeightedSumUtility(
            framework_id=f"fw-{actor_id}", metric_weights={"gain": 1.0}
        )
        self._actor_id = actor_id
        self._calls = calls

    @property
    def framework_id(self) -> str:
        return self._inner.framework_id

    @property
    def is_multi_criteria(self) -> bool:
        return False

    def evaluate(self, perception, actor, context) -> UtilityFrame:
        self._calls.append((self._actor_id, perception.id))
        return self._inner.evaluate(perception, actor, context)


def _make_counted_game_state(
    player_count: int, strategy_count: int, calls: list
) -> GameState:
    """n players x k strategies, every utility evaluation appended to ``calls``."""
    players = []
    for p in range(player_count):
        actor_id = f"actor-{p}"
        strategies = [
            _make_terminal_strategy(f"{actor_id}-s{s}", actor_id, gain=float(s + p))
            for s in range(strategy_count)
        ]
        players.append(
            PlayerProfile(
                actor=Actor(id=actor_id),
                strategies=strategies,
                utility_function=_CountingUtility(actor_id, calls),
            )
        )
    return GameState(id="gs-counted", world_id="world-1", players=players)


class _PerProfilePayoff(PayoffFunction):
    """Same maths as IndependentPayoffFunction, through the default batch hook."""

    def evaluate(self, profile, players, context):
        return IndependentPayoffFunction().evaluate(profile, players, context)


class TestEvaluateAll:
    """Evaluate all behaviour."""

    def test_default_hook_calls_evaluate_once_per_profile_in_order(self):
        """Default hook calls evaluate once per profile in order."""
        seen: list = []

        class _Recording(PayoffFunction):
            def evaluate(self, profile, players, context):
                seen.append(profile)
                return {}

        profiles = [{"a": object()}, {"a": object()}, {"a": object()}]
        results = _Recording().evaluate_all(profiles, [], {})

        assert results == [{}, {}, {}]
        assert seen == profiles
        assert all(left is right for left, right in zip(seen, profiles, strict=True))

    def test_independent_evaluates_each_pair_once(self):
        """3 players x 3 strategies: 9 evaluations, not 3 x 3^3 = 81."""
        calls: list = []
        gs = _make_counted_game_state(3, 3, calls)

        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())

        assert len(game.payoff_vectors) == 27
        assert len(calls) == 9
        assert len(set(calls)) == 9

    def test_per_profile_path_does_evaluate_n_k_pow_n_times(self):
        """Control: the saving above really comes from the batch hook."""
        calls: list = []
        gs = _make_counted_game_state(3, 3, calls)

        NormalFormGame.from_game_state(gs, _PerProfilePayoff())

        assert len(calls) == 81

    def test_results_equal_the_per_profile_path(self):
        """Results equal the per profile path."""
        batch = NormalFormGame.from_game_state(
            _make_counted_game_state(3, 3, []), IndependentPayoffFunction()
        )
        single = NormalFormGame.from_game_state(
            _make_counted_game_state(3, 3, []), _PerProfilePayoff()
        )

        assert batch.to_dict() == single.to_dict()
        for left, right in zip(
            batch.payoff_vectors, single.payoff_vectors, strict=True
        ):
            assert list(left.payoffs) == list(right.payoffs)
            assert list(left.profile) == list(right.profile)
            assert {k: v.to_dict() for k, v in left.payoffs.items()} == {
                k: v.to_dict() for k, v in right.payoffs.items()
            }

    def test_default_game_id_is_unchanged(self):
        """Default game id is unchanged."""
        batch = NormalFormGame.from_game_state(
            _make_two_player_game_state(), IndependentPayoffFunction()
        )
        single = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _PerProfilePayoff()
        )

        assert batch.id.startswith("game-")
        assert batch.id == single.id
        assert batch.to_dict() == single.to_dict()

    def test_payoff_key_order_follows_the_profile_not_the_players(self):
        """Per-profile evaluation keys payoffs by profile order; so does the batch."""
        gs = _make_two_player_game_state()
        reversed_profile = {
            "actor-2": gs.players[1].strategies[0],
            "actor-1": gs.players[0].strategies[0],
        }
        fn = IndependentPayoffFunction()

        batch = fn.evaluate_all([reversed_profile], gs.players, {})[0]
        single = fn.evaluate(reversed_profile, gs.players, {})

        assert list(batch) == list(single) == ["actor-2", "actor-1"]

    def test_unknown_actor_raises_as_in_evaluate(self):
        """Unknown actor raises as in evaluate."""
        gs = _make_two_player_game_state()
        ghost = _make_terminal_strategy("ghost-s", "ghost", gain=1.0)
        profile = {"actor-1": gs.players[0].strategies[0], "ghost": ghost}

        with pytest.raises(ValueError, match="not present in players"):
            IndependentPayoffFunction().evaluate_all([profile], gs.players, {})

    def test_payoff_vectors_never_share_a_frame(self):
        """Mutating one vector's frame must not change any other vector's."""
        gs = _make_two_player_game_state()
        game = NormalFormGame.from_game_state(gs, IndependentPayoffFunction())
        frames = [f for pv in game.payoff_vectors for f in pv.payoffs.values()]

        assert len({id(f) for f in frames}) == len(frames)

        before = [f.to_dict() for f in frames]
        victim = game.payoff_vectors[0].payoffs["actor-1"]
        victim.metadata["tampered"] = True
        victim.criteria_labels.append("x")
        victim.value = -99.0

        after = [f.to_dict() for f in frames]
        assert after[1:] == before[1:]
        assert "tampered" not in game.payoff_vectors[1].payoffs["actor-1"].metadata

    def test_nested_metadata_is_not_shared_either(self):
        """The copy is deep: a nested mapping mutated in one frame stays local."""
        gs = _make_two_player_game_state()
        fn = IndependentPayoffFunction()
        profiles = [
            {"actor-1": gs.players[0].strategies[0], "actor-2": s}
            for s in gs.players[1].strategies
        ]
        results = fn.evaluate_all(profiles, gs.players, {})
        first, second = results[0]["actor-1"], results[1]["actor-1"]

        nested = "terminal_probabilities"
        assert first.metadata[nested] is not second.metadata[nested]
        first.metadata[nested]["injected"] = 1.0
        assert "injected" not in second.metadata[nested]

    def test_overridden_evaluate_is_still_honoured(self):
        """A subclass that only overrides evaluate keeps its own behaviour."""
        game = NormalFormGame.from_game_state(
            _make_two_player_game_state(), _SetMetadataPayoff()
        )

        assert all(
            frame.metadata["seen"] == {1, 2}
            for pv in game.payoff_vectors
            for frame in pv.payoffs.values()
        )

    def test_overridden_evaluate_runs_once_per_profile(self):
        """Overridden evaluate runs once per profile."""
        evaluated: list = []

        class _Spy(IndependentPayoffFunction):
            def evaluate(self, profile, players, context):
                evaluated.append(profile)
                return super().evaluate(profile, players, context)

        NormalFormGame.from_game_state(_make_counted_game_state(2, 3, []), _Spy())

        assert len(evaluated) == 9

    def test_from_game_state_refuses_a_wrong_length_result(self):
        """From game state refuses a wrong length result."""

        class _Short(PayoffFunction):
            def evaluate(self, profile, players, context):
                return {}

            def evaluate_all(self, profiles, players, context):
                return [{} for _ in profiles][:-1]

        class _Long(_Short):
            def evaluate_all(self, profiles, players, context):
                return [{} for _ in profiles] + [{}]

        gs = _make_two_player_game_state()
        for payoff in (_Short(), _Long()):
            with pytest.raises(ValueError, match="results for 4 profiles"):
                NormalFormGame.from_game_state(gs, payoff)


class TestMaxProfiles:
    """Max profiles behaviour."""

    def test_game_at_or_under_the_limit_is_built(self):
        """Game at or under the limit is built."""
        gs = _make_counted_game_state(2, 3, [])  # 9 profiles

        assert (
            len(
                NormalFormGame.from_game_state(
                    gs, IndependentPayoffFunction(), max_profiles=9
                ).payoff_vectors
            )
            == 9
        )
        assert (
            len(
                NormalFormGame.from_game_state(
                    gs, IndependentPayoffFunction(), max_profiles=10
                ).payoff_vectors
            )
            == 9
        )

    def test_game_above_the_limit_is_refused(self):
        """Game above the limit is refused."""
        gs = _make_counted_game_state(2, 3, [])

        with pytest.raises(ValueError, match="9 strategy profiles"):
            NormalFormGame.from_game_state(
                gs, IndependentPayoffFunction(), max_profiles=8
            )

    def test_nothing_is_evaluated_when_refused(self):
        """Nothing is evaluated when refused."""
        calls: list = []
        evaluated: list = []

        class _Counting(IndependentPayoffFunction):
            def evaluate_all(self, profiles, players, context):
                evaluated.append(len(profiles))
                return super().evaluate_all(profiles, players, context)

        gs = _make_counted_game_state(3, 3, calls)
        with pytest.raises(ValueError):
            NormalFormGame.from_game_state(gs, _Counting(), max_profiles=26)

        assert not calls
        assert not evaluated

    def test_per_profile_payoff_is_not_called_when_refused(self):
        """Per profile payoff is not called when refused."""
        evaluated: list = []

        class _Counting(PayoffFunction):
            def evaluate(self, profile, players, context):
                evaluated.append(profile)
                return {}

        gs = _make_counted_game_state(2, 2, [])
        with pytest.raises(ValueError):
            NormalFormGame.from_game_state(gs, _Counting(), max_profiles=3)

        assert not evaluated

    def test_none_means_no_limit(self):
        """None means no limit."""
        gs = _make_counted_game_state(3, 3, [])

        game = NormalFormGame.from_game_state(
            gs, IndependentPayoffFunction(), max_profiles=None
        )

        assert len(game.payoff_vectors) == 27

    def test_limit_does_not_change_the_game(self):
        """Limit does not change the game."""
        gs = _make_two_player_game_state()
        fn = IndependentPayoffFunction()

        assert (
            NormalFormGame.from_game_state(gs, fn, max_profiles=4).to_dict()
            == NormalFormGame.from_game_state(gs, fn).to_dict()
        )

    @pytest.mark.parametrize("bad", [0, -1, -100])
    def test_limit_below_one_raises_value_error(self, bad):
        """Limit below one raises value error."""
        with pytest.raises(ValueError, match="at least 1"):
            NormalFormGame.from_game_state(
                _make_two_player_game_state(),
                IndependentPayoffFunction(),
                max_profiles=bad,
            )

    @pytest.mark.parametrize("bad", [True, False, 2.0, "4", [4]])
    def test_non_int_limit_raises_value_error(self, bad):
        """A non-integer limit is refused with ValueError, like every game argument."""
        with pytest.raises(ValueError, match="max_profiles must be an integer"):
            NormalFormGame.from_game_state(
                _make_two_player_game_state(),
                IndependentPayoffFunction(),
                max_profiles=bad,
            )

    def test_invalid_limit_is_refused_before_any_evaluation(self):
        """Invalid limit is refused before any evaluation."""
        calls: list = []
        gs = _make_counted_game_state(2, 2, calls)

        with pytest.raises(ValueError):
            NormalFormGame.from_game_state(
                gs, IndependentPayoffFunction(), max_profiles=True
            )
        with pytest.raises(ValueError):
            NormalFormGame.from_game_state(
                gs, IndependentPayoffFunction(), max_profiles=0
            )

        assert not calls


@pytest.mark.parametrize(
    "error",
    [
        RecursionError("maximum recursion depth exceeded"),
        TypeError("cannot pickle '_thread.lock' object"),
        copy.Error("un(deep)copyable object"),
        RuntimeError("a __deepcopy__ that fails its own way"),
    ],
    ids=["deep", "lock", "copy-error", "any"],
)
def test_a_frame_that_cannot_be_copied_falls_back_to_per_profile(monkeypatch, error):
    """The cached path copies frames; no copy failure is let out of the build."""

    def _uncopyable(_value, _memo=None):
        raise error

    monkeypatch.setattr(normal_form_module.copy, "deepcopy", _uncopyable)
    calls: list = []
    game = NormalFormGame.from_game_state(
        _make_counted_game_state(2, 2, calls), IndependentPayoffFunction()
    )
    monkeypatch.undo()

    reference_calls: list = []
    reference = NormalFormGame.from_game_state(
        _make_counted_game_state(2, 2, reference_calls), _PerProfilePayoff()
    )
    assert game.to_dict() == reference.to_dict()
    # one evaluation on the cached path before the copy failed, then 2 x 2^2
    assert len(calls) == 1 + len(reference_calls) == 9


def test_an_evaluate_override_on_the_instance_is_honoured():
    """A wrapper set on the instance replaces the cached path, as it used to."""
    function = IndependentPayoffFunction()
    original = function.evaluate
    seen: list = []

    def _marking(profile, players, context):
        seen.append(tuple(sorted(s.id for s in profile.values())))
        payoffs = original(profile, players, context)
        for frame in payoffs.values():
            frame.metadata["wrapped"] = True
        return payoffs

    function.evaluate = _marking
    game = NormalFormGame.from_game_state(_make_counted_game_state(2, 2, []), function)

    assert len(seen) == 4
    assert all(
        frame.metadata["wrapped"]
        for vector in game.payoff_vectors
        for frame in vector.payoffs.values()
    )


class _Index:
    """An integer type that is not an int subclass (as numpy.int64 is not)."""

    def __init__(self, value: int) -> None:
        self._value = value

    def __index__(self) -> int:
        return self._value


def test_max_profiles_accepts_any_integer_type():
    """operator.index decides what an integer is; the limit applies as an int."""
    state = _make_counted_game_state(2, 2, [])
    game = NormalFormGame.from_game_state(
        state, IndependentPayoffFunction(), max_profiles=_Index(4)
    )
    assert len(game.payoff_vectors) == 4
    with pytest.raises(ValueError, match="above max_profiles=3"):
        NormalFormGame.from_game_state(
            state, IndependentPayoffFunction(), max_profiles=_Index(3)
        )
    with pytest.raises(ValueError, match="at least 1"):
        NormalFormGame.from_game_state(
            state, IndependentPayoffFunction(), max_profiles=_Index(0)
        )


class _ReturnsWhat(PayoffFunction):
    """evaluate_all returns whatever ``shape`` makes of the correct results."""

    def __init__(self, shape) -> None:
        self._shape = shape

    def evaluate(self, profile, players, context):
        return IndependentPayoffFunction().evaluate(profile, players, context)

    def evaluate_all(self, profiles, players, context):
        return self._shape(super().evaluate_all(profiles, players, context))


def test_evaluate_all_may_return_any_iterable():
    """A generator of results is materialized, not refused."""
    state = _make_counted_game_state(2, 2, [])
    reference = NormalFormGame.from_game_state(state, _PerProfilePayoff())
    lazy = NormalFormGame.from_game_state(state, _ReturnsWhat(iter))
    assert lazy.to_dict() == reference.to_dict()


@pytest.mark.parametrize(
    ("shape", "message"),
    [
        (lambda results: 42, "one mapping per profile"),
        (lambda results: [{}] + results[1:], "expected exactly"),
        (
            lambda results: [
                {**r, "stranger": next(iter(r.values()))} for r in results
            ],
            "expected exactly",
        ),
        (lambda results: [list(r.values()) for r in results], "not a mapping"),
    ],
    ids=["not-iterable", "missing-player", "extra-player", "not-a-mapping"],
)
def test_a_wrong_evaluate_all_result_is_refused_with_the_profile_named(shape, message):
    """A bad batch result fails at build time, naming the profile."""
    state = _make_counted_game_state(2, 2, [])
    with pytest.raises(ValueError, match=message):
        NormalFormGame.from_game_state(state, _ReturnsWhat(shape))
