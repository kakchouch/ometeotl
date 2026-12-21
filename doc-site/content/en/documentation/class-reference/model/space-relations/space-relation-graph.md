---
title: "SpaceRelationGraph"
---

Source:
- [src/ometeotl_core/model/space_relations.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/space_relations.py)

Local role:
Validated relation graph over spaces.

Big-picture role:
Topology query and validation layer used by [World](/ometeotl/documentation/class-reference/model/world/world/) and by [Sensor](/ometeotl/documentation/class-reference/model/sensor/sensor/) through [Perception](/ometeotl/documentation/class-reference/model/perception/perception/).

Inheritance:
- dataclass, `TokenGuardedStore`

Parameters and fields:
- relations: List[[SpaceRelation](/ometeotl/documentation/class-reference/model/space-relations/space-relation/)] — without duplicates; an observed `GuardedJsonList`, even outside a world
- internal lookup index (`_outgoing`, `_incoming`, `_relation_keys`), excluded from equality and `repr`

Methods:
- mutation: `add_relation(relation, authority_token=None)`, `remove_relation(source_space_id, target_space_id, relation_type, authority_token=None)`
- guard wiring: `set_mutation_guard(guard)`; `None` detaches it
- membership: `has_relation(source_space_id, target_space_id, relation_type) -> bool`
- queries: `relations_from`, `relations_to`, `children_of`, `parents_of`, `neighbors_of`, `intersects_with`
- serialization: `to_dict`, `from_dict`

Notes:
- Queries by source or target use an index and cost O(degree), not O(relations).
- `has_relation` is the public existence check. Symmetric relation types (`adjacent_to`, `intersects_with`) match in either direction, since they are stored in canonical form.
- `relations` stays a public list, observed even outside a world: any direct edit (`append`, `relations[0] = …`, `sort`, `clear`…), one that keeps the length included, marks the index stale, and the next query rebuilds it. Assigning a new list wraps it too, and every copy (deep, shallow or unpickled) observes its own list, so an edit through the copy never leaves the original, or the copy, answering from a stale index. A query never edits the list: it is not reordered, and `to_dict()` sorts the relations by key, so the export stays canonical whatever the list order.
- Containment cannot loop: a relation of a transitive antisymmetric type (`contains_space`) that would close a cycle (A contains B, B contains C, C contains A) raises `ValueError`, since every space of the cycle would contain itself. `add_relation` checks it with a search run from both ends, which stops as soon as one side runs out, through the graph's index; a whole set (the constructor, `from_dict`, an action's effects, the transition) is checked in one linear pass by `relations_on_cycles(keys)`, which returns the relations on a cycle, sorted by key (a relation is on a cycle when its two spaces share a strongly connected component). Chains of 20,000 relations are checked in a fraction of a second.
- Inside a [World](/ometeotl/documentation/class-reference/model/world/world/) the graph is guarded: in authority mode `add_relation` / `remove_relation` need the authority token, checked before anything else, and `relations` refuses direct edits. A standalone graph has no guard.
- A deep copy or a pickle of the graph alone is detached from its world (no guard). `copy.copy` keeps the guard and the relations but gives the copy its own `relations` list: it feeds an index, which belongs to one graph.
- `SpaceRelationGraph(relations=[...])` enforces the same rules as `add_relation` (unknown type, self-relation on a non-reflexive type, antisymmetry), through one shared check, and raises the same `ValueError`. That check is the module function `checked_space_relation(relation, known_keys, successors=None, predecessors=None, *, cycles=True) -> SpaceRelation` (the relation in canonical form, or `ValueError`), with `space_relation_key(relation)` for the `(source, target, type)` key. A caller with an index passes its `successors` / `predecessors` (otherwise one is built from `known_keys`); a caller that checks a set passes `cycles=False` and calls `relations_on_cycles` on the set. `RelationKeyIndex(keys)` (`add`, `discard`, `successors`, `predecessors`) keeps such an index current for a caller that checks relations one by one, such as the projection; the objective transition and the projection apply the same function to the relations an action adds (AM-7). A duplicate keeps its first occurrence in both paths, so building a graph from a list or relation by relation gives the same `to_dict()`.

Example:

```python
from ometeotl_core.model.space_relations import SpaceRelationGraph, SpaceRelation

graph = SpaceRelationGraph()
graph.add_relation(SpaceRelation(
    source_space_id="zone-1", target_space_id="zone-2", relation_type="adjacent_to"
))
graph.add_relation(SpaceRelation(
    source_space_id="zone-2", target_space_id="zone-3", relation_type="adjacent_to"
))

neighbors = graph.neighbors_of("zone-1")      # ["zone-2"]
assert graph.has_relation("zone-2", "zone-1", "adjacent_to")  # symmetric
children = graph.children_of("zone-1")        # directed children
data = graph.to_dict()
```

See also:
- [SpaceObjectGraph](/ometeotl/documentation/class-reference/model/spaces/space-object-graph/)
