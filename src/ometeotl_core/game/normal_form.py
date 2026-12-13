"""Normal-form game representation.

Provides the payoff matrix abstraction over multi-actor strategy profiles
(G-7, G-8, G-9). A NormalFormGame is built from a GameState by enumerating
all combinations of players' strategies and evaluating each profile through a
PayoffFunction.

PayoffFunction is abstract; IndependentPayoffFunction is the V1 concrete
implementation where each player's utility depends only on their own strategy's
terminal perception — no cross-actor projection.
"""

from __future__ import annotations

import copy
import hashlib
import itertools
import math
import operator
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Iterable, Mapping, Optional, Sequence

from ometeotl_core.model.base import JsonMap, _canonical_json
from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.utility import UtilityFrame

from .game_state import GameState, PlayerProfile, _require_players
from .utility import RankedStrategy, StrategyRanker

# actor_id → Strategy chosen for that actor in a single profile
StrategyProfile = dict[str, Strategy]

# The strategy ids of a profile, in player order: the key of an indexed matrix.
ProfileKey = tuple[str, ...]


@dataclass
class PayoffVector:
    """One entry of the payoff matrix: a strategy profile and per-actor utility frames."""

    profile: StrategyProfile
    payoffs: dict[str, UtilityFrame]

    def to_dict(self) -> JsonMap:
        return {
            "profile": {actor_id: s.id for actor_id, s in self.profile.items()},
            "payoffs": {
                actor_id: frame.to_dict() for actor_id, frame in self.payoffs.items()
            },
        }


class PayoffFunction(ABC):
    """Abstract base class for joint payoff evaluation across a strategy profile.

    Subclasses define how each player's utility is derived from the combined
    strategy choices of all players. This abstraction keeps the door open for
    joint projection (where one actor's strategy affects another's terminal
    perception) without requiring it in V1.
    """

    @abstractmethod
    def evaluate(
        self,
        profile: StrategyProfile,
        players: list[PlayerProfile],
        context: JsonMap,
    ) -> dict[str, UtilityFrame]:
        """Return a utility frame for each player given the joint strategy profile.

        Args:
            profile: Mapping from actor_id to the Strategy chosen for this combination.
            players: All PlayerProfiles participating in the game.
            context: Forwarded evaluation context (metric overrides, etc.).

        Returns:
            Mapping from actor_id to UtilityFrame for each player in ``players``.
        """

    def evaluate_all(
        self,
        profiles: Sequence[StrategyProfile],
        players: list[PlayerProfile],
        context: JsonMap,
    ) -> list[dict[str, UtilityFrame]]:
        """Return the payoffs of every profile, in the order of ``profiles``.

        Batch hook used by ``NormalFormGame.from_game_state``. The default calls
        ``evaluate`` once per profile, so existing subclasses keep working
        unchanged; a subclass overrides it when it can share work between
        profiles. It must return exactly one mapping per profile, and the
        mappings must not share mutable frames.
        """
        return [self.evaluate(profile, players, context) for profile in profiles]


