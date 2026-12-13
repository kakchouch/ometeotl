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
| 2 | [Objective transition](#roadmap-2--objective-transition) | validated (design) | 2026-11-14 |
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

**Status:** validated (2026-12-13) · 1.4.0 to 1.4.3 done.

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
| 1.4.4 | Pure Nash, maxmin, Pareto | ●●○○○ | `claude-sonnet-5-5` | `high` |
| 1.4.5 | Result artifacts, doc-site, spec state | ●○○○○ | `claude-sonnet-5-5` | `medium` |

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

### Tasks

| # | Task | Difficulty | Model | Effort |
|---|---|---|---|---|
| 2.0 | Spec amendment F-37…F-40 (text only) | ●●●○○ (fixes the public contract before any code) | `claude-opus-5-5` | `high` |
| 2.1 | Extract effect semantics into `effects.py` (pure refactor) | ●●○○○ (byte-identical artifacts make regressions visible) | `claude-sonnet-5-5` | `high` |
| 2.2 | Objective admissibility (read-only) | ●●●○○ (a silent pass on an unknown prerequisite is the risk) | `claude-sonnet-5-5` | `xhigh` |
| 2.3 | Clock and history on `World` | ●●●●○ (`schema_version` bump and import compatibility are irreversible) | `claude-opus-5-5` | `xhigh` |
| 2.4 | `TransitionTool.apply` + `ConflictPolicy` + authority command | ●●●●● (public API, atomicity, authority lock, determinism) | `claude-opus-5-5` | `xhigh` |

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

### Files concerned

`specs_EN.md`, `specs_FR.md`; `src/ometeotl_core/model/effects.py` (new), `transition.py` (new),
`projection.py`, `world.py`, `resources.py`, `model/__init__.py`;
`src/ometeotl_core/generic/authority.py`; `tests/ometeotl_core/model/test_effects.py`,
`test_transition.py`, `test_world_history.py` (new); `tests/conftest.py`,
`tests/ometeotl_core/_artifact_utils.py`.

### Out of scope

Surprise metric, phase orchestration, domain rules, lab migration, GDL export (see backlog).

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
