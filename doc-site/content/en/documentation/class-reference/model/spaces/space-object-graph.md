---
title: "SpaceObjectGraph"
---

Source:
- [src/ometeotl_core/model/spaces.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/spaces.py)

Local role:
Graph holding spaces and object memberships.

Big-picture role:
Deterministic topology service used by [World](/ometeotl/documentation/class-reference/model/world/world/) and [Sensor](/ometeotl/documentation/class-reference/model/sensor/sensor/).

Inheritance:
- dataclass, `TokenGuardedStore`

Parameters and fields:
- spaces: Dict[ObjectId, [Space](/ometeotl/documentation/class-reference/model/spaces/space/)]
- object_memberships: List[[SpaceObjectMembership](/ometeotl/documentation/class-reference/model/spaces/space-object-membership/)]
- `_membership_keys: set[...]`

Methods:
- mutation: `add_space(space, authority_token=None)`, `add_object_membership(membership, authority_token=None)`, `remove_object_membership(membership, authority_token=None)`
- guard wiring: `set_mutation_guard(guard)`; `None` detaches it
- queries: `get_space`, `require_space`, `spaces_where_object_exists`, `shared_spaces_ids_for_objects`, `list_objects_in_space`
- serialization: `to_dict`, `from_dict`

Notes:
- `get_space(space_id)` returns `None` for an unknown id; `require_space(space_id)` raises `ValueError`. Mutations that need an existing space (`add_object_membership`) go through `require_space`.
- `from_dict` raises only `TypeError` or `ValueError` on a malformed payload and never keeps references to the payload's containers.
- Each key of `spaces` must equal the id of the space stored under it, at construction as on import (`ValueError` otherwise). At construction, `spaces` must be a mapping of `Space` objects (`TypeError` otherwise).
- Inside a [World](/ometeotl/documentation/class-reference/model/world/world/) the graph is guarded: in authority mode each mutating method needs the authority token, checked before anything else, and `spaces` / `object_memberships` become guarded containers that refuse direct edits. A standalone graph has no guard and behaves as before.
- A deep copy of the graph alone is detached from its world (no guard).
- Membership queries scan every membership; unlike `SpaceRelationGraph` they have no index yet.

Example:

```python
from ometeotl_core.model.spaces import SpaceObjectGraph, SpaceObjectMembership

graph = SpaceObjectGraph()
graph.add_space(space)
graph.add_object_membership(SpaceObjectMembership(
    object_id="actor-1", space_id="zone-1", role="occupies"
))
graph.add_object_membership(SpaceObjectMembership(
    object_id="resource-1", space_id="zone-1", role="stored_in"
))

objects = graph.list_objects_in_space("zone-1")
actor_spaces = graph.spaces_where_object_exists("actor-1")
shared = graph.shared_spaces_ids_for_objects(["actor-1", "resource-1"])
```

See also:
- [SpaceRelationGraph](/ometeotl/documentation/class-reference/model/space-relations/space-relation-graph/)
