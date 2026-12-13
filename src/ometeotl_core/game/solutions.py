"""Pure Nash equilibria, maxmin strategies and Pareto optimality (F-41, F-42).

The computation behind ``NormalFormAnalyzer.pure_nash_equilibria``,
``NormalFormAnalyzer.maxmin_strategies`` and
``NormalFormAnalyzer.pareto_optimal_profiles``. Like ``dominance`` it works on
the comparison vectors the analyzer reads once from its checked matrix, and on
nothing else: no utility is ever added, scaled or averaged, so scalar and
lexicographic multi-criteria utilities are analysed alike.

One ranking serves the three concepts. Each player's distinct comparison
vectors are sorted with ``utility._compare_vectors`` (the order of
``compare_frames``, the one ordering of the game layer) and replaced by a dense
integer rank: equal vectors (``-0.0`` and ``0.0`` included) share a rank, a
better vector has a higher rank. Everything after that compares small integers.
Ranking (``rank_vectors``) costs O(d log d) vector comparisons per player, d the
number of distinct vectors of that player (at most the number of profiles).
The functions below take the rankings, not the vectors: ``NormalFormAnalyzer``
ranks each player once and keeps the ranking for every later analysis.

Definitions, for a complete game and a profile ``p`` (one strategy per player):

* ``p`` is a pure Nash equilibrium when no player has a STRICTLY preferred
  unilateral deviation. Indifference does not break it (F-42).
* The maxmin (security) strategies of a player are those whose worst outcome,
  over every profile of the opponents, is the best of the worst outcomes. That
  best worst outcome is the player's security level.
* ``q`` Pareto-dominates ``p`` when every player likes ``q`` at least as much as
  ``p`` and at least one prefers it strictly. A profile is Pareto-optimal when
  no profile dominates it. Two profiles with the same outcome for every player
  do not dominate each other.

Every result is canonical: players in the order of the game, strategy ids
ascending, profiles ordered by their tuple of strategy ids in player order.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cmp_to_key
from typing import Any

from ._profiles import opponent_profiles, profile_dict, with_strategy, without_player
from .dominance import ComparisonVector
from .normal_form import ProfileKey
from .utility import _compare_vectors

# profile -> the rank of one player's comparison vector there (higher = better).
RankTable = dict[ProfileKey, int]

# One player's ranking: its rank table and the vector of each rank (worst first).
PlayerRanking = tuple[RankTable, tuple[ComparisonVector, ...]]


def _canonical_level(vector: ComparisonVector) -> ComparisonVector:
    """Return a vector with ``-0.0`` written ``0.0``.

    Equal vectors are one level, whichever of them the matrix happened to hold
    first: a reported level must not depend on the order of the payoffs.
    """
    return tuple(value + 0.0 for value in vector)


def rank_vectors(vectors: Mapping[ProfileKey, ComparisonVector]) -> PlayerRanking:
    """Rank one player's comparison vectors, worst to best, once.

    Returns:
        ``(ranks, levels)``: ``ranks`` maps each profile to a dense integer
        (0 for the worst vectors present), equal vectors sharing a rank, and
        ``levels[rank]`` is the vector of that rank, ``-0.0`` written ``0.0``.
        The ranks are the order of ``_compare_vectors``: ``rank(a) < rank(b)``
        exactly when ``_compare_vectors(a, b) < 0``.
    """
    # Equal vectors collapse into one dict key (0.0 == -0.0, same hash).
    distinct = sorted(dict.fromkeys(vectors.values()), key=cmp_to_key(_compare_vectors))
    rank_of = {vector: rank for rank, vector in enumerate(distinct)}
    ranks = {key: rank_of[vector] for key, vector in vectors.items()}
    return ranks, tuple(_canonical_level(vector) for vector in distinct)


# ---------------------------------------------------------------------------
# Pure Nash equilibria
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PureNashResult:
    """The pure-strategy Nash equilibria of a game.

    Attributes:
        player_ids: the players' actor ids, in the order of the game.
        equilibria: the equilibrium profiles, ordered by their tuple of strategy
            ids; each profile lists one strategy id per player, in the order of
            ``player_ids``. Empty when the game has no pure equilibrium.
    """

    player_ids: tuple[str, ...]
    equilibria: tuple[ProfileKey, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return plain, canonical data: each profile is ``{actor: strategy}``."""
        return {
            "player_ids": list(self.player_ids),
            "equilibria": [
                profile_dict(self.player_ids, key) for key in self.equilibria
            ],
        }


