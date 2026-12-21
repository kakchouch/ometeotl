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
- object_memberships: List[[SpaceObjectMembership](/ometeotl/documentation/class-reference/model/spaces/space-object-membership/)] — an observed `GuardedJsonList`, even outside a world
- internal membership index, excluded from equality and `repr`

Methods:
- mutation: `add_space(space, authority_token=None)`, `add_object_membership(membership, authority_token=None)`, `remove_object_membership(membership, authority_token=None)`
- guard wiring: `set_mutation_guard(guard)`; `None` detaches it
- queries: `get_space`, `require_space`, `has_membership(object_id, space_id, role="occupies") -> bool`, `memberships_of(object_id)`, `memberships_in(space_id)`, `spaces_where_object_exists`, `shared_spaces_ids_for_objects`, `list_objects_in_space`
- serialization: `to_dict`, `from_dict`

Notes:
- `get_space(space_id)` returns `None` for an unknown id; `require_space(space_id)` raises `ValueError`. Mutations that need an existing space (`add_object_membership`) go through `require_space`.
- `from_dict` raises only `TypeError` or `ValueError` on a malformed payload and never keeps references to the payload's containers.
- Each key of `spaces` must equal the id of the space stored under it, at construction as on import (`ValueError` otherwise). At construction, `spaces` must be a mapping of `Space` objects (`TypeError` otherwise).
- Inside a [World](/ometeotl/documentation/class-reference/model/world/world/) the graph is guarded: in authority mode each mutating method needs the authority token, checked before anything else, and `spaces` / `object_memberships` become guarded containers that refuse direct edits. A standalone graph has no guard and behaves as before.
- A deep copy or a pickle of the graph alone is detached from its world (no guard). `copy.copy` keeps the guard and the memberships but gives the copy its own `spaces` and `object_memberships`: they feed an index, which belongs to one graph.
- Membership queries use an index and cost O(memberships of the object or space), not O(memberships). `memberships_of` and `memberships_in` return lists in canonical order.
- `object_memberships` stays a public list, observed even outside a world: any direct edit, one that keeps the length included, marks the index stale, and the next query rebuilds it. Assigning a new list wraps it too, and every copy (deep, shallow or unpickled) observes its own list, so an edit through the copy never leaves the original, or the copy, answering from a stale index. A query never reorders the list; `remove_object_membership` filters it.
- Known limit: a membership is not frozen, so writing one of its fields in place (`membership.space_id = …`) is not seen by the index.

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
