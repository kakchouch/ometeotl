"""Profile keys of an indexed payoff matrix: the one place that builds them.

A profile key is the tuple of strategy ids of a profile, in player order
(``ProfileKey``). The analyses work on a player and the profiles of its
opponents: these helpers split a key around the player's position and put it
back together, so the layout of a key is written once for the analyzer, the
dominance computation and the solution concepts.
"""

from __future__ import annotations

import itertools
from collections.abc import Sequence

from .normal_form import ProfileKey


def profile_dict(player_ids: Sequence[str], key: Sequence[str]) -> dict[str, str]:
    """Return a profile as ``{actor id: strategy id}``, in player order."""
    return dict(zip(player_ids, key, strict=True))


def opponent_profiles(
    strategy_lists: Sequence[Sequence[str]], position: int
) -> list[ProfileKey]:
    """Return every profile of the opponents of the player at ``position``.

    ``strategy_lists[i]`` holds the strategy ids of the ``i``-th player; the
    profiles follow the order of those lists (sort them first for a canonical
    order), each listing one strategy id per opponent, in player order.
    """
    return list(
        itertools.product(
            *(ids for index, ids in enumerate(strategy_lists) if index != position)
        )
    )


def with_strategy(opponents: ProfileKey, position: int, strategy_id: str) -> ProfileKey:
    """Return the profile key: ``opponents`` with ``strategy_id`` at ``position``."""
    return (*opponents[:position], strategy_id, *opponents[position:])


def without_player(key: ProfileKey, position: int) -> ProfileKey:
    """Return the opponents' part of ``key``: the player at ``position`` removed."""
    return (*key[:position], *key[position + 1 :])
