---
title: "AuthorityCommandHandler"
---

Source:
- [src/ometeotl_core/generic/authority.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/generic/authority.py)

Local role:
Single server-side mutation path that validates and applies allowlisted commands.

Big-picture role:
Authority boundary that locks direct mutation on [World](/ometeotl/documentation/class-reference/model/world/world/), enforces sequencing, handles deduplication, and emits [AuditEntry](/ometeotl/documentation/class-reference/generic/audit-entry/) records.

Inheritance:
- standard class

Constructor parameters:
- world: [World](/ometeotl/documentation/class-reference/model/world/world/)
- `allowed_command_types: Optional[Sequence[str]]`
- `custom_command_handlers: Optional[Mapping[str, CommandHandler]]`
- `object_factories: Optional[Mapping[str, ObjectFactory]]`
- `audit_log_maxlen: int`
- `processed_ids_maxlen: int`
- `sequence_tracker_max_actors: Optional[int]`
- `sequence_history_max_actors: Optional[int]`
- `validation_soft_gate: bool`
- `validation_policy_profile: str` (`observe_only`, `enforce_structure`, `enforce_domain`)
- `validation_stage_mode_overrides: Optional[Mapping[str, str]]`
- `validation_block_on_error: bool`
- `validation_completeness_level: str`
- `transition_tool: Optional[TransitionTool]`: runs `apply_transition` (default [DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/))
- `history_limit: Optional[int]`: bounds the world's history (the dropped records are counted in the export); a refused bound raises and leaves the world unlocked
- `allow_actor_steps: bool = False`: whether an actor other than the system may close a step with `apply_transition` (turn-based play). Must be a `bool` (`TypeError` otherwise, and the world stays unlocked)

Methods:
- submit(command: [CommandEnvelope](/ometeotl/documentation/class-reference/generic/command-envelope/)) -> [CommandResult](/ometeotl/documentation/class-reference/generic/command-result/)
- `close() -> None`
- audit_log -> list[[AuditEntry](/ometeotl/documentation/class-reference/generic/audit-entry/)]
- internal validation and handler methods for `add_space`, `add_space_relation`, `place_object`, `register_object`, `unregister_object`, `apply_transition`

`apply_transition` (allowlisted by default):
- Payload `{"actions": [action payloads]}`. It runs the objective transition (F-38) under the handler's lock and token, and answers with the `TransitionResult.to_dict()` in `applied`.
- A step holds the joint actions of every actor, so by default only the system actor (`system`) closes one. Any other actor's command is rejected with the reason `Only the system actor may apply a transition (allow_actor_steps is off)`, before its payload is read; the rejection consumes no sequence number. Otherwise one actor could close steps alone, keep every other actor's actions out of them, and advance the clock and grow the history at will.
- The system actor may close an empty step: time passes, the clock advances and the step is recorded.
- With `allow_actor_steps=True`, an actor may also close a step, with its own actions only and at least one of them: a foreign action, or an empty list, rejects the command.
- A step that fails is still an accepted command: the world is unchanged and the result says why (`applied: false`, `failure`). A malformed payload is a rejected command, never an exception.
- The world's history grows by one record per step; set `history_limit` for a long-running world.

Authority token:
- The handler enables authority mode on its world with a random token (`secrets.token_hex(32)`) that it never exposes.
- `close()` disables authority mode with that token. Nothing else can switch the world back to direct mutation while the handler is open.

Malformed payloads:
- A command payload is third-party data. It must be a plain tree (no self-reference, nesting within `MAX_PAYLOAD_DEPTH`); a payload whose content cannot be read or reconstructed is rejected with `accepted=False` and a reason starting with `Invalid command payload:`. No internal exception escapes `submit`.

Custom command handlers and reentrancy:
- A custom handler is called as `handler(command, world, authority_token)` while the authority lock is held. The lock is reentrant: the handler may read `audit_log` or call `close()` (the session then ends after the current command).
- A `submit` called from inside a handler is **rejected**, not run: the result has `accepted=False` and the reason `Nested submit from inside a command handler`, and the rejection is audited. Running it would commit, sequence and audit the nested command before the command that caused it, whatever that command's outcome. Its command id and sequence are not consumed, so the same command can be submitted once the handler has returned.
- A handler that needs composite changes applies them directly to `world` with `authority_token`.
- Other threads calling `submit` wait for the current command to finish, as before.

Validation behavior:
- Runs a staged validation pipeline before command application when `validation_soft_gate` is enabled.
- Includes syntactic, structural, completeness, temporal, spatial, admissibility, and epistemic validators.
- Exposes structured validation summaries in [CommandResult](/ometeotl/documentation/class-reference/generic/command-result/) and [AuditEntry](/ometeotl/documentation/class-reference/generic/audit-entry/).
- Can reject commands based on validation errors when `validation_block_on_error=True`.

Example:

```python
from ometeotl_core.generic.authority import AuthorityCommandHandler, CommandEnvelope
import datetime

handler = AuthorityCommandHandler(
    world=world,
    allowed_command_types=["add_space", "place_object"],
    validation_policy_profile="enforce_structure",
    validation_soft_gate=True,
)
envelope = CommandEnvelope(
    command_id="cmd-001",
    actor_id="actor-1",
    command_type="add_space",
    payload={"space": space.to_dict()},
    sequence=1,
    issued_at=datetime.datetime.utcnow().isoformat(),
)
result = handler.submit(envelope)
print(result.accepted, result.reason)

for entry in handler.audit_log:
    print(entry.command_id, entry.accepted)

handler.close()
```

See also:
- [RuntimeContext](/ometeotl/documentation/class-reference/generic/runtime-context/)
- [CommandEnvelope](/ometeotl/documentation/class-reference/generic/command-envelope/)
- [CommandResult](/ometeotl/documentation/class-reference/generic/command-result/)
- [Space](/ometeotl/documentation/class-reference/model/spaces/space/)
- [SpaceRelation](/ometeotl/documentation/class-reference/model/space-relations/space-relation/)
