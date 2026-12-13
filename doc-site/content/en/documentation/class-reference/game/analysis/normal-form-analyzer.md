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
- `dominated_strategies(actor_id, *, weak=False) -> DominatedStrategiesResult`
  - the strategies of `actor_id` dominated in the full game by another of its pure strategies, ascending by id, each with all its dominators
  - `ValueError` if `actor_id` is not a player or `weak` is not a bool
- `iterated_elimination(*, weak=False) -> IteratedEliminationResult`
  - iterated elimination of dominated strategies, by the procedure of F-42 (below)
  - `ValueError` if `weak` is not a bool
- `pure_nash_equilibria() -> PureNashResult`
  - the profiles where no player has a strictly preferred unilateral deviation (see Solution concepts)
- `maxmin_strategies(actor_id) -> MaxminResult`
  - the strategies of `actor_id` whose worst outcome is the best, with the security level; `ValueError` if `actor_id` is not a player
- `pareto_optimal_profiles() -> ParetoResult`
  - the profiles no other profile Pareto-dominates

Dominance:
- `t` **strictly dominates** `s` when the player strictly prefers `t` to `s` against every profile of the opponents' strategies still present; `t` **weakly dominates** `s` when `t` is at least as good against every such profile and strictly better against at least one. `weak=True` reports weakly dominated strategies, which include the strictly dominated ones.
- Preference is the player's own order on its frames, the order of `compare_frames`. Only pure strategies of the same player dominate: dominance by a mixed strategy needs cardinal utilities and belongs in an adapter.
- **Procedure (F-42).** Each round examines every player in the game left by the previous rounds, collects all the strategies dominated in it, and removes them all at once; rounds repeat until one removes nothing. Weak elimination depends on the order of removals in general, which is why this order is fixed. At least one strategy per player always survives.
- Each removal records its round (from 1) and all the strategies that dominated it in that round's game, ascending by id; some of them may be removed in the same round. A `dominated_strategies` entry is round 1, the first step of the procedure for one player.
- Same game, same result whatever the order of the strategies and of the payoff vectors; players are listed in the order of the game.
- Cost: per round and player, O(k² · m) comparisons, k the strategies left and m the opponent profiles left. The comparison vectors are read once, at construction.

Results (frozen dataclasses with `to_dict()`, in [dominance.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/dominance.py)):
- `DominatedStrategy(actor_id, strategy_id, round, dominators: tuple[str, ...])`
- `DominatedStrategiesResult(actor_id, weak, dominated: tuple[DominatedStrategy, ...])`, ascending by strategy id
- `IteratedEliminationResult(weak, rounds, eliminations, surviving)`:
  - `rounds` counts the rounds that removed something (0 when nothing is dominated);
  - `eliminations` are ordered by round, then player (game order), then strategy id;
  - `surviving` maps each player (game order) to its strategies left, ascending; it is read-only. The result hashes, copies and pickles like the other two.

A game where only weak dominance removes anything (p1 plays T or B, p2 plays L or R; payoffs as (p1, p2)): T/L (1, 0), T/R (0, 0), B/L (0, 1), B/R (0, 0).

```python
analyzer.iterated_elimination().rounds  # 0: nothing is strictly dominated
analyzer.iterated_elimination(weak=True).to_dict()
# {"weak": True, "rounds": 1,
#  "eliminations": [{"actor_id": "p1", "strategy_id": "B", "round": 1, "dominators": ["T"]},
#                   {"actor_id": "p2", "strategy_id": "R", "round": 1, "dominators": ["L"]}],
#  "surviving": {"p1": ["T"], "p2": ["L"]}}
```

Both removals happen in the same round, as the procedure requires. Removing B first would leave p2 indifferent between L and R (both 0 against T), and the elimination would stop at ({T}, {L, R}).

