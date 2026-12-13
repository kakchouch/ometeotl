"""Analysis of a complete normal-form game (F-41, F-42).

``NormalFormAnalyzer`` is the entry point of the ordinal solution concepts. It
checks ONCE that the payoff matrix of a ``NormalFormGame`` can be analysed, then
indexes it by the tuple of strategy ids in player order, so that every later
query is a lookup and never a scan of the matrix.

A game built by ``NormalFormGame.from_game_state`` is complete by construction,
but ``NormalFormGame(id=..., players=..., payoff_vectors=...)`` accepts any
list. An analysis of a matrix with a hole, a repeated profile or utilities that
cannot be compared would silently answer for another game, so the analyzer
refuses such a matrix with ``ValueError`` and a diagnosis naming the player or
the profile concerned. ``ValueError`` is the only exception it raises for a
malformed game.

The analyzer only reads each player's preference between two utility frames
(``compare_frames``, ``preference_sort_key``); it never adds, scales or
averages utilities, so scalar and lexicographic multi-criteria utilities are
analysed alike. It reads each frame's comparison vector once, at construction,
so the analyses compare vectors instead of validating frames again.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Mapping
from typing import Any, Sequence

from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.utility import UtilityFrame

from ._profiles import profile_dict, with_strategy
from .best_response import (
    BestResponseResult,
    _opponent_strategy_ids,
    _result_from_responses,
)
from .dominance import (
    ComparisonVector,
    DominatedStrategiesResult,
    IteratedEliminationResult,
    dominated_in_full_game,
    iterated_elimination,
)
from .game_state import PlayerProfile, _require_players
from .normal_form import NormalFormGame, PayoffVector, ProfileKey, StrategyProfile
from .solutions import (
    MaxminResult,
    ParetoResult,
    PlayerRanking,
    PureNashResult,
    RankTable,
    maxmin_strategies,
    pareto_optimal_profiles,
    pure_nash_equilibria,
    rank_vectors,
)
from .utility import _finite_comparison_vector, _require_mutually_comparable


def _strategy_ids_of(player: PlayerProfile) -> list[str]:
    """Return the strategy ids of a player, refusing none, a non-strategy or a repeat.

    Strategy ids are strings (``ObjectId``): the index and every lookup apply
    that one rule, so a profile that is indexed can always be looked up.
    """
    actor_id = player.actor.id
    strategy_ids: list[str] = []
    for position, strategy in enumerate(player.strategies):
        if not isinstance(strategy, Strategy) or not isinstance(strategy.id, str):
            raise ValueError(
                f"Player '{actor_id}': strategies[{position}] is not a Strategy "
                "with a string id"
            )
        strategy_ids.append(strategy.id)
    if not strategy_ids:
        raise ValueError(f"Player '{actor_id}' has no strategy")
    repeated = [sid for sid, count in Counter(strategy_ids).items() if count > 1]
    if repeated:
        raise ValueError(
            f"Player '{actor_id}' lists the strategy id(s) {repeated} more than once: "
            "a profile could not be told from another"
        )
    return strategy_ids


class NormalFormAnalyzer:
    """A checked, indexed payoff matrix: the base of the ordinal analyses.

    Building the analyzer checks the matrix once (``ValueError`` otherwise):

    * the players are at least one, with distinct actor ids;
    * within each player, strategies are ``Strategy`` objects with distinct
      string ids;
    * the profile of every payoff vector names exactly the players of the game,
      each with one of its own strategies (matched by strategy id);
    * every profile of the Cartesian product of the players' strategy ids
      appears exactly once (no missing profile, no duplicated profile);
    * every payoff vector holds a utility frame for exactly the players;
    * all the frames of ONE player are mutually comparable under
      ``compare_frames`` (same framework, consistent criteria labels, same
      vector length, finite real values). Frames of different players are never
      compared and may come from different frameworks.

    The analyzer is a snapshot: the payoff vectors, the players and their
    strategy ids are read once, at construction. Appending to or replacing
    ``game.payoff_vectors`` (or ``game.players``) afterwards does not affect it.
    The snapshot is shallow: the frames and strategies are the game's own, so
    editing one in place after construction is neither detected nor safe.
    ``payoff_vector`` returns copies of the vector's mappings for that reason.

    Memory is one dictionary entry per profile, O(product of the players'
    strategy counts), the size of the matrix itself, plus one comparison vector
    per player and profile.
    """

    def __init__(self, game: NormalFormGame) -> None:
        self._player_ids: list[str] = [p.actor.id for p in game.players]
        _require_players(self._player_ids, "NormalFormAnalyzer")
        self._strategy_ids: dict[str, list[str]] = {
            p.actor.id: _strategy_ids_of(p) for p in game.players
        }
        self._strategy_sets: dict[str, frozenset[str]] = {
            actor_id: frozenset(ids) for actor_id, ids in self._strategy_ids.items()
        }
        self._index: dict[ProfileKey, PayoffVector] = self._index_vectors(
            list(game.payoff_vectors)
        )
        self._check_complete()
        self._check_comparable()
        self._comparison: dict[str, dict[ProfileKey, ComparisonVector]] = (
            self._read_comparison_vectors()
        )
        # Each player's ranking, computed on first use and kept: the snapshot
        # never changes. Two threads may both compute one; they get equal
        # rankings and the last assignment wins, so no lock is needed.
        self._rankings: dict[str, PlayerRanking] = {}

    # ------------------------------------------------------------------
    # Accessors
    # ------------------------------------------------------------------

    @property
    def player_ids(self) -> list[str]:
        """The players' actor ids, in the order of the game."""
        return list(self._player_ids)

    def strategy_ids(self, actor_id: str) -> list[str]:
        """Return a player's strategy ids, in that player's order.

        Raises:
            ValueError: ``actor_id`` is not a player of the game.
        """
        self._require_player(actor_id)
        return list(self._strategy_ids[actor_id])

    def _require_player(self, actor_id: str) -> None:
        """Refuse an ``actor_id`` that is not a player of the game."""
        if not isinstance(actor_id, str) or actor_id not in self._strategy_ids:
            raise ValueError(f"Actor '{actor_id}' is not a player in this game")

    def payoff_vector(self, choice: Mapping[str, str]) -> PayoffVector:
        """Return the payoff vector of a profile: one lookup, no scan.

        The vector returned has its own ``profile`` and ``payoffs`` mappings,
        so replacing an entry in them does not reach the analyzer; the
        strategies and frames inside are the matrix's own and must not be
        edited in place.

        Args:
            choice: actor id -> strategy id, covering exactly the players.

        Raises:
            ValueError: ``choice`` names an actor that is not a player, lacks a
                player, or gives a player a strategy id that is not its own.
        """
        if not isinstance(choice, Mapping):
            raise ValueError(
                "choice must map actor ids to strategy ids, "
                f"got {type(choice).__name__}"
            )
        vector = self._index[self._key_of(dict(choice), "choice")]
        return PayoffVector(profile=dict(vector.profile), payoffs=dict(vector.payoffs))

    # ------------------------------------------------------------------
    # Best response on the index
    # ------------------------------------------------------------------

    def best_response(
        self, actor_id: str, opponent_profile: StrategyProfile
    ) -> BestResponseResult:
        """Return the best response of ``actor_id`` to fixed opponents.

        Same answer as ``BestResponseCalculator().compute(actor_id,
        opponent_profile, game)`` on a complete game (same best strategy, same
        ``all_responses`` order, ties broken by ascending strategy id), but the
        k profiles of the focal player are looked up in the index instead of
        scanning the matrix.

        Args:
            actor_id: the focal player.
            opponent_profile: actor id -> Strategy for every other player;
                strategies are matched by id.

        Raises:
            ValueError: ``actor_id`` is not a player, ``opponent_profile`` is
                not a mapping, holds the focal actor or an actor that is not a
                player, lacks a player, or gives an opponent a strategy that is
                not its own.
        """
        opponent_ids = _opponent_strategy_ids(
            actor_id, opponent_profile, self._strategy_sets
        )
        focal = self._player_ids.index(actor_id)
        opponents = tuple(
            opponent_ids[pid] for pid in self._player_ids if pid != actor_id
        )
        responses: list[tuple[Strategy, UtilityFrame]] = []
        vectors: list[ComparisonVector] = []
        for strategy_id in self._strategy_ids[actor_id]:
            key = with_strategy(opponents, focal, strategy_id)
            vector = self._index[key]
            responses.append((vector.profile[actor_id], vector.payoffs[actor_id]))
            # Ranked on the vectors read at construction, as every analysis is.
            vectors.append(self._comparison[actor_id][key])
        return _result_from_responses(actor_id, opponent_profile, responses, vectors)

    # ------------------------------------------------------------------
    # Dominance
    # ------------------------------------------------------------------

    def dominated_strategies(
        self, actor_id: str, *, weak: bool = False
    ) -> DominatedStrategiesResult:
        """Return the strategies of ``actor_id`` dominated in the FULL game.

        Strategy ``t`` strictly dominates ``s`` when ``actor_id`` strictly
        prefers ``t`` to ``s`` against every profile of the opponents; it
        weakly dominates ``s`` when ``t`` is at least as good against every
        profile and strictly better against at least one. Preference is the
        player's own order on its utility frames (``compare_frames``, higher is
        better); utilities are never added or averaged. Only pure strategies
        of the same player dominate: dominance by a mixed strategy needs
        cardinal utilities and is out of scope.

        With ``weak=True`` a strategy is reported when it is weakly dominated,
        which includes the strictly dominated ones. Each reported strategy
        lists ALL the strategies that dominate it, ascending by id, and is
        marked as removed in round 1: the first step of
        ``iterated_elimination`` on the full game. The result is the same
        whatever the order of the strategies and of the payoff vectors.

        Args:
            actor_id: the player examined.
            weak: ``False`` (default) for strict dominance, ``True`` for weak.

        Raises:
            ValueError: ``actor_id`` is not a player, or ``weak`` is not a bool.
        """
        self._require_player(actor_id)
        return dominated_in_full_game(
            actor_id,
            self._player_ids,
            self._strategy_ids,
            self._comparison,
            weak=weak,
        )

    def iterated_elimination(self, *, weak: bool = False) -> IteratedEliminationResult:
        """Eliminate dominated strategies round after round (F-42).

        Each round examines every player in the game left by the previous
        rounds, collects every strategy dominated in it (strictly dominated,
        or weakly dominated with ``weak=True``; see ``dominated_strategies``),
        and removes them ALL at once, for all players. Rounds repeat until one
        removes nothing. The procedure is the same for strict and weak
        dominance. Strict elimination ends in the same game whatever the order
        of removals; weak elimination does not, which is why the simultaneous
        order is fixed here. At least one strategy per player always survives.

        The result lists, for each eliminated strategy, its player, its round
        (from 1) and ALL its dominators in that round's game, then the
        survivors of each player, ascending by id. Same game, same result
        whatever the order of the strategies and of the payoff vectors; players
        are listed in the order of the game.

        Cost: per round and player, O(k^2 * m) comparisons of cached vectors,
        k the strategies left and m the opponent profiles left.

        Raises:
            ValueError: ``weak`` is not a bool.
        """
        return iterated_elimination(
            self._player_ids, self._strategy_ids, self._comparison, weak=weak
        )

    # ------------------------------------------------------------------
    # Pure Nash, maxmin, Pareto
    # ------------------------------------------------------------------

    def pure_nash_equilibria(self) -> PureNashResult:
        """Return the pure-strategy Nash equilibria of the game.

        A profile is an equilibrium when no player has a STRICTLY preferred
        unilateral deviation: every player's strategy is among its best
        responses (all the strategies tied at the top of its order) to the
        others' strategies. Indifference does not break an equilibrium (F-42).
        Only the players' order on their utility frames is read; utilities are
        never added or averaged. The result lists the equilibria ordered by
        their tuple of strategy ids in player order, whatever the order of the
        strategies and of the payoff vectors; it is empty when there is none
        in pure strategies (mixed equilibria need cardinal utilities and are
        out of scope).

        Cost: one ranking of the vectors per player (kept for every later
        analysis of this analyzer), then O(n * P) integer comparisons and the
        O(n^2 * P) work of building each profile's tuple of opponents, n the
        players and P the profiles.
        """
        return pure_nash_equilibria(self._player_ids, self._rank_tables())

    def maxmin_strategies(self, actor_id: str) -> MaxminResult:
        """Return the maxmin (security) strategies of ``actor_id``.

        The worst outcome of a strategy is the least preferred of its outcomes
        over every profile of the opponents; the maxmin strategies are those
        whose worst outcome is the best of these. That outcome is the security
        level, reported as its comparison vector. The result also lists, for
        each strategy (ascending by id), its worst outcome and the opponent
        profiles that attain it. With no opponent the maxmin strategies are the
        player's best strategies.

        Cost: one ranking of the player's vectors (kept), then one pass over
        its profiles.

        Raises:
            ValueError: ``actor_id`` is not a player of the game.
        """
        self._require_player(actor_id)
        return maxmin_strategies(
            actor_id, self._player_ids, self._strategy_ids, self._ranking(actor_id)
        )

    def pareto_optimal_profiles(self) -> ParetoResult:
        """Return the profiles that no other profile Pareto-dominates.

        A profile ``q`` dominates ``p`` when every player likes ``q`` at least
        as much as ``p`` and at least one prefers it strictly; profiles with
        the same outcome for every player do not dominate each other. Each
        player's order is its own: utilities of different players are never
        compared, added or averaged.

        Cost: one ranking per player (kept), then O(P log P) with two players,
        whatever the game (a constant-sum game, where every profile is
        optimal, included). With three players or more each profile is tested
        against the current front of optimal profiles only: at most P * F
        tests, F the number of distinct optimal outcomes (quadratic only when
        nearly every profile is optimal with its own outcome).
        """
        return pareto_optimal_profiles(self._player_ids, self._rank_tables())

    def _ranking(self, actor_id: str) -> PlayerRanking:
        """Return a player's ranking of its vectors, ranked on first use only."""
        ranking = self._rankings.get(actor_id)
        if ranking is None:
            ranking = rank_vectors(self._comparison[actor_id])
            self._rankings[actor_id] = ranking
        return ranking

    def _rank_tables(self) -> list[RankTable]:
        """Return every player's rank table, in player order."""
        return [self._ranking(actor_id)[0] for actor_id in self._player_ids]

    # ------------------------------------------------------------------
    # Checks made once, at construction
    # ------------------------------------------------------------------

    def _describe(self, key: Sequence[str]) -> str:
        """Return a profile as ``{actor id: strategy id}``, for a diagnosis."""
        return str(profile_dict(self._player_ids, key))

    def _key_of(self, ids: dict[str, Any], where: str) -> ProfileKey:
        """Return the index key of ``actor id -> strategy id``, or refuse it.

        The one validation of a profile, used for the matrix (at construction)
        and for a caller's choice (``payoff_vector``).
        """
        extra = [actor_id for actor_id in ids if actor_id not in self._strategy_sets]
        if extra:
            raise ValueError(
                f"{where}: the profile {ids} names {extra}, which are not "
                "players of this game"
            )
        missing = [actor_id for actor_id in self._player_ids if actor_id not in ids]
        if missing:
            raise ValueError(
                f"{where}: the profile {ids} has no strategy for the players {missing}"
            )
        for actor_id in self._player_ids:
            strategy_id = ids[actor_id]
            if (
                not isinstance(strategy_id, str)
                or strategy_id not in self._strategy_sets[actor_id]
            ):
                raise ValueError(
                    f"{where}: the profile {ids} gives player '{actor_id}' the "
                    f"strategy {strategy_id!r}, which is not one of its strategies"
                )
        return tuple(ids[actor_id] for actor_id in self._player_ids)

    def _index_vectors(
        self, vectors: Sequence[PayoffVector]
    ) -> dict[ProfileKey, PayoffVector]:
        """Index the vectors by profile; refuse a malformed or repeated one."""
        index: dict[ProfileKey, PayoffVector] = {}
        for position, vector in enumerate(vectors):
            where = f"payoff_vectors[{position}]"
            key = self._profile_key(where, vector)
            if key in index:
                raise ValueError(
                    f"Duplicated profile: {where} repeats the profile "
                    f"{self._describe(key)}, which is already in the matrix"
                )
            self._check_payoffs(where, vector, key)
            index[key] = vector
        return index

    def _profile_key(self, where: str, vector: PayoffVector) -> ProfileKey:
        """Return the key of a vector's profile, refusing an unusable profile."""
        if not isinstance(vector, PayoffVector):
            raise ValueError(
                f"{where} is a {type(vector).__name__}, not a PayoffVector"
            )
        if not isinstance(vector.profile, Mapping):
            raise ValueError(f"{where} has no profile mapping actors to strategies")
        ids: dict[str, Any] = {}
        for actor_id, strategy in vector.profile.items():
            if not isinstance(strategy, Strategy):
                raise ValueError(
                    f"{where}: the profile gives '{actor_id}' a "
                    f"{type(strategy).__name__}, not a Strategy"
                )
            ids[actor_id] = strategy.id
        return self._key_of(ids, where)

    def _check_payoffs(self, where: str, vector: PayoffVector, key: ProfileKey) -> None:
        """Refuse a vector that lacks a frame for a player or holds an extra one."""
        profile = self._describe(key)
        if not isinstance(vector.payoffs, Mapping):
            raise ValueError(
                f"{where} (profile {profile}) has no payoffs mapping actors to frames"
            )
        extra = [a for a in vector.payoffs if a not in self._strategy_sets]
        if extra:
            raise ValueError(
                f"{where} (profile {profile}): payoffs are given for {extra}, "
                "which are not players of this game"
            )
        missing = [a for a in self._player_ids if a not in vector.payoffs]
        if missing:
            raise ValueError(
                f"{where} (profile {profile}): missing payoff for the players {missing}"
            )
        for actor_id in self._player_ids:
            frame = vector.payoffs[actor_id]
            if not isinstance(frame, UtilityFrame):
                raise ValueError(
                    f"{where} (profile {profile}): the payoff of player "
                    f"'{actor_id}' is a {type(frame).__name__}, not a UtilityFrame"
                )

    def _check_complete(self) -> None:
        """Refuse a matrix that lacks a profile of the Cartesian product.

        Every indexed key is a distinct profile of the product (checked while
        indexing), so the matrix is complete exactly when it has as many
        entries as the product has profiles.
        """
        expected = math.prod(len(ids) for ids in self._strategy_ids.values())
        if len(self._index) == expected:
            return
        # At most len(index) + 1 keys are drawn: the first absent one is found.
        first = next(
            key
            for key in itertools.product(*self._strategy_ids.values())
            if key not in self._index
        )
        raise ValueError(
            f"Missing profile: {expected - len(self._index)} of the {expected} "
            f"profiles have no payoff vector, the first being {self._describe(first)}"
        )

    def _check_comparable(self) -> None:
        """Refuse a player whose frames cannot all be compared with each other."""
        keys = list(self._index)
        for actor_id in self._player_ids:
            frames = [self._index[key].payoffs[actor_id] for key in keys]
            try:
                _require_mutually_comparable(
                    frames,
                    lambda i: f"the payoff at profile {self._describe(keys[i])}",
                )
            except ValueError as exc:
                raise ValueError(
                    f"Player '{actor_id}' has utilities it cannot compare: {exc}"
                ) from exc

    def _read_comparison_vectors(self) -> dict[str, dict[ProfileKey, ComparisonVector]]:
        """Read, once, the vector each player's utility is compared on.

        The same extraction ``compare_frames`` uses, so a cached comparison
        always agrees with it. Called after the checks: no frame can fail here.
        """
        return {
            actor_id: {
                key: _finite_comparison_vector(vector.payoffs[actor_id], "a payoff")
                for key, vector in self._index.items()
            }
            for actor_id in self._player_ids
        }
