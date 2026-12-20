# PLAN — ometeotl roadmaps

Register of roadmaps. Each roadmap records **why** a change is wanted, the decisions taken,
and the tasks that would deliver it.

- [`specs_EN.md`](specs_EN.md) remains the source of truth. A roadmap that changes behaviour
  starts with a spec-amendment task; no code is written against an unamended spec.
- Every task ends with `bash tools/check.sh` passing (see [`CLAUDE.md`](CLAUDE.md)).
- Feedback to fix goes in [`TICKETS.md`](TICKETS.md), not here.

**Status values:** `proposed` · `validated` · `in progress` · `done` · `dropped`

### Rating each task

Every task carries a difficulty, a model and an effort level.

- **Difficulty** (●○○○○ to ●●●●●) measures irreversible decisions, the cost of a *silent*
  error and how hard the result is to verify, not code volume.
- **Model:** `claude-haiku-5-5` · `claude-sonnet-5-5` · `claude-opus-5-5`.
- **Effort:** `low` · `medium` · `high` · `xhigh` · `max`.
- Ratings on `proposed` work are provisional and are revisited when the roadmap is designed.
- Two failed attempts mean the task was harder than rated: raise effort one notch before
  switching model.

## Index

| # | Roadmap | Status | Date |
|---|---|---|---|
| 1 | [Spec TODO priorities](#roadmap-1--spec-todo-priorities) | in progress | 2026-12-06 |
| 2 | [Objective transition](#roadmap-2--objective-transition) | in progress (2.0–2.6 done; 2.7: amendment AM-7) | 2026-12-20 |
| 3 | [Strategy-game toolkit (`foundations/strategy_games`)](#roadmap-3--strategy-game-toolkit-foundationsstrategy_games) | validated (design, after 2.7) | 2026-12-20 |
| — | [Future roadmaps (backlog)](#future-roadmaps-backlog) | proposed | 2026-11-14 |

---

## Roadmap 1 — Spec TODO priorities

**Status:** in progress (1.1, 1.2, 1.3 done) · **Source:** `specs_EN.md`, "Current TODO priorities"

| # | Task | Difficulty | Model | Effort |
|---|---|---|---|---|
| 1.1 | ~~`adapters/spatial_shapely`: Shapely `SpatialBackend` + `SpatialIndex`~~ **done 2026-12-06** (parity with `BoundingBox` pinned by `test_parity.py`; one review round) | ●●●○○ (DE-9IM edge semantics must match `BoundingBox`) | `claude-sonnet-5-5` | `xhigh` |
| 1.2 | ~~`adapters/networks_networkx`: NetworkX `Graph` + `GraphBackend`~~ **done 2026-12-06** (parity with `AdjacencyGraph` pinned by `test_parity.py`; deterministic shortest paths; one review round) | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 1.3 | ~~Full generation roundtrip integration test (context → pipeline → IO → `to_llm_view` → parse → validate)~~ **done 2026-12-13** (`test_generation_roundtrip.py`; six core defects found and fixed; one review round; 3 strict xfails left on the typed fields of LLM views, see `TICKETS.md`) | ●●●○○ | `claude-sonnet-5-5` | `xhigh` |
| 1.4 | Solver-facing game structures beyond ranking / best-response | ●●●●○ (shapes the public game API) | `claude-opus-5-5` | `xhigh` |
| 1.5 | Additional end-to-end example worlds | ●○○○○ | `claude-haiku-5-5` / `claude-sonnet-5-5` | `medium` |

### 1.4 — Design: ordinal solution concepts on normal-form games

**Status:** validated (2026-12-13) · 1.4.0 to 1.4.5 done: Roadmap 1.4 complete.

#### What the code offers today

- `NormalFormGame` (`game/normal_form.py`) is a flat `payoff_vectors` list. `payoffs_for_profile`
  is a linear scan, and nothing checks that the matrix is complete (one vector per profile,
  one frame per player) when the game is built directly.
- `BestResponseCalculator` (`game/best_response.py`) scans every vector on each call.
- Payoffs are `UtilityFrame`s, possibly multi-criteria (G-6). The only comparison is
  `preference_sort_key`: the comparison vector (`_extract_comparison_vector`), compared
  lexicographically, higher is better. That is an **ordinal total preorder**: no addition,
  no scaling, no probability.
- `IndependentPayoffFunction` evaluates each (player, strategy) once per profile: n·kⁿ
  evaluations where n·k suffice (open ticket, `TICKETS.md` › Game).

#### Guiding principle

**Only concepts that the existing preference order supports.** The game layer compares frames;
it never adds them. Every concept below needs only "is a better than, worse than or as good as
b for this player", so it works unchanged for scalar and lexicographic multi-criteria
utilities, and imposes no purpose (P-1, A-23).

#### Decisions to validate

1. **Scope: ordinal concepts only.** Strict and weak dominance with iterated elimination,
   pure-strategy Nash equilibria, maxmin (security) strategies, Pareto-optimal profiles.
   *Out of scope:* mixed strategies and mixed equilibria (they need cardinal utilities and
   linear programming: an adapter, `stochastic_numpy` or a future `game_*` one), correlated
   equilibria, extensive form and subgames (G-5, G-10: they need the objective transition of
   Roadmap 2), imperfect-information games built from perceptions (G-4).
2. **One comparison.** A single `compare_frames(a, b) -> -1 | 0 | 1` next to
   `preference_sort_key`, on the same comparison vector; two frames of one player with
   vectors of different lengths are a `ValueError`, never a silent tuple comparison.
   `preference_sort_key` stays the tie-break for rankings.
3. **One analyzer over a checked, indexed matrix.** `NormalFormAnalyzer(game)` checks once that
   the matrix is complete (every profile of the Cartesian product exactly once, a frame for
   every player, a consistent vector length per player) and raises `ValueError` otherwise; it
   indexes vectors by strategy-id tuple in player order (O(1) lookup). Its methods:
   `dominated_strategies(actor_id, *, weak=False)`, `iterated_elimination(*, weak=False)`,
   `pure_nash_equilibria()`, `maxmin_strategies(actor_id)`, `pareto_optimal_profiles()`.
   *Amended in 1.4.2:* the index is only meaningful on a checked matrix, so the analyzer
   gets its own `best_response` (O(k) lookups) and `payoff_vector`, while
   `BestResponseCalculator.compute` keeps scanning and still answers an incomplete
   matrix, and `NormalFormGame.payoffs_for_profile` keeps returning `None` for an
   absent profile (both public, kept for compatibility). What the two best-response
   paths share is written once in `best_response.py`: argument validation (same
   errors, an unknown opponent strategy included), the ranking, and the refusal of
   responses that cannot be ranked (a repeated profile, incomparable or non-finite
   frames). `compute` on a complete matrix and `NormalFormAnalyzer.best_response`
   give the same result.
4. **Deterministic, reproducible procedures (F-1).**
   - Weak-dominance elimination is order-dependent in theory; the procedure is fixed:
     each round removes, for **every** player at once, all strategies dominated in the
     current reduced game; rounds repeat until none is removed. Strict dominance gives
     the same result whatever the order.
   - Every result is a frozen dataclass with `to_dict()`, ordered canonically (players in
     game order, strategy ids ascending, profiles by their tuple of strategy ids in player
     order), and records the
     dominator and round of each elimination.
   - An equilibrium is a profile where no player has a **strictly** preferred deviation;
     ties do not break an equilibrium.
5. **Batch payoff hook.** `PayoffFunction.evaluate_all(profiles, players, context)`, whose
   default calls `evaluate` per profile (existing subclasses unchanged).
   `IndependentPayoffFunction` overrides it to evaluate each (player, strategy) once, and
   `from_game_state` calls it. Closes the n·kⁿ ticket.
6. **Size guard, caller-chosen.** `from_game_state(..., max_profiles=None)`: when given, a
   product of strategy counts above it is refused before anything is evaluated.
7. **Spec:** F-37…F-40 are reserved by Roadmap 2, so this adds **F-41** (ordinal solution
   concepts over a complete normal-form game) and **F-42** (deterministic procedures and
   canonical results), and updates item 9 and TODO 4 of "Current repository state".

#### Tasks

| # | Task | Difficulty | Model | Effort |
|---|---|---|---|---|
| 1.4.0 | ~~Spec amendment F-41, F-42 (text only)~~ **done 2026-12-13** | ●●●○○ (fixes the public contract) | `claude-opus-5-5` | `high` |
| 1.4.1 | ~~`compare_frames`, batch payoff hook, `max_profiles`~~ **done 2026-12-13** (one review round) | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 1.4.2 | ~~`NormalFormAnalyzer`: completeness check, index, best response on the index~~ **done 2026-12-13** (one review round) | ●●●○○ (a silently incomplete matrix is the risk) | `claude-sonnet-5-5` | `xhigh` |
| 1.4.3 | ~~Dominance and iterated elimination~~ **done 2026-12-13** (one review round) | ●●●○○ (weak-dominance procedure must be exactly the specified one) | `claude-sonnet-5-5` | `xhigh` |
| 1.4.4 | ~~Pure Nash, maxmin, Pareto~~ **done 2026-12-13** (one review round) | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 1.4.5 | ~~Result artifacts, doc-site, spec state~~ **done 2026-12-13** (one review round; doc-site and spec state kept current task by task) | ●○○○○ | `claude-sonnet-5-5` | `medium` |

*Artifacts deferred to 1.4.5 (decided 2026-12-13):* the `to_dict()` results added by 1.4.3
and 1.4.4 (`DominatedStrategy`, `DominatedStrategiesResult`, `IteratedEliminationResult`,
then the equilibrium, maxmin and Pareto results) are registered as one game-analysis export
surface in the centralized capture (`tests/conftest.py`, `_artifact_utils.py`), once the set
of results is complete. Until then their tests prove correctness only.

Verification for 1.4.3–1.4.4: classic games with known answers (prisoner's dilemma, matching
pennies: no pure equilibrium, coordination: two, a game where only weak dominance removes
anything, a 3-player game), multi-criteria frames where lexicographic order decides,
every permutation of strategy order giving the same result and of player order the same
answers (listed in the new player order), and an
incomplete or inconsistent matrix refused with `ValueError`.

---

## Roadmap 2 — Objective transition

**Status:** validated (design only, not scheduled) · **Date:** 2026-11-14

### Origin

Comparison with GDL (Game Description Language). A GDL game is defined by `legal` (which moves
are allowed) and `next` (what the world becomes). ometeotl only has **subjective** transitions:
`ActionProjection` turns an action into a projected *perception*. Nothing evaluates or applies
an action against the real `World`.

### Gaps observed in the code

| GDL concept | Current state in ometeotl | Reference |
|---|---|---|
| `legal` | `ActionPrerequisite`s are declared but never evaluated (`satisfied: None`) | `src/ometeotl_core/model/projection.py`, prerequisite loop of the assumption builder |
| `next` (subjective) | Effect semantics (consume / produce / transfer, stock vs membership, `context_updates`) exist **only** for perceptions | `src/ometeotl_core/model/projection.py`: `_project_consume_effect`, `_project_produce_effect`, `_project_transfer_effect`, `_RESOURCE_EFFECT_PROJECTORS`, `_build_projected_perception_state` |
| `next` (objective) | Absent. The authority boundary only knows structural commands | `src/ometeotl_core/generic/authority.py`, `_command_handlers` in `AuthorityCommandHandler.__init__` |
| Time / past (A-2, A-8) | No clock or history on `World`; time is an `interaction_time` passed to validation metadata | `src/ometeotl_core/model/world.py`, `src/ometeotl_core/validation/temporal.py` (`TemporalValidator.validate`) |
| Stock quantity | `Resource` has `resource_mode="stock"` but no real quantity; projection only tracks deltas | `src/ometeotl_core/model/resources.py` (`Resource.__post_init__`, `resource_mode`) |
| Action admissibility | `AdmissibilityValidator` only checks `Goal`s | `src/ometeotl_core/validation/admissibility.py` |
| Real-world usage | ≥ 15 labs each hand-write `step(state: SimState)` outside `World` | `examples/**/engine.py`, `examples/core_only_labs/reports/ometeotl-foundations-priority.md` |

### Guiding principle

**The mechanism is neutral; rules are not.** Applying an action's *declared* effects and
evaluating its *declared* prerequisites imposes no purpose (P-1, A-23), so it belongs in the
core. Arbitrating conflicts or encoding domain rules (conquest, transport…) is injected from
foundations or examples.

### Decisions

1. **Layer: `ometeotl_core/model/`.** A `TransitionTool` mirroring `ProjectionTool`, which lets
   projection and transition share one effect semantics (DRY). Putting it in
   `foundations/rules` would duplicate or leak the semantics already in core.
2. **Simultaneous actions, injected `ConflictPolicy`.** Joint actions per time step, as in GDL.
   The default policy **rejects** conflicting actions with a diagnostic and never arbitrates.
   A canonical sequential order was rejected because ordering silently favours some actors.
3. **Clock and history inside `World`.** A monotonic clock plus an append-only history,
   serialized with the world. This makes A-2 (irreversible time) and A-8 (certain past)
   explicit, and lets sensors perceive events, not only states.

### Amendments required by Roadmap 3 (proposed 2026-12-13, validated 2026-12-15)

The strategy-game toolkit (Roadmap 3) writes nothing itself: it goes through `TransitionTool`.
It needs four changes to the design above, to be validated **before task 2.0 starts** and
folded into the spec amendment. Core stays neutral: no `combat`, `tech` or `control` word
enters `ometeotl_core` (P-1, A-23).

| # | Amendment | Why | Lands in |
|---|---|---|---|
| AM-1 | `membership_add` / `membership_remove` deltas carry the membership `role` | control (`"controls"`) and presence (`"occupies"`) are distinct `SpaceObjectMembership`s | 2.1 `effects.py` (the role is always `occupies`: still a pure refactor); 2.3 (an effect may name a role, with the schema bump) |
| AM-2 | Conflict **detection** is injectable (`ConflictDetector`; default = resource over-consumption); a `ConflictPolicy` may reject actions **and** append resolution actions | a fight is a contested space, not an overused resource; its outcome must apply in the same atomic step | 2.4 `transition.py` |
| AM-3 | The clock stays a monotonic `int`; F-39 states that the length of a tick is outside core | RTS runs as deterministic fixed-step (lockstep) ticks; the duration lives in the toolkit's `TimeModel` | 2.0 spec text |
| AM-4 | `PrerequisiteEvaluator`s are registered per `prerequisite_type` through a public registry argument | the toolkit registers `"tech"` and `"unit_capacity"` evaluators without touching core | 2.2 |

Checked against the principles and axioms of the spec: none opposes one; AM-1 supports P-3 / A-3 /
F-40, AM-2 supports A-16 / G-7 / G-8 (the original detector covered resources only, narrower than
A-16), AM-3 supports A-2 / A-21, AM-4 supports P-1 / P-2. The open points that review raised are
settled as follows, and written into F-37…F-40 by task 2.0:

| Point | Settled as | In |
|---|---|---|
| AM-1: where an action names a role; 2.1 must stay a pure refactor | an effect may name the role of the membership it adds or removes, `occupies` by default (today's behaviour); 2.1 always emits `occupies`, 2.3 adds the field with its `schema_version` bump | F-40 |
| AM-2: who authored a resolution action (A-4, A-8) | recorded with its origin (the policy and the actions it resolves), distinct from declared actions | F-38, F-39 |
| AM-2: may a resolution action bypass F-11 / F-12 | no: same admissibility as declared actions | F-38 |
| AM-2: termination (F-6) | one resolution round per step: resolution actions are not submitted to detection again; a step that cannot apply in full leaves the world unchanged | F-38 |
| AM-3: two time scales (A-2 "common time") | during a step, the interaction time of the temporal checks is the clock value; validity windows compared with it are in steps | F-39 |
| AM-4: may the core evaluators be replaced | yes (`resource`, `capability`), but the coexistence checks (F-11, F-12) are not evaluators and cannot be | F-37 |
| AM-4: registry scope | one registry per tool instance, never global | F-37 |
| Roadmap 2 as a whole: reality read by evaluators (P-5, A-10) | objective admissibility states the world's rules; actors' decisions keep depending on their perception | F-37 |

### Amendments AM-5…AM-7 (proposed and validated 2026-12-20)

Found while preparing task 3.0: the transition delivered by 2.4 writes only memberships, stock
quantities and the world's context (a shallow merge, with no conflict when two actions write
the same key). The toolkit could then not, through `TransitionTool`, record research or
queues, create a unit or form an army, and would have to keep that state elsewhere: the drift
Roadmap 3 exists to prevent. Option kept: amend the core with neutral deltas rather than
work around it in the toolkit (unit pools, armies as abstract spaces, queues in the context).
Review of that proposal added AM-7: the emergence of spaces is in the spec (A-19, A-3) apart
from any game, and a step could not create a space either.

| # | Amendment | Why | Lands in |
|---|---|---|---|
| AM-5 | An effect sets top-level keys of a registered object's `state`; two applied actions writing the same key of one object's state **or of the world's context** are a write collision, always reported to the policy, whatever detector is injected, as conflicts of an explicitly named kind; settling them is the policy's explicit, replaceable decision (default: reject every colliding action; a decision that keeps two colliding writers fails the step); a resolution's write prevails over a declared one | research progress, queues, hit points live in the world (F-43); a step must never settle a collision by the order of its actions | 2.5 |
| AM-6 | An effect creates an object (actor, resource, generic object; complete payload, import rules, new id) and adds / removes `component` links (no cycle, joint check at the end of the step); no delta deletes an object | units are produced, armies are formed and split, inside the atomic step and its history (A-7, A-8) | 2.6 |
| AM-7 | An effect creates a space (complete payload, import rules, new id) and adds / removes space relations (the rules of each relation type, checked on the joint result); an action may place objects in a space it creates; no delta deletes a space | new spaces may emerge (A-19) and exist in time (A-3), in any domain: a founded city, a new market, a new legal jurisdiction | 2.7 |

Written into F-38 / F-40, with the new F-43 (stateless domain toolkits), by task 3.0. AM-5
supports A-16 (a write collision is a conflict born of coexistence) and F-6; AM-6 supports
A-7, A-8 and A-18; AM-7 supports A-3 and A-19. No schema change: the declarations live in `Action.state_changes`, already
serialized, and the history stores action payloads. Behaviour change to accept: two actions
writing the same world-context key in one step, silently last-writer-wins until now, become a
conflict (rejected by the default policy).

### Tasks

| # | Task | Difficulty | Model | Effort |
|---|---|---|---|---|
| 2.0 | Spec amendment F-37…F-40 (text only) — **done 2026-12-15** | ●●●○○ (fixes the public contract before any code) | `claude-opus-5-5` | `high` |
| 2.1 | Extract effect semantics into `effects.py` (pure refactor) — **done 2026-12-15** | ●●○○○ (byte-identical artifacts make regressions visible) | `claude-sonnet-5-5` | `high` |
| 2.2 | Objective admissibility (read-only) — **done 2026-12-15** | ●●●○○ (a silent pass on an unknown prerequisite is the risk) | `claude-sonnet-5-5` | `xhigh` |
| 2.3 | Clock and history on `World` — **done 2026-12-15** | ●●●●○ (`schema_version` bump and import compatibility are irreversible) | `claude-opus-5-5` | `xhigh` |
| 2.4 | `TransitionTool.apply` + `ConflictPolicy` + authority command — **done 2026-12-16** | ●●●●● (public API, atomicity, authority lock, determinism) | `claude-opus-5-5` | `xhigh` |
| 2.5 | AM-5: object state writes + write collisions (state and context) — **done 2026-12-20** (one review round) | ●●●●○ (collisions must be found whatever detector is injected) | `claude-opus-5-5` | `xhigh` |
| 2.6 | AM-6: object creation + `component` links — **done 2026-12-20** (one review round) | ●●●●○ (a created object is hostile data; a joint cycle must fail the whole step) | `claude-opus-5-5` | `xhigh` |
| 2.7 | AM-7: space creation + space relations | ●●●●○ (planning must know the spaces an action creates; relation rules on the joint result) | `claude-opus-5-5` | `xhigh` |

Each task ships with tests, then `$PY -m black src tests` and `bash tools/check.sh` green,
then stops for validation.

#### 2.0 — Spec amendment (text only)

Add to `specs_EN.md` (then `specs_FR.md`), and update "Current repository state" / TODO:
- **F-37** objective admissibility of an action against the real world;
- **F-38** objective transition over joint actions, explicit conflicts, injected resolution;
- **F-39** monotonic clock and append-only history serialized with the `World`;
- **F-40** a single effect semantics shared by projection and transition.

#### 2.1 — Extract effect semantics (pure refactor)

- New `src/ometeotl_core/model/effects.py`: `Action` + resource index → ordered neutral
  `EffectDelta`s (`membership_remove`, `membership_add`, `stock_delta`, `context_update`) with
  resolved space ids.
- Starting point: the per-effect functions `_project_consume_effect` / `_project_produce_effect` /
  `_project_transfer_effect` and their dispatch table `_RESOURCE_EFFECT_PROJECTORS` in
  `projection.py` already isolate each effect's semantics; extract them rather than rewrite them.
- `_build_projected_perception_state` consumes these deltas.
- **Verify:** existing suite unchanged and green; audit artifacts for projection under
  `local_lab/artifacts/` are byte-identical (diff).

#### 2.2 — Objective admissibility (read-only)

- New `src/ometeotl_core/model/transition.py`: `ActionAdmissibilityResult` (serializable),
  `PrerequisiteEvaluator` ABC injectable per `prerequisite_type`.
- Neutral defaults: `resource` (presence / quantity in the action's space), `capability`
  (actor attribute / tag). Unknown type → `satisfied=None` plus a diagnostic, never a silent pass.
- Reuse `TemporalValidator` / `SpatialValidator` for F-11 / F-12; do not copy them.
- **Verify:** prerequisites satisfied, missing, unknown type; actor outside temporal or spatial
  coexistence.

#### 2.3 — Clock and history on `World`

- `World.clock` (monotonic int, default 0) and `World.history` (append-only `TransitionRecord`s),
  mutable only under `authority_token` when authority mode is on.
- `to_dict` / `from_dict`: missing keys default, so old files still import. Schema change →
  **`schema_version` bump** (F-8).
- Unbounded growth: optional `history_maxlen`; truncation leaves an explicit marker in the
  export, never a silent loss.
- Register the new export surface in `tests/conftest.py` + `tests/ometeotl_core/_artifact_utils.py`.
- **Verify:** roundtrip with and without history; import of an old file without `clock`;
  mutation refused without token in authority mode; truncation reported.

#### 2.4 — `TransitionTool.apply` and `ConflictPolicy`

- `TransitionTool` ABC + `DefaultTransitionTool`:
  1. canonical sort of actions by id;
  2. admissibility (task 2.2); rejected actions recorded with their reason;
  3. conflict detection (two actions consuming / transferring the same resource beyond what is
     available);
  4. injected `ConflictPolicy`; default `RejectConflictsPolicy`;
  5. atomic application of deltas (task 2.1) to `World`: all or nothing per step;
  6. `clock += 1`, append a `TransitionRecord` to `history`.
- Authority mode: new `apply_transition` command going through `submit()` (lock, dedup, audit).
  No direct `World` mutation that bypasses authority.
- Real stock quantity: `quantity` attribute on `Resource` (default 0.0 when absent).
- `TransitionResult` / `TransitionRecord`: `to_dict` / `from_dict` / `to_llm_view` (P-6), with
  artifact capture.
- **Verify:** consume / produce / transfer for stock and membership; conflict rejected by
  default; custom policy applied; atomicity (failure → world unchanged); determinism (same
  input → same result, input order irrelevant); authority path audited; layer boundaries intact.

#### 2.5 — AM-5: object state writes and write collisions

- Declaration: `state_changes["object_state_updates"] = {object_id: {key: value}}`; new delta
  kind `object_state_update` in `effects.py` (canonical order: object id, then key; values
  deep-copied and JSON-safe).
- Transition: the simulation keeps the writes; `World.set_object_state(object_id, updates,
  authority_token)` commits them. A write to an object the world does not hold rejects the
  action (its effects cannot apply).
- Write collisions (same object and key, same world-context key) are computed by the tool
  itself and added to the detector's conflicts with their own named kind (`WRITE-COLLISION`),
  so a policy can tell them apart. `RejectConflictsPolicy` rejects every colliding action
  (documented); a replacement policy may keep one writer or add a resolution action. A decision
  that keeps two colliding writers, or two resolution actions writing the same key, fails the
  step (`POLICY-INVALID`).
- Projection: state writes go into the projected context, as stocks do.
- **Verify:** collisions reported with a custom detector that reports nothing; a custom
  policy that keeps one writer; a policy that keeps both fails the step; resolution prevails; atomicity; determinism under permutation; authority token; the context-collision
  behaviour change covered by a test.

#### 2.6 — AM-6: object creation and component links

- Declarations: `state_changes["created_objects"] = [payload, ...]` and
  `state_changes["component_links"] = {"add": [[composite, component], ...], "remove": [...]}`;
  new delta kinds in `effects.py`; creations first in the plan.
- A payload is rebuilt by the registry's reconstruction (`from_dict` rules, `TypeError` /
  `ValueError` only); the id must be new to the world and to the step; a space goes through
  2.7. A created object gets the world's mutation guard on commit.
- A link needs a `composite` actor; the component graph after the step must stay acyclic
  (checked once on the simulated result; a cycle fails the step).
- Collisions: the same id created twice, the same link added and removed.
- Projection: a creation is reported as not projected; the links become projected
  `PerceivedComponentLink`s; memberships of the created object are carried.
- **Verify:** hostile payloads (wrong types, `NaN`, existing id, a space); creation then
  placement in one action; another action of the step cannot see the created object; joint
  cycle; JSON roundtrip of a world after creation; authority token.

#### 2.7 — AM-7: space creation and space relations

- Declarations: `state_changes["created_spaces"] = [payload, ...]` and
  `state_changes["space_relations"] = {"add": [relation, ...], "remove": [...]}` (relation
  payloads as `SpaceRelation.to_dict`); new delta kinds in `effects.py`.
- A space payload is rebuilt by `Space.from_dict`; its id must be new to the world (spaces and
  objects) and to the step; committed through `World.add_space`, which binds the guard.
- Planning: the known spaces of an action include the spaces it creates, so its membership
  effects can target them; the other actions of the step do not see them.
- Relations: the rules of `SpaceRelationGraph._checked_relation` (known type, reflexivity,
  antisymmetry) applied once to the simulated result; a violation fails the step. One rule
  implementation, reused, not copied.
- Collisions: the same space id created twice (also against an object id), the same relation
  added and removed.
- Projection: a created space becomes a projected `PerceivedSpace`, a relation a projected
  `PerceivedRelation`.
- **Verify:** hostile payloads; creation then placement in one action; an unknown relation type;
  antisymmetry broken jointly by two actions; JSON roundtrip; LLM view lists the new space;
  authority token.

### Files concerned

`specs_EN.md`, `specs_FR.md`; `src/ometeotl_core/model/effects.py` (new), `transition.py` (new),
`projection.py`, `world.py`, `resources.py`, `model/__init__.py`;
`src/ometeotl_core/generic/authority.py`; `tests/ometeotl_core/model/test_effects.py`,
`test_transition.py`, `test_world_history.py` (new); `tests/conftest.py`,
`tests/ometeotl_core/_artifact_utils.py`.

### Out of scope

Surprise metric, phase orchestration, domain rules, lab migration, GDL export (see backlog).

---

## Roadmap 3 — Strategy-game toolkit (`foundations/strategy_games`)

**Status:** validated (design) · **Date:** 2026-12-13, realigned 2026-12-20 · **Depends on:** Roadmap 2, amendments AM-1…AM-7 included

### Origin

Labs 3–15 (`examples/core_only_labs/abstract_geopolitical_sim/`, about 20 000 lines of
`engine.py`) each rewrite by hand the same strategy-game mechanics: territory control, BFS and
borders, transport, conquest, income and stock caps, tech, victory, fog of war (a custom
`CoverageRule`) and the `step()` loop (`examples/core_only_labs/reports/ometeotl-foundations-priority.md`).
The lab12 audit (`reports/lab12_ometeotl_custom_usage_audit.md`) names the main risk: lab state
kept **next to** the `World` (two topologies, two registries) drifts apart silently.

### Guiding principle

**The `World` is the only authority. The toolkit reads typed views of it and builds `Action`s;
only `TransitionTool` writes.** No toolkit object holds game state of its own:
- control / presence: `SpaceObjectMembership` with a `role` (`"controls"`, `"occupies"`);
- stocks: `Resource.quantity` (task 2.4);
- research, queues, hit points: namespaced top-level keys of an object's `state`
  (`"strategy_games.research"`, `"strategy_games.queue"`, …), written by AM-5 and read and
  validated by typed views through the payload helpers of `model/base.py`; one key per
  concern, so a research order and a production order of the same actor never collide;
- static unit profiles: `attributes` (never written during play);
- new units and armies: created and linked by AM-6;
- time: `World.clock` (task 2.3).

Serialization, history, authority mode, perception and LLM views then come for free, and the
drift of lab12 cannot happen.

### Decisions

1. **Foundation, not adapter.** Pure Python with domain vocabulary; an adapter wraps exactly
   one third-party library. Package `src/ometeotl_foundations/strategy_games/`, named so as not
   to clash with `model.Strategy`; the generic stubs `rules/`, `temporal/`, `agents/` stay
   neutral.
2. **Roadmap 2 first.** The toolkit has no mutation engine of its own (DRY with `TransitionTool`).
3. **4X and RTS from v1.** Turn-based and fixed-step ticks share the integer clock (AM-3);
   positions are node-based (`networks`) or continuous (`spatial`).
4. **Dependencies:** `ometeotl_core.model`, `ometeotl_core.game` (`compare_frames`), and the
   protocols of `ometeotl_foundations.networks` / `.spatial` (precedent:
   `networks/spatial_bridge.py`). Never an adapter: backends are injected.
5. **Every typed object** has `to_dict` / `from_dict` (only `TypeError` / `ValueError`, no
   aliasing), canonical ordering, and `to_llm_view` where it informs a decision (P-6).

### Modules

| Module | Content |
|---|---|
| `time_model.py` | `TimeModel` (frozen): `mode` `"turn"` / `"fixed_step"`, finite `tick_duration > 0`; converts `World.clock` ↔ game time; speeds expressed per tick |
| `namespace.py` | single reader / writer of the `"strategy_games.*"` state keys: key names and payload validation in one place |
| `territory.py` | `ControlView` (who controls which space, from memberships), `frontier`, `border_spaces`, `hop_distances(graph, sources, max_hops, passable)` (deterministic BFS over the `Graph` protocol); RTS proximity through `SpatialMap` / an injected `SpatialIndex`; `control_actions` builders |
| `economy.py` | `ProductionRule` (yield per controlled space or per actor), `UpkeepRule`, `StockCap`, `ProductionQueue` view; `economy_actions(world, actor_id) -> list[Action]` (produce / consume) |
| `tech_tree.py` | `TechNode`, `TechTree` (validated DAG: unknown prerequisite, cycle, duplicate → `ValueError`; deterministic topological order), `ResearchState` view, `available_techs`, `research_actions`, `TechPrerequisiteEvaluator` (`"tech"`, AM-4) |
| `units.py` | units are `Actor`s; stacks / armies are core composite actors (A-7, `component` relations); `UnitProfile` view (strength, defence, hit points, speed, range, upkeep); `move_actions` for node-based (4X) and continuous (RTS, `SpatialExtent`) positions |
| `combat.py` | `CombatResolver` ABC (injected); default `StrengthRatioResolver`, deterministic, randomness only through an injected seeded `random.Random`; `CombatOutcome` (serializable, `to_llm_view`); `ContestedSpaceDetector` + `CombatConflictPolicy` for `TransitionTool` (AM-2) |
| `victory.py` | `VictoryCondition` ABC; `DominationVictory` (control share ≥ threshold), `EliminationVictory`, `TurnLimitVictory` (reads `World.clock`), `ScoreVictory` (`compare_frames`, never adds utilities); `VictoryCheck` result (serializable) |
| `fog.py` | `CoverageRule`s for the core `Sensor`: `ControlRangeCoverageRule` (k hops from controlled / occupied spaces, 4X), `SightRadiusCoverageRule` (distance from units, RTS) |
| `turn.py` | `TurnRunner`: orders → `TransitionTool.apply` (with the toolkit's detector, policy and evaluators) → economy → victory; one call = one tick. Generic phase scheduling stays for `foundations/temporal` (backlog) |

### Tasks

| # | Task | Difficulty | Model | Effort |
|---|---|---|---|---|
| 3.0 | Spec + text: F-38 / F-40 amendments (AM-5, AM-6), F-43 ("World is the only authority", foundation dependencies), spec state / TODO, `CLAUDE.md` — **done 2026-12-20** | ●●●○○ (fixes the public contract) | `claude-opus-5-5` | `high` |
| 3.1 | `time_model.py`, `namespace.py`, `territory.py` (views, BFS, frontier, control builders) | ●●●○○ | `claude-sonnet-5-5` | `high` |
| 3.2 | `tech_tree.py` + `TechPrerequisiteEvaluator` | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 3.3 | `economy.py` (production, upkeep, cap, queues) | ●●●○○ | `claude-sonnet-5-5` | `high` |
| 3.4 | `units.py` (profiles, stacks, node and continuous movement) | ●●●○○ | `claude-sonnet-5-5` | `xhigh` |
| 3.5 | `combat.py` (resolver, detector, `CombatConflictPolicy`; atomicity with `TransitionTool`) | ●●●●○ (a partial combat outcome is the risk) | `claude-opus-5-5` | `xhigh` |
| 3.6 | `fog.py` + `victory.py` | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 3.7 | `turn.py` `TurnRunner` + integration tests (a 4X game and an RTS skirmish played to a victory) | ●●●○○ | `claude-sonnet-5-5` | `xhigh` |
| 3.8 | Examples `examples/foundations_labs/strategy_4x_lab/` and `rts_lab/` (self-contained, DRY-exempt) | ●○○○○ | `claude-sonnet-5-5` | `medium` |
| 3.9 | Doc-site `class-reference/foundations/strategy_games/` (after the code is validated) | ●○○○○ | `claude-haiku-5-5` | `medium` |

Each task ships with tests, then `$PY -m black src tests` and `bash tools/check.sh` green,
then stops for validation.

### Verification

- Edge cases: cyclic or unknown tech prerequisites; empty map; actor without territory;
  zero-strength combat; ties resolved deterministically; hostile `"strategy_games.*"` state
  payloads (wrong types, `NaN`, `"1.5"` strings) → `ValueError` / `TypeError`.
- Determinism (F-6): any permutation of actions or actors gives the same result; the same seed
  gives the same game.
- Atomicity: a failed combat leaves the world unchanged. Authority mode: `TurnRunner` is refused
  without the token. Fog: a perception never holds a space outside coverage (P-5).
- Roundtrip: world after N ticks → `world_to_json` → `world_from_json` → identical toolkit views.
  New export surface `exports/foundations/strategy_games/{to_dict,to_llm_view}/` registered in
  `tests/conftest.py` + `tests/ometeotl_core/_artifact_utils.py`.
- `tools/check.sh`: new `chk` line, `ometeotl_core` never mentions `strategy_games`.
- End-to-end: both labs play a game to a `VictoryCheck` from the CLI with a fixed seed, twice,
  same output.

### Files concerned

New: `src/ometeotl_foundations/strategy_games/*.py`,
`tests/ometeotl_foundations/strategy_games/test_*.py`, the two labs. Edited: `specs_EN.md`,
`specs_FR.md`, `CLAUDE.md`, `tests/conftest.py`, `tests/ometeotl_core/_artifact_utils.py`,
`tools/check.sh`. Reused, not copied: `Sensor` / `CoverageRule` (`model/sensor.py`), composite
actors (`model/actors.py`), `SpaceObjectMembership.role` (`model/spaces.py`), `Graph` +
`AdjacencyNetworkSpace` (`foundations/networks/`), `SpatialMap` / `SpatialIndex`
(`foundations/spatial/`), `compare_frames` (`game/`), payload helpers (`model/base.py`),
`TransitionTool` / `ConflictPolicy` / `PrerequisiteEvaluator` (Roadmap 2).

### Out of scope

AI opponents beyond a greedy example policy; weighted pathfinding (inject the NetworkX
adapter's `shortest_path`); wall-clock real time (`temporal_simpy`); migration of the existing
labs (backlog "Lab `step()` migration").

---

## Future roadmaps (backlog)

All `proposed`, with provisional ratings; each needs its own design pass before becoming a
numbered roadmap.

| Roadmap | Why | Depends on | Difficulty | Model | Effort |
|---|---|---|---|---|---|
| Surprise metric | Compare an actor's projection with its perception after the objective transition. Makes A-24 / G-4 measurable | Roadmap 2 | ●●○○○ | `claude-sonnet-5-5` | `high` |
| GDL export | Project `World` + frozen `UtilityFrame` + horizon + discretization into GDL to reach existing general game players (relates to task 1.4). Lossy and one-way by nature (A-22, open time) | Roadmap 2 | ●●●●○ (lossy mapping, choice of frame) | `claude-opus-5-5` | `xhigh` |
| GDL import as corpus | Use public GDL games as example worlds and validation test corpus (relates to task 1.5). Imported files are hostile third-party data | — | ●●●○○ | `claude-sonnet-5-5` | `xhigh` |
| Lab `step()` migration | Replace the per-lab `step()` with `TransitionTool` + `foundations/temporal` (phases) + `foundations/rules` (domain rules) | Roadmap 2 | ●●○○○ (per lab; behaviour must stay identical) | `claude-sonnet-5-5` | `high` |