class IndependentPayoffFunction(PayoffFunction):
    """Payoff function where each player's utility depends only on their own strategy.

    Each player's terminal perception is evaluated in isolation using their own
    UtilityFunction via StrategyRanker. No cross-actor projection is performed.
    This is the V1 default and sufficient for modelling competitive scenarios
    where actors do not directly alter each other's perception branches.
    """

    def evaluate(
        self,
        profile: StrategyProfile,
        players: list[PlayerProfile],
        context: JsonMap,
    ) -> dict[str, UtilityFrame]:
        payoffs: dict[str, UtilityFrame] = {}
        player_index = {p.actor.id: p for p in players}

        for actor_id, strategy in profile.items():
            player = player_index.get(actor_id)
            if player is None:
                raise ValueError(
                    f"Profile references actor '{actor_id}' not present in players"
                )
            ranker = StrategyRanker(player.utility_function)
            ranked: RankedStrategy = ranker.evaluate_strategy(
                strategy, actor=player.actor, context=context
            )
            payoffs[actor_id] = ranked.utility_frame

        return payoffs

    def evaluate_all(
        self,
        profiles: Sequence[StrategyProfile],
        players: list[PlayerProfile],
        context: JsonMap,
    ) -> list[dict[str, UtilityFrame]]:
        """Evaluate each (player, strategy) pair once: n*k evaluations, not n*k^n.

        A player's payoff depends only on their own strategy, so the frame of a
        pair is computed once and copied for every further profile that
        contains it: two payoff vectors never share a mutable frame. Pairs are
        told apart by actor id and strategy object identity within this call.

        This assumes each player's utility function is deterministic for a
        given (strategy, context), as a payoff matrix does: a sampled or
        stateful utility gets one draw per pair, not one per profile. To
        evaluate per profile instead, override ``evaluate`` (in a subclass or
        on the instance): any override is honoured through the default
        per-profile loop. So is a frame that cannot be deep-copied (an
        uncopyable or too deeply nested metadata value): the build then pays
        n*k^n evaluations instead of failing.
        """
        if getattr(self.evaluate, "__func__", None) is not (
            IndependentPayoffFunction.evaluate
        ):
            return super().evaluate_all(profiles, players, context)
        try:
            return self._evaluate_all_once_per_pair(profiles, players, context)
        except _UncopyableFrameError:
            return super().evaluate_all(profiles, players, context)

    def _evaluate_all_once_per_pair(
        self,
        profiles: Sequence[StrategyProfile],
        players: list[PlayerProfile],
        context: JsonMap,
    ) -> list[dict[str, UtilityFrame]]:
        player_index = {p.actor.id: p for p in players}
        cache: dict[tuple[str, int], UtilityFrame] = {}
        results: list[dict[str, UtilityFrame]] = []
        for profile in profiles:
            payoffs: dict[str, UtilityFrame] = {}
            for actor_id, strategy in profile.items():
                player = player_index.get(actor_id)
                if player is None:
                    raise ValueError(
                        f"Profile references actor '{actor_id}' not present in players"
                    )
                key = (actor_id, id(strategy))
                if key not in cache:
                    ranked = StrategyRanker(player.utility_function).evaluate_strategy(
                        strategy, actor=player.actor, context=context
                    )
                    cache[key] = ranked.utility_frame
                payoffs[actor_id] = _independent_copy(cache[key])
            results.append(payoffs)
        return results


class _UncopyableFrameError(Exception):
    """A cached frame could not be deep-copied; evaluate per profile instead."""


def _independent_copy(frame: UtilityFrame) -> UtilityFrame:
    """Deep-copy *frame*, or raise ``_UncopyableFrameError``.

    Frame metadata is caller data: ``__deepcopy__`` or ``__reduce__`` of a value
    in it may raise anything (``TypeError`` for a lock or a generator,
    ``RecursionError`` for deep nesting, ``copy.Error``...). None of these may
    fail a build that the per-profile path completes, so every one of them
    means "fall back", and nothing else.
    """
    try:
        return copy.deepcopy(frame)
    except Exception as exc:  # noqa: BLE001 - arbitrary __deepcopy__/__reduce__
        raise _UncopyableFrameError(str(exc)) from exc


def _profile_limit(value: object) -> int:
    """Read ``max_profiles``: any integer but a bool, at least 1.

    ``ValueError`` only, wrong type included, like every argument check of the
    game layer (``compare_frames``, ``NormalFormAnalyzer``).
    """
    if isinstance(value, bool):
        raise ValueError("max_profiles must be an integer or None, not a bool")
    try:
        limit = operator.index(value)
    except TypeError as exc:
        raise ValueError(
            f"max_profiles must be an integer or None, got {type(value).__name__}"
        ) from exc
    if limit < 1:
        raise ValueError("max_profiles must be at least 1")
    return limit


def _checked_payoffs(
    results: Iterable[Mapping[str, UtilityFrame]],
    profiles: Sequence[StrategyProfile],
) -> list[dict[str, UtilityFrame]]:
    """Check what ``evaluate_all`` returned before it becomes a payoff matrix.

    ``evaluate_all`` is an extension point: a wrong result must fail here, with
    the profile named, not later in an analysis far from the cause.
    """
    try:
        materialized = list(results)
    except TypeError as exc:
        raise ValueError(
            "PayoffFunction.evaluate_all must return one mapping per profile"
        ) from exc
    if len(materialized) != len(profiles):
        raise ValueError(
            f"PayoffFunction returned {len(materialized)} results "
            f"for {len(profiles)} profiles"
        )
    checked: list[dict[str, UtilityFrame]] = []
    for profile, payoffs in zip(profiles, materialized, strict=True):
        profile_ids = {actor_id: s.id for actor_id, s in profile.items()}
        if not isinstance(payoffs, Mapping):
            raise ValueError(
                f"PayoffFunction returned {type(payoffs).__name__} for profile "
                f"{profile_ids}, not a mapping of actor ids to utility frames"
            )
        if set(payoffs) != set(profile):
            raise ValueError(
                f"PayoffFunction returned payoffs for {sorted(payoffs)} "
                f"for profile {profile_ids}: expected exactly {sorted(profile)}"
            )
        checked.append(dict(payoffs))
    return checked


