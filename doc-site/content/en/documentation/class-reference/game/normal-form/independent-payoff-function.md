---
title: "IndependentPayoffFunction"
---

Source:
- [src/ometeotl_core/game/normal_form.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/normal_form.py)

Local role:
Concrete `PayoffFunction` where each player's utility depends only on their own strategy's terminal perception — no cross-actor projection.

Big-picture role:
Embodies the non-interference assumption: each actor's outcomes are determined solely by their own choices, regardless of what opponents do. This holds when actors compete over shared resources or space without one actor directly distorting another's perception — they coexist and compete, but do not manipulate each other's informational world.

Inheritance:
- `PayoffFunction`

Constructor:
- `IndependentPayoffFunction()` — stateless, no arguments

Methods:
- `evaluate(profile, players, context) -> dict[str, UtilityFrame]`
  - for each actor in `profile`, builds a `StrategyRanker` from the player's `utility_function` and calls `evaluate_strategy`
  - raises `ValueError` if the profile references an actor not present in `players`
- `evaluate_all(profiles, players, context) -> list[dict[str, UtilityFrame]]`
  - evaluates each (player, strategy) pair once and gives every profile its own deep copy of the frame: n·k evaluations instead of n·kⁿ for n players with k strategies each
  - pairs are told apart by actor id and strategy object identity within one call
  - falls back to one `evaluate` call per profile when `evaluate` is overridden (in a subclass or on the instance) or when a frame cannot be deep-copied

Important behavior:
- player evaluation is completely independent; opponent strategies do not influence a player's terminal perception
- each call creates a new `StrategyRanker` per player (lightweight: holds only a reference)
- the batch path assumes each player's utility function is deterministic for a given (strategy, context), as a payoff matrix does: a sampled or stateful utility gets one draw per pair, not one per profile. Override `evaluate` to evaluate per profile instead.

Example:

```python
from ometeotl_core.game.normal_form import NormalFormGame, IndependentPayoffFunction

# Non-interference assumption: each player's outcome depends only on their own strategy
payoff_fn = IndependentPayoffFunction()
game = NormalFormGame.from_game_state(game_state, payoff_fn)

# The matrix now contains one PayoffVector per strategy profile combination
print(len(game.payoff_vectors))
```

See also:
- [PayoffFunction](/ometeotl/documentation/class-reference/game/normal-form/payoff-function/)
- [StrategyRanker](/ometeotl/documentation/class-reference/game/utility/strategy-ranker/)
- [NormalFormGame](/ometeotl/documentation/class-reference/game/normal-form/normal-form-game/)
