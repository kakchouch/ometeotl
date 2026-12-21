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
3. **Admissibility** of each action at the world's clock: only an action whose verdict is `True` goes on. `False` and undetermined (`None`) both reject it with code `INADMISSIBLE` and the admissibility result in its details. An action whose effects cannot plan is rejected with `EFFECT-INVALID`: a malformed `object_state_updates`, a state write to an object neither the world nor the action holds, a created payload no import would accept or under an id the world holds, a component link the composition rules refuse, a space relation added between spaces neither the world nor the action holds, or that breaks the rules of its type on its own (against the world's relations and the action's other changes).
4. **Conflicts**: the detector reads the effect plans of the admitted actions. The write collisions (two actions writing one key of an object's state or of the context, creating one id, one adding and one removing the same component link or space relation, or two adding one space relation with different metadata) are added whatever the detector: see [ConflictPolicy](/ometeotl/documentation/class-reference/model/conflicts/conflict-policy/).
5. **Policy**, only when there are conflicts: it rejects actions (its own codes) and may add resolution actions. A resolution action must be admissible and recordable; it is not submitted to the detector again, so a step has one resolution round. It is recorded with its origin (the policy's `name` and the actions it resolves). A decision that leaves a write collision to the order of the actions fails the step, and so does one that applies two creations of one id, declared or added.
6. **Application** of the remaining actions' effects, then of the resolution actions', to a simulation of the world. Every value the commit will write is checked first, and so are the composition graph (a component link the step adds must close no cycle) and the space relations (each relation the step adds must obey the rules of its type among the relations the world holds after the step).
7. **Commit and record**, in this order: the created objects are registered and the created spaces added (`World.add_space`; both get the world's mutation guard), then memberships, stock quantities (`World.set_resource_quantity`, only for stocks that changed), context updates (`World.update_context`), object state writes (`World.set_object_state`), component link removals, then additions (`World.set_component_link`), space relation removals, then additions (`World.add_space_relation`); then the `TransitionRecord` is appended, which advances the clock. Removals come before additions, so an action may reverse a link or a containment without a cycle or an antisymmetry breach halfway through.

Object state writes (F-40, AM-5): an action declares `state_changes={"object_state_updates": {object_id: {key: value}}}`. The object is the world itself (its own id), a registered object, or a sub-space; the top-level keys are set, none is deleted, and the values are plain JSON, copied. Every action sees the world as the step began. The history stores the action, so a recorded write survives an export; there is no schema change.

Object creation and component links (F-40, AM-6): an action declares `state_changes={"created_objects": [payload, ...], "component_links": {"add": [[composite, component]], "remove": [...]}}` (see [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/) for the declaration rules).
- A created object is a complete payload (actor, resource, generic object), rebuilt by the rules of an import, under an id the world does not hold (no object, sub-space or the world itself). A space is refused (AM-7). No delta deletes an object.
- The action that creates an object may place it (a `produce` into a space), write its state, link it, and consume from it when it is a stock. The other actions of the step plan against the world as the step began: they do not see it, and a write to it or a link to it rejects them.
- A link is added between two actors, to one in `composite` mode; a removal only needs the composite to be an actor, so a link to an actor no longer registered can still be removed. Adding a link already there, or removing one that is not, changes nothing.
- The composition graph is the `component` relations of every object, whatever its type, after the step. A link the step adds, declared or carried by a created non-actor object, must close no cycle, checked on the joint result: two links that are each fine alone may fail the step together (`COMPONENT-CYCLE`). A cycle the world already holds, which no added link goes through, does not block the step.
- The history stores the action, payloads included, so a created object survives an export of the world and of its history.

Space creation and space relations (F-40, AM-7): an action declares `state_changes={"created_spaces": [payload, ...], "space_relations": {"add": [relation, ...], "remove": [...]}}`, each relation a `SpaceRelation.to_dict()` payload (see [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/)).
- A created space is a complete `Space` payload, rebuilt by the rules of an import, under an id the world does not hold (no sub-space, object or the world itself). No delta deletes a space.
- The action that creates a space may place objects in it (a `produce` or a `transfer` into it), write its state and relate it. The other actions of the step do not see it: a write to it or a relation to it rejects them.
- A relation is added between two spaces the world holds or the action creates; a removal names a relation, not spaces that must still exist. Adding a relation the world holds keeps it as it is, metadata included, as `World.add_space_relation` does; removing one it does not hold changes nothing.
- The rules of a relation's type are those of the world's [SpaceRelationGraph](/ometeotl/documentation/class-reference/model/space-relations/space-relation-graph/), one function (`checked_space_relation`). They are checked against the world for each action (a breach rejects it alone, `EFFECT-INVALID`) and once on the joint result: two relations that are each fine alone may fail the step together (`SPACE-RELATION-INVALID`).
- The created space and its relations appear in the world's export and in its LLM view.

The record's `metadata` holds the `conflicts` and the `outcomes` (per applied effect: action, effect index and type, resource, space, `applied`, metadata).

All of the step or nothing: a step that cannot be applied in full leaves the world unchanged, records nothing, and returns a failure:

| Code | Cause |
|---|---|
| `STOCK-NEGATIVE`, `STOCK-OVERFLOW` | a stock would end below zero or beyond float range |
| `STOCK-UNREADABLE` | a stock written by the step has an unreadable quantity |
| `STATE-INVALID` | a state value the commit would write is not plain JSON |
| `COMPONENT-CYCLE` | a component link the step adds closes a cycle; the details name the link (`composite_id`, `component_id`) |
| `SPACE-RELATION-INVALID` | space relations added by several actions break the rules of their type together (a `contains_space` and its inverse); the details name the relation |
| `RESOLUTION-INADMISSIBLE`, `RESOLUTION-EFFECT-INVALID` | a resolution action is not admissible, or its effects cannot plan |
| `POLICY-ERROR`, `POLICY-INVALID` | the policy raised, or answered outside the step (an unknown or reused id, an unrecordable resolution, a resolving policy without a name), or left a write collision unsettled |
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
    SpaceRelation,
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

# Object state writes: two writers of one key collide, other keys apply.
writes = [
    Action(id="a-hp", actor_id="alice", world_id="w", space_id="depot",
           state_changes={"object_state_updates": {"bob": {"hp": 1}}}),
    Action(id="b-hp", actor_id="bob", world_id="w", space_id="depot",
           state_changes={"object_state_updates": {"bob": {"hp": 2}}}),
    Action(id="c-owner", actor_id="bob", world_id="w", space_id="depot",
           state_changes={"object_state_updates": {"dock": {"owner": "bob"}}}),
]
result = DefaultTransitionTool().apply(world, writes)
print([e.action_id for e in result.record.applied])  # ['c-owner']
print([c["code"] for c in result.record.metadata["conflicts"]])  # ['WRITE-COLLISION']
print(world.get_space("dock").state)  # {'owner': 'bob'}

# Creation and links: what an action creates, it may place, write, link, consume.
army = Actor(id="army")
army.composition_mode = "composite"
world.add_object_to_space(army, "depot")
ore = Resource(id="ore")
ore.attributes.update({"resource_mode": "stock", "quantity": 5})
raise_scout = Action(
    id="a-raise", actor_id="alice", world_id="w", space_id="depot",
    state_changes={
        "created_objects": [Actor(id="scout").to_dict(), ore.to_dict()],
        "object_state_updates": {"scout": {"hp": 3}},
        "component_links": {"add": [["army", "scout"]]},
    },
    resource_effects=[
        ResourceEffect("scout", "produce", target_id="dock"),
        ResourceEffect("ore", "consume", 2),
    ],
)
result = DefaultTransitionTool().apply(world, [raise_scout])
print(result.applied, world.model_registry.get("scout").state)  # True {'hp': 3}
print(world.model_registry.get("army").relations["component"])  # ['scout']
print(world.model_registry.get("ore").quantity)  # 3.0

# Two links that close a cycle together fail the whole step.
navy = Actor(id="navy")
navy.composition_mode = "composite"
world.add_object_to_space(navy, "depot")


def link(action_id, actor_id, composite_id, component_id):
    return Action(
        id=action_id, actor_id=actor_id, world_id="w", space_id="depot",
        state_changes={"component_links": {"add": [[composite_id, component_id]]}},
    )


result = DefaultTransitionTool().apply(
    world, [link("a-link", "alice", "army", "navy"), link("b-link", "bob", "navy", "army")]
)
print(result.failure.code, world.model_registry.get("navy").relations)  # COMPONENT-CYCLE {}
# Space creation and relations: an action founds a space, places, relates it.
found = Action(
    id="a-found", actor_id="alice", world_id="w", space_id="depot",
    state_changes={
        "created_spaces": [Space(id="harbour").to_dict()],
        "object_state_updates": {"harbour": {"open": True}},
        "space_relations": {"add": [
            SpaceRelation("dock", "harbour", "contains_space").to_dict(),
        ]},
    },
    resource_effects=[ResourceEffect("alice", "produce", target_id="harbour")],
)
result = DefaultTransitionTool().apply(world, [found])
print(result.applied, world.get_space("harbour").state)  # True {'open': True}
print(world.space_relation_graph.children_of("dock"))  # ['harbour']

# Two actions that break antisymmetry together fail the whole step.
def contains(action_id, actor_id, outer, inner):
    return Action(
        id=action_id, actor_id=actor_id, world_id="w", space_id="depot",
        state_changes={"space_relations": {"add": [
            SpaceRelation(outer, inner, "contains_space").to_dict()
        ]}},
    )


result = DefaultTransitionTool().apply(
    world, [contains("a-in", "alice", "depot", "dock"), contains("b-in", "bob", "dock", "depot")]
)
print(result.failure.code, world.space_relation_graph.children_of("depot"))
# SPACE-RELATION-INVALID []
```

See also:
- [ConflictPolicy](/ometeotl/documentation/class-reference/model/conflicts/conflict-policy/)
- [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/)
- [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)
