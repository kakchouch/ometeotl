---
title: "TransitionRecord"
---

Source:
- [src/ometeotl_core/model/history.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/history.py)

Local role:
What one step of the objective transition did: the actions it applied and the ones it rejected, with why.

Big-picture role:
The unit of a world's [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/) (F-39). The objective transition (PLAN 2.4) builds one per applied step; a step that cannot be applied in full leaves the world unchanged and records nothing.

Inheritance:
- frozen dataclass

Fields:
- `step: int`: the clock value during the step (non-negative `int`, a `bool` is not one)
- `applied: tuple[RecordedAction, ...]`: the applied actions, in the order they were applied
- `rejected: tuple[RejectedAction, ...]`
- `metadata`: plain JSON

An action id appears once in a record (`ValueError` otherwise).

Entry types (frozen dataclasses, `to_dict` / `from_dict`):
- `RecordedAction(action, origin=None)`: `action` is an `Action` or an action payload, stored as the action's canonical payload (a payload the library would refuse is refused). `origin` is `None` for an action its actor declared and a `ResolutionOrigin` for an action a conflict policy added (F-38), so the two are never confused. Properties `action_id`, `is_resolution`; `to_action()` rebuilds an `Action`.
- `RejectedAction(action, code, message, details={})`: the reason is a non-empty `code` and `message`; `details` is plain JSON (no set, object, NaN or infinity).
- `ResolutionOrigin(policy, resolves)`: the name of the policy and the ids of the actions it resolves (at least one, each once, kept sorted).

The past is certain (A-8):
- Records are frozen down to their payloads: `record.applied[0].action["id"] = …` raises `TypeError`. What a record was built from can change afterwards without reaching it, and `to_dict()` returns independent plain dicts and lists.
- A record can be rebuilt from another record's fields (`dataclasses.replace`, a rejected action made from an applied one's payload).
- `copy` / `deepcopy` return the record itself; `pickle` rebuilds an equal one.
- `RecordedAction`, `RejectedAction` and `TransitionRecord` are not hashable (their payloads are mappings); `ResolutionOrigin` is.

`from_dict` raises `TypeError` / `ValueError` only and never aliases its payload; `details` and `metadata` that are not mappings (an empty list included) are refused, not read as empty.

Example: see [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/).

See also:
- [WorldHistory](/ometeotl/documentation/class-reference/model/history/world-history/)
- [Action](/ometeotl/documentation/class-reference/model/actions/action/)
