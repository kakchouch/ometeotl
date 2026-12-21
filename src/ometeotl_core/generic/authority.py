"""Authoritative command boundary for server-owned world mutation.

This module implements a minimal, explicit mutation gateway that can be used
by a server process to apply allowlisted commands while clients remain unable
to mutate ``World`` directly when authority mode is enabled.
"""

from __future__ import annotations

import secrets
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Optional, Sequence

from ometeotl_core.model.actions import Action
from ometeotl_core.model.base import (
    JsonMap,
    ModelObject,
    ObjectId,
    _canonical_json_map,
    _dict_from_data,
    _require_non_empty,
    _require_payload_strings,
    _str_from_data,
)
from ometeotl_core.model.registry import reconstruct_model_object
from ometeotl_core.model.space_relations import SpaceRelation
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.transition import DefaultTransitionTool, TransitionTool
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    LEVEL_RECOMMENDED,
    MODE_WARN_ONLY,
    PROFILE_OBSERVE_ONLY,
    AdmissibilityValidator,
    CompletenessValidator,
    EpistemicValidator,
    SpatialValidator,
    StructuralValidator,
    SyntacticValidator,
    TemporalValidator,
    ValidationContext,
    ValidationIssue,
    ValidationPipeline,
    ValidationResult,
    build_stage_modes,
    check_payload_shape,
)

ObjectFactory = Callable[[Mapping[str, Any]], ModelObject]
CommandHandler = Callable[["CommandEnvelope", World, str], JsonMap]