def _content_game_id(
    game_state: GameState, player_ids: list[str], payoff_vectors: list[PayoffVector]
) -> str:
    """Return the id of a game the caller did not name.

    The id is derived from where the game comes from (the game state's id and
    its world id) and from its canonical content, so the same game state with
    the same players, strategy profiles and payoffs gives the same id and
    ``to_dict()`` is reproducible (F-1). Another game state, another world or
    any difference in the matrix gives another id: two games of different
    origins never share an id because their payoffs happen to be equal.

    That holds only when every payoff frame is JSON-serializable. A frame
    carrying a value JSON cannot represent (a set, a datetime, a Decimal, a
    numpy scalar...) has no canonical form: the id then falls back to a random
    UUID, as before, rather than failing the whole build. So does a frame
    nested too deeply to canonicalize: ``to_dict`` recurses once per level and
    raises ``RecursionError`` long before ``json.dumps`` is reached. Name the
    game (``game_id=``) to keep a reproducible id in those cases.
    """
    try:
        content = _canonical_json(
            {
                "game_state_id": game_state.id,
                "world_id": game_state.world_id,
                "player_ids": player_ids,
                "payoff_vectors": [pv.to_dict() for pv in payoff_vectors],
            }
        )
    except (ValueError, RecursionError):
        return str(uuid.uuid4())
    return f"game-{hashlib.sha256(content.encode('utf-8')).hexdigest()[:16]}"


@dataclass
class NormalFormGame:
    """Full payoff matrix for a multi-actor game.

    Built from a GameState by enumerating all combinations of player strategies
    and evaluating each via a PayoffFunction. Scalability is O(∏ strategy counts)
    — intentionally small-game scoped for V1.
    """

    id: str
    players: list[PlayerProfile]
    payoff_vectors: list[PayoffVector]

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("NormalFormGame id cannot be empty")
        _require_players([p.actor.id for p in self.players], "NormalFormGame")

    @classmethod
    def from_game_state(
        cls,
        game_state: GameState,
        payoff_function: PayoffFunction,
        *,
        game_id: Optional[str] = None,
        max_profiles: Optional[int] = None,
    ) -> NormalFormGame:
        """Build the full payoff matrix from a GameState.

        Enumerates the Cartesian product of each player's strategy list and
        evaluates every combination through ``payoff_function.evaluate_all``.

        Args:
            max_profiles: when given, an integer >= 1 (any value
                ``operator.index`` accepts, a bool excepted) bounding the
                number of profiles (the product of the players' strategy
                counts). A larger game is refused with ``ValueError`` before
                any payoff is evaluated. ``None`` (default) applies no bound.

        Raises:
            ValueError: ``max_profiles`` is not an integer (a bool is refused)
                or is < 1, the game has more profiles than
                ``max_profiles``, or ``payoff_function.evaluate_all`` did not
                return one mapping per profile holding a payoff for exactly
                the players of that profile. The order of the results cannot be
                checked (every profile has the same players): it is the
                ``evaluate_all`` contract.
        """
        if max_profiles is not None:
            max_profiles = _profile_limit(max_profiles)

        player_ids = [p.actor.id for p in game_state.players]
        strategy_lists = [p.strategies for p in game_state.players]

        profile_count = math.prod(len(strategies) for strategies in strategy_lists)
        if max_profiles is not None and profile_count > max_profiles:
            raise ValueError(
                f"Game has {profile_count} strategy profiles, above "
                f"max_profiles={max_profiles}"
            )

        profiles: list[StrategyProfile] = [
            dict(zip(player_ids, combo, strict=True))
            for combo in itertools.product(*strategy_lists)
        ]
        all_payoffs = _checked_payoffs(
            payoff_function.evaluate_all(
                profiles, game_state.players, game_state.context
            ),
            profiles,
        )
        payoff_vectors = [
            PayoffVector(profile=profile, payoffs=payoffs)
            for profile, payoffs in zip(profiles, all_payoffs, strict=True)
        ]

        return cls(
            id=game_id or _content_game_id(game_state, player_ids, payoff_vectors),
            players=game_state.players,
            payoff_vectors=payoff_vectors,
        )

    def payoffs_for_profile(self, profile: StrategyProfile) -> Optional[PayoffVector]:
        """Return the PayoffVector matching the given strategy profile, or None."""
        target = {actor_id: s.id for actor_id, s in profile.items()}
        for pv in self.payoff_vectors:
            candidate = {actor_id: s.id for actor_id, s in pv.profile.items()}
            if candidate == target:
                return pv
        return None

    def to_dict(self) -> JsonMap:
        return {
            "id": self.id,
            "player_ids": [p.actor.id for p in self.players],
            "payoff_vectors": [pv.to_dict() for pv in self.payoff_vectors],
        }
