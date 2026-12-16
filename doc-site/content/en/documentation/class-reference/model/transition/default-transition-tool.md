---
title: "DefaultTransitionTool"
---

Source:
- [src/ometeotl_core/model/transition.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/transition.py)

Local role:
Applies the joint actions of one time step to the real [World](/ometeotl/documentation/class-reference/model/world/world/), all or nothing, and returns a `TransitionResult`.

Big-picture role:
The objective transition (F-38), GDL's `next` on the real world. Projection says what an actor *expects* an action to do to its perception; this tool *does* it to the world, with the same effect semantics (F-40), and records the step in the world's [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/) (F-39).

Inheritance:
- `TransitionTool` (ABC): `apply(world, actions, *, authority_token=None) -> TransitionResult`

Constructor (all keyword, all optional):
- `admissibility_tool`: an `ActionAdmissibilityTool` (default [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/))
- `conflict_detector`: a `ConflictDetector` (default `ResourceOverConsumptionDetector`)
- `conflict_policy`: a `ConflictPolicy` (default `RejectConflictsPolicy`)

Each is type-checked (`TypeError`). See [ConflictPolicy](/ometeotl/documentation/class-reference/model/conflicts/conflict-policy/) for the two extension points.

What `apply` does:
1. **Canonical order**: the actions are sorted by id, so the outcome never depends on submission order. Two actions with one id raise `ValueError`; an entry that is not an `Action`, or an action no export can write (the history records every action), raises `TypeError` / `ValueError` before anything is evaluated.
2. **Authority**: in authority mode the token is checked before any work (`PermissionError`).
3. **Admissibility** of each action at the world's clock: only an action whose verdict is `True` goes on. `False` and undetermined (`None`) both reject it with code `INADMISSIBLE` and the admissibility result in its details. An action whose effects cannot plan is rejected with `EFFECT-INVALID`.
4. **Conflicts**: the detector reads the effect plans of the admitted actions.
5. **Policy**, only when there are conflicts: it rejects actions (its own codes) and may add resolution actions. A resolution action must be admissible and recordable; it is not submitted to the detector again, so a step has one resolution round. It is recorded with its origin (the policy's `name` and the actions it resolves).
6. **Application** of the remaining actions' effects, then of the resolution actions', to a simulation of the world. Every value the commit will write is checked first.
7. **Commit and record**: memberships, stock quantities (`World.set_resource_quantity`, only for stocks that changed) and context updates (`World.update_context`) are written, then the `TransitionRecord` is appended, which advances the clock.

The record's `metadata` holds the `conflicts` and the `outcomes` (per applied effect: action, effect index and type, resource, space, `applied`, metadata).

All of the step or nothing: a step that cannot be applied in full leaves the world unchanged, records nothing, and returns a failure:

| Code | Cause |
|---|---|
| `STOCK-NEGATIVE`, `STOCK-OVERFLOW` | a stock would end below zero or beyond float range |
| `STOCK-UNREADABLE` | a stock written by the step has an unreadable quantity |
| `RESOLUTION-INADMISSIBLE`, `RESOLUTION-EFFECT-INVALID` | a resolution action is not admissible, or its effects cannot plan |
| `POLICY-ERROR`, `POLICY-INVALID` | the policy raised, or answered outside the step (an unknown or reused id, an unrecordable resolution, a resolving policy without a name) |
| `DETECTOR-ERROR`, `DETECTOR-INVALID` | the detector raised, or named actions outside the step |
| `ADMISSIBILITY-ERROR` | the admissibility tool raised or did not return the action's result |

The failure's details also list the conflicts and rejections found before it.

`TransitionResult` (frozen, `to_dict` / `from_dict` / `to_llm_view`):
- `step`: the clock value the step ran at
- exactly one of `record` (a `TransitionRecord`; `applied` is `True`) and `failure` (a `TransitionFailure(code, message, details)`)
- `from_dict` checks that a stated `applied` agrees with what the payload holds
- `to_llm_view()`: `{"kind": "transition_result", "epistemic_status": "certain", ...}`, with the record's compact view (who did what, what was rejected and why, which actions a policy added). Objective: what happened in the world, not a perception of it.

`plan_world_effects(action, world)`: the effect plans of an action against the world (its spaces are the known spaces; a registered `Resource` in `stock` mode is a stock).

Authority mode: go through the authority command `apply_transition` ([AuthorityCommandHandler](/ometeotl/documentation/class-reference/generic/authority-command-handler/)), which holds a lock and the token. The tool itself keeps no state between steps and is not thread-safe on its own.

Example:

```python
from ometeotl_core.model import (
    Action,
    Actor,
    ConflictPolicy,
    DefaultTransitionTool,
    PolicyDecision,
    PolicyRejection,
    Resource,
    ResourceEffect,
    Space,
    World,
)

world = World(id="w")
world.add_space(Space(id="depot"))
world.add_space(Space(id="dock"))
for actor_id in ("alice", "bob"):
    world.add_object_to_space(Actor(id=actor_id), "depot")
fuel = Resource(id="fuel")
fuel.attributes["quantity"] = 5
world.add_object_to_space(fuel, "depot")
crate = Resource(id="crate")
crate.attributes["resource_mode"] = "flow"  # an object, moved by memberships
world.add_object_to_space(crate, "depot")


def act(action_id, actor_id, *effects):
    return Action(
        id=action_id,
        actor_id=actor_id,
        world_id="w",
        space_id="depot",
        resource_effects=list(effects),
    )


step = [
    act("a-fuel", "alice", ResourceEffect("fuel", "consume", 3)),
    act("b-fuel", "bob", ResourceEffect("fuel", "consume", 4)),
    act("a-move", "alice", ResourceEffect("crate", "transfer", source_id="depot", target_id="dock")),
]
result = DefaultTransitionTool().apply(world, step)
print(result.applied, world.clock, fuel.quantity)  # True 1 5.0
print([e.action_id for e in result.record.applied])  # ['a-move']
print([(e.action_id, e.code) for e in result.record.rejected])
# [('a-fuel', 'CONFLICT'), ('b-fuel', 'CONFLICT')]


class FirstComes(ConflictPolicy):
    """Keeps the conflicting action with the smallest id."""

    @property
    def name(self):
        return "first_comes"

    def resolve(self, conflicts, actions, world):
        losers = sorted({i for c in conflicts for i in c.action_ids})[1:]
        return PolicyDecision(
            rejected=tuple(PolicyRejection(i, "LOST", "came later") for i in losers)
        )


tool = DefaultTransitionTool(conflict_policy=FirstComes())
result = tool.apply(world, step[:2])
print([e.action_id for e in result.record.applied], fuel.quantity)  # ['a-fuel'] 2.0
print(world.clock)  # 2
```

See also:
- [ConflictPolicy](/ometeotl/documentation/class-reference/model/conflicts/conflict-policy/)
- [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/)
- [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)