# What a malformed command payload can raise while it is validated or turned
# into model objects. A command is third-party data: every one of these means
# "reject the command", never "crash the authority".
_MALFORMED_PAYLOAD_ERRORS = (
    AttributeError,
    LookupError,
    RecursionError,
    TypeError,
    ValueError,
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CommandEnvelope:
    """Canonical command payload accepted by the authority boundary."""

    command_id: str
    actor_id: ObjectId
    command_type: str
    payload: JsonMap = field(default_factory=dict)
    sequence: int = 0
    issued_at: str = field(default_factory=_utc_now_iso)

    def __post_init__(self) -> None:
        """The string rule of ``from_dict``, so an export always re-imports."""
        _require_payload_strings(
            self, ("command_id", "actor_id", "command_type"), ("issued_at",)
        )

    def to_dict(self) -> JsonMap:
        """Canonical serialization for transport and logs."""
        return {
            "command_id": self.command_id,
            "actor_id": self.actor_id,
            "command_type": self.command_type,
            "payload": _canonical_json_map(self.payload),
            "sequence": self.sequence,
            "issued_at": self.issued_at,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CommandEnvelope":
        """Build a command envelope from mapping data."""
        command_id = _str_from_data(data, "command_id", "")
        actor_id = _str_from_data(data, "actor_id", "")
        command_type = _str_from_data(data, "command_type", "")
        _require_non_empty(command_id, "Command id cannot be empty")
        _require_non_empty(actor_id, "Actor id cannot be empty")
        _require_non_empty(command_type, "Command type cannot be empty")
        sequence_raw = data.get("sequence", 0)
        try:
            sequence = int(sequence_raw) if sequence_raw is not None else 0
        except (TypeError, ValueError) as exc:
            raise ValueError("Command sequence must be a valid integer") from exc
        if sequence < 0:
            raise ValueError("Command sequence cannot be negative")
        return cls(
            command_id=command_id,
            actor_id=actor_id,
            command_type=command_type,
            payload=_dict_from_data(data, "payload"),
            sequence=sequence,
            issued_at=_str_from_data(data, "issued_at", _utc_now_iso()),
        )


@dataclass(frozen=True)
class CommandResult:
    """Result of command processing at the authority boundary."""

    accepted: bool
    reason: str = ""
    applied: Optional[JsonMap] = None
    validation: JsonMap = field(default_factory=dict)


@dataclass(frozen=True)
class AuditEntry:
    """Immutable audit record for accepted/rejected commands."""

    command_id: str
    actor_id: ObjectId
    command_type: str
    sequence: int
    accepted: bool
    reason: str
    validation_summary: JsonMap = field(default_factory=dict)
    logged_at: str = field(default_factory=_utc_now_iso)


class AuthorityCommandHandler:
    """Single mutation path for authoritative world updates.

    The handler enforces minimal structural checks and an allowlist of command
    types. Structural commands do not check domain admissibility; the
    ``apply_transition`` command runs the objective transition (F-38), which
    checks admissibility, detects conflicts and applies a step atomically,
    under the handler's lock and token. A step holds the joint actions of
    every actor, so by default only the system actor closes one, and may close
    an empty one (time passes). With ``allow_actor_steps=True`` (turn-based
    play) an actor may also close a step, with its own actions only and at
    least one of them. The world's history grows by one record per step:
    ``history_limit`` bounds it (the dropped records are counted, never
    silent).

        Validation policy options:
        - ``validation_policy_profile`` controls default stage strictness.
            ``observe_only`` is non-blocking by default,
            ``enforce_structure`` hardens schema-oriented stages, and
            ``enforce_domain`` hardens both schema and domain stages.
        - ``validation_stage_mode_overrides`` can override individual stage modes
            (``strict``, ``lenient``, ``warn_only``).
        - ``validation_block_on_error`` rejects commands when effective validation
            result is invalid.
    """

    SYSTEM_ACTOR_ID = "system"

    def __init__(
        self,
        world: World,
        allowed_command_types: Optional[Sequence[str]] = None,
        custom_command_handlers: Optional[Mapping[str, CommandHandler]] = None,
        object_factories: Optional[Mapping[str, ObjectFactory]] = None,
        audit_log_maxlen: int = 1000,
        processed_ids_maxlen: int = 10000,
        sequence_tracker_max_actors: Optional[int] = 1000,
        sequence_history_max_actors: Optional[int] = None,
        validation_soft_gate: bool = True,
        validation_policy_profile: str = PROFILE_OBSERVE_ONLY,
        validation_stage_mode_overrides: Optional[Mapping[str, str]] = None,
        validation_block_on_error: bool = False,
        validation_completeness_level: str = LEVEL_RECOMMENDED,
        transition_tool: Optional[TransitionTool] = None,
        history_limit: Optional[int] = None,
        allow_actor_steps: bool = False,
    ) -> None:
        if audit_log_maxlen <= 0:
            raise ValueError("audit_log_maxlen must be greater than 0")
        if processed_ids_maxlen <= 0:
            raise ValueError("processed_ids_maxlen must be greater than 0")
        if sequence_tracker_max_actors is not None and sequence_tracker_max_actors <= 0:
            raise ValueError("sequence_tracker_max_actors must be greater than 0")
        if sequence_history_max_actors is not None and sequence_history_max_actors <= 0:
            raise ValueError("sequence_history_max_actors must be greater than 0")

        resolved_sequence_history_max_actors = (
            sequence_history_max_actors
            if sequence_history_max_actors is not None
            else processed_ids_maxlen
        )
        if (
            sequence_tracker_max_actors is not None
            and sequence_tracker_max_actors > resolved_sequence_history_max_actors
        ):
            raise ValueError(
                "sequence_tracker_max_actors cannot exceed "
                "sequence_history_max_actors"
            )

        if transition_tool is not None and not isinstance(
            transition_tool, TransitionTool
        ):
            raise TypeError(
                "transition_tool must be a TransitionTool, "
                f"got {type(transition_tool).__name__}"
            )
        self._transition_tool: TransitionTool = (
            transition_tool if transition_tool is not None else DefaultTransitionTool()
        )
        if type(allow_actor_steps) is not bool:
            raise TypeError(
                "allow_actor_steps must be a boolean, "
                f"got {type(allow_actor_steps).__name__}"
            )
        # Whether an actor other than the system may close a step: one that
        # can would keep every other actor's actions out of it.
        self._allow_actor_steps = allow_actor_steps

        self.world = world
        self._authority_token = secrets.token_hex(32)
        self._command_handlers: dict[str, CommandHandler] = {
            "add_space": self._handle_add_space,
            "add_space_relation": self._handle_add_space_relation,
            "place_object": self._handle_place_object,
            "register_object": self._handle_register_object,
            "unregister_object": self._handle_unregister_object,
            "apply_transition": self._handle_apply_transition,
        }
        if custom_command_handlers:
            self._command_handlers.update(custom_command_handlers)
        self.allowed_command_types = tuple(
            allowed_command_types
            if allowed_command_types is not None
            else tuple(self._command_handlers.keys())
        )
        unsupported_allowed_types = [
            command_type
            for command_type in self.allowed_command_types
            if command_type not in self._command_handlers
        ]
        if unsupported_allowed_types:
            unsupported = ", ".join(sorted(unsupported_allowed_types))
            raise ValueError(
                "Allowed command type has no registered handler: " f"{unsupported}"
            )
        self._object_factories: dict[str, ObjectFactory] = {
            str(type_name).lower(): factory
            for type_name, factory in (object_factories or {}).items()
        }
        self._audit_log: deque[AuditEntry] = deque(maxlen=audit_log_maxlen)
        self._processed_ids_maxlen = processed_ids_maxlen
        self._sequence_tracker_max_actors = sequence_tracker_max_actors
        self._sequence_history_max_actors = resolved_sequence_history_max_actors
        self._processed_command_ids: set[str] = set()
        self._processed_command_order: deque[str] = deque()
        # First-come tracker: existing actors keep their sequence slot.
        self._last_sequence_by_actor: dict[ObjectId, int] = {}
        self._retired_sequence_by_actor: OrderedDict[ObjectId, int] = OrderedDict()
        self._active_tracked_actor_ids: set[ObjectId] = set()
        # Reentrant: a custom command handler runs while the lock is held, and
        # reading ``audit_log`` (or calling ``close``) from it must not
        # deadlock the authority. A nested ``submit`` is refused instead; see
        # ``_in_command``.
        self._lock = threading.RLock()
        self._in_command = False
        self._closed = False
        self._validation_soft_gate = bool(validation_soft_gate)
        self._validation_stage_modes = build_stage_modes(
            policy_profile=validation_policy_profile,
            stage_mode_overrides=validation_stage_mode_overrides,
        )
        self._validation_block_on_error = bool(validation_block_on_error)
        self._validation_completeness_level = str(
            validation_completeness_level or LEVEL_RECOMMENDED
        )
        self._validation_pipeline: Optional[ValidationPipeline] = None
        if self._validation_soft_gate:
            self._validation_pipeline = ValidationPipeline(
                validators=[
                    SyntacticValidator(),
                    StructuralValidator(),
                    CompletenessValidator(),
                    TemporalValidator(),
                    SpatialValidator(),
                    AdmissibilityValidator(),
                    EpistemicValidator(),
                ]
            )
        # Lock activation is the final init step to avoid partial-init lock side effects.
        self.world.enable_authority_mode(self._authority_token)
        if history_limit is not None:
            # A world driven step by step keeps every record unless bounded;
            # the records dropped are counted in the export (F-39).
            try:
                self.world.set_history_limit(
                    history_limit, authority_token=self._authority_token
                )
            except (TypeError, ValueError):
                self.world.disable_authority_mode(self._authority_token)
                raise

    @property
    def audit_log(self) -> list[AuditEntry]:
        """Read-only copy of audit entries."""
        with self._lock:
            return list(self._audit_log)

    def close(self) -> None:
        """Release authority lock on the world."""
        with self._lock:
            if self._closed:
                return
            self.world.disable_authority_mode(self._authority_token)
            self._closed = True

    def submit(self, command: CommandEnvelope) -> CommandResult:
        """Validate minimal structure and apply an allowlisted command.

        A command handler that calls ``submit`` gets the nested command
        rejected: running it in the middle of the enclosing command would
        commit it, sequence and audit it before the command that caused it,
        whatever that command's outcome. A handler already receives the world
        and the authority token, so it can apply composite changes directly.
        """
        with self._lock:
            if self._in_command:
                return self._reject(
                    command, "Nested submit from inside a command handler"
                )
            self._in_command = True
            try:
                return self._submit_locked(command)
            finally:
                self._in_command = False

    def _submit_locked(self, command: CommandEnvelope) -> CommandResult:
        """Run one command; the caller holds the lock."""
        if self._closed:
            return self._reject(command, "Command handler is closed")

        duplicate = command.command_id in self._processed_command_ids
        if duplicate:
            return self._reject(command, "Duplicate command id")

        if command.command_type not in self.allowed_command_types:
            return self._reject(command, "Command type is not allowlisted")

        if (
            command.command_type == "apply_transition"
            and command.actor_id != self.SYSTEM_ACTOR_ID
            and not self._allow_actor_steps
        ):
            return self._reject(
                command,
                "Only the system actor may apply a transition "
                "(allow_actor_steps is off)",
            )

        if not self._actor_exists(command.actor_id):
            return self._reject(
                command,
                "Actor id is unknown to this world registry",
            )

        if not self._is_sequence_valid(command.actor_id, command.sequence):
            return self._reject(
                command,
                "Command sequence is not strictly increasing",
            )

        if not self._has_sequence_capacity(command.actor_id):
            return self._reject(
                command,
                "Sequence tracker capacity reached for new actor",
            )

        # Nothing below may raise on a hostile payload: an exception here
        # would take the authority down instead of rejecting one command.
        try:
            check_payload_shape(command.payload)
            validation_payload = self._validation_payload_for_command(command)
            validation_result = self._run_soft_validation(command, validation_payload)
            validation_export = self._serialize_validation_result(validation_result)
        except _MALFORMED_PAYLOAD_ERRORS as exc:
            return self._reject(command, f"Invalid command payload: {exc}")
        if self._validation_block_on_error and not validation_result.valid:
            return self._reject(
                command,
                "Validation policy rejected command",
                validation_summary=validation_export["summary"],
            )

        try:
            applied = self._apply_command(command)
        except _MALFORMED_PAYLOAD_ERRORS as exc:
            return self._reject(command, f"Invalid command payload: {exc}")

        self._mark_processed(command.command_id)
        self._set_last_sequence(command.actor_id, command.sequence)
        self._append_audit(
            AuditEntry(
                command_id=command.command_id,
                actor_id=command.actor_id,
                command_type=command.command_type,
                sequence=command.sequence,
                accepted=True,
                reason="accepted",
                validation_summary=validation_export["summary"],
            )
        )
        return CommandResult(
            accepted=True,
            applied=applied,
            validation=validation_export,
        )

    def _reject(
        self,
        command: CommandEnvelope,
        reason: str,
        validation_summary: Optional[JsonMap] = None,
    ) -> CommandResult:
        self._append_audit(
            AuditEntry(
                command_id=command.command_id,
                actor_id=command.actor_id,
                command_type=command.command_type,
                sequence=command.sequence,
                accepted=False,
                reason=reason,
                validation_summary=dict(validation_summary or {}),
            )
        )
        validation_payload: JsonMap = {}
        if validation_summary:
            validation_payload = {"summary": dict(validation_summary)}
        return CommandResult(
            accepted=False,
            reason=reason,
            validation=validation_payload,
        )

    def _validation_payload_for_command(self, command: CommandEnvelope) -> Any:
        payload = command.payload
        if command.command_type == "add_space":
            return payload.get("space")
        if command.command_type == "register_object":
            return payload.get("object")
        if command.command_type == "place_object":
            return {
                "actor_id": str(payload.get("object_id") or ""),
                "space_id": str(payload.get("space_id") or ""),
            }
        return None

    def _run_soft_validation(
        self,
        command: CommandEnvelope,
        payload: Any,
    ) -> ValidationResult:
        if not self._validation_soft_gate or self._validation_pipeline is None:
            return ValidationResult(
                stage="authority.soft_gate",
                policy_mode=MODE_WARN_ONLY,
            )

        if payload is None:
            return ValidationResult(
                issues=[
                    ValidationIssue(
                        code="VAL-NO-TARGET",
                        severity="warning",
                        message=(
                            "No validation payload target for this command type; "
                            "soft-gate checks skipped"
                        ),
                        object_id=command.command_id,
                        context={"command_type": command.command_type},
                    )
                ],
                stage="authority.soft_gate",
                policy_mode=MODE_WARN_ONLY,
            )

        validation_context = ValidationContext.for_world(
            self.world,
            stage="authority.soft_gate",
            policy_mode=MODE_WARN_ONLY,
            actor_id=command.actor_id,
            interaction_time=command.issued_at,
            format="auto",
            completeness_level=self._validation_completeness_level,
        )
        return self._validation_pipeline.validate(
            payload,
            mode=MODE_WARN_ONLY,
            context=validation_context,
            stage_modes=self._validation_stage_modes,
            raise_on_error=False,
        )

    def _serialize_validation_result(self, result: ValidationResult) -> JsonMap:
        serialized_issues = [
            {
                "code": issue.code,
                "severity": issue.severity,
                "message": issue.message,
                "object_id": issue.object_id,
                "path": issue.path,
                "suggestion": issue.suggestion,
                "context": dict(issue.context),
            }
            for issue in result.issues
        ]
        return {
            "stage": result.stage,
            "policy_mode": result.policy_mode,
            "summary": result.summary,
            "issues": serialized_issues,
        }

    def _actor_exists(self, actor_id: ObjectId) -> bool:
        if actor_id == self.SYSTEM_ACTOR_ID:
            return True
        return self.world.model_registry.exists(actor_id)

    def _is_sequence_valid(self, actor_id: ObjectId, sequence: int) -> bool:
        last_active_sequence = self._last_sequence_by_actor.get(actor_id, -1)
        last_retired_sequence = self._retired_sequence_by_actor.get(actor_id, -1)
        return sequence > max(last_active_sequence, last_retired_sequence)

    def _has_sequence_capacity(self, actor_id: ObjectId) -> bool:
        if actor_id == self.SYSTEM_ACTOR_ID:
            return True
        if actor_id in self._active_tracked_actor_ids:
            return True

        limit = self._sequence_tracker_max_actors
        if limit is not None and len(self._active_tracked_actor_ids) >= limit:
            return False

        if actor_id in self._last_sequence_by_actor:
            return True
        if actor_id in self._retired_sequence_by_actor:
            return True

        return self._sequence_entry_count() < self._sequence_history_max_actors

    def _mark_processed(self, command_id: str) -> None:
        self._processed_command_ids.add(command_id)
        self._processed_command_order.append(command_id)
        while len(self._processed_command_order) > self._processed_ids_maxlen:
            expired_command_id = self._processed_command_order.popleft()
            self._processed_command_ids.discard(expired_command_id)

    def _set_last_sequence(self, actor_id: ObjectId, sequence: int) -> None:
        self._retired_sequence_by_actor.pop(actor_id, None)
        if actor_id in self._last_sequence_by_actor:
            self._last_sequence_by_actor[actor_id] = sequence
            if actor_id != self.SYSTEM_ACTOR_ID:
                self._active_tracked_actor_ids.add(actor_id)
            return
        self._last_sequence_by_actor[actor_id] = sequence
        if actor_id != self.SYSTEM_ACTOR_ID:
            self._active_tracked_actor_ids.add(actor_id)

    def _sequence_entry_count(self) -> int:
        return len(self._last_sequence_by_actor) + len(self._retired_sequence_by_actor)

    def _remember_retired_sequence(self, actor_id: ObjectId, sequence: int) -> None:
        self._retired_sequence_by_actor.pop(actor_id, None)
        self._retired_sequence_by_actor[actor_id] = sequence
        while self._sequence_entry_count() > self._sequence_history_max_actors:
            self._retired_sequence_by_actor.popitem(last=False)

    def _append_audit(self, entry: AuditEntry) -> None:
        self._audit_log.append(entry)

    def _apply_command(self, command: CommandEnvelope) -> JsonMap:
        command_handler = self._command_handlers.get(command.command_type)
        if command_handler is None:
            raise ValueError(f"Unsupported command type: {command.command_type}")
        return command_handler(command, self.world, self._authority_token)

    def _handle_add_space(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        payload = self._require_payload_fields(command.payload, ("space",))
        space = self._reconstruct_registered_object(payload["space"])
        if not isinstance(space, Space):
            raise ValueError(
                "Payload does not describe a Space " f"(got {type(space).__name__})"
            )
        world.add_space(space, authority_token=authority_token)
        return {"space_id": space.id}

    def _handle_add_space_relation(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        payload = self._require_payload_fields(command.payload, ("relation",))
        relation = SpaceRelation.from_dict(payload["relation"])
        world.add_space_relation(relation, authority_token=authority_token)
        return {
            "source_space_id": relation.source_space_id,
            "target_space_id": relation.target_space_id,
            "relation_type": relation.relation_type,
        }

    def _handle_place_object(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        payload = self._require_payload_fields(
            command.payload,
            ("object_id", "space_id"),
        )
        role = str(payload.get("role") or "occupies")
        world.place_object(
            object_id=str(payload["object_id"]),
            space_id=str(payload["space_id"]),
            role=role,
            authority_token=authority_token,
        )
        return {
            "object_id": str(payload["object_id"]),
            "space_id": str(payload["space_id"]),
            "role": role,
        }

    def _handle_register_object(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        payload = self._require_payload_fields(command.payload, ("object",))
        obj = self._reconstruct_registered_object(payload["object"])
        world.register_object(obj, authority_token=authority_token)
        return {"object_id": obj.id}

    def _reconstruct_registered_object(
        self, raw_object: Mapping[str, Any]
    ) -> ModelObject:
        return reconstruct_model_object(raw_object, self._object_factories)

    def _handle_unregister_object(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        payload = self._require_payload_fields(command.payload, ("object_id",))
        object_id = str(payload["object_id"])
        last_sequence = self._last_sequence_by_actor.pop(object_id, None)
        if last_sequence is not None:
            self._remember_retired_sequence(object_id, last_sequence)
        world.unregister_object(object_id, authority_token=authority_token)
        self._active_tracked_actor_ids.discard(object_id)
        return {"object_id": object_id}

    def _handle_apply_transition(
        self,
        command: CommandEnvelope,
        world: World,
        authority_token: str,
    ) -> JsonMap:
        """Apply one step of joint actions (F-38); the result says what happened.

        The command is accepted once processed, whether the step was applied
        or not: a step that fails leaves the world unchanged and its result
        (``applied: false``, ``failure``) says why.
        """
        payload = self._require_payload_fields(command.payload, ("actions",))
        raw_actions = payload["actions"]
        if not isinstance(raw_actions, list):
            raise TypeError(
                "Payload field 'actions' must be a list of action payloads, "
                f"got {type(raw_actions).__name__}"
            )
        actions = [Action.from_dict(raw_action) for raw_action in raw_actions]
        if command.actor_id != self.SYSTEM_ACTOR_ID:
            # Reached only with allow_actor_steps: an actor's step is a move
            # of its own. An empty one would only advance the clock and add a
            # record, which is the system's decision (time passes).
            if not actions:
                raise ValueError(
                    f"Actor {command.actor_id!r} must submit at least one action "
                    "to close a step"
                )
            foreign = sorted(
                action.id for action in actions if action.actor_id != command.actor_id
            )
            if foreign:
                raise ValueError(
                    f"Actor {command.actor_id!r} may only submit its own actions; "
                    f"not {foreign}"
                )
        result = self._transition_tool.apply(
            world, actions, authority_token=authority_token
        )
        return result.to_dict()

    @staticmethod
    def _require_payload_fields(
        payload: Mapping[str, Any],
        fields: Sequence[str],
    ) -> JsonMap:
        missing = [
            field_name for field_name in fields if payload.get(field_name) is None
        ]
        if missing:
            missing_str = ", ".join(sorted(missing))
            raise ValueError(f"Missing required payload field(s): {missing_str}")
        return dict(payload)
