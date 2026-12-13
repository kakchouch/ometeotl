"""Dominance and iterated elimination of dominated strategies (F-41, F-42).

The computation behind ``NormalFormAnalyzer.dominated_strategies`` and
``NormalFormAnalyzer.iterated_elimination``. It works on the comparison
vectors the analyzer reads once from its checked matrix, and on nothing else:
a player's preference between two utilities is the lexicographic order of
their vectors (``utility._compare_vectors``, the order of ``compare_frames``).
No utility is ever added, scaled or averaged, so scalar and lexicographic
multi-criteria utilities are analysed alike.

Definitions, for a player and its pure strategies ``s`` and ``t`` in a game
(the full game, or a game reduced by earlier eliminations). The opponent
profiles are the combinations of the opponents' strategies still present.

* ``t`` strictly dominates ``s`` when, against every opponent profile, the
  player strictly prefers ``t`` to ``s``.
* ``t`` weakly dominates ``s`` when, against every opponent profile, the player
  likes ``t`` at least as much as ``s``, and strictly prefers it against at
  least one.

Both relations are irreflexive and transitive, so a finite set of strategies
always keeps at least one undominated strategy: no player is ever left without
a strategy. Dominance by a MIXED strategy is out of scope: it needs cardinal
utilities (expected values), which the game layer never uses; it belongs in an
adapter.

The elimination procedure is the one of F-42 and is the same for strict and
weak dominance. Weak-dominance elimination is order-dependent in theory (two
different sequences of removals can end in different games), so the order is
part of the definition: each round examines EVERY player in the game as it
stands at the start of the round, collects all the strategies dominated in it,
removes them all at once, and the rounds repeat until one removes nothing.
"""

from __future__ import annotations

import itertools
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from .normal_form import ProfileKey
from .utility import _compare_vectors

# One player's utility at one profile, as the vector it is compared on.
ComparisonVector = tuple[float, ...]

# actor id -> profile -> that player's comparison vector at that profile.
ComparisonTable = Mapping[str, Mapping[ProfileKey, ComparisonVector]]


def _require_weak_flag(weak: Any) -> None:
    """Refuse a ``weak`` that is not a ``bool`` (``"false"`` and ``0`` included)."""
    if not isinstance(weak, bool):
        raise ValueError(f"weak must be a bool, got {type(weak).__name__}")


@dataclass(frozen=True)
class DominatedStrategy:
    """One dominated strategy, the round it was removed in and who dominates it.

    Attributes:
        actor_id: the player the strategy belongs to.
        strategy_id: the dominated strategy.
        round: the round of the elimination, counted from 1. A single-step
            result (``dominated_strategies``) is round 1: the first round of
            the procedure, restricted to one player.
        dominators: ALL the strategies of that player that dominate it in the
            game reduced at the start of that round (strictly or weakly, as
            asked), ascending by id. Some of them may be removed in the same
            round, by another dominator.
    """

    actor_id: str
    strategy_id: str
    round: int
    dominators: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return plain data: ``dominators`` is a list, the rest is as stored."""
        return {
            "actor_id": self.actor_id,
            "strategy_id": self.strategy_id,
            "round": self.round,
            "dominators": list(self.dominators),
        }


@dataclass(frozen=True)
class DominatedStrategiesResult:
    """The strategies of one player dominated in the full game (one step).

    Attributes:
        actor_id: the player examined.
        weak: ``False`` for strictly dominated strategies; ``True`` for weakly
            dominated ones, which includes the strictly dominated ones.
        dominated: the dominated strategies, ascending by strategy id; every
            entry has ``round == 1``. Empty when the player has none.
    """

    actor_id: str
    weak: bool
    dominated: tuple[DominatedStrategy, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return plain, canonical data (strategies ascending by id)."""
        return {
            "actor_id": self.actor_id,
            "weak": self.weak,
            "dominated": [item.to_dict() for item in self.dominated],
        }


