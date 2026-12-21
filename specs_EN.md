## 0 — Purpose

- **0-1. Project objective** the library must make it possible to represent, generate, validate, serialize, and exploit multi-actor, multi-space, and multi-metric systems.
- **0-2. Nature of the core** the core must be abstract, agnostic, extensible, and minimally teleological; it must not impose any substantive objective on the model.
- **0-3. Target domains** the library must be usable in simulation, symbolic AI, generative AI, strategic games, synthetic worlds, and structural analysis.

## P — Principles

- **P-1. Teleological neutrality** no concrete purpose must be imposed by the core.
- **P-2. Extensibility** new spaces, metrics, actors, rules, and formats must be addable without structural breakage.
- **P-3. Multi-space** an actor or a resource must be able to exist in several spaces simultaneously.
- **P-4. Hierarchy and emergence** an actor must be able to contain other actors or emerge from perceived, real, or projected properties.
- **P-5. Reality/perception dissociation** decisions must depend on perception, not necessarily on ontological reality.
- **P-6. Text interoperability** every object in the system must be exportable to a text format usable by AI systems.

## A — Axioms

- **A-1. Existence** there are objects in the model; an object is any distinguishable and representable entity.
- **A-2. Temporality** every object, actor, resource, and attribute exists in time; time is ordered, irreversible, and common to the model.
- **A-3. Spaces of existence** every object exists in one or more spaces of existence, physical or abstract, whose validity depends on time.
- **A-4. Actor** an actor is an object capable of perception, decision, and action.
- **A-5. Finitude** every actor is finite in time, space, resources, and cognitive capacities.
- **A-6. Resources** an actor’s resources are objects with their own spaces of existence, and may consist of objects, actors, or both.
- **A-7. Composition** an actor may contain sub-actors with distinct attributes, constraints, and intentions.
- **A-8. Reality of the model** the past of the model is ontologically certain at the system level.
- **A-9. Partial perception** each actor has its own partial, biased, and potentially erroneous perception of the past, present, and future.
- **A-10. Reality/perception dissociation** actors’ decisions depend on their perception, not on the ontological reality of the model.
- **A-11. Manipulability of perceptions** perceptions can be modified by action, noise, forgetting, or informational transformation.
- **A-12. Objectives** an actor may have objectives concerning its own space of existence, that of others, its resources, or its continuity.
- **A-13. Final and intermediate objectives** final objectives may be stable and distant; intermediate objectives emerge dynamically from the perceived state of the world, resources, and competition.
- **A-14. Capacity for conception** an actor can only formulate or pursue objectives that it is capable of conceiving and sustaining in light of its resources, constraints, values, and horizon.
- **A-15. Coexistence** two actors can interact only if they coexist in time and share at least one relevant space of existence.
- **A-16. Emergent conflict** conflict can emerge from mere coexistence, without prior hostile intent, if spaces, resources, or objectives overlap.
- **A-17. Harm** harming an actor consists in reducing one or more dimensions of its space of existence toward null or critical values.
- **A-18. Emergence of actors** actors may emerge from other actors, from perceived properties, or from projections, even without full formal existence.
- **A-19. Multiplicity of spaces** spaces of existence may be physical, informational, symbolic, social, cognitive, legal, digital, or conceptual, and new spaces may emerge.
- **A-20. Structural isomorphism** actions of radically different nature may be considered equivalent if they produce structurally analogous effects on relevant metrics.
- **A-21. Heterogeneous metrics** effects are described by vectors of quantitative, qualitative, subjective, symbolic, or physical metrics, with no imposed common unit.
- **A-22. Interpretive framework** any global optimum exists only relative to an explicit interpretive framework defining objectives, weights, values, and constraints.
- **A-23. Teleological neutrality** the model presupposes no concrete goal; it provides a structure for representation, comparison, and evaluation.
- **A-24. Emerging irrationality- ** : goals and strategies are valid for an actor only according to their perceptions, projections and belief, independently of the world ontological reality.

## G — Game Theory

- **G-1. Actors → players** each actor in the model can be projected as a player in a game.
- **G-2. Admissible actions → available strategies** the set of actions compatible with resources, constraints, time, and space forms the set of admissible strategies.
- **G-3. World state → game state** the multi-space configuration of actors, resources, and perceptions defines the current game state.
- **G-4. Partial perception → imperfect information** games derived from the model are naturally games with incomplete or imperfect information.
- **G-5. Intermediate objectives → subgames / stages** intermediate objectives structure strategic trajectories as successive subgames.
- **G-6. Heterogeneous metrics → multi-criteria utility functions** utilities are not given a priori; they are derived from metrics through an interpretive framework.
- **G-7. Conflict through coexistence → strategic competition** mere coexistence in a shared space is enough to generate a potential competitive game.
- **G-8. Limited resources → constraints and rivalries** strategic rivalry may arise from overlap in resource spaces of existence, even without initial hostility.
- **G-9. Reduction of the adversary’s space of existence → strategic gain/loss** harming an opponent amounts to reducing their useful space of existence, which naturally translates into game utilities.
- **G-10. Irreversible time → path-dependent dynamic games** time irreversibility imposes a sequential, historical, and path-dependent reading of interactions.
- **G-11. Uncertain future → optimization under projection** an actor does not optimize a certain future, but a transition between a known past and an anticipated future.
- **G-12. Internal hierarchy → nested games / internal coordination** a composite actor may itself contain subgames of alignment, leadership, or coordination.

