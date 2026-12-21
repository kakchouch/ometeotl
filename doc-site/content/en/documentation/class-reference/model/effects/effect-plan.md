---
title: "EffectPlan"
---

Source:
- [src/ometeotl_core/model/effects.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/effects.py)

Local role:
The ordered [EffectDelta](/ometeotl/documentation/class-reference/model/effects/effect-delta/)s of one declared effect of an [Action](/ometeotl/documentation/class-reference/model/actions/action/), with what is needed to read its outcome back.

Big-picture role:
`effects.py` is the only place that says what an action's `state_changes` and `resource_effects` mean (F-40). It knows neither a `Perception` nor a `World`: which spaces are known and which resources are stocks are injected, and the target is reached through a `DeltaApplier`.

Inheritance:
- frozen dataclass

Fields:
- `effect_index: Optional[int]`: position in `Action.resource_effects` (`None` for the `state_changes` plan)
- `effect_type: str`: `consume`, `produce`, `transfer` or `state_changes`
- `resource_id: Optional[ObjectId]`
- `quantity: float`: finite
- `is_stock: bool`
- `space_id: Optional[ObjectId]`: the space the effect is reported against (source for `consume`, target for `produce` and `transfer`)
- `source_space_id`, `target_space_id: Optional[ObjectId]`: the resolved sides
- `deltas: tuple[EffectDelta, ...]`

An unknown `effect_type` or a non-finite `quantity` raises `ValueError` when the plan is built, before any delta reaches a target.

Functions of the module:
- `plan_action_effects(action, *, known_space_ids, is_stock_resource) -> tuple[EffectPlan, ...]`: the `state_changes` plan first (when the action has state changes), then one plan per resource effect in declaration order. Effect types the module does not know are skipped, and the indexes of the others are kept. What the action creates is known to its own resource effects: a created stock resource is a stock for them, and a created space is a known space, so the action can place objects in it. It raises `TypeError` / `ValueError` on a malformed `object_state_updates`, `created_objects`, `created_spaces`, `component_links` or `space_relations` (below).
- `apply_effect_plan(plan, applier) -> EffectOutcome`: applies the deltas in order and returns `EffectOutcome(space_id, applied, metadata)`. A `state_changes` plan is applied when one of its deltas changed the target: a context or state write always does; a creation or a link does when the applier says so.
- `created_objects(plans) -> dict[str, ModelObject]` / `created_spaces(plans) -> dict[str, Space]`: the objects (spaces) the `object_create` (`space_create`) deltas of the plans carry, by id (the objects themselves, not copies).
- `rebuild_created_space(payload, where) -> Space`: rebuilds a created space payload by the rules of an import; anything but a `Space` (a world, an actor…) is refused.
- `space_relation_of(delta) -> SpaceRelation`: the relation a space relation delta adds or removes.
- `rebuild_created_object(payload, where) -> ModelObject`: rebuilds a created payload by the rules of an import; refuses a space, and an actor that carries `component` relations.
- `is_stock_resource_object(obj) -> bool`: whether `obj` is a `Resource` in `stock` mode; the one test the transition and the projection share.
- `resolve_known_space_id(known_space_ids, candidate, *, fallback_space_id)`: the candidate if known, else the fallback if known, else `None`.
- `DeltaApplier` (protocol): `remove_membership(delta) -> int`, `add_membership(delta) -> bool`, `apply_stock_delta(delta)`, `update_context(delta)`, `update_object_state(delta)`, `create_object(delta) -> bool`, `remove_component_link(delta) -> int`, `add_component_link(delta) -> bool`, `create_space(delta) -> bool`, `remove_space_relation(delta) -> int`, `add_space_relation(delta) -> bool`. The last seven were added with object state writes (AM-5), object creation (AM-6) and space creation (AM-7): only an action that declares the matching key yields such a delta, and an applier without the method then gets a `TypeError` naming it, never a write passed over. `create_object` returns `False` when the target cannot hold objects (a perception).

