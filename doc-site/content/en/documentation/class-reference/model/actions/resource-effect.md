---
title: "ResourceEffect"
---

Source:
- [src/ometeotl_core/model/actions.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/actions.py)

Local role:
Describes one resource effect of one [Action](/ometeotl/documentation/class-reference/model/actions/action/).

Big-picture role:
Encodes consumption, production, or transfer semantics for [Resource](/ometeotl/documentation/class-reference/model/resources/resource/).

Inheritance:
- dataclass

Parameters and fields:
- `resource_id: ObjectId`: non-empty, at construction and on import (the effect semantics needs a resource to act on)
- `effect_type: str`
- `quantity: float`: finite; NaN and the infinities raise `ValueError`, at construction and on import
- `source_id: Optional[ObjectId]`
- `target_id: Optional[ObjectId]`
- `metadata: JsonMap`
- `role: Optional[str] = None`: for a resource that is not a stock, the role of the membership the effect removes or adds; `None` means `occupies`, the presence of the resource (F-40, AM-1). A domain gives other roles a meaning (`controls`…). A non-empty string or `None`, at construction and on import; absent in a schema 1.0 payload

Methods:
- `to_dict(...)`
- `from_dict(...)`: reads `quantity` as a real number (default `1.0`); a string such as `"1.5"` or a flag raises `TypeError`, a non-finite number `ValueError`

What the effect does to a perception or a world is defined once, in [EffectPlan](/ometeotl/documentation/class-reference/model/effects/effect-plan/) (F-40).

Example:

```python
from ometeotl_core.model.actions import ResourceEffect

# Consume effect: actor uses 5 units of fuel from a depot space
effect = ResourceEffect(
    resource_id="fuel-1",
    effect_type="consume",
    quantity=5.0,
    source_id="depot-1",
)

# Transfer effect: move resource between two spaces
transfer = ResourceEffect(
    resource_id="fuel-1",
    effect_type="transfer",
    quantity=1.0,
    source_id="depot-1",
    target_id="vehicle-1",
)
data = effect.to_dict()
```

See also:
- [ActionPrerequisite](/ometeotl/documentation/class-reference/model/actions/action-prerequisite/)
