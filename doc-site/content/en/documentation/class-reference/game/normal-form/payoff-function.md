---
title: "PayoffFunction"
---

Source:
- [src/ometeotl_core/game/normal_form.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/normal_form.py)

Local role:
Abstract base class defining how joint payoffs are derived from a strategy profile.

Big-picture role:
The relationship between strategies and outcomes is not fixed — it depends on how actors interact, whether their decisions influence each other's conditions, and what theory of interference is assumed. PayoffFunction is the expression of that theory: it answers the question "given that everyone plays these strategies, what does each player end up with?"

Inheritance:
- ABC

Abstract methods:
- `evaluate(profile, players, context) -> dict[str, UtilityFrame]`
  - `profile: StrategyProfile` — actor_id → Strategy for every player
  - `players: list[PlayerProfile]` — all participating players
  - `context: JsonMap` — forwarded from `GameState.context`
  - returns a `UtilityFrame` per player

Methods:
- `evaluate_all(profiles, players, context) -> list[dict[str, UtilityFrame]]` — batch hook called by `NormalFormGame.from_game_state` with every profile of the game
  - default: calls `evaluate` once per profile, in order, so a subclass that only implements `evaluate` works unchanged
  - override it when work can be shared between profiles. It must return one mapping per profile, in the order of `profiles`, each holding a frame for exactly the players of that profile, and two mappings must not share a mutable frame. `from_game_state` checks the count and the players of each result and raises `ValueError` naming the profile; the order cannot be checked and is part of the contract.

Example:

```python
from ometeotl_core.game.normal_form import PayoffFunction
from ometeotl_core.game.utility import StrategyRanker

class MyPayoffFunction(PayoffFunction):
    """Evaluate each player independently using their own utility function."""

    def evaluate(self, profile, players, context):
        results = {}
        for pp in players:
            ranker = StrategyRanker(pp.utility_function)
            ranked = ranker.evaluate_strategy(profile[pp.actor.id], pp.actor, context)
            results[pp.actor.id] = ranked.utility_frame
        return results

game = NormalFormGame.from_game_state(game_state, MyPayoffFunction())
```

See also:
- [IndependentPayoffFunction](/ometeotl/documentation/class-reference/game/normal-form/independent-payoff-function/)
- [NormalFormGame](/ometeotl/documentation/class-reference/game/normal-form/normal-form-game/)
