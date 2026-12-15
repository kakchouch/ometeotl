---
title: "ModelObject"
---

Source:
- [src/ometeotl_core/model/base.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/base.py)

Local role:
Universal schema root for core model entities.

Big-picture role:
Canonical serialization backbone used by [GenericObject](/ometeotl/documentation/class-reference/model/objects/generic-object/), [Action](/ometeotl/documentation/class-reference/model/actions/action/), and all domain subclasses.

Inheritance:
- dataclass root

Parameters and fields:
- `id: ObjectId`
- `object_type: str`
- `schema_version: SchemaVersion`: the current version is `1.1` (`SUPPORTED_SCHEMA_VERSION`). A readable older version (`READABLE_SCHEMA_VERSIONS`: `1.0`, `1.1`) is migrated to it, at construction as on import; an unknown one raises `ValueError` (F-8)
- `attributes: JsonMap`
- `relations: RelationMap`
- `state: JsonMap`
- `context: JsonMap`
- `provenance: JsonMap`

Methods:
- mutation helpers: `set_mutation_guard`, `release_mutation_guard`, `add_relation`, `remove_relation`, `_manage_relation`
- map/list helpers: `set_attribute`, `set_state`, `set_provenance`, `add_to_attribute_list`, `remove_from_attribute_list`
- serialization: `to_dict`, `from_dict`, `_base_kwargs`
- AI export: `to_llm_view` (delegates to `LLMViewBuilder().view_for`)

Deserialization contract:
- `from_dict` raises only `TypeError` or `ValueError` on a malformed payload, and the rebuilt object never shares containers with the payload.
- Subclasses read nested fields through the helpers of `model/base.py` (`_require_mapping_payload`, `_nested_mapping_from_data`, `_nested_list_from_data`, `_dict_from_data`) instead of a bare `data.get(...)`.

Copying:
- `copy.deepcopy(obj)` does not follow the mutation guard. The guard is a bound method of the owning `World`, so following it would copy the whole world. The copy is detached and editable, unless the owner is copied in the same operation, in which case the copy is bound to the copied owner.
- A subclass that overrides `__deepcopy__` must call `super().__deepcopy__(memo)`.

Equality:
- `==` compares content: every dataclass field except the mutation guard (`compare=False`). The guard records who owns the object, not what it holds, so `Actor(id="a") == Actor(id="a")`, and an object restored by `from_dict` equals the original whether or not a world owns either of them.

Example:

```python
from ometeotl_core.model.base import ModelObject

obj = ModelObject(id="obj-1", object_type="generic")
obj.set_attribute("label", "Demo Object")
obj.add_relation("owns", "resource-1")
obj.set_state("active", True)
obj.set_provenance("created_by", "system")

data = obj.to_dict()
obj2 = ModelObject.from_dict(data)
assert obj2.id == obj.id
```

See also:
- [GenericObject](/ometeotl/documentation/class-reference/model/objects/generic-object/)
- [WorldModelRegistry](/ometeotl/documentation/class-reference/model/registry/world-model-registry/)
