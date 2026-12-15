"""Objective admissibility of an action against the real world (F-37).

Projection reasons about a *perception*. This module asks a different question
of the *real* :class:`~ometeotl_core.model.world.World`: may this action be
performed now? It answers with an :class:`ActionAdmissibilityResult` made of

* the two **coexistence checks** (F-11 temporal, F-12 spatial), run by the
  validators of ``ometeotl_core.validation``, which are reused and not copied;
* one verdict per declared **prerequisite**, given by the
  :class:`PrerequisiteEvaluator` registered for its ``prerequisite_type``.

Every verdict is tri-state: ``True`` (satisfied), ``False`` (not satisfied) or
``None`` (undetermined: the world cannot tell). Nothing is ever reported as
satisfied by default: an unknown prerequisite type, a missing interaction time,
a malformed number and an evaluator that fails are all ``None`` with a
diagnostic. The result is ``True`` only when every check is ``True``.

Evaluation is read-only: the tool writes nothing. It never holds the authority
token, so in authority mode an injected evaluator cannot change the world's
registry or graphs either; the attributes of the objects themselves are not
guarded, and an evaluator must not write to them (P-5: it reads the world).

Presence in a space (the actor's for F-12, a resource's for its prerequisite)
is a membership of the space, whatever its ``validity`` window: like
``SpatialValidator``, this module does not read membership time windows yet.

The mechanism is neutral (P-1, A-23): the core evaluators know a resource
and an actor attribute or tag, nothing about what they mean. Domain rules are
evaluators that a caller registers on its own tool instance (AM-4); there is
no global registry.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Mapping, Optional

from .actions import Action, ActionPrerequisite
from .actors import Actor
from .base import (
    JsonMap,
    _canonical_json_map,
    _deep_plain_copy,
    _finite_float,
    _nested_list_from_data,
    _normalize_optional_bool,
    _require_json_safe,
    _require_mapping_payload,
    _required_field,
    _required_string,
)
from .effects import DEFAULT_MEMBERSHIP_ROLE
from .resources import Resource
from .world import World

if TYPE_CHECKING:
    # Type only: validation imports model, so this is never imported at run time.
    from ometeotl_core.validation.base import ValidationResult

#: Names of the coexistence checks, in the order a result lists them.
CHECK_TEMPORAL = "temporal"
CHECK_SPATIAL = "spatial"
COEXISTENCE_CHECKS: tuple[str, ...] = (CHECK_TEMPORAL, CHECK_SPATIAL)

#: ``prerequisite_type`` of the two evaluators the core provides.
PREREQUISITE_RESOURCE = "resource"
PREREQUISITE_CAPABILITY = "capability"


def _require_text(value: Any, name: str, *, allow_empty: bool = False) -> None:
    """A text field is a ``str`` (``TypeError``), not empty unless allowed."""
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string, got {type(value).__name__}")
    if not value and not allow_empty:
        raise ValueError(f"{name} cannot be empty")


def _details_from_data(payload: Mapping[str, Any], owner: str) -> Mapping[str, Any]:
    """Read ``details`` as strictly as the constructor checks it.

    Absent or null is ``{}``; any other value that is not a mapping is refused,
    never read as "no details". The constructor copies what it receives.
    """
    value = payload.get("details")
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(
            f"{owner}: 'details' must be a mapping, got {type(value).__name__}"
        )
    return value


def _require_index(value: Any, name: str) -> None:
    """A position is a non-negative ``int`` (a ``bool`` is not one)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    if value < 0:
        raise ValueError(f"{name} cannot be negative, got {value}")


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AdmissibilityVerdict:
    """The tri-state verdict of one check, with its diagnostic.

    ``satisfied`` is ``True``, ``False`` or ``None`` (undetermined). ``code`` is
    a stable identifier of the outcome (``RESOURCE-NOT-IN-SPACE``), ``message``
    says it in words and ``details`` carries data worth keeping; it must be
    plain JSON (no set, object, NaN or infinity), so the result always
    exports. A verdict always explains itself: an empty code or message is
    refused.

    This is what a :class:`PrerequisiteEvaluator` returns. A verdict owns its
    ``details`` (copied when built); it is hashable, ``details`` excluded.
    """

    satisfied: Optional[bool]
    code: str
    message: str
    details: JsonMap = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        _normalize_optional_bool(
            self.satisfied, field_name=f"{type(self).__name__}.satisfied"
        )
        _require_text(self.code, f"{type(self).__name__} code")
        _require_text(self.message, f"{type(self).__name__} message")
        if not isinstance(self.details, Mapping):
            raise TypeError(
                f"{type(self).__name__} details must be a mapping, "
                f"got {type(self.details).__name__}"
            )
        details = _deep_plain_copy(dict(self.details), "details")
        # The result is serializable (F-37): refuse what no export can write.
        _require_json_safe(details, f"{type(self).__name__} details")
        object.__setattr__(self, "details", details)

    def to_dict(self) -> JsonMap:
        """Serialize the verdict in canonical form."""
        return {
            "satisfied": self.satisfied,
            "code": self.code,
            "message": self.message,
            "details": _canonical_json_map(self.details),
        }

    @classmethod
    def _verdict_fields(cls, data: Any) -> JsonMap:
        """Read the fields every verdict shares from a payload."""
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        return {
            "satisfied": _normalize_optional_bool(
                _required_field(payload, "satisfied", owner),
                field_name=f"{owner}.satisfied",
            ),
            "code": _required_string(payload, "code", owner),
            "message": _required_string(payload, "message", owner),
            "details": _details_from_data(payload, owner),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AdmissibilityVerdict":
        """Reconstruct a verdict from serialized data.

        ``satisfied`` must be present and a ``bool`` or null: an absent or
        non-boolean value is never read as satisfied.

        Raises:
            TypeError: If the payload or one of its fields has a wrong type.
            ValueError: If a required key is missing or a value is refused.
        """
        return cls(**cls._verdict_fields(data))


@dataclass(frozen=True, kw_only=True)
class CoexistenceCheck(AdmissibilityVerdict):
    """The verdict of one coexistence check (F-11 ``temporal``, F-12 ``spatial``)."""

    check: str

    def __post_init__(self) -> None:
        super().__post_init__()
        _require_text(self.check, "CoexistenceCheck check")
        if self.check not in COEXISTENCE_CHECKS:
            raise ValueError(
                f"Unknown coexistence check {self.check!r}; "
                f"expected one of {list(COEXISTENCE_CHECKS)}"
            )

    def to_dict(self) -> JsonMap:
        """Serialize the check in canonical form."""
        return {"check": self.check, **super().to_dict()}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "CoexistenceCheck":
        """Reconstruct a coexistence check from serialized data."""
        fields = cls._verdict_fields(data)
        return cls(check=_required_string(data, "check", cls.__name__), **fields)


@dataclass(frozen=True, kw_only=True)
class PrerequisiteResult(AdmissibilityVerdict):
    """The verdict of one declared prerequisite, identified by its position.

    ``index`` is the position of the prerequisite in ``Action.prerequisites``
    (declaration order); ``prerequisite_type`` and ``field_name`` repeat what
    it declared, so the result reads on its own.
    """

    index: int
    prerequisite_type: str
    field_name: str

    def __post_init__(self) -> None:
        super().__post_init__()
        _require_index(self.index, "PrerequisiteResult index")
        # What the action declared is reported as it is, even when empty.
        _require_text(
            self.prerequisite_type,
            "PrerequisiteResult prerequisite_type",
            allow_empty=True,
        )
        _require_text(
            self.field_name, "PrerequisiteResult field_name", allow_empty=True
        )

    def to_dict(self) -> JsonMap:
        """Serialize the prerequisite result in canonical form."""
        return {
            "index": self.index,
            "prerequisite_type": self.prerequisite_type,
            "field_name": self.field_name,
            **super().to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PrerequisiteResult":
        """Reconstruct a prerequisite result from serialized data."""
        owner = cls.__name__
        fields = cls._verdict_fields(data)
        return cls(
            index=_required_field(data, "index", owner),
            prerequisite_type=_required_string(data, "prerequisite_type", owner),
            field_name=_required_string(data, "field_name", owner),
            **fields,
        )


@dataclass(frozen=True)
class ActionAdmissibilityResult:
    """Whether an action is admissible in the real world, and why.

    ``coexistence`` always holds the temporal then the spatial check;
    ``prerequisites`` holds one result per declared prerequisite, in
    declaration order. The overall :attr:`admissible` is derived, never
    stored: ``False`` if any check is ``False``, else ``None`` if any is
    ``None``, else ``True``. A result without its two coexistence checks is
    refused, so an empty result can never read as admissible.
    """

    action_id: str
    coexistence: tuple[CoexistenceCheck, ...]
    prerequisites: tuple[PrerequisiteResult, ...] = ()

    def __post_init__(self) -> None:
        _require_text(self.action_id, "ActionAdmissibilityResult action_id")
        object.__setattr__(self, "coexistence", tuple(self.coexistence))
        object.__setattr__(self, "prerequisites", tuple(self.prerequisites))
        for check in self.coexistence:
            if not isinstance(check, CoexistenceCheck):
                raise TypeError(
                    "ActionAdmissibilityResult coexistence entries must be "
                    f"CoexistenceCheck, got {type(check).__name__}"
                )
        for prerequisite in self.prerequisites:
            if not isinstance(prerequisite, PrerequisiteResult):
                raise TypeError(
                    "ActionAdmissibilityResult prerequisites entries must be "
                    f"PrerequisiteResult, got {type(prerequisite).__name__}"
                )
        names = tuple(check.check for check in self.coexistence)
        if names != COEXISTENCE_CHECKS:
            raise ValueError(
                "ActionAdmissibilityResult needs exactly the coexistence checks "
                f"{list(COEXISTENCE_CHECKS)} in that order, got {list(names)}"
            )
        positions = [prerequisite.index for prerequisite in self.prerequisites]
        if positions != list(range(len(positions))):
            raise ValueError(
                "ActionAdmissibilityResult prerequisites must be listed in "
                f"declaration order (indexes 0..n-1), got {positions}"
            )

    @property
    def admissible(self) -> Optional[bool]:
        """``False`` if any check failed, ``None`` if any is undetermined."""
        verdicts = (*self.coexistence, *self.prerequisites)
        if any(verdict.satisfied is False for verdict in verdicts):
            return False
        if any(verdict.satisfied is None for verdict in verdicts):
            return None
        return True

    def to_dict(self) -> JsonMap:
        """Serialize the result in canonical, deterministic form."""
        return {
            "action_id": self.action_id,
            "admissible": self.admissible,
            "coexistence": [check.to_dict() for check in self.coexistence],
            "prerequisites": [
                prerequisite.to_dict() for prerequisite in self.prerequisites
            ],
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ActionAdmissibilityResult":
        """Reconstruct a result from serialized data.

        ``admissible`` is derived from the checks. A payload that states it
        must agree with them: a claim of ``true`` over a failed check is
        refused, not believed.

        Raises:
            TypeError: If the payload or one of its fields has a wrong type.
            ValueError: If a required key is missing, a value is refused or the
                stated ``admissible`` contradicts the checks.
        """
        owner = cls.__name__
        payload = _require_mapping_payload(data)
        result = cls(
            action_id=_required_string(payload, "action_id", owner),
            coexistence=tuple(
                CoexistenceCheck.from_dict(item)
                for item in _nested_list_from_data(payload, "coexistence")
            ),
            prerequisites=tuple(
                PrerequisiteResult.from_dict(item)
                for item in _nested_list_from_data(payload, "prerequisites")
            ),
        )
        if "admissible" in payload:
            stated = _normalize_optional_bool(
                payload["admissible"], field_name=f"{owner}.admissible"
            )
            if stated is not result.admissible:
                raise ValueError(
                    f"{owner}: 'admissible' is {stated!r} but its checks give "
                    f"{result.admissible!r}"
                )
        return result


# ---------------------------------------------------------------------------
# Prerequisite evaluators
# ---------------------------------------------------------------------------


class PrerequisiteEvaluator(ABC):
    """Evaluates the prerequisites of one ``prerequisite_type`` against the world.

    An evaluator is registered on a tool under the type it handles (AM-4). It
    reads the **real** world (P-5) and must not modify it. It receives no
    authority token, which keeps the registry and graphs of a world in
    authority mode out of its reach, but not the attributes of the objects it
    reads: leaving those alone is its contract. It returns a
    :class:`AdmissibilityVerdict`:

    * ``True`` / ``False`` only when the world settles the question;
    * ``None`` (with a diagnostic) when it cannot, for instance because the
      prerequisite carries a value the evaluator cannot read.

    An evaluator that raises is not trusted to have said yes: the tool turns
    the failure into an undetermined verdict.
    """

    @abstractmethod
    def evaluate(
        self,
        prerequisite: ActionPrerequisite,
        action: Action,
        world: World,
    ) -> AdmissibilityVerdict:
        """Evaluate one prerequisite of *action* against *world*."""


def _occupies(world: World, object_id: str, space_id: str) -> bool:
    """Whether *object_id* is present (role ``occupies``) in *space_id*."""
    return any(
        membership.object_id == object_id
        and membership.space_id == space_id
        and membership.role == DEFAULT_MEMBERSHIP_ROLE
        for membership in world.space_object_graph.object_memberships
    )


class ResourcePrerequisiteEvaluator(PrerequisiteEvaluator):
    """Presence and quantity of a resource in the action's space.

    Convention of a ``resource`` prerequisite:

    * ``field_name`` is the id of the resource;
    * ``required_value`` is the minimum quantity, or ``None`` for presence only.

    The resource must be registered in the world as a
    :class:`~ometeotl_core.model.resources.Resource` (``False`` otherwise) and
    be present in ``action.space_id``: a membership with the role ``occupies``,
    the role the effects of F-40 add and remove (``False`` otherwise). With a
    required value, ``Resource.quantity`` must be at least that value.

    A required value or a stored quantity that is no finite number gives
    ``None``: the question cannot be settled, and a comparison is never
    guessed. A ``bool`` is not a number.
    """

    def evaluate(
        self,
        prerequisite: ActionPrerequisite,
        action: Action,
        world: World,
    ) -> AdmissibilityVerdict:
        resource_id = prerequisite.field_name
        space_id = action.space_id
        details: JsonMap = {"resource_id": resource_id, "space_id": space_id}

        resource = world.model_registry.get(resource_id)
        if not isinstance(resource, Resource):
            reason = (
                "is not registered in the world"
                if resource is None
                else f"is registered as {resource.object_type!r}, not as a resource"
            )
            return AdmissibilityVerdict(
                False,
                "RESOURCE-UNKNOWN",
                f"Resource {resource_id!r} {reason}",
                details,
            )
        if not _occupies(world, resource_id, space_id):
            return AdmissibilityVerdict(
                False,
                "RESOURCE-NOT-IN-SPACE",
                f"Resource {resource_id!r} is not present in space {space_id!r}",
                details,
            )

        if prerequisite.required_value is None:
            return AdmissibilityVerdict(
                True,
                "RESOURCE-PRESENT",
                f"Resource {resource_id!r} is present in space {space_id!r}",
                details,
            )
        return _compare_quantity(resource, prerequisite.required_value, details)


def _compare_quantity(
    resource: Resource, required_value: Any, details: JsonMap
) -> AdmissibilityVerdict:
    """Compare the stored quantity of *resource* with a required minimum.

    Either number may be unusable (a ``bool``, a string, NaN...): the verdict is
    then ``None``, never a guess.
    """
    resource_id = resource.id
    try:
        required = _finite_float(required_value, "required_value")
    except (TypeError, ValueError):
        return AdmissibilityVerdict(
            None,
            "RESOURCE-INVALID-REQUIRED-VALUE",
            f"The required quantity of resource {resource_id!r} is not a "
            "finite number; the quantity cannot be compared",
            {**details, "required_value_type": type(required_value).__name__},
        )
    try:
        available = resource.quantity
    except (TypeError, ValueError):
        stored = resource.attributes.get("quantity")
        return AdmissibilityVerdict(
            None,
            "RESOURCE-INVALID-QUANTITY",
            f"The stored quantity of resource {resource_id!r} is not a "
            "finite number; the quantity cannot be compared",
            {**details, "quantity_type": type(stored).__name__},
        )
    details = {**details, "required": required, "available": available}
    if available >= required:
        return AdmissibilityVerdict(
            True,
            "RESOURCE-QUANTITY-OK",
            f"Resource {resource_id!r} has {available} (at least {required} "
            "required)",
            details,
        )
    return AdmissibilityVerdict(
        False,
        "RESOURCE-QUANTITY-INSUFFICIENT",
        f"Resource {resource_id!r} has {available} ({required} required)",
        details,
    )


def _has_tag(actor: Actor, name: str) -> bool:
    """Whether *name* is one of the actor's tags.

    Read from the stored list, not through ``Actor.tags``: a malformed ``tags``
    (a string, say) must not be iterated into one tag per character.
    """
    tags = actor.attributes.get("tags")
    return isinstance(tags, (list, tuple, set, frozenset)) and name in tags


def _same_value(actual: Any, required: Any) -> bool:
    """Equality in which a ``bool`` only equals a ``bool`` (``True`` is not ``1``)."""
    if isinstance(actual, bool) or isinstance(required, bool):
        return type(actual) is type(required) and actual == required
    return bool(actual == required)


class CapabilityPrerequisiteEvaluator(PrerequisiteEvaluator):
    """A capability of the action's actor: one of its tags or attributes.

    Convention of a ``capability`` prerequisite, read on the actor registered
    under ``action.actor_id`` (``False`` if there is none):

    * ``required_value`` is ``None``: ``field_name`` must be one of the actor's
      tags, or the name of an attribute that is ``True``. An attribute that is
      not a boolean is no flag (``"false"`` is not ``False``): the verdict is
      ``None``, and the prerequisite should state a ``required_value``.
    * ``required_value`` is given: the attribute ``field_name`` must exist and
      equal it (a ``bool`` only equals a ``bool``); tags are not read.

    Roles are not read: F-37 names attributes and tags. A domain that gives
    roles a meaning registers its own evaluator.
    """

    def evaluate(
        self,
        prerequisite: ActionPrerequisite,
        action: Action,
        world: World,
    ) -> AdmissibilityVerdict:
        name = prerequisite.field_name
        details: JsonMap = {"actor_id": action.actor_id, "field_name": name}

        actor = world.model_registry.get(action.actor_id)
        if not isinstance(actor, Actor):
            return AdmissibilityVerdict(
                False,
                "CAPABILITY-UNKNOWN-ACTOR",
                f"Actor {action.actor_id!r} is not registered in the world",
                details,
            )
        if prerequisite.required_value is None:
            return _flag_verdict(actor, name, details)
        return _value_verdict(actor, name, prerequisite.required_value, details)


def _flag_verdict(actor: Actor, name: str, details: JsonMap) -> AdmissibilityVerdict:
    """A capability named by a tag or by an attribute that is ``True``."""
    if _has_tag(actor, name):
        return AdmissibilityVerdict(
            True,
            "CAPABILITY-TAG",
            f"Actor {actor.id!r} has the tag {name!r}",
            details,
        )
    flag = actor.attributes.get(name)
    if flag is True:
        return AdmissibilityVerdict(
            True,
            "CAPABILITY-FLAG",
            f"Actor {actor.id!r} has the attribute {name!r} set",
            details,
        )
    if flag is not None and not isinstance(flag, bool):
        return AdmissibilityVerdict(
            None,
            "CAPABILITY-NOT-A-FLAG",
            f"Attribute {name!r} of actor {actor.id!r} is not a boolean flag; "
            "state the required value to compare it",
            {**details, "attribute_type": type(flag).__name__},
        )
    return AdmissibilityVerdict(
        False,
        "CAPABILITY-ABSENT",
        f"Actor {actor.id!r} has neither the tag {name!r} nor a true attribute "
        "of that name",
        details,
    )


def _value_verdict(
    actor: Actor, name: str, required: Any, details: JsonMap
) -> AdmissibilityVerdict:
    """A capability named by an attribute that must have a given value."""
    if isinstance(required, float) and not math.isfinite(required):
        # NaN equals nothing: a mismatch would be a guess, as for a resource.
        return AdmissibilityVerdict(
            None,
            "CAPABILITY-INVALID-REQUIRED-VALUE",
            f"The required value of attribute {name!r} is not a finite number; "
            "it cannot be compared",
            details,
        )
    if name not in actor.attributes:
        return AdmissibilityVerdict(
            False,
            "CAPABILITY-ABSENT",
            f"Actor {actor.id!r} has no attribute {name!r}",
            details,
        )
    if _same_value(actor.attributes[name], required):
        return AdmissibilityVerdict(
            True,
            "CAPABILITY-VALUE-MATCH",
            f"Attribute {name!r} of actor {actor.id!r} has the required value",
            details,
        )
    return AdmissibilityVerdict(
        False,
        "CAPABILITY-VALUE-MISMATCH",
        f"Attribute {name!r} of actor {actor.id!r} does not have the required value",
        details,
    )


def default_prerequisite_evaluators() -> dict[str, PrerequisiteEvaluator]:
    """A new registry holding the two evaluators the core provides.

    A fresh dict on every call: a caller adds to it, or replaces a core type,
    without touching what another tool uses.
    """
    return {
        PREREQUISITE_RESOURCE: ResourcePrerequisiteEvaluator(),
        PREREQUISITE_CAPABILITY: CapabilityPrerequisiteEvaluator(),
    }


# ---------------------------------------------------------------------------
# Admissibility tool
# ---------------------------------------------------------------------------


#: Validator errors that say the world cannot tell, not that the check failed:
#: a time that cannot be compared proves neither coexistence nor its absence.
_UNDETERMINED_ERROR_CODES = frozenset({"TEMP-NORMALIZATION-FAILED"})


def _check_from_validation(
    check: str,
    result: "ValidationResult",
    *,
    ok_code: str,
    ok_message: str,
) -> CoexistenceCheck:
    """Read a validator's outcome as a tri-state coexistence check.

    An error issue is ``False``, unless it only says the data cannot be
    compared (``_UNDETERMINED_ERROR_CODES``); such an error, or a warning (the
    validator could not prove coexistence), is ``None``; no issue, or only
    information, is ``True``. The codes of every issue are kept in ``details``.
    """
    details: JsonMap = {"issue_codes": [issue.code for issue in result.issues]}
    failures = [
        issue for issue in result.errors if issue.code not in _UNDETERMINED_ERROR_CODES
    ]
    unsure = [
        issue for issue in result.errors if issue.code in _UNDETERMINED_ERROR_CODES
    ] + list(result.warnings)
    if failures:
        issue, satisfied = failures[0], False
    elif unsure:
        issue, satisfied = unsure[0], None
    else:
        return CoexistenceCheck(
            check=check,
            satisfied=True,
            code=ok_code,
            message=ok_message,
            details=details,
        )
    return CoexistenceCheck(
        check=check,
        satisfied=satisfied,
        code=issue.code,
        message=issue.message,
        details=details,
    )


def _coexistence_checks(
    action: Action, world: World, interaction_time: Any
) -> tuple[CoexistenceCheck, CoexistenceCheck]:
    """Run the temporal (F-11) and spatial (F-12) checks with the validators.

    The validators check nothing when an id they need is empty, and their
    silence must not read as "coexists": an action without an actor or a space
    is undetermined, and an action of another world fails the spatial check.
    """
    # Lazy import, like ``from_context`` and ``to_llm_view``: the validation
    # package imports ``model``, so a module-level import here is circular.
    from ometeotl_core.validation import (
        SpatialValidator,
        TemporalValidator,
        ValidationContext,
    )

    context = ValidationContext.for_world(
        world, actor_id=action.actor_id, interaction_time=interaction_time
    )
    if interaction_time is None:
        # TemporalValidator checks nothing without a time; that silence must
        # not read as "coexists".
        temporal = CoexistenceCheck(
            check=CHECK_TEMPORAL,
            satisfied=None,
            code="TEMP-NO-INTERACTION-TIME",
            message=(
                "No interaction time was given: the temporal coexistence of "
                f"actor {action.actor_id!r} cannot be proven"
            ),
        )
    elif not _is_id(action.actor_id):
        temporal = _incomplete_action(CHECK_TEMPORAL, "TEMP-NO-ACTOR", "an actor")
    else:
        temporal = _check_from_validation(
            CHECK_TEMPORAL,
            TemporalValidator().validate(action, context),
            ok_code="TEMP-OK",
            ok_message=(
                f"Actor {action.actor_id!r} coexists with interaction time "
                f"{interaction_time!r}"
            ),
        )
    if not _is_id(action.world_id):
        spatial = _incomplete_action(CHECK_SPATIAL, "SPATIAL-NO-WORLD-ID", "a world")
    elif action.world_id != world.id:
        spatial = CoexistenceCheck(
            check=CHECK_SPATIAL,
            satisfied=False,
            code="SPATIAL-WORLD-MISMATCH",
            message=(
                f"The action belongs to world {action.world_id!r}, "
                f"not to world {world.id!r}"
            ),
            details={"action_world_id": action.world_id, "world_id": world.id},
        )
    elif not _is_id(action.actor_id) or not _is_id(action.space_id):
        spatial = _incomplete_action(
            CHECK_SPATIAL, "SPATIAL-NO-ACTOR-OR-SPACE", "an actor and a space"
        )
    else:
        spatial = _check_from_validation(
            CHECK_SPATIAL,
            SpatialValidator().validate(action, context),
            ok_code="SPATIAL-OK",
            ok_message=(
                f"Actor {action.actor_id!r} is present in space {action.space_id!r}"
            ),
        )
    return temporal, spatial


def _is_id(value: Any) -> bool:
    """Whether *value* is a usable id: a non-empty string."""
    return isinstance(value, str) and bool(value)


def _incomplete_action(check: str, code: str, missing: str) -> CoexistenceCheck:
    """The check cannot run: the action does not name what it needs."""
    return CoexistenceCheck(
        check=check,
        satisfied=None,
        code=code,
        message=f"The action does not name {missing}: the check cannot be run",
    )


class ActionAdmissibilityTool(ABC):
    """Contract for evaluating an action against the real world (F-37)."""

    @abstractmethod
    def evaluate(
        self,
        action: Action,
        world: World,
        *,
        interaction_time: Any = None,
    ) -> ActionAdmissibilityResult:
        """Evaluate whether *action* is admissible in *world*, without changing it."""


class DefaultActionAdmissibilityTool(ActionAdmissibilityTool):
    """Admissibility from the coexistence validators and a prerequisite registry.

    The registry maps a ``prerequisite_type`` to the evaluator that handles it.
    It starts with the core evaluators (``resource``, ``capability``); the
    *evaluators* given here are added to it and replace a core type of the same
    name. The tool copies what it receives, so later edits by the caller do not
    reach it, and no registry is shared between tools.

    The coexistence checks are not part of the registry: no registry content
    can replace, skip or override them.
    """

    def __init__(
        self, evaluators: Optional[Mapping[str, PrerequisiteEvaluator]] = None
    ) -> None:
        registry = default_prerequisite_evaluators()
        if evaluators is not None:
            if not isinstance(evaluators, Mapping):
                raise TypeError(
                    "evaluators must be a mapping of prerequisite type to "
                    f"evaluator, got {type(evaluators).__name__}"
                )
            for prerequisite_type, evaluator in evaluators.items():
                _require_text(prerequisite_type, "evaluator prerequisite type")
                if not isinstance(evaluator, PrerequisiteEvaluator):
                    raise TypeError(
                        f"The evaluator for {prerequisite_type!r} must be a "
                        f"PrerequisiteEvaluator, got {type(evaluator).__name__}"
                    )
                registry[prerequisite_type] = evaluator
        self._evaluators = registry

    @property
    def evaluators(self) -> Mapping[str, PrerequisiteEvaluator]:
        """Read-only view of this tool's registry."""
        return MappingProxyType(self._evaluators)

    def evaluate(
        self,
        action: Action,
        world: World,
        *,
        interaction_time: Any = None,
    ) -> ActionAdmissibilityResult:
        """Evaluate *action* against *world* at *interaction_time*.

        The world has no clock yet, so the interaction time of the temporal
        check is given by the caller; without one the temporal check is
        undetermined, never passed. The world is only read.

        Raises:
            TypeError: If *action* is not an ``Action`` or *world* not a
                ``World``. A malformed prerequisite is reported, not raised.
        """
        if not isinstance(action, Action):
            raise TypeError(f"action must be an Action, got {type(action).__name__}")
        if not isinstance(world, World):
            raise TypeError(f"world must be a World, got {type(world).__name__}")
        prerequisites = [
            self._evaluate_prerequisite(index, prerequisite, action, world)
            for index, prerequisite in enumerate(action.prerequisites)
        ]
        return ActionAdmissibilityResult(
            action_id=action.id,
            coexistence=_coexistence_checks(action, world, interaction_time),
            prerequisites=tuple(prerequisites),
        )

    def _evaluate_prerequisite(
        self,
        index: int,
        prerequisite: Any,
        action: Action,
        world: World,
    ) -> PrerequisiteResult:
        """Give one prerequisite to its evaluator; never report a silent pass.

        A malformed prerequisite (not an ``ActionPrerequisite``, or a type or
        field name that is not a string) is undetermined, like a failing
        evaluator: one bad entry must not abort the evaluation of the action.
        """
        malformed = _malformation(prerequisite)
        if malformed is not None:
            return PrerequisiteResult(
                index=index,
                prerequisite_type=_text_or_empty(
                    getattr(prerequisite, "prerequisite_type", "")
                ),
                field_name=_text_or_empty(getattr(prerequisite, "field_name", "")),
                satisfied=None,
                code="PREREQ-MALFORMED",
                message=f"Action prerequisite {index} is malformed: {malformed}",
            )
        prerequisite_type = prerequisite.prerequisite_type
        evaluator = self._evaluators.get(prerequisite_type)
        if evaluator is None:
            verdict = AdmissibilityVerdict(
                None,
                "PREREQ-UNKNOWN-TYPE",
                f"No evaluator is registered for prerequisite type "
                f"{prerequisite_type!r}: it stays undetermined",
                {"registered_types": sorted(self._evaluators)},
            )
        else:
            verdict = _run_evaluator(evaluator, prerequisite, action, world)
        return PrerequisiteResult(
            index=index,
            prerequisite_type=prerequisite_type,
            field_name=prerequisite.field_name,
            satisfied=verdict.satisfied,
            code=verdict.code,
            message=verdict.message,
            details=verdict.details,
        )


def _malformation(prerequisite: Any) -> Optional[str]:
    """Say what is wrong with *prerequisite*, or ``None`` if it is well formed."""
    if not isinstance(prerequisite, ActionPrerequisite):
        return f"{type(prerequisite).__name__} is not an ActionPrerequisite"
    for name in ("prerequisite_type", "field_name"):
        value = getattr(prerequisite, name)
        if not isinstance(value, str):
            return f"its {name} is a {type(value).__name__}, not a string"
    return None


def _text_or_empty(value: Any) -> str:
    """*value* if it is a string, else ``""`` (what a result can report)."""
    return value if isinstance(value, str) else ""


def _run_evaluator(
    evaluator: PrerequisiteEvaluator,
    prerequisite: ActionPrerequisite,
    action: Action,
    world: World,
) -> AdmissibilityVerdict:
    """Run an evaluator; a failure or a wrong answer is undetermined.

    The evaluator is injected code and the prerequisite it reads is data from
    outside: one malformed prerequisite must not abort the evaluation of an
    action (nor, later, the step of every other actor), and must never read as
    satisfied. The failure is reported, with the exception type, as ``None``.
    """
    prerequisite_type = prerequisite.prerequisite_type
    try:
        verdict = evaluator.evaluate(prerequisite, action, world)
    except Exception as exc:  # noqa: BLE001 - injected code, hostile prerequisite
        return AdmissibilityVerdict(
            None,
            "PREREQ-EVALUATOR-ERROR",
            f"The evaluator for prerequisite type {prerequisite_type!r} raised "
            f"{type(exc).__name__}: {exc}",
            {"exception_type": type(exc).__name__},
        )
    if not isinstance(verdict, AdmissibilityVerdict):
        return AdmissibilityVerdict(
            None,
            "PREREQ-INVALID-EVALUATION",
            f"The evaluator for prerequisite type {prerequisite_type!r} returned "
            f"{type(verdict).__name__} instead of an AdmissibilityVerdict",
            {"returned_type": type(verdict).__name__},
        )
    try:
        # Checked again: the evaluator may have edited ``details`` after
        # building the verdict, which would break the export (F-37).
        return AdmissibilityVerdict(
            verdict.satisfied, verdict.code, verdict.message, verdict.details
        )
    except (TypeError, ValueError) as exc:
        return AdmissibilityVerdict(
            None,
            "PREREQ-INVALID-EVALUATION",
            f"The evaluator for prerequisite type {prerequisite_type!r} returned "
            f"a verdict that cannot be kept: {exc}",
            {"exception_type": type(exc).__name__},
        )