The `state_changes` plan reads six keys of `Action.state_changes`, in this order; other keys give no delta:
- `created_objects`: a list of complete object payloads (actor, resource, generic object). Each is rebuilt now by the registry's reconstruction, so a payload no import would accept is refused when the action is planned. A space is refused (it goes in `created_spaces`), so is an id created twice by the action, and so is an actor that carries `component` relations: links between actors are declared in `component_links`. Another object keeps its `component` relations. One `object_create` delta per object, by id, first: the rest of the action can place, write, link and consume what it creates.
- `created_spaces`: a list of complete space payloads, rebuilt the same way; each must describe a `Space`, not a world nor another object. One `space_create` delta per space, by id, right after the objects. An action creates an id once, as an object or as a space.
- `context_updates`: a mapping merged into the target's context (one `context_update` delta). The rule of `object_state_updates` applies: a declaration that is not a mapping (`None` included), declares no key, or has a key that is not a non-empty string raises. It used to be ignored, so an action that meant to write passed for one that wrote nothing.
- `object_state_updates`: `{object_id: {key: value}}`, top-level keys of each object's `state` to set (never to delete). One `object_state_update` delta per object, by object id, keys sorted. A declaration that is not a mapping (`None` included), an entry that is not a mapping or declares no key, an empty id or key raise: a state write that does not say what it writes must not pass for one that writes nothing.
- `component_links`: `{"add": [[composite, component], ...], "remove": [...]}`. Each entry is a pair of two different non-empty ids; any other key, or a link both added and removed, raises. The `component_link_remove` deltas come before the `component_link_add` deltas, each sorted. The composition rules (actors, `composite` mode, no cycle) are the target's to check: see [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/).
- `space_relations`: `{"add": [relation, ...], "remove": [...]}`, each relation a `SpaceRelation.to_dict()` payload. Each is put in canonical form and checked by the rule function of the space relation graph (`checked_space_relation`): a type it does not know, or a self-relation of a non-reflexive type, raises. A relation listed twice counts once; an addition listed twice with different metadata, a relation both added and removed, any key but `add` / `remove`, or additions that break the rules of their type together (a `contains_space` and its inverse, or a `contains_space` cycle, checked in one linear pass over the action's relations) raise. The `space_relation_remove` deltas come before the `space_relation_add` deltas, each by key; an addition carries the relation's metadata.

Semantics per effect type:

| Effect | Membership resource | Stock resource | `applied` |
|---|---|---|---|
| `consume` | remove from the source | `-quantity` | membership: something was removed; stock: always |
| `produce` | add to the target | `+quantity` | membership: newly added; stock: always |
| `transfer` | remove from the source, then add to the target **only if the removal removed something** | `-quantity` if the source is known, `+quantity` if the target is known, `0.0` if neither is | membership: removed and added; stock: always |

An unknown source or target falls back to the action's space; if that is unknown too, the side is `None` and a membership effect on it emits no delta. `removed_membership_count` adds up every removal of the plan.

Example:

```python
from ometeotl_core.model.actions import Action, ResourceEffect
from ometeotl_core.model.effects import apply_effect_plan, plan_action_effects

action = Action(
    id="move-1",
    actor_id="actor-1",
    world_id="world-1",
    space_id="depot",
    resource_effects=[
        ResourceEffect("crate-1", "transfer", source_id="depot", target_id="dock"),
        ResourceEffect("fuel", "consume", quantity=5.0),
    ],
    state_changes={"context_updates": {"phase": "loading"}},
)

plans = plan_action_effects(
    action,
    known_space_ids={"depot", "dock"},
    is_stock_resource=lambda resource_id: resource_id == "fuel",
)
for plan in plans:
    print(plan.effect_index, plan.effect_type, [d.kind for d in plan.deltas])
# None state_changes ['context_update']
# 0 transfer ['membership_remove', 'membership_add']
# 1 consume ['stock_delta']


class Log:
    """A target that only prints what it is asked to do."""

    def remove_membership(self, delta):
        print("remove", delta.resource_id, "from", delta.space_id)
        return 1

    def add_membership(self, delta):
        print("add", delta.resource_id, "to", delta.space_id, "as", delta.role)
        return True

    def apply_stock_delta(self, delta):
        print("stock", delta.resource_id, delta.quantity)

    def update_context(self, delta):
        print("context", dict(delta.updates))

    def update_object_state(self, delta):
        print("state of", delta.resource_id, dict(delta.updates))


for plan in plans:
    outcome = apply_effect_plan(plan, Log())
    print("->", outcome.applied, outcome.metadata)
# context {'phase': 'loading'}
# -> True {}
# remove crate-1 from depot
# add crate-1 to dock as occupies
# -> True {'quantity': 1.0, 'source_space_id': 'depot', 'target_space_id': 'dock', 'removed_membership_count': 1}
# stock fuel -5.0
# -> True {'quantity': 5.0, 'method': 'stock_delta'}
```

See also:
- [EffectDelta](/ometeotl/documentation/class-reference/model/effects/effect-delta/)
- [DefaultProjectionTool](/ometeotl/documentation/class-reference/model/projection/default-projection-tool/), the first consumer
- [ProjectedPerceptionChange](/ometeotl/documentation/class-reference/model/projection/projected-perception-change/)
