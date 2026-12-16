---
title: "Class Reference"
description: "One class per page reference for Ometeotl/ometeotl_core and ometeotl_foundations"
---

This section contains one page per implemented class.
The filetree mirrors the repository architecture in `src/ometeotl_core/`, `src/ometeotl_foundations/` and `src/ometeotl_adapters/`.

Repository source:
- [GitHub repository](https://github.com/kakchouch/ometeotl)
- [specs_EN.md](https://github.com/kakchouch/ometeotl/blob/main/specs_EN.md)

## Ometeotl Core
## Generic
- [CommandEnvelope](/ometeotl/documentation/class-reference/generic/command-envelope/)
- [CommandResult](/ometeotl/documentation/class-reference/generic/command-result/)
- [AuditEntry](/ometeotl/documentation/class-reference/generic/audit-entry/)
- [AuthorityCommandHandler](/ometeotl/documentation/class-reference/generic/authority-command-handler/)
- [RuntimeContext](/ometeotl/documentation/class-reference/generic/runtime-context/)

### Validation
- [Validation index](/ometeotl/documentation/class-reference/validation/)
- [ValidationIssue](/ometeotl/documentation/class-reference/validation/validation-issue/)
- [ValidationContext](/ometeotl/documentation/class-reference/validation/validation-context/)
- [ValidationResult](/ometeotl/documentation/class-reference/validation/validation-result/)
- [ValidationPipeline](/ometeotl/documentation/class-reference/validation/validation-pipeline/)
- [Validation policy profiles](/ometeotl/documentation/class-reference/validation/validation-policy/)
- [DiagnosticBuilder](/ometeotl/documentation/class-reference/validation/diagnostic-builder/)
- [Validators overview](/ometeotl/documentation/class-reference/validation/validators-overview/)

### Model/base.py
- [GuardedJsonDict](/ometeotl/documentation/class-reference/model/base/guarded-json-dict/)
- [GuardedJsonList](/ometeotl/documentation/class-reference/model/base/guarded-json-list/)
- [ModelObject](/ometeotl/documentation/class-reference/model/base/model-object/)

### Model/objects.py
- [GenericObject](/ometeotl/documentation/class-reference/model/objects/generic-object/)

### Model/actors.py
- [Actor](/ometeotl/documentation/class-reference/model/actors/actor/)

### Model/resources.py
- [Resource](/ometeotl/documentation/class-reference/model/resources/resource/)

### Model/spaces.py
- [Space](/ometeotl/documentation/class-reference/model/spaces/space/)
- [SpaceObjectMembership](/ometeotl/documentation/class-reference/model/spaces/space-object-membership/)
- [SpaceObjectGraph](/ometeotl/documentation/class-reference/model/spaces/space-object-graph/)

### Model/space_relations.py
- [SpaceRelationType](/ometeotl/documentation/class-reference/model/space-relations/space-relation-type/)
- [SpaceRelation](/ometeotl/documentation/class-reference/model/space-relations/space-relation/)
- [SpaceRelationGraph](/ometeotl/documentation/class-reference/model/space-relations/space-relation-graph/)

### Model/perception.py
- [PerceivedSpace](/ometeotl/documentation/class-reference/model/perception/perceived-space/)
- [PerceivedMembership](/ometeotl/documentation/class-reference/model/perception/perceived-membership/)
- [PerceivedRelation](/ometeotl/documentation/class-reference/model/perception/perceived-relation/)
- [Perception](/ometeotl/documentation/class-reference/model/perception/perception/)

### Model/sensor.py
- [CoverageRule](/ometeotl/documentation/class-reference/model/sensor/coverage-rule/)
- [TotalCoverageRule](/ometeotl/documentation/class-reference/model/sensor/total-coverage-rule/)
- [NoiseRule](/ometeotl/documentation/class-reference/model/sensor/noise-rule/)
- [IdentityNoiseRule](/ometeotl/documentation/class-reference/model/sensor/identity-noise-rule/)
- [Sensor](/ometeotl/documentation/class-reference/model/sensor/sensor/)

### Model/actions.py
- [Action](/ometeotl/documentation/class-reference/model/actions/action/)
- [ResourceEffect](/ometeotl/documentation/class-reference/model/actions/resource-effect/)
- [ActionPrerequisite](/ometeotl/documentation/class-reference/model/actions/action-prerequisite/)

### Model/projection.py
- [ProjectionAssumption](/ometeotl/documentation/class-reference/model/projection/projection-assumption/)
- [ProjectedPerceptionChange](/ometeotl/documentation/class-reference/model/projection/projected-perception-change/)
- [ProjectedPerceptionState](/ometeotl/documentation/class-reference/model/projection/projected-perception-state/)
- [ActionProjection](/ometeotl/documentation/class-reference/model/projection/action-projection/)
- [ProjectionBatch](/ometeotl/documentation/class-reference/model/projection/projection-batch/)
- [ProjectionTool](/ometeotl/documentation/class-reference/model/projection/projection-tool/)
- [DefaultProjectionTool](/ometeotl/documentation/class-reference/model/projection/default-projection-tool/)

### Model/history.py
- [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/)
- [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)

### Model/transition.py
- [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/)

### Model/conflicts.py
- [ConflictPolicy](/ometeotl/documentation/class-reference/model/conflicts/conflict-policy/)

### Model/admissibility.py
- [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/)
- [PrerequisiteEvaluator](/ometeotl/documentation/class-reference/model/transition/prerequisite-evaluator/)
- [ActionAdmissibilityResult](/ometeotl/documentation/class-reference/model/transition/action-admissibility-result/)

### Model/effects.py
- [EffectDelta](/ometeotl/documentation/class-reference/model/effects/effect-delta/)
- [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/)

### Model/strategies.py
- [StrategyBuildStep](/ometeotl/documentation/class-reference/model/strategies/strategy-build-step/)
- [StrategyOutcomeBranch](/ometeotl/documentation/class-reference/model/strategies/strategy-outcome-branch/)
- [StrategyNode](/ometeotl/documentation/class-reference/model/strategies/strategy-node/)
- [Strategy](/ometeotl/documentation/class-reference/model/strategies/strategy/)

### Model/goals.py
- [GoalBuildStep](/ometeotl/documentation/class-reference/model/goals/goal-build-step/)
- [Goal](/ometeotl/documentation/class-reference/model/goals/goal/)
- [GoalDecompositionTree](/ometeotl/documentation/class-reference/model/goals/goal-decomposition-tree/)

### Model/goal_tools.py
- [GoalFeasibilityResult](/ometeotl/documentation/class-reference/model/goal-tools/goal-feasibility-result/)
- [GoalFeasibilityTool](/ometeotl/documentation/class-reference/model/goal-tools/goal-feasibility-tool/)
- [DefaultGoalFeasibilityTool](/ometeotl/documentation/class-reference/model/goal-tools/default-goal-feasibility-tool/)
- [GoalAdmissibilityResult](/ometeotl/documentation/class-reference/model/goal-tools/goal-admissibility-result/)
- [GoalAdmissibilityChecker](/ometeotl/documentation/class-reference/model/goal-tools/goal-admissibility-checker/)

### Model/utility.py
- [UtilityFrame](/ometeotl/documentation/class-reference/model/utility/utility-frame/)
- [UtilityFunction](/ometeotl/documentation/class-reference/model/utility/utility-function/)

### Model/registry.py
- [reconstruct_model_object](/ometeotl/documentation/class-reference/model/registry/reconstruct-model-object/)
- [WorldModelRegistry](/ometeotl/documentation/class-reference/model/registry/world-model-registry/)
- [MinimalModelRegistry](/ometeotl/documentation/class-reference/model/registry/minimal-model-registry/)

### Model/world.py
- [World](/ometeotl/documentation/class-reference/model/world/world/)

### Game/utility.py
- [WeightedSumUtility](/ometeotl/documentation/class-reference/game/utility/weighted-sum-utility/)
- [LexicographicUtility](/ometeotl/documentation/class-reference/game/utility/lexicographic-utility/)
- [RankedStrategy](/ometeotl/documentation/class-reference/game/utility/ranked-strategy/)
- [StrategyRanker](/ometeotl/documentation/class-reference/game/utility/strategy-ranker/)

### IO
- [IO index](/ometeotl/documentation/class-reference/io/)
- [World export](/ometeotl/documentation/class-reference/io/world-export/)
- [World import / WorldImportResult](/ometeotl/documentation/class-reference/io/world-import/)
- [LLM view export](/ometeotl/documentation/class-reference/io/llm-view-export/)

### Generation
- [Generation index](/ometeotl/documentation/class-reference/generation/)
- [GenerationContext / GenerationPlacement](/ometeotl/documentation/class-reference/generation/generation-context/)
- [ContextualBuilder / per-kind builders](/ometeotl/documentation/class-reference/generation/context-builder/)
- [GenerationRule / GenerationRuleSet / RuleRegistry](/ometeotl/documentation/class-reference/generation/rule-engine/)
- [LLMGenerationAdapter / LLMRefinementResult](/ometeotl/documentation/class-reference/generation/llm-integration/)
- [ContextualGenerationPipeline / GenerationResult](/ometeotl/documentation/class-reference/generation/pipeline/)
- [Generation examples](/ometeotl/documentation/class-reference/generation/examples/)

---

## Ometeotl Foundations

### Foundations/Spatial — `ometeotl_foundations/spatial/`
- [Spatial overview](/ometeotl/documentation/class-reference/foundations/spatial/)
- [Coordinate2D / Coordinate3D / GeoCoordinate / GridCell](/ometeotl/documentation/class-reference/foundations/spatial/coordinates/)
- [CoordinateKind / CoordinateSystem / predefined singletons](/ometeotl/documentation/class-reference/foundations/spatial/coordinate-system/)
- [Geometry Protocol](/ometeotl/documentation/class-reference/foundations/spatial/geometry/)
- [BoundingBox](/ometeotl/documentation/class-reference/foundations/spatial/bounding-box/)
- [SpatialIndex Protocol](/ometeotl/documentation/class-reference/foundations/spatial/spatial-index/)
- [SpatialBackend Protocol](/ometeotl/documentation/class-reference/foundations/spatial/spatial-backend/)
- [GeometricSpace](/ometeotl/documentation/class-reference/foundations/spatial/geometric-space/)
- [SpatialExtent](/ometeotl/documentation/class-reference/foundations/spatial/spatial-extent/)
- [SpatialMap](/ometeotl/documentation/class-reference/foundations/spatial/spatial-map/)
- [derive_space_relations](/ometeotl/documentation/class-reference/foundations/spatial/relation-derivation/)

### Foundations/Networks — `ometeotl_foundations/networks/`
- [Networks overview](/ometeotl/documentation/class-reference/foundations/networks/)
- [GraphKind / GraphSpec / predefined singletons](/ometeotl/documentation/class-reference/foundations/networks/graph-kind/)
- [Graph Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-protocol/)
- [GraphBackend Protocol](/ometeotl/documentation/class-reference/foundations/networks/graph-backend-protocol/)
- [AdjacencyGraph](/ometeotl/documentation/class-reference/foundations/networks/adjacency-graph/)
- [SpaceRelationGraphAdapter](/ometeotl/documentation/class-reference/foundations/networks/relation-graph-adapter/)
- [NetworkSpace](/ometeotl/documentation/class-reference/foundations/networks/network-space/)
- [AdjacencyNetworkSpace](/ometeotl/documentation/class-reference/foundations/networks/adjacency-network-space/)
- [NetworkExtent](/ometeotl/documentation/class-reference/foundations/networks/network-extent/)
- [NetworkMap](/ometeotl/documentation/class-reference/foundations/networks/network-map/)
- [derive_space_relations_from_network](/ometeotl/documentation/class-reference/foundations/networks/relation-derivation/)

## Ometeotl Adapters
- [Adapters overview and installation](/ometeotl/documentation/class-reference/adapters/)

### Adapters/Spatial (Shapely) — `ometeotl_adapters/spatial_shapely/`
- [Spatial adapter overview](/ometeotl/documentation/class-reference/adapters/spatial_shapely/)
- [ShapelyGeometry](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-geometry/)
- [ShapelySpatialBackend](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-backend/)
- [ShapelySpatialIndex](/ometeotl/documentation/class-reference/adapters/spatial_shapely/shapely-spatial-index/)
