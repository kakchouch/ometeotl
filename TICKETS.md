# TICKETS — feedback to fix

One ticket per line: `- [ ] description`, ticked `- [x]` once fixed.
Grouped by theme under `##` headings, created as needed.
Roadmaps and design work go in [`PLAN.md`](PLAN.md).

<!--
Example:

## Validation

- [ ] Short description of the problem (file:line if known)
-->

<!-- Everything below comes from the full review of 2026-11-14 (code review, DRY,
     security, performance). Ticked lines were fixed in that review, each with tests;
     open lines need a design decision or belong to a separate piece of work. -->

## Performance

- [x] `copy.deepcopy` of a world-bound object followed its mutation guard and copied the whole world: `Sensor.sense()` took 7 s for 400 spaces and every perceived space carried a hidden copy of reality. `ModelObject.__deepcopy__` now detaches the copy (5 ms) (`src/ometeotl_core/model/base.py`).
- [x] `SpaceRelationGraph.add_relation` re-sorted and re-keyed the whole list on every insertion (0.82 s for 4 000 relations); sorted insertion brings it to 0.01 s (`src/ometeotl_core/model/space_relations.py`).
- [x] `relations_from`, `relations_to`, `neighbors_of`, `children_of`, `parents_of` scanned every relation; a source/target index answers in O(degree) and rebuilds itself if `relations` is edited directly.
- [x] `AdjacencyGraph.neighbors` and `degree` scanned every node on undirected graphs; edges are now stored under both endpoints (`src/ometeotl_foundations/networks/adjacency_graph.py`).
- [x] `AdjacencyNetworkSpace.neighbors`, `has_node`, `remove_node` and `SpaceRelationGraphAdapter.neighbors`, `has_node` scanned the whole relation list; they use the core index.
- [x] A serialized world was parsed twice on import, by the importer then by the syntactic stage: `world_from_yaml` went from 967 ms to 500 ms on a 600-object world (`src/ometeotl_core/io/importers.py`).
- [x] `_deep_plain_copy` called `copy.deepcopy` on every scalar, and per-node `isinstance` checks used `typing.Mapping`; both now take a fast path (`model/base.py`, `validation/syntactic.py`).
- [x] `world_view` walked the registry six times to group members by type; one pass now (`src/ometeotl_core/io/llm_export.py`).

## Authority

- [x] `World.disable_authority_mode()` needed no token: any holder of the world could drop the boundary. The token is now required while the mode is on; `AuthorityCommandHandler.close()` passes it (`src/ometeotl_core/model/world.py`).
- [x] `GuardedJsonDict |= …` and `GuardedJsonList *= n` wrote past the mutation guard (`model/base.py`).
- [x] A guarded container placed in a second owner was re-bound in place: an object of a locked world became writable once its copy was registered in another world. Containers owned elsewhere are now copied.
- [x] `ModelObject.from_dict` and `GenericObject.from_dict` aliased the nested containers of their payload (the root of the leak above).
- [x] `AuthorityCommandHandler.submit` raised `AttributeError` / `RecursionError` on a malformed payload instead of rejecting the command (`src/ometeotl_core/generic/authority.py`).
- [x] Authority tokens were generated with `uuid4` and compared with `!=`; now `secrets.token_hex` and a constant-time comparison.
- [x] `GuardedJsonDict.pop(missing)` returned `None` where a plain dict raises `KeyError`: the same object behaved differently before and after registration.
- [x] An unregistered object stayed frozen by, and kept a reference to, the world it had left; `unregister_object` releases its guard.
- [x] `World.add_object_to_space` left the object registered when the target space did not exist.
- [x] Authority mode did not guard the two graphs: `world.space_object_graph` and `world.space_relation_graph` could be mutated directly without the token. Their mutating methods now take `authority_token`, and their public containers (`spaces`, `object_memberships`, `relations`) refuse direct edits. The guard plumbing lives once in `TokenGuardedStore` (`model/base.py`), shared with the registry (`tests/ometeotl_core/model/test_world_graph_guard.py`).
- [x] `copy.deepcopy` of a world's registry or graph on its own followed the guard and copied the whole world; the copy is now detached (`TokenGuardedStore.__deepcopy__`).
- [ ] Rebinding a world attribute (`world.space_object_graph = …`, `world.model_registry = …`, `obj.attributes = …`) is not guarded: authority mode covers methods and container contents, not attribute assignment. Closing it needs a guarded `__setattr__` on `ModelObject` (`src/ometeotl_core/model/base.py`).
- [x] `AuthorityCommandHandler.submit` held a non-reentrant lock while a custom command handler ran: a handler calling `submit` or reading `audit_log` deadlocked. The lock is now an `RLock`; `audit_log` and `close()` work from a handler, and a nested `submit` is rejected (`Nested submit from inside a command handler`) without consuming its id or sequence (`tests/ometeotl_core/generic/test_authority_reentrancy.py`).
- [ ] Any known actor may issue any allowlisted command, including unregistering another actor; per-command authorization is not modelled (`authority.py`, `submit`). Exception since 2026-12-21: `apply_transition` is the system actor's unless the handler sets `allow_actor_steps`.

