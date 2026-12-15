---
title: "WorldHistory"
---

Source:
- [src/ometeotl_core/model/history.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/history.py)

Local role:
The clock of a [World](/ometeotl/documentation/class-reference/model/world/world/) and the [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)s of the steps applied to it, kept in `world.history`.

Big-picture role:
Makes irreversible time (A-2) and the certain past (A-8) explicit (F-39). The clock counts the steps of the objective transition (F-38); how long a step lasts is an interpretation that stays outside the core (A-21). During a step, the interaction time of the temporal checks is the clock value, so validity windows compared with it are expressed in steps.

Inheritance:
- `TokenGuardedStore` (guarded by the owning world in authority mode)

Read-only properties:
- `clock: int`: the number of the current step, i.e. how many steps were recorded
- `records: tuple[TransitionRecord, ...]`: the retained records, oldest first
- `max_records: Optional[int]`: the bound of the history (`None`: unbounded)
- `dropped_records: int`: how many of the oldest records the bound dropped

Methods:
- `record_step(record, authority_token=None)`: appends the record of the current step (`record.step == clock`, else `ValueError`) and advances the clock by one. It is the only way forward: neither the clock nor the records can be edited directly.
- `set_max_records(max_records, authority_token=None)`: `None` or an `int` of at least 1; the excess is dropped at once and counted.
- `to_dict()` / `from_dict(data)`: `{"clock", "max_records", "dropped_records", "records"}`; `from_dict(None)` is a fresh history.

Invariants (checked at construction and on import, `TypeError` / `ValueError` otherwise):
- the records' steps follow each other and the last one is `clock - 1`;
- every step the clock counted is kept or counted as dropped: `dropped_records + len(records) == clock`, so a missing record cannot pass for a shorter past and a truncation is never silent;
- at most `max_records` records are kept.

Through the world:
- `world.clock`, `world.record_step(record, authority_token=None)`, `world.set_history_limit(max_records, authority_token=None)`.
- In authority mode both changes need the world's authority token, through the world or the store. A deep copy of a world keeps its history, guarded by the copy.
- Known gap: rebinding `world.history = …` is not guarded, like the other world stores.

Import of older files: a world written in schema 1.0 has no `history` and imports with clock 0 and an empty history.

Example:

```python
from ometeotl_core.io import world_from_json, world_to_json
from ometeotl_core.model import (
    Action,
    Actor,
    RecordedAction,
    RejectedAction,
    ResolutionOrigin,
    Space,
    TransitionRecord,
    World,
)

world = World(id="w")
world.add_space(Space(id="depot"))
world.add_object_to_space(Actor(id="alice"), "depot")
world.add_object_to_space(Actor(id="bob"), "depot")


def act(action_id, actor_id):
    return Action(id=action_id, actor_id=actor_id, world_id="w", space_id="depot")


print(world.clock)  # 0
world.record_step(
    TransitionRecord(
        step=world.clock,  # the record is for the current step
        applied=(
            RecordedAction(act("load-a", "alice")),
            RecordedAction(
                act("share-1", "alice"),
                ResolutionOrigin(policy="split-fuel", resolves=["load-b", "load-a"]),
            ),
        ),
        rejected=(
            RejectedAction(
                act("load-b", "bob"), "CONFLICT", "fuel over-consumed", {"with": ["load-a"]}
            ),
        ),
    )
)
print(world.clock)  # 1
record = world.history.records[0]
print([entry.action_id for entry in record.applied])  # ['load-a', 'share-1']
print(record.applied[1].origin.resolves)  # ('load-a', 'load-b')

world.record_step(TransitionRecord(step=world.clock))
world.record_step(TransitionRecord(step=world.clock))
world.set_history_limit(2)
print(world.clock, len(world.history.records), world.history.dropped_records)  # 3 2 1

again = world_from_json(world_to_json(world)).world
print(again == world, again.history.to_dict()["dropped_records"])  # True 1

record.applied[0].action["id"] = "forged"  # TypeError: the past is read-only
```

See also:
- [TransitionRecord](/ometeotl/documentation/class-reference/model/history/transition-record/)
- [World](/ometeotl/documentation/class-reference/model/world/world/)
