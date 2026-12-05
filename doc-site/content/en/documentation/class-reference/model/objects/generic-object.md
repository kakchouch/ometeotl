---
title: "GenericObject"
---

Source:
- [src/ometeotl_core/model/objects.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/objects.py)

Local role:
First semantic layer above [ModelObject](/ometeotl/documentation/class-reference/model/base/model-object/).

Big-picture role:
Shared convenience API inherited by [Actor](/ometeotl/documentation/class-reference/model/actors/actor/), [Resource](/ometeotl/documentation/class-reference/model/resources/resource/), and [Space](/ometeotl/documentation/class-reference/model/spaces/space/).

Inheritance:
- [ModelObject](/ometeotl/documentation/class-reference/model/base/model-object/)

Parameters and fields:
- inherited base fields

Methods:
- metadata properties: `label`, `description`, `tags`, `profile`
- metadata mutators: `add_tag`, `remove_tag`, `set_profile_item`
- space binding helpers: `add_space_membership`, `remove_space_membership` via [SpaceObjectGraph](/ometeotl/documentation/class-reference/model/spaces/space-object-graph/); both accept `authority_token=` for a world's graph in authority mode

Example:

```python
from ometeotl_core.model.objects import GenericObject

obj = GenericObject(id="landmark-1", object_type="generic")
obj.set_attribute("label", "City Center")
obj.set_attribute("description", "Main urban hub")
obj.add_tag("urban")
obj.add_tag("landmark")
obj.set_profile_item("population", 50_000)

print(obj.label)   # "City Center"
print(obj.tags)    # ["urban", "landmark"]
```

See also:
- [SpaceObjectMembership](/ometeotl/documentation/class-reference/model/spaces/space-object-membership/)
