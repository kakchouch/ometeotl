---
title: "World"
---

Source:
- [src/ometeotl_core/model/world.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/world.py)

Local role:
Root simulation container and orchestration hub.

Big-picture role:
Aggregates [SpaceObjectGraph](/ometeotl/documentation/class-reference/model/spaces/space-object-graph/), [SpaceRelationGraph](/ometeotl/documentation/class-reference/model/space-relations/space-relation-graph/), and [WorldModelRegistry](/ometeotl/documentation/class-reference/model/registry/world-model-registry/), while enabling authority mode used by [AuthorityCommandHandler](/ometeotl/documentation/class-reference/generic/authority-command-handler/).

Inheritance:
- [Space](/ometeotl/documentation/class-reference/model/spaces/space/)
- [GenericObject](/ometeotl/documentation/class-reference/model/objects/generic-object/)
- [ModelObject](/ometeotl/documentation/class-reference/model/base/model-object/)

Parameters and fields:
- `object_type: str = "world"`
- `is_root_world: bool`
- space_object_graph: [SpaceObjectGraph](/ometeotl/documentation/class-reference/model/spaces/space-object-graph/)
- space_relation_graph: [SpaceRelationGraph](/ometeotl/documentation/class-reference/model/space-relations/space-relation-graph/)
- model_registry: [WorldModelRegistry](/ometeotl/documentation/class-reference/model/registry/world-model-registry/)
- history: [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/), the clock and the records of the applied steps (F-39)

Methods:
- authority mode: `enable_authority_mode(token)`, `disable_authority_mode(authority_token=None)`
- topology operations: `add_space`, `add_space_relation`, `place_object`, `get_space`
- combined operation: `add_object_to_space(obj, space_id, role="occupies")`
- abstract-space helper: `is_space_abstract`
- registry operations: `register_object`, `unregister_object`
- writes of the objective transition (F-38): `set_resource_quantity(resource_id, quantity, authority_token=None)` (a registered `Resource`, a finite quantity of at least 0), `update_context(updates, authority_token=None)` (plain JSON, copied), `set_object_state(object_id, updates, authority_token=None)` (sets top-level keys of the `state` of the object `state_owner(object_id)` returns: the world itself for its own id, else a registered object, else a sub-space; plain JSON, copied, checked in full before the first key is written; never deletes a key), `set_component_link(composite_id, component_id, linked, authority_token=None)` (adds or removes a component link: an addition is between two registered actors, to a `composite` one, and never closes a cycle through the `component` relations of the registered objects; a removal only needs the composite to be a registered actor; adding a link already there or removing one that is not changes nothing; an emptied relation is deleted; `ValueError` on a rule it breaks), `check_authority_token(authority_token)` (raises `PermissionError` unless the token may mutate the world now). In authority mode they need the token; they are the only way to change a resource's quantity, an object's state, an actor's component links or the world's context then, since the objects' own containers refuse direct edits.
- clock and history (F-39): `clock` (read-only), `record_step(record, authority_token=None)` (appends the record of the current step and advances the clock by one), `set_history_limit(max_records, authority_token=None)`
- serialization: `to_dict`, `from_dict`

Authority mode:
- `enable_authority_mode(token)` makes every mutating world API require `authority_token=token`. Objects owned by the world (its sub-spaces and registered objects) refuse direct edits of their `attributes`, `state`, `relations`… with `PermissionError`.
- `disable_authority_mode(authority_token)` needs the same token while authority mode is on; a wrong or missing token raises `PermissionError`. Otherwise any holder of the world could drop the boundary and then mutate it freely. On a world that is not in authority mode the call is a no-op and needs no token.
- Tokens are compared in constant time.
- The two graphs are guarded too. `space_object_graph.add_space`, `add_object_membership`, `remove_object_membership` and `space_relation_graph.add_relation`, `remove_relation` take `authority_token`; a direct edit of `spaces`, `object_memberships` or `relations` (`append`, `pop`, `[...] = …`) raises `PermissionError`. Queries are unaffected.
- The history is guarded too: `record_step` and `set_history_limit` need the token, through the world or `world.history`.
- Known gap: rebinding an attribute (`world.space_object_graph = …`, `world.history = …`) is not guarded.

Notes:
- `is_space_abstract(space_id)` is a convenience query over registered spaces and returns `False` for unknown space ids.
- `add_object_to_space` registers and places the object as one step: an unknown sub-space is refused before anything is registered.
- `unregister_object` releases the object's mutation guard, so a removed object no longer references the world and can be edited again. An object that is also one of the world's sub-spaces stays guarded.
- The export carries a `history` block (`clock`, `max_records`, `dropped_records`, `records`). A world written in schema 1.0 has none and imports with clock 0 and an empty history.
- A deep copy of a world-owned object, of the registry or of one graph does not carry the world with it: the copy is detached and editable. A deep copy of the whole world keeps its graphs guarded by the copied world.
- A world can be pickled. The unpickled world guards its registry, graphs and objects again, and is independent of the original. A world in authority mode refuses to be pickled (`TypeError`): the pickle would carry its authority token. Disable authority mode first, or export the world (`world_to_json`). An object, the registry or a graph pickled alone leaves the world behind.
- `==` compares content: fields, sub-spaces, placements, space relations, registered objects and the history. The authority state (`_authority_mode_enabled`, `_authority_token`) is runtime access control, not exported and left out of equality, so a world read back with `world_from_json` / `world_from_yaml` equals the original, in authority mode or not.

Example:

```python
from ometeotl_core.model.world import World
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.actors import Actor

world = World(id="world-1", is_root_world=True)

space = Space(id="zone-1", kind="physical")
world.add_space(space)

actor = Actor(id="actor-1")
world.place_object(actor.id, space.id)
world.register_object(actor)

data = world.to_dict()
world2 = World.from_dict(data)
```

See also:
- [Sensor](/ometeotl/documentation/class-reference/model/sensor/sensor/)