@dataclass(frozen=True)
class IteratedEliminationResult:
    """The outcome of the iterated elimination of dominated strategies.

    Attributes:
        weak: ``False`` for strict dominance, ``True`` for weak dominance.
        rounds: the number of rounds that removed something (0: nothing is
            dominated in the full game).
        eliminations: every removed strategy, ordered by round, then player
            (order of the game), then strategy id.
        surviving: actor id -> the strategies left, ascending by id; players
            in the order of the game, none of them ever empty. Read-only.

    Like the other results it can be hashed, copied and pickled: the read-only
    view is rebuilt from a plain dict, and the hash covers the survivors in
    player order.
    """

    weak: bool
    rounds: int
    eliminations: tuple[DominatedStrategy, ...]
    surviving: Mapping[str, tuple[str, ...]]

    def __post_init__(self) -> None:
        # A frozen dataclass whose dict could still be edited would not be one.
        survivors = {actor: tuple(ids) for actor, ids in self.surviving.items()}
        object.__setattr__(self, "surviving", MappingProxyType(survivors))

    def __hash__(self) -> int:
        # The generated hash would hash the mapping proxy, which cannot be.
        return hash(
            (self.weak, self.rounds, self.eliminations, tuple(self.surviving.items()))
        )

    def __reduce__(self) -> tuple[Any, tuple[Any, ...]]:
        # copy, deepcopy and pickle rebuild from a plain dict: a mapping proxy
        # cannot be pickled, and __post_init__ makes the view read-only again.
        return (
            type(self),
            (self.weak, self.rounds, self.eliminations, dict(self.surviving)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Return plain, canonical data: players in game order, ids ascending."""
        return {
            "weak": self.weak,
            "rounds": self.rounds,
            "eliminations": [item.to_dict() for item in self.eliminations],
            "surviving": {actor: list(ids) for actor, ids in self.surviving.items()},
        }


def _dominates(
    better: Sequence[ComparisonVector], worse: Sequence[ComparisonVector], *, weak: bool
) -> bool:
    """Whether the row ``better`` dominates the row ``worse``.

    Each row holds one player's vector for one of its strategies against every
    opponent profile, in the same order. The first profile where ``better`` is
    worse settles it (and so does a tie when the dominance must be strict);
    otherwise the dominance holds when ``better`` wins somewhere (weak) or
    everywhere (strict, where a tie has already answered).
    """
    wins = False
    for mine, theirs in zip(better, worse, strict=True):
        order = _compare_vectors(mine, theirs)
        if order < 0 or (order == 0 and not weak):
            return False
        wins = wins or order > 0
    return wins


def _dominators_by_strategy(
    position: int,
    alive: Sequence[Sequence[str]],
    vectors: Mapping[ProfileKey, ComparisonVector],
    *,
    weak: bool,
) -> dict[str, tuple[str, ...]]:
    """Return strategy id -> its dominators, for each dominated strategy of a player.

    The game examined is the one the players still have: ``alive[i]`` holds the
    strategy ids left to the ``i``-th player. ``position`` is the examined
    player and ``vectors`` its comparison vectors, over the full matrix.

    Cost: the player's rows are built once (``k`` strategies against ``m``
    opponent profiles), then every ordered pair of strategies is compared,
    O(k^2 * m) comparisons at worst.
    """
    own = alive[position]
    opponents = list(
        itertools.product(*(ids for i, ids in enumerate(alive) if i != position))
    )
    rows: dict[str, list[ComparisonVector]] = {
        strategy_id: [
            vectors[(*opponent[:position], strategy_id, *opponent[position:])]
            for opponent in opponents
        ]
        for strategy_id in own
    }
    found: dict[str, tuple[str, ...]] = {}
    for strategy_id in own:
        dominators = [
            other
            for other in own
            if other != strategy_id
            and _dominates(rows[other], rows[strategy_id], weak=weak)
        ]
        if dominators:
            found[strategy_id] = tuple(sorted(dominators))
    return found


def dominated_in_full_game(
    actor_id: str,
    player_ids: Sequence[str],
    strategy_ids: Mapping[str, Sequence[str]],
    table: ComparisonTable,
    *,
    weak: bool,
) -> DominatedStrategiesResult:
    """Return the strategies of ``actor_id`` dominated by another one of its own.

    One step on the full game, nothing removed: the first round of
    ``iterated_elimination``, for one player.
    """
    _require_weak_flag(weak)
    alive = [strategy_ids[player_id] for player_id in player_ids]
    found = _dominators_by_strategy(
        list(player_ids).index(actor_id), alive, table[actor_id], weak=weak
    )
    return DominatedStrategiesResult(
        actor_id=actor_id,
        weak=weak,
        dominated=tuple(
            DominatedStrategy(actor_id, strategy_id, 1, found[strategy_id])
            for strategy_id in sorted(found)
        ),
    )


def iterated_elimination(
    player_ids: Sequence[str],
    strategy_ids: Mapping[str, Sequence[str]],
    table: ComparisonTable,
    *,
    weak: bool,
) -> IteratedEliminationResult:
    """Eliminate dominated strategies round after round (the procedure of F-42).

    In each round, every player's dominated strategies are computed in the
    game as it stood at the START of the round, and only then are they all
    removed. Rounds stop when one removes nothing. The result does not depend
    on the order of the players' strategies, nor on the order of the payoffs.
    """
    _require_weak_flag(weak)
    alive = [list(strategy_ids[player_id]) for player_id in player_ids]
    eliminations: list[DominatedStrategy] = []
    rounds = 0
    while True:
        # Every player is examined before anything is removed: the removals of
        # this round never change what another player is compared against in it.
        found = [
            _dominators_by_strategy(position, alive, table[player_id], weak=weak)
            for position, player_id in enumerate(player_ids)
        ]
        if not any(found):
            break
        rounds += 1
        for position, player_id in enumerate(player_ids):
            eliminations.extend(
                DominatedStrategy(
                    player_id, strategy_id, rounds, found[position][strategy_id]
                )
                for strategy_id in sorted(found[position])
            )
            alive[position] = [
                strategy_id
                for strategy_id in alive[position]
                if strategy_id not in found[position]
            ]
            # Dominance is irreflexive and transitive: a maximal strategy
            # exists. Checked explicitly (not by assert, which -O strips): an
            # empty survivor set would break every analysis built on it.
            if not alive[position]:
                raise RuntimeError(
                    f"Dominance elimination removed every strategy of player "
                    f"'{player_id}': the dominance relation is no longer a strict "
                    "partial order (internal error)"
                )
    return IteratedEliminationResult(
        weak=weak,
        rounds=rounds,
        eliminations=tuple(eliminations),
        surviving={
            player_id: tuple(sorted(alive[position]))
            for position, player_id in enumerate(player_ids)
        },
    )
