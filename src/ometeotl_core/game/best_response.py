"""Best-response computation for normal-form games.

Given a NormalFormGame and a fixed opponent strategy profile, BestResponseCalculator
finds the strategy that maximises the focal actor's utility. Ranking uses the
rank_key tuple convention already established by StrategyRanker/RankedStrategy so
comparison semantics are identical across the game layer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import AbstractSet

from ometeotl_core.model.base import JsonMap
from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.utility import UtilityFrame

from .normal_form import NormalFormGame, StrategyProfile
from .utility import (
    _finite_comparison_vector,
    _require_mutually_comparable,
    preference_sort_key,
)


@dataclass
class BestResponseResult:
    """Best-response for one actor given a fixed opponent strategy profile."""

    actor_id: str
    opponent_profile: StrategyProfile
    best_strategy: Strategy
    best_utility: UtilityFrame
    all_responses: list[tuple[Strategy, UtilityFrame]] = field(default_factory=list)

    def to_dict(self) -> JsonMap:
        return {
            "actor_id": self.actor_id,
            "opponent_profile": {aid: s.id for aid, s in self.opponent_profile.items()},
            "best_strategy_id": self.best_strategy.id,
            "best_utility": self.best_utility.to_dict(),
            "all_responses": [
                {"strategy_id": s.id, "utility": f.to_dict()}
                for s, f in self.all_responses
            ],
        }


def _opponent_strategy_ids(
    actor_id: str,
    opponent_profile: StrategyProfile,
    strategies_by_player: Mapping[str, AbstractSet[str]],
) -> dict[str, str]:
    """Check an opponent profile against the players; return it as strategy ids.

    The one validation of the arguments of a best response, shared by
    ``BestResponseCalculator.compute`` (scan) and
    ``NormalFormAnalyzer.best_response`` (index), so the two refuse the same
    calls with the same messages.

    Args:
        strategies_by_player: actor id -> the strategy ids of that player.

    Raises:
        ValueError: ``actor_id`` is not a player (a non-string included),
            ``opponent_profile`` is not a mapping, holds the focal actor or an
            actor that is not a player, lacks a player, gives an opponent an
            object without a string ``id``, or a strategy that is not one of
            that opponent's.
    """
    player_ids = strategies_by_player.keys()
    if not isinstance(actor_id, str) or actor_id not in player_ids:
        raise ValueError(f"Actor '{actor_id}' is not a player in this game")
    if not isinstance(opponent_profile, Mapping):
        raise ValueError(
            "opponent_profile must map actor ids to strategies, "
            f"got {type(opponent_profile).__name__}"
        )

    for opp_id in opponent_profile:
        if opp_id == actor_id:
            raise ValueError("opponent_profile must not contain the focal actor")
        if opp_id not in player_ids:
            raise ValueError(f"Opponent '{opp_id}' is not a player in this game")

    expected_opponents = set(player_ids) - {actor_id}
    provided_opponents = set(opponent_profile.keys())
    missing_opponents = expected_opponents - provided_opponents
    if missing_opponents:
        raise ValueError(
            "opponent_profile is missing strategies for opponents: "
            f"{sorted(missing_opponents)}"
        )

    opponent_ids: dict[str, str] = {}
    for opp_id, strategy in opponent_profile.items():
        # Duck typing, as before: anything with a string id names a strategy.
        strategy_id = getattr(strategy, "id", None)
        if not isinstance(strategy_id, str):
            raise ValueError(
                f"opponent_profile gives '{opp_id}' a {type(strategy).__name__} "
                "without a string id, not a strategy"
            )
        if strategy_id not in strategies_by_player[opp_id]:
            raise ValueError(
                f"Strategy '{strategy_id}' is not a strategy of player '{opp_id}'"
            )
        opponent_ids[opp_id] = strategy_id
    return opponent_ids


def _require_rankable(
    actor_id: str,
    responses: Sequence[tuple[Strategy, UtilityFrame]],
) -> None:
    """Refuse responses that cannot be ranked into one answer.

    ``compute`` scans a matrix nobody checked (``NormalFormAnalyzer`` checks it
    once, at construction): a profile repeated in the matrix would list a
    strategy twice, and a NaN or frames of another framework would make the
    order of the ranking arbitrary. Both are refused here instead.
    """
    seen: set[str] = set()
    for strategy, _ in responses:
        if strategy.id in seen:
            raise ValueError(
                f"The matrix holds the profile of strategy '{strategy.id}' of "
                f"actor '{actor_id}' more than once for this opponent profile"
            )
        seen.add(strategy.id)
    try:
        _require_mutually_comparable(
            [frame for _, frame in responses],
            lambda i: f"the payoff of strategy '{responses[i][0].id}'",
        )
    except ValueError as exc:
        raise ValueError(
            f"Cannot rank the responses of actor '{actor_id}': {exc}"
        ) from exc


def _result_from_responses(
    actor_id: str,
    opponent_profile: StrategyProfile,
    responses: Sequence[tuple[Strategy, UtilityFrame]],
    vectors: Sequence[Sequence[float]],
) -> BestResponseResult:
    """Rank the focal actor's responses and build the best-response result.

    The one ranking of a best response, shared by the scan and the index:
    most preferred first, ties broken by ascending strategy id. Same key as
    ``StrategyRanker.rank_strategies``, so both always agree. ``vectors[i]`` is
    the comparison vector of ``responses[i]``, read by
    ``_finite_comparison_vector`` (the analyzer reads it once, at construction,
    so all its analyses rank the same snapshot). Callers guarantee that
    ``responses`` is not empty, that its strategy ids are distinct and its
    frames mutually comparable (the analyzer by its checks at construction,
    ``compute`` through ``_require_rankable``), so the order never depends on
    the order of ``responses``.
    """
    order = sorted(
        range(len(responses)),
        key=lambda i: preference_sort_key(vectors[i], responses[i][0].id),
    )
    responses_sorted = [responses[i] for i in order]
    best_strategy, best_utility = responses_sorted[0]

    return BestResponseResult(
        actor_id=actor_id,
        opponent_profile=dict(opponent_profile),
        best_strategy=best_strategy,
        best_utility=best_utility,
        all_responses=responses_sorted,
    )


class BestResponseCalculator:
    """Finds the best-response strategy for a focal actor against fixed opponents.

    Operates on a precomputed NormalFormGame so no re-evaluation is needed.
    Tie-breaking is deterministic: equal rank_keys are broken by strategy id
    (lexicographic), matching the convention in StrategyRanker.rank_strategies.
    """

    def compute(
        self,
        actor_id: str,
        opponent_profile: StrategyProfile,
        game: NormalFormGame,
    ) -> BestResponseResult:
        """Return the best-response for ``actor_id`` given fixed opponent strategies.

        Args:
            actor_id: The focal player whose best response is sought.
            opponent_profile: Fixed strategies for all other players (actor_id → Strategy).
            game: Precomputed NormalFormGame containing the full payoff matrix.

        Returns:
            BestResponseResult with the dominant strategy and a ranked list of all options.

        Raises:
            ValueError: If actor_id is not a player in the game, if opponent_profile
                is not a mapping or references unknown actors, if no matching
                payoff vectors are found, or if the responses cannot be ranked
                (a repeated profile, incomparable or non-finite frames).
        """
        opponent_strategy_ids = _opponent_strategy_ids(
            actor_id,
            opponent_profile,
            {
                p.actor.id: {getattr(s, "id", None) for s in p.strategies}
                for p in game.players
            },
        )

        responses: list[tuple[Strategy, UtilityFrame]] = []
        for pv in game.payoff_vectors:
            profile_opponent_ids = {
                aid: s.id for aid, s in pv.profile.items() if aid != actor_id
            }
            if profile_opponent_ids != opponent_strategy_ids:
                continue

            focal_strategy = pv.profile.get(actor_id)
            focal_frame = pv.payoffs.get(actor_id)
            if focal_strategy is None or focal_frame is None:
                continue
            responses.append((focal_strategy, focal_frame))

        if not responses:
            raise ValueError(
                f"No payoff vectors found for actor '{actor_id}' with the given opponent profile"
            )
        _require_rankable(actor_id, responses)
        vectors = [
            _finite_comparison_vector(frame, "a response") for _, frame in responses
        ]
        return _result_from_responses(actor_id, opponent_profile, responses, vectors)
