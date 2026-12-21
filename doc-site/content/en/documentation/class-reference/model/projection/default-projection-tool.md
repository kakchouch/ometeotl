---
title: "DefaultProjectionTool"
---

Source:
- [src/ometeotl_core/model/projection.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/projection.py)

Local role:
Minimal concrete [ProjectionTool](/ometeotl/documentation/class-reference/model/projection/projection-tool/) that turns action/perception/resource inputs into explicit assumptions and one projected successor perceived state without executing actions or building strategy nodes.

Big-picture role:
First-order strategizing helper: it prepares both the assumption basis and the next perceived state that later strategy-building steps may consume.

Inheritance:
- [ProjectionTool](/ometeotl/documentation/class-reference/model/projection/projection-tool/)

Methods:
- `project_action(action, perception, resources=()) -> ActionProjection`
  - Builds [ProjectionAssumption](/ometeotl/documentation/class-reference/model/projection/projection-assumption/) entries for actor binding, source context, space binding, each `ResourceEffect` (indexed as `effect:{idx}:…`), each `ActionPrerequisite` (indexed as `prerequisite:{idx}:…`), each declared component link (`component_link`, unresolved), and each added space relation to a space the perception neither holds nor sees created (`space_relation`, unresolved).
  - For `consume`/`transfer` effects, verifies that the resource has a `PerceivedMembership` in `effect.source_id` (or `action.space_id` as fallback); sets `satisfied=False` when the resource is not perceived there.
  - Calls `_build_projected_perception_state` and attaches the result as `projected_state`.
  - Status is `"blocked"` (no `projected_state`) when the action is another actor's, or when its effects cannot be planned: a malformed `object_state_updates`, `created_objects`, `created_spaces`, `component_links` or `space_relations` adds an unsatisfied `effect_declaration` assumption that says why, instead of raising, so one bad action does not stop `project_actions`. Otherwise `"partial"` when a required resource is missing, else `"projected"`.
- inherited `project_actions(actions, perception, resources=()) -> ProjectionBatch`

Resource projection modes:
- **Discrete** (`resource_mode != "stock"` or `quantity == 1.0`): consume removes `PerceivedMembership`, produce appends one, transfer moves membership between spaces.
- **Stock** (`resource_mode == "stock"` and `quantity != 1.0`): writes a cumulative delta to `perception.context["projected_stock_deltas"]` instead of changing memberships.

Object state writes (`object_state_updates`) go to `perception.context["projected_object_state"][object_id][key]`: the perception holds no object's state, so the expected writes are kept apart from what was perceived.

Object creation and component links (`created_objects`, `component_links`):
- A perception holds no objects: each creation is reported as an `object_added` change with `applied=False` and the reason in its metadata, never dropped. The memberships the action gives a created object (a `produce` into a perceived space) are projected.
- A link becomes a projected `PerceivedComponentLink` (`component_added`) or is removed from the perception (`component_removed`); each change says whether the perception changed. A link that would close a cycle of the perceived links is not projected (`applied=False`, the reason in its metadata): the transition would refuse it.
- The other composition rules (actors at both ends, a composite in `composite` mode) need actors, which a perception does not hold: each declared link adds a `component_link` assumption with `satisfied=None`.
- The `state_changes` change is applied only when one of its deltas changed the perception: an action that only creates objects reports it not applied.

Space creation and space relations (`created_spaces`, `space_relations`):
- A perception holds spaces: a created space becomes a `PerceivedSpace` with the `projected` status (`space_added`, applied). A perception that already holds that id keeps its space and reports the creation not applied. Memberships into the created space are projected.
- A relation becomes a projected `PerceivedRelation` (`space_relation_added`) or is removed from the perception (`space_relation_removed`). Perceived relations are compared in canonical form, so a symmetric relation perceived in either direction is found. An added relation is checked against the perceived relations with the graph's own rule function: one the transition would refuse (a `contains_space` whose inverse is perceived) is not projected, the reason in its metadata.
- A relation to a space the perception does not hold adds a `space_relation` assumption with `satisfied=None`: the transition checks that the space exists.

Related module-level function:
- [`reconstruct_model_object`](/ometeotl/documentation/class-reference/model/registry/reconstruct-model-object/) in [src/ometeotl_core/model/registry.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/registry.py)

Example:

```python
from ometeotl_core.model.projection import DefaultProjectionTool

tool = DefaultProjectionTool()
projection = tool.project_action(action, perception, resources=[fuel_resource])

# Inspect assumption satisfaction
for assumption in projection.assumptions:
    print(assumption.assumption_type, "->", assumption.satisfied)

# Inspect the projected successor state
if projection.projected_state:
    for change in projection.projected_state.changes:
        print(change.change_type, change.subject_id)
```

See also:
- [ProjectionAssumption](/ometeotl/documentation/class-reference/model/projection/projection-assumption/)
- [ActionProjection](/ometeotl/documentation/class-reference/model/projection/action-projection/)
- [ProjectedPerceptionState](/ometeotl/documentation/class-reference/model/projection/projected-perception-state/)