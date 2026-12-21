---
title: "ConflictPolicy"
---

Source:
- [src/ometeotl_core/model/conflicts.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/conflicts.py)

Local role:
The two extension points of the objective transition: a `ConflictDetector` finds the conflicts among the admitted actions of a step, a `ConflictPolicy` decides what happens to them.

Big-picture role:
Simultaneous actions may overlap on a resource, a space or an objective (A-16). The mechanism is neutral; the rules are not (P-1, A-23): what counts as a conflict and how it is settled are injected into [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/) (F-38, AM-2).

`ConflictDetector` (ABC):
- `detect(world, actions, plans) -> Sequence[Conflict]`: `plans` maps each admitted action id to the effect plans the step will apply (F-40), so a detector reads what the actions will do, never a second interpretation of their effects. Every conflict must name admitted actions of the step.

`ResourceOverConsumptionDetector` (default): actions that consume or transfer more of a resource than is available.
- Stock: the amounts taken (negative stock deltas) are added up and compared with `Resource.quantity` before the step. Production in the same step does not count: the actions are simultaneous. An unreadable quantity is a conflict (`RESOURCE-QUANTITY-UNREADABLE`), never a pass. Otherwise `RESOURCE-OVER-CONSUMED`, details `resource_id`, `available`, `demanded`.
- Membership: an object held in a space with a role can be taken once. More takers than memberships (one, or none) puts every taker in conflict (`MEMBERSHIP-OVER-CONSUMED`): taking an object that is not there is rejected, not applied with no effect.
- One action alone can over-consume; its conflict names it alone.

`ConflictPolicy` (ABC):
- `name` (property, default the class name): recorded as the origin of the resolution actions the policy adds (A-4, A-8). A policy that adds resolution actions needs a non-empty name.
- `resolve(conflicts, actions, world) -> PolicyDecision`: called only when there are conflicts; reads the world, never writes it.

`RejectConflictsPolicy` (default, name `reject_conflicts`): rejects every conflicting action with code `CONFLICT` and its conflicts in the details. It never arbitrates: choosing one action over another would favour an actor.

Value types (frozen dataclasses, `to_dict` / `from_dict`, `TypeError` / `ValueError` only):
- `Conflict(code, action_ids, message, details={})`: `action_ids` sorted, each once, at least one; `details` plain JSON.
- `PolicyRejection(action_id, code, message, details={})`.
- `PolicyResolution(action, resolves)`: an `Action` and the ids of the actions it settles (at least one).
- `PolicyDecision(rejected=(), resolutions=())`: no action rejected twice, no two added actions with one id.

Write collisions (built in, F-38):
- Two applied actions that write the same key, of one object's `state` or of the world's context, are an ambiguity of the step, not a conflict of the domain. So are two actions that create one id (an object or a space), two actions of which one adds a component link or a space relation the other removes, and two actions that add one space relation with different metadata (two equal additions agree, and both apply). `find_write_collisions(actions, plans)` reports one `WRITE-COLLISION` conflict (constant `WRITE_COLLISION`) per key two or more actions write, sorted by key, with the key in its details: `target` (`context`, `object_state`, `created_id`, `component_link` or `space_relation`), `object_id` (`None` for the context and a created id, the composite for a link, the source space for a space relation), `key` (the state or context key, the created id, the component, or `"<relation type>:<target space>"`). `written_keys(plans)` lists the keys some plans write; `write_collision_key(conflict)` reads the key back (`None` for another code).
- The transition adds them to what the detector reports, so no detector can hide them. One the detector already reports (same actions, same key, whatever its message) is not repeated.
- Settling them is the policy's decision. The default rejects every colliding action (`CONFLICT`); a policy may keep one writer, or keep several and add a resolution action that writes the key: resolutions apply after the declared actions, so its value holds (a resolution's link or space relation, added or removed, prevails too). A creation has nothing to prevail over: no two applied actions, declared or added, may create one id.
- Behaviour change (AM-5): two actions writing one context key in the same step used to apply in id order, the last one winning silently; they are now a write collision.

What the transition checks in a decision: a rejected id must be an admitted action; a resolution action must not reuse an id of the step, must resolve admitted actions only, must export as JSON, and must be admissible; no two kept declared actions write one key unless a resolution action writes it too, no two resolution actions write one key, and no two applied actions create one id. Otherwise the step fails and the world is unchanged.

Example: see [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/).

See also:
- [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/)
- [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)