## Serialization and IO

- [x] A 421-byte YAML alias bomb kept `world_from_yaml` busy for 40 s; a self-referencing or deeply nested document raised `RecursionError`. One guarded parser, `parse_serialized_payload`, now refuses them (`src/ometeotl_core/validation/syntactic.py`).
- [x] JSON/YAML parsing was implemented twice, in `io/importers.py` and `validation/syntactic.py`; the importers now call the single parser.
- [x] A world payload with a wrongly typed nested entry raised `AttributeError` / `TypeError` from deep inside `from_dict`; it is reported as a `ValidationException` (`IO-RECONSTRUCTION-FAILED`).
- [x] Every core `from_dict` read nested containers with a bare `data.get(...)`: 20 sites now go through `_require_mapping_payload`, `_nested_mapping_from_data`, `_nested_list_from_data`, and fail with `TypeError` / `ValueError` only.
- [x] A string given where a list of ids was expected was split into characters (relation targets, `child_goal_ids`, `strategy_ids`).
- [x] YAML turned `2024-01-01` into a `date`, which `world_to_json` then refused; an impossible date raised a bare `ValueError`. Date-like scalars stay strings.
- [x] `to_dict()` returned the live guarded containers of the model, unsorted below the first level. It now returns plain copies, canonical at every depth (`_canonical_json_map`).
- [x] `UtilityFrame.to_dict` did not sort its metadata; `CommandEnvelope.to_dict` re-implemented the canonical ordering.
- [x] `AdjacencyGraph.to_dict` only listed nodes that had metadata: an isolated node was lost on a round trip. All nodes are listed, sorted.
- [x] `SpaceObjectGraph` sorted memberships by one key in its constructor and inserted them by another.
- [x] The schema version literal `"1.0"` was repeated in `Perception` and in the perception builder.
- [x] `world_to_json` wrote `NaN` / `Infinity` for non-finite floats: invalid JSON for strict parsers, and `NaN` broke round-trip equality. Decision: refuse them. Both exports raise `ValueError`; every entry point refuses them as values or mapping keys (JSON `NaN` / `Infinity` / `1e400`, YAML `.nan` / `.inf`, native mappings, float subclasses) with `NonFiniteNumberError` (`tests/ometeotl_core/io/test_non_finite_numbers.py`).
- [x] In `auto` mode, a JSON document whose content was refused fell back to YAML, which re-read `NaN` or `1e400` as strings. Content refusals now raise `UnsafePayloadError` (a `ValueError`) at once, in `parse_serialized_payload` and in the importer's own loop.
- [ ] Explicit YAML tags (`!!set`, `!!binary`, `!!timestamp`) still yield values JSON cannot represent; only implicit date-like scalars are kept as strings (`src/ometeotl_core/validation/syntactic.py`).
- [x] `SpaceObjectGraph.from_dict`, `GoalDecompositionTree.from_dict` and `Perception.from_dict` did not check that a mapping key matches the `id` of the object stored under it. One helper, `_require_matching_id` (`model/base.py`), now checks it on import and at construction (and in `Sensor` after the noise rule), so the library cannot produce an object it would refuse to re-import (`tests/ometeotl_core/model/test_id_keyed_payloads.py`).
- [ ] An entry assigned after construction (`perception.perceived_spaces[k] = …`) is not checked against its key until the next `to_dict` / `from_dict`.
- [ ] Sub-spaces are always rebuilt as plain `Space`: a `Space` subclass loses its type on a world round trip (`src/ometeotl_core/model/spaces.py`, `SpaceObjectGraph.from_dict`).
- [x] A hand-written YAML id such as `id: 3` is read by PyYAML as the integer `3`, and `_non_null_str` now refuses it (`TypeError`, a `ValidationException` at `world_from_yaml`) instead of turning it into `"3"`. The refusal is kept on purpose: PyYAML loses information before we read the value (`007` becomes `7`, `1.10` becomes `1.1`, `yes` becomes `True`), so converting would import a different id than the one written. Our own exports quote number-like strings, so round trips are unaffected. To do: make the message say how to fix the file, e.g. `id must be a string, got int: quote it in YAML (id: "3")`, in `_non_null_str` only (one place), with a test; add one line to the import doc page. Not chosen: converting integers only (`007` stays silent, since the loss happens in the parser), or a loader that reads every scalar as a string (`parse_serialized_payload` is generic, and real numbers would become strings) (`src/ometeotl_core/model/base.py`). Fixed: the refusal keeps its reason and says how to fix the file (`must be a string, got int. In YAML, quote an id or a name that reads as a number or a boolean ("3", not 3)`), written once in `_non_string_hint` (`model/base.py`) and used by `_non_null_str` and the `STR-FIELD-TYPE` message (`test_a_yaml_number_id_is_refused_with_how_to_fix_it`).

