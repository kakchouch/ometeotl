---
title: "BestResponseCalculator"
---

Source:
- [src/ometeotl_core/game/best_response.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/best_response.py)

Local role:
Finds the best-response strategy for a focal actor against a fixed set of opponent strategies, using a prebuilt `NormalFormGame`.

Big-picture role:
An actor can only reason about their best move relative to their beliefs about what others will do. BestResponseCalculator instantiates that conditional rationality: given fixed beliefs about opponents, it identifies the choice that maximises an actor's own outcomes. It is the minimal expression of strategic reasoning in a world where actors are finite, self-interested, and uncertain about each other.

Inheritance:
- standard class (stateless)

Constructor:
- `BestResponseCalculator()` — no arguments

Methods:
- `compute(actor_id, opponent_profile, game) -> BestResponseResult`
  - `actor_id: str` — the focal player whose best response is sought
  - `opponent_profile: StrategyProfile` — fixed strategies for all other players
  - `game: NormalFormGame` — prebuilt payoff matrix
  - returns `BestResponseResult` with the best strategy and all ranked options

Important behavior:
- filters `game.payoff_vectors` to rows where opponent strategy ids match `opponent_profile`
- ranks remaining options descending by `comparison_values` from the utility frame metadata, falling back to the raw utility value; ties broken ascending by strategy id — consistent with the `rank_key` convention in `RankedStrategy`
- an opponent's strategy is matched by its `id`: any object with a string `id` is accepted
- scans the matrix, so it also answers on an incomplete matrix, as long as the focal player has at least one response for this opponent profile
- raises `ValueError` if:
  - `actor_id` is not a player in the game (a non-string included);
  - `opponent_profile` is not a mapping;
  - a key in `opponent_profile` equals `actor_id`, or is not a player in the game;
  - `opponent_profile` lacks an opponent;
  - an opponent is given an object without a string `id`, or a strategy that is not one of its own (`Strategy 'w' is not a strategy of player 'a2'`);
  - no matching payoff vectors are found;
  - the responses cannot be ranked into one answer: the matrix holds the same focal strategy more than once for this opponent profile, or the focal player's frames are not mutually comparable under [compare_frames](/ometeotl/documentation/class-reference/game/utility/compare-frames/) (another framework, a NaN). Such a ranking would depend on the order of the matrix.
- the argument checks, their messages and the ranking are shared with [NormalFormAnalyzer.best_response](/ometeotl/documentation/class-reference/game/analysis/normal-form-analyzer/), which gives the same result on a complete matrix by index lookup instead of a scan

Example:

```python
from ometeotl_core.game.best_response import BestResponseCalculator
from ometeotl_core.game.normal_form import NormalFormGame, IndependentPayoffFunction

game = NormalFormGame.from_game_state(game_state, IndependentPayoffFunction())

calc = BestResponseCalculator()
result = calc.compute(
    actor_id="actor-1",
    opponent_profile={"actor-2": actor2_strategy},
    game=game,
)
print(result.best_strategy.id)
print(result.best_utility.scalar_value)
```

See also:
- [BestResponseResult](/ometeotl/documentation/class-reference/game/best-response/best-response-result/)
- [NormalFormGame](/ometeotl/documentation/class-reference/game/normal-form/normal-form-game/)
- [RankedStrategy](/ometeotl/documentation/class-reference/game/utility/ranked-strategy/)
- [NormalFormAnalyzer](/ometeotl/documentation/class-reference/game/analysis/normal-form-analyzer/)