Solution concepts:
- **Pure Nash equilibrium.** A profile where every player's strategy is among its best responses (all the strategies tied at the top of its order) to the others' strategies. Indifference does not break an equilibrium (F-42). The result is empty when the game has none in pure strategies; mixed equilibria need cardinal utilities and belong in an adapter. Every equilibrium survives the iterated elimination of strictly dominated strategies.
- **Maxmin (security).** The worst outcome of a strategy is the least preferred of its outcomes over every profile of the opponents; the maxmin strategies are those whose worst outcome is the best of these, the security level. The level is reported as its comparison vector: it is compared, never computed on. With no opponent, the maxmin strategies are the player's best strategies.
- **Pareto optimality.** `q` dominates `p` when every player likes `q` at least as much as `p` and at least one prefers it strictly. Each player's order is its own: utilities of different players are never compared, added or averaged. Profiles with the same outcome for every player do not dominate each other.
- All three rank each player's comparison vectors once per analyzer (the ranking is kept for every later analysis) and then compare integers. Costs, P the profiles and n the players:
  - Nash: O(n · P) comparisons, plus O(n² · P) to build each profile's tuple of opponents;
  - maxmin: one pass over the player's profiles;
  - Pareto: O(P log P) with two players, whatever the game (a constant-sum game, where every profile is optimal, included); with three players or more each profile is tested against the current front only, at most P · F tests, F the number of distinct optimal outcomes.
- Same game, same result whatever the order of the strategies and of the payoff vectors; with the players reordered, the same answers listed in the new player order.

Results (frozen dataclasses with `to_dict()`, in [solutions.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/game/solutions.py); made of tuples only, so they hash, copy and pickle):
- `PureNashResult(player_ids, equilibria)`: each equilibrium is a tuple of strategy ids in the order of `player_ids`, ordered by that tuple
- `ParetoResult(player_ids, optimal_profiles)`: same profile format
- `MaxminResult(actor_id, opponent_ids, security_level, maxmin_strategies, strategies)`; `strategies` lists one `StrategySecurity(strategy_id, worst_level, worst_against)` per strategy, ascending by id, `worst_against` holding the opponent profiles (in the order of `opponent_ids`) that attain the worst level
- In `to_dict()`, every profile is an `{actor id: strategy id}` mapping in player order; a level written `-0.0` is reported as `0.0`.
- Every `to_dict()` of the game layer, these results included, is a registered audit-artifact surface (`local_lab/artifacts/exports/game/to_dict/`).

On the prisoner's dilemma (p1 and p2 play C or D; payoffs as (p1, p2): C/C (3, 3), C/D (0, 5), D/C (5, 0), D/D (1, 1)):

```python
analyzer.pure_nash_equilibria().to_dict()
# {"player_ids": ["p1", "p2"], "equilibria": [{"p1": "D", "p2": "D"}]}
analyzer.pareto_optimal_profiles().to_dict()
# {"player_ids": ["p1", "p2"],
#  "optimal_profiles": [{"p1": "C", "p2": "C"}, {"p1": "C", "p2": "D"}, {"p1": "D", "p2": "C"}]}
analyzer.maxmin_strategies("p1").to_dict()
# {"actor_id": "p1", "opponent_ids": ["p2"], "security_level": [1.0], "maxmin_strategies": ["D"],
#  "strategies": [{"strategy_id": "C", "worst_level": [0.0], "worst_against": [{"p2": "D"}]},
#                 {"strategy_id": "D", "worst_level": [1.0], "worst_against": [{"p2": "D"}]}]}
```

The only equilibrium, (D, D), is the one profile that is not Pareto-optimal.

Important behavior:
- **Snapshot.** The players, strategy ids, payoff vectors and each frame's comparison vector are read once; every analysis (best response, dominance, Nash, maxmin, Pareto) ranks those vectors, so all of them answer for the same snapshot. Appending to or replacing `game.payoff_vectors` or `game.players` afterwards does not affect the analyzer.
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
