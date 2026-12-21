---
title: "EffectDelta"
---

Source:
- [src/ometeotl_core/model/effects.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/effects.py)

Local role:
One neutral change that a declared effect asks of its target: remove or add a membership, change a stock, update a context, set keys of an object's state, create an object or a space, remove or add a component link or a space relation.

Big-picture role:
The vocabulary of the single effect semantics (F-40). [Action](/ometeotl/documentation/class-reference/model/actions/action/) effects are translated into deltas once, in `effects.py`; projection applies them to a perception, and the objective transition applies the same deltas to the `World`. Neither consumer interprets an effect on its own.

Inheritance:
- frozen dataclass

Fields:
- `kind: str`: `membership_remove`, `membership_add`, `stock_delta`, `context_update`, `object_state_update`, `object_create`, `component_link_remove`, `component_link_add`, `space_create`, `space_relation_remove` or `space_relation_add` (constants `DELTA_MEMBERSHIP_REMOVE`, `DELTA_MEMBERSHIP_ADD`, `DELTA_STOCK`, `DELTA_CONTEXT_UPDATE`, `DELTA_OBJECT_STATE`, `DELTA_OBJECT_CREATE`, `DELTA_COMPONENT_LINK_REMOVE`, `DELTA_COMPONENT_LINK_ADD`, `DELTA_SPACE_CREATE`, `DELTA_SPACE_RELATION_REMOVE`, `DELTA_SPACE_RELATION_ADD`)
- `resource_id: Optional[ObjectId]`: the object a membership delta moves, the stock resource, the object whose state an `object_state_update` writes, the id an `object_create` or a `space_create` creates, the composite actor of a link, or the source space of a space relation
- `space_id: Optional[ObjectId]`: the space of a membership delta
- `role: Optional[str]`: the role of the membership; always `occupies` (`DEFAULT_MEMBERSHIP_ROLE`) for now
- `quantity: float`: the signed amount of a stock delta
- `updates: tuple[tuple[str, Any], ...]`: the ordered key/value pairs of a context update or an object state update; for an `object_create` or a `space_create`, the canonical payload of the created object or space (its `to_dict()`), for reading; for a `space_relation_add`, the relation's metadata
- `after_removal: bool`: on a `membership_add`, apply only if the removal just before it removed something
- `related_id: Optional[ObjectId]`: the component of a link delta, or the target space of a space relation
- `relation_type: Optional[str]`: the type of a space relation delta (the relation is in canonical form: a symmetric one has its two spaces in order)
- `created: Optional[ModelObject]`: the object an `object_create` creates (the space of a `space_create`), rebuilt and checked once when the action is planned. It is the object the world registers when the step commits: every reader of the plan gets that object, not a copy, and must not edit it. It takes no part in comparisons.

Validation (`ValueError`):
- an unknown `kind`;
- a membership delta without a non-empty `resource_id`, `space_id` and `role`;
- a stock delta without a non-empty `resource_id`, or with a non-finite `quantity`;
- an object state delta without a non-empty `resource_id`, or with a key that is not a non-empty string;
- an `object_create` delta without a non-empty `resource_id`, or whose `created` is not a model object with that id;
- a link delta without a non-empty `resource_id` and `related_id`, or whose two ends are the same id;
- a `space_create` delta whose `created` is not a `Space` with that id;
- a space relation delta without a non-empty `resource_id`, `related_id` and `relation_type`.

Notes:
- Stock deltas are keyed by resource, not by space.
- Context and object state updates are deep-copied from the action when the plan is built, so editing the action afterwards does not change the delta. A delta that carries mapping values is not hashable.

See also:
- [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/)
- [ResourceEffect](/ometeotl/documentation/class-reference/model/actions/resource-effect/)