## Validation

- [x] `SyntacticValidator` raised on text it could not parse (`RecursionError`, bare `ValueError` from PyYAML) instead of returning `SYN-PARSE-FAILED`.
- [x] `EpistemicValidator` recursed once per nesting level and never terminated on a self-referencing payload; the scan is iterative and visits each mapping once.
- [x] `TemporalValidator` read naive datetimes in the host's local time: the verdict depended on the machine's timezone and a date before 1970 raised `OSError` on Windows. Naive values are read as UTC.
- [x] A `NaN` interaction time passed every validity interval.
- [x] `StructuralValidator` let `AttributeError` escape when a strategy or goal-tree payload held a wrongly typed entry (fixed through the `from_dict` helpers).
- [x] The generation pipeline and `AuthorityCommandHandler` each built their own world-aware `ValidationContext`, with different keys. Both go through `ValidationContext.for_world` (PLAN 1.3 review).
- [ ] One `ValidationPipeline` cannot validate both perceptions and model objects: `EpistemicValidator` refuses a goal (`EPI-UNSUPPORTED-TYPE`) and `StructuralValidator` a perception (`STR-UNSUPPORTED-TYPE`), so each kind needs its own pipeline. A validator could skip a type it does not handle instead of failing it.

## LLM views (P-6)

- [x] `space_view` reported `is_abstract: false` for an abstract space: it read the flag at the top level of the serialized space instead of in its attributes.
- [x] `_build_base_view` and `_build_reality_block` implemented the same `include_*` rules twice; the fallback view of `ModelObject.to_llm_view` duplicated the epistemic block inside `model/`. One implementation each, in `io/llm_export.py`.
- [x] The top-level fields of a view and its `reality` block shared their nested containers.
- [x] `world_view` listed registry members only: a world with two sub-spaces reported `total_spaces: 0`, and no placement or space relation reached the view. It now lists graph sub-spaces once, `placements` and `space_relations` (PLAN 1.3).
- [ ] `goal_view` and `strategy_view` fill a `structure` block from relations the builders never set (always empty); the goal view omits `actor_id`, `kind`, `priority`, `status`, `target_condition` and the parent/child links, the strategy view `actor_id` and `goal_id`, and the generic view of an action `actor_id`, `space_id` and `action_type` (`src/ometeotl_core/io/llm_export.py`). Pinned by the strict xfail `test_view_carries_typed_fields` (`tests/ometeotl_core/integration/test_generation_roundtrip.py`). Schema decision.
- [ ] `world_view` does not list the registered goals, strategies and actions in `members`.
- [ ] `LLMViewContext.seen_ids` and `reference_style` are written but never read: the cycle handling its docstring announces does not exist (`llm_export.py`).

## Generation

- [x] A model response could set `validate`, `validation_mode`, `stage_modes`, `operation`, `target_id` and `registration_policy`: it could switch off its own validation and rewrite another object of the world. `LLMGenerationAdapter` now accepts content fields only, unless `allowed_override_keys` says otherwise (`src/ometeotl_core/generation/llm_integration.py`).
- [x] The pipeline registered a generated object, and wrote an update to its target, before validating. Validation now comes first and a failure leaves the world untouched (F-18) (`src/ometeotl_core/generation/pipeline.py`).
- [x] A relation target given as a bare string, by a context or by a model, was split into characters (`relation_targets`).
- [x] The four `from_context` methods repeated the same pipeline call, validation check and type check (`_generate_from_context`).
- [x] `_apply_partial_update` and `_apply_corrective_update` differed by three lines; `generate_hybrid` and `generate_from_text_response` rebuilt the same result.
- [x] The builders repeated "metadata first, then context" twenty times (`_generation_value`).
- [x] `build_world` silently dropped the `goals`, `strategies` and `actions` of a world `GenerationContext`; they are now built and registered after actors and resources, and an invalid one raises instead of vanishing (`src/ometeotl_core/generation/builders.py`).
- [x] `GenerationContext.copy_with` listed every field by hand; it now iterates `dataclasses.fields`, so a new field cannot be lost by copies (`src/ometeotl_core/generation/context.py`).
- [x] The pipeline never handed the world to its validators: `SpatialValidator` only warned `SPATIAL-NO-WORLD`, so an action in an unknown space was registered (PLAN 1.3).
- [x] An update of the world itself was validated against the world before the update: a world made invalid by the update passed and was written. The updated copy is now the world the validators receive (PLAN 1.3 review).
- [x] `registration_policy="require"` was silently ignored for a perception, a space or a world. It now raises before anything is built (PLAN 1.3).
- [x] A model response nested past the interpreter's stack let a bare `RecursionError` out of the default parser when the fallback was off; it now parses through `parse_serialized_payload` (PLAN 1.3), and its output is no longer walked a second time.
- [ ] The pipeline cannot pass `interaction_time` to its validators, so `TemporalValidator` checks nothing during generation.
- [ ] A model response's `metadata` override replaces the whole mapping instead of merging into it. Decide which is intended.
- [ ] `generation/examples.py` ships demo code with `print` calls and domain-flavoured data inside the core package (P-1).

