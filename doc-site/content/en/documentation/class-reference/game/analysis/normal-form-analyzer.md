---
title: "NormalFormAnalyzer"
---

Source:
- [src/ometeotl_core/game/analysis.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/analysis.py)

Local role:
A checked, indexed payoff matrix: checks once that a `NormalFormGame` can be analysed, then answers every query by a lookup instead of a scan of the matrix.

Big-picture role:
The ordinal solution concepts of the game layer (F-41) all read the same thing: what each player gets at each profile, and whether one outcome is better for that player than another. Their answer is only meaningful on a complete matrix whose utilities a player can compare. `NormalFormGame.from_game_state` builds such a matrix, but `NormalFormGame(...)` accepts any list of payoff vectors; analysing a matrix with a hole or a repeated profile would silently answer for another game. The analyzer is the place where that is checked, once, before any analysis.

Inheritance:
- standard class

Constructor:
- `NormalFormAnalyzer(game: NormalFormGame)`

Checks at construction (raises `ValueError`, naming the player or the profile concerned):
- at least one player, with distinct actor ids (the same rule and messages as `GameState` and `NormalFormGame`);
- each player lists at least one strategy, every entry is a `Strategy` with a string id, and no id is repeated;
- every payoff vector is a `PayoffVector` whose profile names exactly the players, each with one of its own strategies (matched by id);
- every profile of the Cartesian product of the players' strategies appears exactly once: a missing profile is reported with the count and the first one missing, a duplicated one with its position;
- every payoff vector holds a `UtilityFrame` for exactly the players;
- all the frames of one player are mutually comparable under [compare_frames](/ometeotl/documentation/class-reference/game/utility/compare-frames/) (same framework, consistent criteria labels, same vector length, finite real values). Frames of different players are never compared and may come from different frameworks.

`ValueError` is the only exception it raises for a malformed game.

Accessors:
- `player_ids -> list[str]` — the players' actor ids, in the order of the game
- `strategy_ids(actor_id) -> list[str]` — a player's strategy ids, in that player's order; `ValueError` for an actor that is not a player
- `payoff_vector(choice: Mapping[str, str]) -> PayoffVector` — the payoff vector of a profile given as `actor id -> strategy id`, one lookup; `ValueError` if `choice` is not a mapping, names an actor that is not a player, lacks a player, or gives a player a strategy id that is not its own

Methods:
- `best_response(actor_id, opponent_profile) -> BestResponseResult`
  - same arguments, checks and errors as [BestResponseCalculator.compute](/ometeotl/documentation/class-reference/game/best-response/best-response-calculator/), without the `game` argument
  - same result as `compute` on the same game (same best strategy, same `all_responses` order, ties broken by ascending strategy id), but the focal player's k profiles are looked up in the index: O(k) instead of a scan of the whole matrix

Important behavior:
- **Snapshot.** The players, strategy ids and payoff vectors are read once. Appending to or replacing `game.payoff_vectors` or `game.players` afterwards does not affect the analyzer.
- **Shallow snapshot.** The strategies and frames are the game's own. `payoff_vector` returns a vector with its own `profile` and `payoffs` mappings, so replacing an entry in them does not reach the analyzer, but editing a frame or a strategy in place after construction is neither detected nor safe.
- **Ordinal only.** It reads each player's preference between two frames and never adds, scales or averages utilities, so scalar and lexicographic multi-criteria utilities are analysed alike.
- **Memory.** One dictionary entry per profile, the size of the matrix itself.

Example:

```python
from ometeotl_core.game import IndependentPayoffFunction, NormalFormAnalyzer, NormalFormGame

game = NormalFormGame.from_game_state(game_state, IndependentPayoffFunction())
analyzer = NormalFormAnalyzer(game)        # ValueError if the matrix cannot be analysed

vector = analyzer.payoff_vector({"actor-1": "cooperate", "actor-2": "defect"})
result = analyzer.best_response("actor-1", {"actor-2": actor2_strategy})
print(result.best_strategy.id)
```

See also:
- [NormalFormGame](/ometeotl/documentation/class-reference/game/normal-form/normal-form-game/)
- [BestResponseCalculator](/ometeotl/documentation/class-reference/game/best-response/best-response-calculator/)
- [compare_frames](/ometeotl/documentation/class-reference/game/utility/compare-frames/)