def pure_nash_equilibria(
    player_ids: Sequence[str], ranks_by_player: Sequence[RankTable]
) -> PureNashResult:
    """Return the profiles where no player has a strictly preferred deviation.

    ``ranks_by_player[i]`` is the rank table of the ``i``-th player. For each
    player and each profile of the opponents, the player's best responses are
    the strategies tied at the top of its order; a profile is an equilibrium
    when every player's strategy is one of them. The best rank per opponent
    profile is found in one pass over the matrix, instead of re-scanning the k
    strategies of a player for each profile.

    Cost: O(n * P) integer comparisons, n players and P profiles, plus the
    O(n^2 * P) work of building and hashing the (n - 1)-tuple of opponents of
    each profile, for each player (twice).
    """
    survivors = set(ranks_by_player[0])
    for position, ranks in enumerate(ranks_by_player):
        best: dict[ProfileKey, int] = {}
        for key, rank in ranks.items():
            opponents = without_player(key, position)
            if opponents not in best or rank > best[opponents]:
                best[opponents] = rank
        survivors = {
            key
            for key in survivors
            if ranks[key] == best[without_player(key, position)]
        }
    return PureNashResult(tuple(player_ids), tuple(sorted(survivors)))


# ---------------------------------------------------------------------------
# Maxmin strategies
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StrategySecurity:
    """What one strategy of a player guarantees: its worst outcome.

    Attributes:
        strategy_id: the strategy.
        worst_level: the comparison vector of the strategy's worst outcome over
            every profile of the opponents, under the player's order.
        worst_against: the opponent profiles that attain it, ordered by their
            tuple of strategy ids; each lists one strategy id per opponent, in
            the order of ``MaxminResult.opponent_ids`` (a single empty profile
            when the player has no opponent).
    """

    strategy_id: str
    worst_level: ComparisonVector
    worst_against: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class MaxminResult:
    """The maxmin (security) strategies of one player.

    Attributes:
        actor_id: the player examined.
        opponent_ids: the other players' actor ids, in the order of the game.
        security_level: the best of the strategies' worst outcomes, as its
            comparison vector (ordinal: it is compared, never computed on).
        maxmin_strategies: the strategies whose worst outcome is the security
            level, ascending by id.
        strategies: every strategy of the player with its worst outcome,
            ascending by id.
    """

    actor_id: str
    opponent_ids: tuple[str, ...]
    security_level: ComparisonVector
    maxmin_strategies: tuple[str, ...]
    strategies: tuple[StrategySecurity, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return plain, canonical data: opponent profiles are ``{actor: strategy}``."""
        return {
            "actor_id": self.actor_id,
            "opponent_ids": list(self.opponent_ids),
            "security_level": list(self.security_level),
            "maxmin_strategies": list(self.maxmin_strategies),
            "strategies": [
                {
                    "strategy_id": item.strategy_id,
                    "worst_level": list(item.worst_level),
                    "worst_against": [
                        profile_dict(self.opponent_ids, opponents)
                        for opponents in item.worst_against
                    ],
                }
                for item in self.strategies
            ],
        }


def maxmin_strategies(
    actor_id: str,
    player_ids: Sequence[str],
    strategy_ids: Mapping[str, Sequence[str]],
    ranking: PlayerRanking,
) -> MaxminResult:
    """Return the strategies of ``actor_id`` with the best worst outcome.

    ``ranking`` is the player's ranking (``rank_vectors``). Cost: one pass over
    its k * m profiles (k strategies, m opponent profiles) of integer
    comparisons.
    """
    position = list(player_ids).index(actor_id)
    ranks, levels = ranking
    opponent_ids = tuple(pid for pid in player_ids if pid != actor_id)
    # Sorted lists: the opponent profiles come out in canonical order.
    against = opponent_profiles(
        [sorted(strategy_ids[pid]) for pid in player_ids], position
    )
    # Per strategy: its worst rank and the opponent profiles attaining it.
    worst: dict[str, tuple[int, list[tuple[str, ...]]]] = {}
    for strategy_id in sorted(strategy_ids[actor_id]):
        row = [ranks[with_strategy(opp, position, strategy_id)] for opp in against]
        low = min(row)
        worst[strategy_id] = (
            low,
            [opp for opp, rank in zip(against, row, strict=True) if rank == low],
        )
    security = max(low for low, _ in worst.values())
    return MaxminResult(
        actor_id=actor_id,
        opponent_ids=opponent_ids,
        security_level=levels[security],
        maxmin_strategies=tuple(
            sid for sid, (low, _) in worst.items() if low == security
        ),
        strategies=tuple(
            StrategySecurity(sid, levels[low], tuple(against))
            for sid, (low, against) in worst.items()
        ),
    )


# ---------------------------------------------------------------------------
# Pareto optimality
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParetoResult:
    """The Pareto-optimal profiles of a game.

    Attributes:
        player_ids: the players' actor ids, in the order of the game.
        optimal_profiles: the profiles no other profile Pareto-dominates,
            ordered by their tuple of strategy ids; each lists one strategy id
            per player, in the order of ``player_ids``. Never empty.
    """

    player_ids: tuple[str, ...]
    optimal_profiles: tuple[ProfileKey, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return plain, canonical data: each profile is ``{actor: strategy}``."""
        return {
            "player_ids": list(self.player_ids),
            "optimal_profiles": [
                profile_dict(self.player_ids, key) for key in self.optimal_profiles
            ],
        }


def _pareto_dominates(better: tuple[int, ...], worse: tuple[int, ...]) -> bool:
    """Whether the ranks ``better`` are all at least ``worse``, one strictly more."""
    return better != worse and all(
        mine >= theirs for mine, theirs in zip(better, worse, strict=True)
    )


def _pareto_front(outcomes: Mapping[ProfileKey, tuple[int, ...]]) -> list[ProfileKey]:
    """Return the undominated profiles, for any number of players.

    The profiles are visited from the best rank tuple to the worst
    (lexicographic order): a profile that dominates another has a greater tuple,
    so it is visited first. Dominance is transitive, so a profile is dominated
    by someone exactly when it is dominated by a member of the front built so
    far (the profiles visited that nobody dominated); each profile is therefore
    tested against the front only, never against every profile.

    Cost: an O(P log P) sort and at most P * F tests of n integers (F the
    number of distinct outcomes on the front, n the players). A game whose
    profiles are mostly optimal with distinct outcomes (F close to P) is still
    quadratic; with three players or more that happens, for instance, when the
    players' interests are strongly opposed.
    """
    front: list[tuple[int, ...]] = []
    optimal: list[ProfileKey] = []
    for key in sorted(outcomes, key=outcomes.__getitem__, reverse=True):
        ranks = outcomes[key]
        if not any(_pareto_dominates(member, ranks) for member in front):
            optimal.append(key)
            if not front or front[-1] != ranks:  # equal outcomes: one test suffices
                front.append(ranks)
    return optimal


def _pareto_front_of_two(
    outcomes: Mapping[ProfileKey, tuple[int, ...]],
) -> list[ProfileKey]:
    """Return the undominated profiles of a two-player game, in O(P log P).

    The general front is quadratic on a constant-sum game, where every profile
    is optimal; with two players a sweep avoids it. Profiles are grouped by the
    first player's rank, best group first. A profile is undominated exactly
    when its second rank is the best of its group (nothing ties the first rank
    and beats the second) and beats every second rank of the better groups
    (nothing beats the first rank without losing on the second).
    """
    by_first: dict[int, list[ProfileKey]] = {}
    for key, (first, _) in outcomes.items():
        by_first.setdefault(first, []).append(key)
    optimal: list[ProfileKey] = []
    best_above = -1  # the best second rank among the better groups (ranks >= 0)
    for first in sorted(by_first, reverse=True):
        group = by_first[first]
        top = max(outcomes[key][1] for key in group)
        if top > best_above:
            optimal.extend(key for key in group if outcomes[key][1] == top)
            best_above = top
    return optimal


def pareto_optimal_profiles(
    player_ids: Sequence[str], ranks_by_player: Sequence[RankTable]
) -> ParetoResult:
    """Return the profiles that no other profile Pareto-dominates.

    ``ranks_by_player[i]`` is the rank table of the ``i``-th player. Two
    players: an O(P log P) sweep (``_pareto_front_of_two``), whatever the game.
    Otherwise: each profile is tested against the current front only
    (``_pareto_front``), at most P * F tests. Both give the same profiles.
    """
    outcomes = {
        key: tuple(ranks[key] for ranks in ranks_by_player)
        for key in ranks_by_player[0]
    }
    find = _pareto_front_of_two if len(player_ids) == 2 else _pareto_front
    return ParetoResult(tuple(player_ids), tuple(sorted(find(outcomes))))