## Model

- [x] Projection change ids ignored the effect index in five of six branches: two effects of one type on one resource got the same id. `resource_transfer` was emitted but missing from `VALID_PROJECTED_PERCEPTION_CHANGE_TYPES`.
- [x] The resource-effect projection was written out six times (consume / produce / transfer × stock / membership); one projector per effect type and a single change record now (`src/ometeotl_core/model/projection.py`).
- [x] `Strategy.validate_tree` accepted cyclic strategies and raised `KeyError` on an empty child id.
- [x] `GoalDecompositionTree` checked its root twice with different messages and detected cycles recursively (`RecursionError` on a long chain). Cycle detection is shared with strategies and iterative (`_first_node_on_cycle`).
- [x] A `NaN` metric made strategy ranking order-dependent; `resolve_numeric_metrics` treats it as an invalid value.
- [x] The canonical relation key was computed in three places, two of them reaching into `SpaceRelationGraph._relation_keys` from foundations; `has_relation` is the public entry.
- [x] Dead code: `_default_goal_id`, and 31 unused imports across `src/` and `tests/`.
- [x] `ModelObject` equality included the mutation guard (bound to its own instance), so `Actor(id="a") == Actor(id="a")` was False; `World` equality also compared the authority token and the registry by identity. The guard and the authority state are `compare=False`, `WorldModelRegistry` compares its objects: a world read back from JSON or YAML equals the original (PLAN 1.3).
- [x] `_deep_plain_copy` recursed without a bound: a `from_dict` given a self-referencing or deeply nested field (`attributes`, a prerequisite's `required_value`, a graph node's metadata) raised `RecursionError`. It now refuses more than `MAX_PAYLOAD_DEPTH` levels with `ValueError`; the parser and the copy share that one constant, defined in `model/base.py` (PLAN 1.4.5 review).
- [x] An object accepts metadata of any depth at construction, but `to_dict()` recurses once per level (`_canonical_json_map`) and raises `RecursionError` beyond the recursion limit. Construction should refuse what the export cannot write. Fixed: export and import share one depth limit, `MAX_PAYLOAD_DEPTH`, checked before the empty-mapping shortcut (`_canonical_json_map`), so a value the export refuses is also one the import refuses (`test_export_and_import_agree_on_the_depth_limit`).
- [x] `MinimalModelRegistry` is process-global mutable state without locking, used by tests only: deprecate or remove (`src/ometeotl_core/model/registry.py`). Fixed: removed (class, tests and doc page); nothing in `src/` or `examples/` used it. A test of world isolation now checks another `World`'s registry instead.
- [x] `resolve_component_tree` and `get_real_world_base` recurse once per level: a component chain deeper than the recursion limit raises `RecursionError` (`src/ometeotl_core/model/actors.py`). Fixed: both walks are iterative (`tests/ometeotl_core/model/test_actors.py`).
- [x] `SpaceRelationGraph(relations=[...])` skipped the checks `add_relation` enforces. Both now go through `_checked_relation`, and both keep the first of two duplicates.
- [ ] Presence in a space ignores the membership's `validity` window: `SpatialValidator` (actor, F-12) and the `resource` prerequisite evaluator (`model/transition.py`) both count a membership whose window has ended. Making presence time-aware belongs in one place shared by both, with the interaction time passed to it; `test_presence_ignores_membership_validity_like_the_spatial_validator` pins the current behaviour (PLAN 2.2 review).
- [x] A `World` (or its registry) cannot be pickled: unpickling a `GuardedJsonDict` fails with `AttributeError: _mutation_guard`, because the guard is set in `__init__`, which pickle does not call. `deepcopy` works (`__deepcopy__`); the history records pickle on their own (PLAN 2.3). Fixed: guarded containers pickle as plain ones, objects and stores pickle without the owner's guard, and `World.__setstate__` binds the guards again (`_bind_guards`). A world in authority mode refuses to be pickled, since the pickle would carry its token. `copy.copy` keeps its meaning (`tests/ometeotl_core/model/test_pickle.py`).
- [x] `SpaceObjectGraph` membership queries scan every membership; unlike the relation graph they have no index (`src/ometeotl_core/model/spaces.py`). Fixed: `SpaceObjectGraph` keeps a membership index (`has_membership`, `memberships_of`, `memberships_in`). `object_memberships` stays an observed list even outside a world, so any direct edit, same-length ones included, marks the index stale; a query never reorders the public list. `SpaceRelationGraph` uses the same scheme.
- [x] A `state_changes["context_updates"]` that is not a mapping (`None`, a list, a string) is ignored in silence: the action is applied as if it wrote nothing, in the transition and in projection, while a malformed `object_state_updates` is refused (`EFFECT-INVALID`, blocked projection). Refuse it the same way in `_state_changes_plan`; this changes the behaviour of existing actions, so it needs its own test of the old cases (`src/ometeotl_core/model/effects.py`, PLAN 2.5 review). Fixed: `_context_delta` refuses a `context_updates` that is not a mapping, like `object_state_updates` (`tests/ometeotl_core/model/test_effects.py`).
- [x] `ModelObject` reconstruction is lenient where an import should refuse: `_validated_model_object_kwargs` (`model/base.py`) turns an id `3` into `"3"` (`_require_non_null_string`) and replaces `attributes`, `state`, `context`, `provenance` or `relations` that are not mappings with empty ones (`_dict_from_data`). Every `from_dict` of a model object, and so every object an action creates (AM-6), inherits it. Refuse both with `TypeError` / `ValueError`, checking which committed files and fixtures rely on the leniency (PLAN 2.6). Fixed: ids, names and relation targets are read strictly (`_non_null_str`: `ValueError` on null, `TypeError` on a non-string, nothing converted), and non-mapping containers are refused. Construction applies the same rule (`_require_payload_strings`) to every core payload class, `ModelObject` and the networks foundations (`tests/ometeotl_core/model/test_string_construction.py`). Validators read leniently and report `STR-FIELD-TYPE`.
- [x] `contains_space` is declared transitive and antisymmetric, but `checked_space_relation` (`src/ometeotl_core/model/space_relations.py`), the one rule function of the space relation graph, only refuses a relation whose direct inverse is held: a longer containment cycle (A contains B, B contains C, C contains A) is accepted by `SpaceRelationGraph`, `World.add_space_relation`, an import and the transition (AM-7), and a cycle makes every space contain itself. Refuse a relation that closes a cycle of an antisymmetric transitive type, in that one function (with the graph it checks against), so the graph, the import and the transition change together; check which committed worlds and fixtures hold such a cycle (PLAN 2.7). Fixed: `checked_space_relation` refuses a relation that closes a cycle of a transitive antisymmetric type. Linear checks: one strongly-connected-components pass for a set (`relations_on_cycles`: construction, import, effects, transition), a bidirectional search for one addition (`add_relation`), an incremental `RelationKeyIndex` in projection; 20k-relation chains in well under a second.
- [ ] The string-attribute property pattern (`kind`, `rivalry`, `composition_mode`…) is written out a dozen times across `Actor`, `Resource` and `Space`.
- [x] Core `from_dict` still read numbers with a bare `float(...)`, which converts the string `"1.5"` and `true` instead of refusing them. `ResourceEffect.quantity`, `Goal.priority` and `UtilityFrame.value` now use `_finite_float` (PLAN 2.1 review); left: the frame values of `game/utility.py` (rankings still read comparison values with `float()` through `_extract_comparison_vector`; `compare_frames` reads the same values strictly since PLAN 1.4.1). Move them to `_finite_float` (foundations did, 2026-12-06), deciding case by case where a string number is legitimate input (an LLM response, a CLI value). Fixed: `game/utility.py` reads frame values through `_finite_float`, and `UtilityFrame` refuses non-finite, boolean and text values at construction.

