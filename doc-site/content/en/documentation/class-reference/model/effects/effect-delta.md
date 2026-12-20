---
title: "EffectDelta"
---

Source:
- [src/ometeotl_core/model/effects.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/effects.py)

Local role:
One neutral change that a declared effect asks of its target: remove or add a membership, change a stock, update a context, set keys of an object's state.

Big-picture role:
The vocabulary of the single effect semantics (F-40). [Action](/ometeotl/documentation/class-reference/model/actions/action/) effects are translated into deltas once, in `effects.py`; projection applies them to a perception, and the objective transition applies the same deltas to the `World`. Neither consumer interprets an effect on its own.

Inheritance:
- frozen dataclass

Fields:
- `kind: str`: `membership_remove`, `membership_add`, `stock_delta`, `context_update` or `object_state_update` (constants `DELTA_MEMBERSHIP_REMOVE`, `DELTA_MEMBERSHIP_ADD`, `DELTA_STOCK`, `DELTA_CONTEXT_UPDATE`, `DELTA_OBJECT_STATE`)
- `resource_id: Optional[ObjectId]`: the object a membership delta moves, the stock resource, or the object whose state an `object_state_update` writes
- `space_id: Optional[ObjectId]`: the space of a membership delta
- `role: Optional[str]`: the role of the membership; always `occupies` (`DEFAULT_MEMBERSHIP_ROLE`) for now
- `quantity: float`: the signed amount of a stock delta
- `updates: tuple[tuple[str, Any], ...]`: the ordered key/value pairs of a context update or an object state update
- `after_removal: bool`: on a `membership_add`, apply only if the removal just before it removed something

Validation (`ValueError`):
- an unknown `kind`;
- a membership delta without a non-empty `resource_id`, `space_id` and `role`;
- a stock delta without a non-empty `resource_id`, or with a non-finite `quantity`;
- an object state delta without a non-empty `resource_id`, or with a key that is not a non-empty string.

Notes:
- Stock deltas are keyed by resource, not by space.
- Context and object state updates are deep-copied from the action when the plan is built, so editing the action afterwards does not change the delta. A delta that carries mapping values is not hashable.

See also:
- [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/)
- [ResourceEffect](/ometeotl/documentation/class-reference/model/actions/resource-effect/)