## F — Functional Requirements

- **F-1. Canonical serialization** all core objects must implement a canonical serialization protocol.
- **F-2. Canonical format** the reference format must be JSON; YAML must be supported as a secondary view.
- **F-3. Minimum metadata** each export must contain at least `id`, `type`, `schema_version`, `attributes`, `relations`, `state`, `context`, `provenance`.
- **F-4. Cross-references** cycles and cross-relations must be exported through identifier references, not infinite duplication.
- **F-5. LLM/SLM view** a dedicated language-model view must explicitly distinguish reality, perception, belief, hypothesis, and projection.
- **F-6. Determinism** exports must be deterministic and diffable.
- **F-7. Schema validation** exports must be schema-validatable.
- **F-8. Versioning** any schema break must trigger a version change.
- **F-9. Syntactic validation** the library must validate JSON/YAML documents.
- **F-10. Structural validation** the library must validate types, fields, relations, and hierarchies.
- **F-11. Temporal validation** the library must prevent any interaction outside temporal coexistence.
- **F-12. Spatial/contextual validation** the library must prevent any interaction without a relevant shared space.
- **F-13. Admissibility validation** the library must prevent the generation of intermediate objectives or strategies outside of the actors own perceived capabilities.
- **F-14. Epistemic validation** the library must make the status of perceptions explicit and allow the coexistence of errors, hypotheses, and certainties.
- **F-15. Minimum completeness** the library must reject or flag any instantiable object that is incomplete beyond a defined threshold.
- **F-16. Contextual construction** the library must allow the construction of worlds, actors, perceptions, resources, or strategies from a context.
- **F-17. Generation protocol** the library must provide a `from_context` protocol for generable objects.
- **F-18. Generation pipeline** the library must support the pipeline `context -> text generation -> parsing -> validation -> instantiation`.
- **F-19. Partial generation** the library must allow partial, incremental, or corrective generation.
- **F-20. Explicit uncertainty** the library must allow the generation of incomplete worlds with explicit uncertainty zones.
- **F-21. Hybrid generation** the library must allow rule-based symbolic generation and structured-prompt generative generation.
- **F-22. Repair** the library must be able to propose repairs or diagnostics in case of validation failure.
- **F-23. Modularity** the library must be organized around an abstract core and complementary modules.
- **F-24. Separation of responsibilities** the model, validation, export, generation, and game theory must be separated into distinct layers.
- **F-25. Directory structure** the project must follow a clear structure including `model/`, `game/`, `io/`, `validation/`, `generation/`, and `examples/`.
- **F-26. Minimum interfaces** the interfaces `Serializable`, `Validatable`, `LLMExportable`, `ContextualBuildable`, `Strategy`, and `UtilityFunction` must exist.
- **F-27. Demo world** the system must allow instantiating a coherent small world with several actors, spaces, and resources.
- **F-28. Full export** the system must support export to JSON and YAML.
- **F-29. Re-import** the system must support re-import without essential structural loss.
- **F-30. Motivated rejection** the system must reject an incoherent world with an explicit diagnosis.
- **F-31. Minimal generation** the system must generate at least one actor and one strategy from a context.
- **F-32. Minimal game** the system must produce a simple game instance with relative utilities.
- **F-33. Ontological statuses** the system must clearly document the real, perceived, hypothetical, and emergent statuses.
- **F-34. Implementation priority** V1 must prove the full chain representation → validation → export → generation → game.
- **F-35. Minimal core** V1 must first deliver the abstract core, canonical JSON, YAML, basic validation, minimal contextual generation, and a minimal game-theory interface.
- **F-36. Reference examples** V1 must include at least two examples: a simple world and a hierarchical multi-actor case.
- **F-37. Objective admissibility** the library must evaluate an action against the real `World`, not a perception: the temporal and spatial coexistence of its actor (F-11, F-12) and each of its declared prerequisites. A prerequisite is evaluated by the evaluator registered for its `prerequisite_type` in a registry given to the evaluating tool (one per tool instance, never global). The core provides neutral evaluators for `resource` (presence and quantity in the action's space) and `capability` (an actor attribute or tag); a registry may add types or replace these two, but the coexistence checks are not evaluators and cannot be replaced. A prerequisite of an unknown type is reported as undetermined with a diagnostic, never as satisfied. An actor registered in the world that declares no validity window exists at any time (absence of a declared constraint is no constraint); a validity that is not a mapping, or an actor the world does not hold, cannot prove coexistence. The result is serializable. Objective admissibility states the rules of the world; an actor's decisions keep depending on its perception (P-5, A-10).
- **F-38. Objective transition** the library must apply the joint actions of one time step to the `World` atomically: all of the step or nothing. Actions are taken in a canonical order (by id), so the outcome never depends on the order they were submitted in. Only an action whose admissibility (F-37) is satisfied is applied: a failed or an undetermined verdict rejects it, and it is recorded with its reason. Conflicts are found by an injected detector, since conflict may arise from overlapping resources, spaces or objectives (A-16); the default detector reports actions that consume or transfer more of a resource than is available. An injected policy then decides; the default policy rejects every conflicting action with a diagnostic and never arbitrates. A policy may also add resolution actions, applied in the same step: each is recorded with its origin (the policy and the actions it resolves), distinct from the actions actors declared, goes through the same admissibility, and is not submitted to conflict detection again, so one step has exactly one resolution round. Every action of a step is evaluated and planned against the world as it was when the step began: an object or a space an action creates (F-40) exists for that action's own later effects and for the following steps, not for the other actions of the same step. Some collisions are not conflicts of the domain but ambiguities of the step itself: two applied actions that write the same key of the same object's state or of the world's context, create the same id, or add and remove the same component link or space relation. The transition always reports these write collisions to the policy as conflicts of their own, explicitly named kind, in addition to what the injected detector reports. How they are settled is a decision of the policy, explicit and replaceable like any other: the default policy rejects every colliding action, as it does for every conflict; another policy may keep one writer, or settle the collision with a resolution action. A step never settles a collision silently through the order of its actions: a decision that keeps two colliding writers fails the step. Resolution actions are applied after the declared actions, so a resolution's write to a key prevails over a declared write to the same key (the policy that adds it has decided); any other collision that involves a resolution action fails the step. A step that cannot be applied in full (an inadmissible resolution action, a stock that would become negative, a component link that would close a cycle, a space relation that breaks the rules of its type) leaves the world unchanged, and its result says why. In authority mode, a transition goes through the authority boundary like every other write.
- **F-39. Clock and history** the `World` must carry a monotonic integer clock, which an applied step advances by one, and an append-only history of transition records (applied actions, rejected actions with their reasons, resolution actions with their origin), both serialized with the world (A-2, A-8). The clock counts steps; the duration a step stands for is an interpretation that stays outside the core (A-21). During a step, the interaction time of the temporal checks (F-11) is the clock value of that step, so validity windows compared with it are expressed in steps. A world exported before the clock existed imports with a clock of 0 and an empty history; the schema change bumps `schema_version` (F-8). The history may be bounded, in which case a truncation is recorded in the export, never silent. In authority mode, clock and history change only with the authority token.
- **F-40. One effect semantics** an action's declared effects must be turned into an ordered list of neutral deltas (membership removal, membership addition, stock change, context update, with resolved space ids) by a single implementation, which both the projection onto a perception and the objective transition apply; the two never interpret an effect differently. A membership delta carries the role of the membership; an effect that names no role uses `occupies`, the current behaviour. An effect may also set keys of the state of an object the world holds, create an object or a space, add or remove a component link between two actors (A-7), and add or remove a relation between two spaces (new spaces may emerge, A-19, and their validity depends on time, A-3). A state write sets top-level keys of the object's state to a copy of the given values and never deletes a key. A created object or space is given as a complete payload, rebuilt and checked by the same rules as an import, under an id the world does not hold. An action's creations come before its other deltas, so the action can place objects in a space it creates, and write and link what it creates. A component link joins a composite actor to a component actor and may not close a cycle. A space relation obeys the rules of its type in the world's space relation graph. No delta removes an object or a space from the world: what has existed stays in the world and in its history (A-8). The core sets no ownership rule on these writes (F-43 says where such a rule belongs). A target that cannot represent a kind of delta reports it as not applied, never drops it silently: a perception holds spaces but no objects, so a projection carries a created space and its relations with the projected status, reports the creation of an object as not projected while carrying its memberships and component links, and carries state writes in its projected context as it already does for stocks. These declarations live in the action's state changes, which are already serialized, so they change no schema.
- **F-41. Ordinal solution concepts** on a complete normal-form game, the game layer must compute, for any number of players, the strictly and the weakly dominated strategies and their iterated elimination, the pure-strategy Nash equilibria, the maxmin (security) strategies and the Pareto-optimal profiles. It must use only each player's preference order between two utility frames (better, worse or as good) and never add, scale or average utilities, so that scalar and lexicographic multi-criteria utilities are analysed alike. A matrix with a missing or duplicated profile, a missing payoff, or utilities a player cannot compare must be rejected with an explicit diagnosis. Concepts that need cardinal utilities (mixed strategies and mixed equilibria) stay outside the core and belong in an adapter.
- **F-42. Deterministic game analysis** an analysis result must be serializable and deterministic: the same game gives the same result whatever the order of its strategies, listed in a canonical order. A procedure whose outcome depends on an order fixes that order in its definition: weak-dominance elimination removes, in each round, every dominated strategy of every player at once, and repeats until a round removes nothing. A profile stops being an equilibrium only when some player has a strictly preferred unilateral deviation; indifference does not break it.
- **F-43. Stateless domain toolkits** a foundation that gives the core a domain vocabulary (a strategy game, for instance) holds no state of its own: it reads typed views of the `World` and builds `Action`s, and only the objective transition (F-38) changes the world, so serialization, history, authority mode and perception apply to the toolkit's state as to any other. Two copies of one state, the world's and a toolkit's, drift apart silently. A toolkit's keys in an object's state are namespaced, and are read and validated in one place by the same rules as an import, since a state may come from a hostile file. A rule of the domain that an actor must not escape is enforced by an injected conflict detector and policy (F-38), which see every action, not by a prerequisite (F-37), which the actor declares and could omit. A foundation depends on the core and on the protocols of other foundations, never on an adapter, and the core never names a foundation (P-1, A-23).

## V1 priority

V1 must first demonstrate the system core with a reduced but complete scope: abstract core, canonical serialization, validation, minimal generation, and projection into game theory. The goal is to validate the end-to-end chain before adding mathematical refinements, more sophisticated solvers, or advanced features.

### V1 priorities

1. Abstract core of the model objects.
2. Canonical JSON + YAML.
3. Base-level full validation system.
4. Minimal contextual generation.
5. Minimal game-theory interface.
6. Two examples: a simple world and a hierarchical multi-actor case.

## Current repository state (June 2026)

The project delivers a broad functional V1 core. All layers from model through validation, IO, LLM export, and contextual generation are implemented and tested.

**04/25/26 - major architectural overhaul:**
  Local tests reveal the current architecture is too abstract for any practical implementation. It has been decided to :
  - to keep the current code in a core module `ometeotl_core`, which is intended to remain abstract;
  - to add a primary layer of specialization `ometeotl_foundations`, including  :
    - spatial: primary layer of spatial implementation of `ometeotl_core`;
    - networks: primary layer of graph theory implementation of `ometeotl_core`
    - ...
  - to add, lastly, an adapter layer `ometeotl_adapters`, which implements each specialization layer with a reputable library.

### Implemented and tested now

1. Core object model in `src/ometeotl_core/model/`:
    - `ModelObject`, `GenericObject`, `Actor`, `Resource`, `Space`, `World`.
    - `WorldModelRegistry` and reconstruction helpers.
2. Spatial structures:
    - `SpaceObjectGraph` and `SpaceObjectMembership`, with indexed membership queries.
    - `SpaceRelation`, `SpaceRelationType`, and `SpaceRelationGraph` with canonicalization and relation constraints: antisymmetry, and no cycle of a transitive antisymmetric type (`contains_space`), checked in linear time.
3. Actor hierarchy and abstraction support:
    - Composition modes on `Actor`.
    - Explicit `component` relations for composite actors.
    - Hierarchy helpers: cycle detection, tree resolution, parent lookup.
    - Abstract-space support through `Space.is_abstract` and world helpers.
    - Abstract hierarchy utilities for traversing back to real-world actor leaves.
4. Perception layer:
    - `Perception`, `PerceivedSpace`, `PerceivedMembership`, `PerceivedRelation`, `PerceivedComponentLink`.
    - Epistemic status validation (`certain`, `believed`, `hypothesis`, `projected`, `error`).
    - Deterministic serialization order for perceived memberships, relations, and perceived component links.
5. Sensor pipeline:
    - `CoverageRule` and `NoiseRule` abstractions.
    - `TotalCoverageRule` and `IdentityNoiseRule` defaults.
    - Snapshot timestamp support in `Sensor.sense(...)`.
    - Deterministic perception IDs when timestamp is provided.
    - Unique perception IDs when timestamp is omitted.
6. Projection layer:
    - `ProjectionAssumption`, `ProjectedPerceptionChange`, `ProjectedPerceptionState`, `ActionProjection`, `ProjectionBatch`.
    - `DefaultProjectionTool`.
    - Projection support for perceived component links and projected composition changes.
7. Strategy layer:
    - `Strategy`, `StrategyNode`, `StrategyOutcomeBranch`, `StrategyBuildStep`.
    - `build_linear_strategy(...)` and `build_branching_strategy(...)` builders driven by projected successor perceptions.
    - Projected successor perceived states carried by `StrategyOutcomeBranch`, enabling one action to emit distinct outcomes per branch.
8. Teleology and utility layers:
    - `Goal`, `GoalBuildStep`, `GoalDecompositionTree`.
    - `GoalFeasibilityResult`, `GoalFeasibilityTool`, `DefaultGoalFeasibilityTool`.
    - `GoalAdmissibilityResult`, `GoalAdmissibilityChecker`.
    - `UtilityFunction`, `UtilityFrame`.
9. Game layer in `src/ometeotl_core/game/`:
    - `WeightedSumUtility`, `LexicographicUtility`, `RankedStrategy`, `StrategyRanker`; `compare_frames`, the single comparison between two utility frames of a player (F-41).
    - `PlayerProfile`, `GameState` — multi-actor game snapshot (G-1, G-2, G-3).
    - `PayoffFunction` (abstract, with the batch hook `evaluate_all`), `IndependentPayoffFunction` (each player-strategy pair evaluated once), `PayoffVector`, `NormalFormGame` — payoff matrix over strategy profiles (G-7, G-8, G-9); `from_game_state` takes an optional `max_profiles` bound.
    - `BestResponseResult`, `BestResponseCalculator` — best-response computation over a prebuilt `NormalFormGame`; refuses responses it cannot rank (a repeated profile, incomparable frames).
    - `NormalFormAnalyzer` — checks once that a payoff matrix can be analysed (complete, no duplicated profile, every payoff present, each player's utilities mutually comparable) and indexes it; best response and payoff lookup on the index; strictly and weakly dominated strategies and their iterated elimination by the simultaneous procedure of F-42 (`dominance.py`: `DominatedStrategy`, `DominatedStrategiesResult`, `IteratedEliminationResult`); pure Nash equilibria, maxmin strategies and Pareto-optimal profiles (`solutions.py`: `PureNashResult`, `MaxminResult`, `StrategySecurity`, `ParetoResult`) (F-41).
10. Core runtime infrastructure in `src/ometeotl_core/generic/`:
    - `AuthorityCommandHandler`, `CommandEnvelope`, `CommandResult`, `AuditEntry`.
    - `RuntimeContext` and `build_runtime(...)`.
    - Optional authority mode for server-owned mutation boundaries: the authority token is required to mutate the world and to switch the mode off, and a malformed command is rejected, never raised.
11. Validation layer in `src/ometeotl_core/validation/`:
    - Validation contracts (`ValidationIssue`, `ValidationContext`, `ValidationResult`, `ValidationException`) and staged `ValidationPipeline`.
    - Validator families: syntactic, structural, temporal, spatial, admissibility, epistemic, completeness.
    - Policy hardening profiles: `observe_only`, `enforce_structure`, `enforce_domain`.
    - Diagnostic and repair suggestions through `DiagnosticBuilder`.
12. Minimum interfaces in `src/ometeotl_core/model/interfaces.py`:
    - `Serializable`, `Validatable`, `LLMExportable`, `ContextualBuildable`.
13. IO layer in `src/ometeotl_core/io/`:
    - Canonical JSON and YAML world export (`world_to_json`, `world_to_yaml`, `write_world_json`, `write_world_yaml`).
    - Validated world import (`world_from_json`, `world_from_yaml`, `WorldImportResult`). Third-party text goes through one safe parser (`parse_serialized_payload`) that refuses self-referencing structures, excessive nesting, alias expansion and non-finite numbers (`NaN`, `Infinity`, which the exports refuse as well); a payload that cannot be rebuilt is reported as a `ValidationException`.
    - LLM/SLM view exporter (`llm_export.py`) implementing F-5: `world_to_llm_view`, `actor_to_llm_view`, `perception_to_llm_view`, and `ModelObject.to_llm_view()` with explicit reality/perception/belief/hypothesis/projection separation. The world view lists the registered actors, spaces and resources plus the sub-spaces of the space graph, and carries the space hierarchy (`placements`, `space_relations`).
14. Generation layer in `src/ometeotl_core/generation/`:
    - `GenerationContext` declarative input dataclass with nested child contexts, placement instructions, constraint declarations, and `copy_with` for rule-safe mutation.
    - `GenerationPlacement` for explicit object-to-space placement in world generation.
    - Class-based `ContextualBuilder` ABC with concrete builders for all core kinds (`WorldContextualBuilder`, `ActorContextualBuilder`, `StrategyContextualBuilder`, `GoalContextualBuilder`, `PerceptionContextualBuilder`).
    - Pluggable `GenerationRule` / `GenerationRuleSet` / `RuleRegistry` rule engine.
    - Built-in constraint propagation rules: `temporal_constraint_rules`, `spatial_constraint_rules`, `admissibility_constraint_rules`, and `combined_generation_rules`.
    - `default_rule_registry()` pre-populated with `"default"`, `"temporal"`, `"spatial"`, `"admissibility"`, `"combined"`.
    - `LLMGenerationAdapter` for optional provider-agnostic LLM-assisted context refinement with fallback. A model response may only override content fields by default; pipeline-control fields (`operation`, `target_id`, `validate`, …) require an explicit `allowed_override_keys`.
    - `ContextualGenerationPipeline` orchestrating rules → build → optional validation → registration or update only when validation passed → `GenerationResult`. Given a world, every validation stage receives it through `ValidationContext.for_world` (the builder the authority handler uses too). `registration_policy="require"` on a kind no registry holds (perception, space, world) is refused before anything is built.
    - `from_context()` classmethods on `World`, `Actor`, `Strategy`, and `Goal`.
    - Four runnable demo scenarios in `generation/examples.py`.
15. **Spatial foundations layer** in `src/ometeotl_foundations/spatial/`:
    - Coordinate value types: `Coordinate2D`, `Coordinate3D`, `GeoCoordinate` (with range validation), `GridCell`.
    - Coordinate system vocabulary: `CoordinateKind` (str enum), `CoordinateSystem` with `to_dict`/`from_dict`, predefined singletons `CARTESIAN_2D`, `CARTESIAN_3D`, `WGS84`, `GRID`.
    - Structural protocols (`runtime_checkable`): `Geometry`, `SpatialIndex`, `SpatialBackend`.
    - `BoundingBox`: pure-Python frozen dataclass implementing `Geometry` with DE-9IM-correct `touches()`, `contains()`, `intersects()`, `distance()`, convenience methods (`expand`, `union`, `from_center`, `from_point`), and `to_dict`/`from_dict` round-trip.
    - `GeometricSpace[G]`: frozen generic dataclass composing a core `Space` with a concrete geometry; proxy properties (`id`, `kind`, `is_abstract`, `dimensions`); injected-deserializer `from_dict`.
    - `SpatialExtent[G]`: frozen generic dataclass recording an object's footprint/position within a named coordinate frame; injected-deserializer `from_dict`.
    - `SpatialMap[G]`: mutable generic container (CRUD + O(n) spatial queries `ids_containing_point`, `ids_intersecting`); subclassable for index-backed overrides.
    - `derive_space_relations()`: bridge function that derives a `SpaceRelationGraph` from geometry comparisons (containment → boundary contact as `adjacent_to` → interior overlap as `intersects_with` → gap within `adjacency_tolerance` as `adjacent_to`, following DE-9IM `touches`; with `skip_abstract` and per-relation-type flags, each flag suppressing only its own relation).
16. **Networks foundations layer** in `src/ometeotl_foundations/networks/`:
    - `NodeId = str` type alias (matches `ObjectId`; nodes correspond to Space/Object IDs in `ometeotl_core`).
    - Graph vocabulary: `GraphKind` (str enum), `GraphSpec` frozen dataclass with `to_dict`/`from_dict`, predefined singletons `UNDIRECTED_SIMPLE`, `DIRECTED_SIMPLE`, `UNDIRECTED_WEIGHTED`, `DIRECTED_WEIGHTED`.
    - Structural protocols (`runtime_checkable`): `Graph` (10 members: `is_directed`, `node_count`, `edge_count`, `nodes`, `edges`, `has_node`, `has_edge`, `neighbors`, `degree`, `to_dict`) and `GraphBackend` (adapter factory: `make_graph`, `make_from_edges`, `make_from_adjacency`).
    - `AdjacencyGraph`: standalone pure-Python mutable graph satisfying `Graph` Protocol; directed and undirected modes; undirected edges stored under both endpoints (O(degree) neighbour queries) and reported once in canonical `u ≤ v` form; full CRUD (`add_node`, `remove_node`, `add_edge`, `remove_edge`); serialisation round-trip.
    - `SpaceRelationGraphAdapter`: read-only `Graph` Protocol view of a `SpaceRelationGraph` filtered to one relation type; `is_directed` derived from `SPACE_RELATION_TYPES` symmetry (symmetric → undirected, antisymmetric → directed); O(1) `has_edge`; `from_dict` classmethod.
    - `NetworkSpace[G]`: frozen generic dataclass composing a core `Space` with a concrete graph; proxy properties (`id`, `kind`, `is_abstract`, `dimensions`); injected-deserializer `from_dict`; mirrors `GeometricSpace[G]`.
    - `AdjacencyNetworkSpace`: mutable foundations-layer class whose `_relations: SpaceRelationGraph` IS the canonical topology — single source of truth; `add_node`, `remove_node`, `add_connection`, `remove_connection`; query methods (`nodes`, `has_node`, `has_connection`, `neighbors`, `connections_of`); `as_graph()` → `SpaceRelationGraphAdapter`; `to_network_space()` frozen snapshot; serialisation round-trip with `ValueError` on missing keys.
    - `NetworkExtent`: frozen value object recording an object's position at a named node within a named network; `to_dict`/`from_dict`.
    - `NetworkMap`: mutable container `ObjectId → NetworkExtent` (CRUD + O(n) positional queries `objects_at_node`, `objects_in_network`).
    - `derive_space_relations_from_network()`: bridge from `NetworkSpace[G]` back to `SpaceRelationGraph`; pure `Graph` Protocol usage, no `isinstance` checks; mirrors `derive_space_relations()` in the spatial layer.
    - `spatial_bridge.build_proximity_network()`: optional spatial-network coupling (not exported from `__init__.py`); builds an `AdjacencyNetworkSpace` from geometric proximity.
17. **Spatial adapter** in `src/ometeotl_adapters/spatial_shapely/` (optional extra `spatial`: `pip install -e ".[spatial]"`; Shapely ≥ 2.0 is imported nowhere else):
    - `ShapelyGeometry`: immutable `Geometry` wrapping a Shapely `Point`, `LineString`, `Polygon` or `MultiPolygon` (non-empty, GEOS-valid). On rectangles every predicate equals `BoundingBox`'s, degenerate boxes included (a zero-extent box is a `LineString` or a `Point`, never a flat polygon). `contains` is closed-set containment (DE-9IM `covers`), as in `BoundingBox`. Predicates are 2-D; a Z coordinate is kept and serialised. A `BoundingBox` operand is converted exactly; any other geometry is compared by its bounds. `to_dict` writes GeoJSON-style coordinate lists (`"type": "shapely_geometry"`), exact on round trip; `from_dict` is the `geometry_deserializer` for `GeometricSpace` / `SpatialExtent` and raises only `TypeError` / `ValueError`.
    - `ShapelySpatialBackend`: `SpatialBackend` factory (`make_point`, `make_point_3d`, `make_polygon`, `make_buffer`, `make_bounding_box`, `make_index`). A buffer that leaves nothing is refused; `buffer_quad_segs` is bounded to 1–1024.
    - `ShapelySpatialIndex`: mutable `SpatialIndex` over an STRtree snapshot rebuilt lazily once more than `max(32, √n)` entries changed; closed intersection, sorted results, re-insertion replaces. Not thread-safe.
    - Every ordinate entering the adapter is finite and within `MAX_ABS_ORDINATE = 1e75` (GEOS centroids overflow from about 1e103); `area`, `centroid` and `distance` never return a non-finite value. GEOS errors surface as `ValueError`.
18. **Networks adapter** in `src/ometeotl_adapters/networks_networkx/` (optional extra `networks`: `pip install -e ".[networks]"`; NetworkX ≥ 3.0 is imported nowhere else):
    - `NetworkXGraph`: mutable `Graph` over a private `networkx.Graph` / `DiGraph`, with exactly `AdjacencyGraph`'s answers (an undirected self-loop counts once in `degree`; an unknown node has no neighbours and degree 0) and its mutation API. `to_dict` is `AdjacencyGraph`'s format with `"type": "networkx_graph"`; `from_dict` accepts both types and is the `graph_deserializer` for `NetworkSpace`. Ids are `str`, weights finite real numbers, metadata passes `check_payload_shape`; nothing is aliased; `to_networkx()` returns an independent copy for any other algorithm.
    - Algorithms: `shortest_path`, `shortest_path_length` (Dijkstra, or Bellman-Ford with negative weights; a reachable negative cycle or an overflowing length is a `ValueError`; no path is `None`) and `connected_components` (weak when directed). They run on a cached copy built in sorted order, so equal graphs give equal answers, ties included (F-1). Not thread-safe.
    - `NetworkXGraphBackend`: `GraphBackend` factory (`make_graph`, `make_from_edges`, `make_from_adjacency`).
19. Quality gate:
    - Automated tests in `tests/ometeotl_core/model/`, `tests/ometeotl_core/generic/`, `tests/ometeotl_core/game/`, `tests/ometeotl_core/io/`, `tests/ometeotl_core/validation/`, `tests/ometeotl_core/generation/`, `tests/ometeotl_foundations/spatial/`, `tests/ometeotl_foundations/networks/`, `tests/ometeotl_adapters/spatial_shapely/` and `tests/ometeotl_adapters/networks_networkx/` (each skipped when its library is absent; `tools/check.sh` then fails).
    - Full generation roundtrip in `tests/ometeotl_core/integration/test_generation_roundtrip.py`: context → pipeline (validated, registered) → JSON / YAML → `world_from_*` → `to_llm_view()` → `parse_serialized_payload`, the language-model path with a fake text generator, and hostile responses and tampered exports.
    - Current baseline: `3732` collected tests.
20. **Objective transition** (F-37…F-40, `PLAN.md` Roadmap 2) in `src/ometeotl_core/model/`:
    - `effects.py`: the single effect semantics (action → ordered neutral deltas with resolved space ids; a membership delta carries the effect's role, `occupies` by default), shared by projection and transition. As amended for domain toolkits and the emergence of spaces, an effect also writes object state, creates objects and spaces, and adds or removes component links and space relations (AM-5…AM-7, `PLAN.md` 2.5–2.7); the transition reports write collisions to the policy whatever detector is injected.
    - `admissibility.py`: `DefaultActionAdmissibilityTool` evaluates an action against the real world: temporal and spatial coexistence through the validators (an actor that declares no validity exists at any time), prerequisites through a per-tool evaluator registry (core: `resource`, `capability`), tri-state verdicts.
    - `history.py`: `World.history` holds the clock and the frozen `TransitionRecord`s (schema 1.1; a 1.0 world imports with clock 0); a bounded history counts what it drops.
    - `conflicts.py` and `transition.py`: `DefaultTransitionTool` applies one step atomically (canonical order, only admissible actions, injected `ConflictDetector` / `ConflictPolicy`, one resolution round, simulation then commit, record); the authority command `apply_transition` runs it under the lock and the token; a step holds every actor's actions, so only the system actor closes one unless the handler allows actor steps (`allow_actor_steps`, turn-based play: own actions only, at least one).

### Present but still incomplete or scaffolded

The following layers remain incomplete relative to the target architecture and roadmap:

- `src/ometeotl_foundations/agents/`, `inference/`, `perception/`, `rules/`, `stochastic/`, `temporal/` — scaffolded stub directories (`__init__.py` only); not yet implemented.
- `ometeotl_adapters/io_pydantic/`, `stochastic_numpy/`, `temporal_simpy/` — stub only.
- `examples/` further extended with additional end-to-end demo worlds (labs 2–15 and the strategy game demo are present; more are planned).
- F-43 (domain toolkits, `PLAN.md` Roadmap 3): specified but not implemented yet; the transition writes it needs (F-38, F-40 as amended) are implemented.

### Current source layout

```
ometeotl/
├── src/
│   ├── ometeotl_core/
│   │   ├── generic/
│   │   │   ├── authority.py
│   │   │   └── runtime.py
│   │   ├── io/
│   │   │   ├── exporters.py
│   │   │   ├── importers.py
│   │   │   └── llm_export.py
│   │   ├── generation/
│   │   │   ├── builders.py
│   │   │   ├── context.py
│   │   │   ├── context_builder.py
│   │   │   ├── examples.py
│   │   │   ├── llm_integration.py
│   │   │   ├── pipeline.py
│   │   │   ├── rule_engine.py
│   │   │   └── rules.py        # backward-compat re-export
│   │   ├── game/
│   │   │   ├── utility.py
│   │   │   ├── game_state.py
│   │   │   ├── normal_form.py
│   │   │   ├── best_response.py
│   │   │   ├── analysis.py
│   │   │   ├── dominance.py
│   │   │   ├── solutions.py
│   │   │   └── _profiles.py    # profile keys, shared by the analyses
│   │   ├── validation/
│   │   │   ├── base.py
│   │   │   ├── pipeline.py
│   │   │   ├── policy.py
│   │   │   ├── syntactic.py
│   │   │   ├── structural.py
│   │   │   ├── temporal.py
│   │   │   ├── spatial.py
│   │   │   ├── admissibility.py
│   │   │   ├── epistemic.py
│   │   │   ├── completeness.py
│   │   │   └── diagnostic.py
│   │   └── model/
│   │       ├── actions.py
│   │       ├── actors.py
│   │       ├── admissibility.py
│   │       ├── base.py
│   │       ├── conflicts.py
│   │       ├── effects.py
│   │       ├── goals.py
│   │       ├── goal_tools.py
│   │       ├── history.py
│   │       ├── interfaces.py
│   │       ├── objects.py
│   │       ├── perception.py
│   │       ├── projection.py
│   │       ├── registry.py
│   │       ├── resources.py
│   │       ├── sensor.py
│   │       ├── space_relations.py
│   │       ├── spaces.py
│   │       ├── strategies.py
│   │       ├── transition.py
│   │       ├── utility.py
│   │       └── world.py
│   ├── ometeotl_foundations/
│   │   ├── spatial/
│   │   │   ├── bounding_box.py
│   │   │   ├── coordinate_system.py
│   │   │   ├── coordinates.py
│   │   │   ├── geometric_space.py
│   │   │   ├── geometry.py
│   │   │   ├── relation_derivation.py
│   │   │   ├── spatial_backend.py
│   │   │   ├── spatial_extent.py
│   │   │   ├── spatial_index.py
│   │   │   └── spatial_map.py
│   │   └── networks/
│   │       ├── adjacency_graph.py
│   │       ├── adjacency_network_space.py
│   │       ├── graph.py
│   │       ├── graph_backend.py
│   │       ├── graph_kind.py
│   │       ├── network_extent.py
│   │       ├── network_map.py
│   │       ├── network_space.py
│   │       ├── relation_derivation.py
│   │       ├── relation_graph_adapter.py
│   │       └── spatial_bridge.py
│   └── ometeotl_adapters/
│       ├── spatial_shapely/
│       │   ├── _support.py
│       │   ├── shapely_backend.py
│       │   ├── shapely_geometry.py
│       │   └── shapely_index.py
│       ├── networks_networkx/
│       │   ├── _support.py
│       │   ├── networkx_backend.py
│       │   └── networkx_graph.py
│       ├── io_pydantic/           # stub
│       ├── stochastic_numpy/      # stub
│       └── temporal_simpy/        # stub
├── examples/
│   ├── core_only_labs/
│   │   ├── abstract_geopolitical_sim/   # multi_agent_sim, lab3 … lab15
│   │   └── strategy_game/
│   └── foundations_labs/
│       ├── lab_spatial_geopolitics/
│       └── spatial_map_lab/
└── tests/
    ├── ometeotl_core/
    │   ├── generic/
    │   ├── game/
    │   ├── generation/
    │   ├── io/
    │   ├── model/
    │   └── validation/
    ├── ometeotl_foundations/
    │   ├── spatial/
    │   └── networks/
    ├── ometeotl_adapters/
    │   ├── spatial_shapely/
    │   └── networks_networkx/
    └── example_labs/
```

### Practical V1 interpretation

V1 is validated on the full chain: ontology, perception, projection, strategy, teleology/utility, game ranking, multi-actor game structures (normal-form payoff matrix, best-response), authority/runtime, validation, IO (JSON/YAML + LLM export), contextual generation with pluggable rule engine and LLM adapter, spatial foundations (coordinates, geometry, DE-9IM relations, spatial map) with a Shapely adapter, and networks foundations (graph protocols, adjacency graph, space-relation graph adapter, network space, relation derivation) with a NetworkX adapter.

### Current TODO priorities

1. Done: `ometeotl_adapters/spatial_shapely/` (Shapely-backed `SpatialBackend` + `SpatialIndex`, see item 17 above).
2. Done: `ometeotl_adapters/networks_networkx/` (NetworkX-backed `Graph` + `GraphBackend`, see item 18 above).
3. Done: full generation roundtrip integration test (context → pipeline → generated objects → IO export → `to_llm_view()` → parse → validate, see item 19 above).
4. Extend the game layer beyond the current utility/ranking primitives with the ordinal solution concepts of F-41 and F-42 (dominance, pure Nash equilibria, maxmin, Pareto optimality; `PLAN.md` 1.4). Mixed strategies are left to an adapter. *Done (`PLAN.md` 1.4): all four concepts are implemented in `NormalFormAnalyzer`, and every `to_dict()` of the game layer is an audit-artifact surface (`exports/game/to_dict/`).*
5. Extend `examples/` with additional end-to-end demo worlds beyond the existing lab series.
6. Done: the objective transition of F-37…F-40 (`PLAN.md`, Roadmap 2), see item 20 above.
7. Deliver the strategy-game toolkit `ometeotl_foundations/strategy_games/` under F-43 (`PLAN.md` Roadmap 3). Done first: the writes a domain toolkit and the emergence of spaces need in the objective transition (F-38, F-40: object state, object and space creation, component links, space relations, write collisions; `PLAN.md` 2.5–2.7).


## Status
This document is the source of truth for architecture and behavior.

If parts are outdated:
- Prefer current implementation for those parts
- Flag inconsistencies explicitly in PRs