## Foundations

- [x] The docstrings of `Geometry.intersects`, `BoundingBox.intersects` and `derive_space_relations` said "shares interior area" where the code implements DE-9IM `intersects` (boundary contact counts).
- [x] `AdjacencyGraph.from_dict` raised `IndexError` / `AttributeError` on a malformed payload.
- [x] `derive_space_relations` reported spaces that only touch as `intersects_with`, so `adjacent_to` was never derived at tolerance 0. Decision: DE-9IM `touches` gives `adjacent_to`, interior overlap gives `intersects_with` (even with a shared edge), a gap within `adjacency_tolerance` gives `adjacent_to`. Each flag now suppresses only its own relation: an overlapping pair was reported as adjacent when `derive_intersection=False`.
- [x] `BoundingBox.touches` treated two overlapping collinear segments (zero-height boxes) as touching; interiors are now compared per axis, a zero-extent axis having the coordinate itself as interior.
- [x] Ten foundations `from_dict` raised `AttributeError` / `KeyError` / `IndexError` / `OverflowError` on a hostile payload, aliased nested metadata, and turned a null id into `"None"`. They now raise only `TypeError` / `ValueError` (`_required_field`, `_required_string` in `model/base.py`); `tests/ometeotl_foundations/test_hostile_payloads.py` walks every entry at every depth.
- [ ] `derive_space_relations` and `build_proximity_network` compare every pair of spaces. A `SpatialIndex` now exists (`ShapelySpatialIndex`), but neither function uses one for pruning: 262 ms for 300 Shapely-backed spaces.
- [x] `BoundingBox`, the coordinate types, `GridCell` and `AdjacencyGraph` weights accepted NaN and infinities. They refuse them at construction (`_require_finite`). `BoundingBox.area` / `distance` raise `ValueError` instead of returning `inf`, `distance` uses `math.hypot`, and `centroid` neither overflows nor loses subnormals.
- [ ] `derive_space_relations` `_safe_*` helpers compare by bounds whenever `type(a) is not type(b)`: a `ShapelyGeometry` beside a `BoundingBox` is approximated although the adapter answers exactly. Ask the left operand first, or let a geometry declare it handles the other type.
- [x] `Geometry.contains` said "fully contains"; the protocol docstring now says closed-set containment (DE-9IM `covers`).
- [ ] `SpaceRelationGraphAdapter` treats an unknown relation type as directed in its constructor, a branch no longer reachable from a `SpaceRelationGraph` (which refuses unknown types): simplify it.
- [x] `AdjacencyGraph.from_dict` read `"directed": "false"` as directed (`bool(...)`) and converted string and boolean weights; `GraphSpec.from_dict` coerced `allows_self_loops` the same way, `BoundingBox.from_dict` its bounds, and `CoordinateSystem.from_dict` truncated `srid` 4326.9 to 4326. Payload numbers and flags are now read with `_finite_float` / `_payload_bool` (`model/base.py`), and `srid` must be an integer at construction too.
- [ ] `AdjacencyGraph.add_node` stores metadata without a shape check: NaN metadata exports a payload `from_dict` then refuses, and a self-referencing dict recurses. `NetworkXGraph` runs `check_payload_shape`, which lives in `core/validation`, outside what foundations may import (core `model` only). Decide: move the shape check into `model/`, or allow foundations to use it.
- [ ] `SpatialIndex` and `SpatialBackend` protocols are silent on re-inserting an id, non-finite input, result order, zero/negative buffers, empty results and 3-D semantics; `ShapelySpatialIndex` / `ShapelySpatialBackend` decided each (see their docstrings). Lift those decisions into the protocols.

