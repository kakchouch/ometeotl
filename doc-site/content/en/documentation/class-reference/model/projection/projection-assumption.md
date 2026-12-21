---
title: "ProjectionAssumption"
---

Source:
- [src/ometeotl_core/model/projection.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/projection.py)

Local role:
One explicit assumption extracted from evaluating an [Action](/ometeotl/documentation/class-reference/model/actions/action/) under a [Perception](/ometeotl/documentation/class-reference/model/perception/perception/) and a resource set.

Big-picture role:
Projection atom used to externalize the assumptions from which later strategy nodes may be built.

Inheritance:
- dataclass

Parameters and fields:
- `assumption_id: str` — unique ID within a projection; format `"{action_id}:{type}"` for actor/context/space bindings and `"{action_id}:effect_declaration"`, `"{action_id}:effect:{idx}:{resource_id}:{effect_type}"` for resource effects (positional index prevents collisions for duplicate effects), `"{action_id}:prerequisite:{idx}:{prerequisite_type}:{field_name}"` for prerequisites, `"{action_id}:{delta_kind}:{composite_id}->{component_id}"` for component links, `"{action_id}:{delta_kind}:{source}->{target}:{relation_type}"` for space relations
- `assumption_type: str` — one of `actor_binding`, `perception_context`, `space_binding`, `resource_effect`, `prerequisite`, `component_link` (one per declared link; `satisfied=None`: a perception holds no actors, so the composition rules are left to the transition), `space_relation` (one per added space relation to a space the perception does not hold; `satisfied=None`, the spaces in `metadata.unperceived_space_ids`) and `effect_declaration` (only when the action's effects cannot be planned; `satisfied=False`, the reason in `rationale`)
- `description: str`
- `subject_id: Optional[str]`
- `epistemic_status: str` — default `"projected"`
- `satisfied: Optional[bool]` — `None` means deferred to a later stage
- `rationale: str`
- `metadata: dict`

Methods:
- `to_dict() -> dict`
- `from_dict(data) -> ProjectionAssumption`

Example:

```python
tool = DefaultProjectionTool()
proj = tool.project_action(action, perception, resources=[resource])

for assumption in proj.assumptions:
    # assumption_type: "actor_binding", "resource_effect", "prerequisite", ...
    print(assumption.assumption_type)
    print(assumption.satisfied)        # True | False | None
    print(assumption.description)
    print(assumption.epistemic_status) # "projected" by default
```

See also:
- [ActionProjection](/ometeotl/documentation/class-reference/model/projection/action-projection/)
- [ProjectionTool](/ometeotl/documentation/class-reference/model/projection/projection-tool/)