## Adapters

<!-- PLAN 1.1, 2026-12-06: ometeotl_adapters/spatial_shapely, plus one code-review round. -->

- [x] Shapely's `contains` is False for a segment or point on a polygon edge, where `BoundingBox.contains` is True (2,400 of 50,625 grid pairs). `ShapelyGeometry.contains` uses DE-9IM `covers`; parity with `BoundingBox` is pinned for every predicate (`tests/ometeotl_adapters/spatial_shapely/test_parity.py`).
- [x] A zero-extent box as a Shapely polygon is invalid and answers `touches` / `covers` wrongly; the adapter builds a `LineString` or a `Point` instead.
- [x] GEOS overflows from about 1e103 (centroid `nan`) while every input was only checked for finiteness. Every ordinate entering the adapter is bounded by `MAX_ABS_ORDINATE = 1e75`, and `area` / `centroid` / `distance` refuse a non-finite result (`tests/ometeotl_adapters/spatial_shapely/test_limits.py`).
- [x] `ShapelySpatialIndex` stored un-normalised bounds: entries waiting for a rebuild were compared in exact integer arithmetic, the STRtree in float64, so one query gave two answers. Bounds are stored as floats.
- [x] `buffer_quad_segs` had no upper bound (10**7 built 4e7-vertex buffers); it is bounded to 1–1024.
- [x] Without Shapely the adapter tests were skipped silently and `tools/check.sh` still said OK; check.sh now fails with the install command.
- [x] `ShapelyGeometry.to_dict` was not captured as an audit artifact; it is registered (`exports/adapters/spatial_shapely/to_dict/`) only when Shapely imports.
- [ ] Shapely is planar: with `WGS84` coordinates, distances and buffers are in degrees. A geodesic backend, or a refusal of geographic frames, is needed before geographic use.
- [ ] `make_buffer` vertices can differ between GEOS versions: round trips stay exact (coordinates are stored), but a buffer is not bit-stable across installs.

<!-- PLAN 1.2, 2026-12-06: ometeotl_adapters/networks_networkx, plus one code-review round. -->

- [x] NetworkX counts an undirected self-loop twice in `degree` and raises on an unknown node; `NetworkXGraph` answers as `AdjacencyGraph` (distinct neighbours, `[]` / `0`), pinned by `tests/ometeotl_adapters/networks_networkx/test_parity.py`.
- [x] Shortest paths depended on insertion order when paths tie; the algorithms run on a copy built in sorted order (F-1).
- [x] Node metadata was only checked to be a mapping: NaN metadata exported a payload `from_dict` refused, and a self-referencing dict raised `RecursionError`. Metadata passes `check_payload_shape` at every entry point.
- [x] `AdjacencyGraph.from_dict` read falsy node metadata (`[]`, `0`, `""`, `False`) as "no metadata"; only `null` means that now, the rest is a `TypeError` (PLAN 1.4.5 review).
- [x] `shortest_path(a, a)` returned `[a]` with a reachable negative cycle while `shortest_path(a, b)` raised: Bellman-Ford now runs without a target, so any reachable negative cycle raises.
- [x] Every shortest-path query re-sorted the whole graph; the sorted copy and its negative-weight flag are cached and dropped by every mutation.
- [x] Without NetworkX the adapter tests were skipped silently; `tools/check.sh` fails with the install command, CI installs `.[dev,spatial,networks]`, and `NetworkXGraph.to_dict` is captured (`exports/adapters/networks_networkx/to_dict/`).
- [x] `NetworkXGraph.from_dict` reads ids with `str()` like every `from_dict` (`1` becomes `"1"`), while its constructors refuse non-`str` ids. Harmless for JSON, but the two entry points disagree. Fixed: `NetworkXGraph.from_dict` reads ids with the strict core rule, like its constructors.

## Game

- [x] `StrategyRanker.rank_strategies` broke ties by descending strategy id while `BestResponseCalculator` used ascending id: the two named a different "best" strategy. Both use `preference_sort_key`.
- [x] `BestResponseCalculator` re-implemented the comparison-vector extraction of the ranker.
- [x] `IndependentPayoffFunction` re-evaluated each (player, strategy) once per profile: n·kⁿ evaluations where n·k would do (87 ms for 4 players × 6 strategies). `PayoffFunction.evaluate_all` is the batch hook; `IndependentPayoffFunction` evaluates each pair once and deep-copies the frame per profile, falling back to per-profile evaluation when a frame cannot be copied or `evaluate` is overridden (PLAN 1.4.1).
- [x] `NormalFormGame.from_game_state` used a random UUID when `game_id` was omitted. The default id is now a SHA-256 of the game state's id, its world id and the canonical game content (the origin was added in the PLAN 1.4.5 review: two game states with equal payoffs shared an id); it falls back to a UUID only when a payoff frame is not JSON-serializable.
- [x] A payoff frame nested too deeply made `from_game_state` raise `RecursionError` instead of falling back to a UUID; `_canonical_json` also turns that error into `ValueError` (PLAN 1.3 review).

## Tests and tooling

- [x] `test_rejects_empty_id` asserted nothing: its check had ended up in the next test (`tests/ometeotl_core/game/test_normal_form.py`).
- [x] Three tests asserted `pytest.raises(Exception)` where `FrozenInstanceError` was meant.
- [x] Ratchet: ruff now also runs `B` and `PLE`; findings went from 155 to 79 (all `E501`), Black from 6 files to 0, and `RUFF_MAX_OTHER=0` keeps every rule but `E501` at zero (`tools/check.sh`, `pyproject.toml`).
- [x] `tools/check.sh` scored 0.00 as soon as a tracked `.py` file was deleted without being staged, and did not lint new untracked files.
- [x] New boundary check: `yaml.load*` / `json.loads` only in `validation/syntactic.py` and `generation/llm_integration.py`. Tightened on 2026-12-06 (PLAN 1.3): `validation/syntactic.py` only, the LLM adapter now parses through `parse_serialized_payload`.
- [x] An empty `src/examples/` package shadowed the real `examples/` everywhere except at the repository root; removed.
- [x] `.gitattributes` keeps `*.sh` in LF so `tools/check.sh` survives a Windows checkout.
- [x] Audit capture (PLAN 1.4.5): every `to_dict` of the game layer is captured (`exports/game/to_dict/`); one slug limit for every layer; only exports asked for by test code are recorded (nested and internal calls wrote thousands of files); the fallback of a failed write is guarded and short, so an audit write never fails a test.
- [x] The game tests that check a refused frame (`_frame`, `_edited` in `test_analysis.py`, `_scalar`, `_vector` in `test_compare_frames.py`, `_value_frame` in `test_analysis_robustness.py`) build a valid `UtilityFrame`, then write the bad value: construction now refuses NaN, infinite, boolean and text values. The scenario is real (the dataclass is not frozen) but hidden. To do: rename the helpers to say so (e.g. `_frame_corrupted_after_construction`) and add a one-line comment: construction refuses this value, only a later write can produce it. Keep the check in `game/`: it is defence in depth, not a duplicate, since `value` can be reassigned after construction. Also check in the code whether comparison values can come from a mutable mapping that no construction check protects, and record the answer in the comment. Not chosen: validating on assignment (a property or `__setattr__` on `value`): heavier on a `ModelObject` dataclass, blind to edits inside a mutable dict, and the `game/` check would still be needed (`tests/ometeotl_core/game/`). Fixed: the helpers construct valid frames; `_corrupted_after_construction`, `_corrupted_frame`, `_corrupted_vector` and `_corrupted_value_frame` write the bad value after construction, with the reason in their docstring. Answer recorded there: `metadata["comparison_values"]` is never checked at construction, and the `value` list can be edited in place, so the `game/` check stays.

## CI and workflows

- [x] `contributors_update.yaml` trusted the `rank-data` artifact of any run named "Ometeotl Rank", including one a fork could start with its own workflow file, and committed it to `develop` with the bot token. The job now requires `workflow_run.event == 'pull_request_target'`. Not testable locally.
- [x] `pylint.yml` used the deprecated `actions/setup-python@v3` and the default token permissions; now `@v5` and `contents: read`.
- [x] No workflow ran the test suite; `.github/workflows/ci.yml` now runs `bash tools/check.sh` on every push and pull request to `main` and `develop` (read-only token). Checked against the latest Black and ruff releases: same findings as locally.
- [x] `pylint.yml` installed pylint without the project's dependencies; it now installs `.[dev]`. It duplicates the pylint step of `ci.yml` and can be removed once `Check` is the required status check.
- [x] `leaderboard_update.yaml` and `contributors_update.yaml` kept the bot PAT in `.git/config` while running unpinned `pip install` and processing a downloaded artifact. Both check out with `persist-credentials: false`; the leaderboard installs `leaderboard/requirements.txt`, every package pinned by hash (unused `numpy` dropped); both job tokens went from `contents: write` to `contents: read`, since pushes use the PAT.
- [x] `contributors_update.yaml` declared `schedule` and `workflow_dispatch` triggers that could never run (removed), and wrote PR titles into `CONTRIBUTORS.md` unescaped. Titles and rank titles are now Markdown-escaped; the username, counts and PR URLs are validated and a forged entry fails the job.
- [x] `ometeotl_ranks.yaml` requested `actions: write` without needing it (removed; `upload-artifact` does not use the job token).

## Examples

- [x] The 15 lab web servers served any local file: `GET /../engine.py` and `GET /C:/Windows/win.ini` were answered. `_resolve_static_file` only serves regular files inside `STATIC_DIR` (`examples/**/web_server.py`, `tests/example_labs/`).
- [x] The same servers crashed their handler on a non-numeric or negative `Content-Length` and on a JSON body that was not an object; `_read_json_body` returns `{}` and refuses bodies over 1 MB.
- [x] The lab servers sent `Access-Control-Allow-Origin: *`, so any page open in the browser could drive or reset a running lab. Removing the header was not enough (a `text/plain` POST still runs, only its response is hidden): the 15 servers drop the header and `do_OPTIONS`, and refuse with 403 any request whose `Origin` is foreign or whose `Host` is not loopback (DNS rebinding). Their `app.js` called `http://127.0.0.1:<port>` in absolute form, which is why the wildcard existed; it now uses relative paths, so a lab opened on `localhost` works too.
- [x] `strategy_game/web_server.py` mutated `GAME_STATE` from request threads without a lock; reads, actions and resets now hold `_state_lock`. It also gets the origin check, and a malformed `Content-Length` or body answers 400 instead of raising.
- [x] `lab10_complex_behavior_sim` and `lab11_technology` both listened on port 8774; lab11 now uses 8779.

## Documentation

- [x] `specs_EN.md` and `specs_FR.md`, "Current repository state": authority, import, LLM adapter, pipeline order, `AdjacencyGraph` storage and test baseline (1178) brought in line with the code.
- [x] `CLAUDE.md`: third-party-data rules, contracts, technology and boundary tables, ratchet state and five new verified pitfalls.
- [x] Doc-site brought in line with the review: authority (`disable_authority_mode(token)`, handler token, malformed-payload rejection), generation (override allowlist, validation before any write, `generate_hybrid`), IO (safe parser, `IO-RECONSTRUCTION-FAILED`), validation (`parse_serialized_payload`, `check_payload_shape`, temporal UTC/NaN), networks (`AdjacencyGraph` storage and serialized `nodes`, index-backed adapters), model (`SpaceRelationGraph.has_relation` and index, `require_space`, guard release and deep-copy contract), spatial (DE-9IM `intersects`, derivation semantics flagged as under review), overview.
- [x] Doc-site drift found on the way: `LLMGenerationAdapter.refine()` documented instead of `refine_context()`; `SpaceRelation` / `SpaceRelationGraph` examples used the unknown type `"adjacent"` and a nonexistent `canonicalize(is_symmetric=...)`; guarded containers documented as raising `RuntimeError` instead of `PermissionError`; 38 links to `class-reference/core/…` pages that live under `generic/`. All internal links checked against a Hugo build.
- [x] `PLAN.md` cited line ranges that moved with the review; they are replaced by symbol names (`_project_*_effect`, `_RESOURCE_EFFECT_PROJECTORS`, `_command_handlers`…), which do not drift. Task 2.1 now names the effect functions as its starting point.
