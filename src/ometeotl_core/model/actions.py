"""
This module defines Action and related classes for modeling changes in the world.

An Action is a discrete, intentional change that an actor may perform within a
world and a specific space. Actions are:
- bound to an actor (the performer) and a location (space_id, world_id)
- constrained by the rules of the space/world and the actor's perception
- capable of consuming and producing resources
- capable of modifying space/world state

Core specs addressed: A-11 (manipulability), A-12 (objectives), P-2 (extensibility),
F-1 (canonical serialization).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Mapping, Optional

from .base import (
    JsonMap,
    ModelObject,
    ObjectId,
    _base_kwargs_from_typed_payload,
    _canonical_json,
    _canonical_json_map,
    _deep_plain_copy,
    _dict_from_data,
    _finite_float,
    _nested_list_from_data,
    _optional_field,
    _require_finite,
    _require_non_empty,
    _require_non_null_string,
    _require_payload_strings,
    _str_from_data,
)


@dataclass
class ResourceEffect:
    """Describes how an action affects a specific resource.

    A resource effect may be:
    - consumption: removing a quantity from the world/space
    - production: adding a quantity to the world/space
    - transfer: moving a quantity from one location/actor to another

    For a resource that is not a stock, the effect removes or adds a
    membership of the resource in a space. ``role`` names the role of that
    membership; ``None`` means ``occupies``, the presence of the resource
    (F-40). A domain gives other roles a meaning (``controls``...).
    """

    resource_id: ObjectId
    effect_type: str  # "consume", "produce", "transfer"
    quantity: float = 1.0
    source_id: Optional[ObjectId] = None  # originating location or actor
    target_id: Optional[ObjectId] = None  # destination location or actor
    metadata: JsonMap = field(default_factory=dict)
    role: Optional[str] = None  # membership role; None means "occupies"

    def __post_init__(self) -> None:
        # The effect semantics (F-40) needs a resource to act on: an empty id
        # used to slip through and fail later, at planning.
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(self, ("resource_id",), ("effect_type",))
        _require_non_empty(
            self.resource_id, "ResourceEffect resource_id cannot be empty"
        )
        _require_finite(self.quantity, "ResourceEffect quantity")
        if self.role is not None:
            if not isinstance(self.role, str):
                raise TypeError(
                    "ResourceEffect role must be a string, "
                    f"got {type(self.role).__name__}"
                )
            _require_non_empty(self.role, "ResourceEffect role cannot be empty")

    def to_dict(self) -> JsonMap:
        """Serialize the resource effect."""
        return {
            "resource_id": self.resource_id,
            "effect_type": self.effect_type,
            "quantity": self.quantity,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "metadata": _canonical_json_map(self.metadata),
            "role": self.role,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ResourceEffect":
        """Deserialize a resource effect."""
        return cls(
            resource_id=_require_non_null_string(data, "resource_id"),
            effect_type=_str_from_data(data, "effect_type", "consume"),
            quantity=(
                _finite_float(data["quantity"], "ResourceEffect.from_dict: 'quantity'")
                if data.get("quantity") is not None
                else 1.0
            ),
            source_id=(str(data["source_id"]) if data.get("source_id") else None),
            target_id=(str(data["target_id"]) if data.get("target_id") else None),
            metadata=_dict_from_data(data, "metadata"),
            # Absent before schema 1.1; a value that is not a string is refused
            # by the constructor, never converted.
            role=_optional_field(data, "role"),
        )


@dataclass
class ActionPrerequisite:
    """A condition that must be satisfied for an action to be admissible.

    Prerequisites may be:
    - resource requirements (actor must have minimum quantity)
    - perception requirements (actor must perceive a certain state)
    - space rules (space or world restricts action)
    - actor capability (actor must have a certain attribute/role/tag)
    """

    prerequisite_type: str  # "resource", "perception", "space_rule", "capability"
    field_name: str  # which attribute or condition
    required_value: Any = None  # required quantity, perceived state, etc.
    metadata: JsonMap = field(default_factory=dict)

    def __post_init__(self) -> None:
        """The string rule of ``from_dict``, so an export always re-imports."""
        _require_payload_strings(self, ("field_name",), ("prerequisite_type",))

    def to_dict(self) -> JsonMap:
        """Serialize the prerequisite."""
        return {
            "prerequisite_type": self.prerequisite_type,
            "field_name": self.field_name,
            "required_value": self.required_value,
            "metadata": _canonical_json_map(self.metadata),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ActionPrerequisite":
        """Deserialize a prerequisite."""
        return cls(
            prerequisite_type=_str_from_data(data, "prerequisite_type", "resource"),
            field_name=_require_non_null_string(data, "field_name"),
            required_value=_deep_plain_copy(data.get("required_value")),
            metadata=_dict_from_data(data, "metadata"),
        )


@dataclass
class Action(ModelObject):
    """A discrete, intentional change that an actor may perform in a world/space.

    An action is bound to:
    - an actor (the performer)
    - a world and space (the location where it occurs)
    - a set of resource effects (what is consumed/produced)
    - a set of prerequisites (what must be true for the action to be admissible)
    - optional state changes (modifications to space/world/actor state)

    An action is constrained by:
    - space and world rules (spatial/contextual validation)
    - the actor's perception (the actor can only perform actions it perceives as feasible)
    - the actor's resources and capabilities
    """

    object_type: str = "action"
    actor_id: ObjectId = ""
    world_id: ObjectId = ""
    space_id: ObjectId = ""
    action_type: str = "generic"  # e.g., "move", "consume", "interact", "transform"
    resource_effects: List[ResourceEffect] = field(default_factory=list)
    prerequisites: List[ActionPrerequisite] = field(default_factory=list)
    outcome_description: str = ""  # human-readable description of what the action does
    state_changes: JsonMap = field(default_factory=dict)  # modifications to state

    def __post_init__(self) -> None:
        # The string rule of from_dict, so an export always re-imports.
        _require_payload_strings(
            self,
            ("actor_id", "world_id", "space_id"),
            ("action_type", "outcome_description"),
        )
        super().__post_init__()
        if self.object_type != "action":
            self.object_type = "action"
        _require_non_empty(self.id, "Action id cannot be empty")
        _require_non_empty(self.actor_id, "Action actor_id cannot be empty")
        _require_non_empty(self.world_id, "Action world_id cannot be empty")
        _require_non_empty(self.space_id, "Action space_id cannot be empty")
        _require_non_empty(self.action_type, "Action type cannot be empty")

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the action."""
        base = super().to_dict()
        base.update(
            {
                "actor_id": self.actor_id,
                "world_id": self.world_id,
                "space_id": self.space_id,
                "action_type": self.action_type,
                "resource_effects": [
                    re.to_dict()
                    for re in sorted(
                        self.resource_effects,
                        key=lambda x: (
                            x.resource_id,
                            x.effect_type,
                            x.quantity,
                            str(x.source_id),
                            str(x.target_id),
                            _canonical_json(x.metadata),
                        ),
                    )
                ],
                "prerequisites": [
                    p.to_dict()
                    for p in sorted(
                        self.prerequisites,
                        key=lambda x: (
                            x.prerequisite_type,
                            x.field_name,
                            str(x.required_value),
                            _canonical_json(x.metadata),
                        ),
                    )
                ],
                "outcome_description": self.outcome_description,
                "state_changes": _canonical_json_map(self.state_changes),
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Action":
        """Reconstruct an action from its canonical representation."""
        return cls(
            **_base_kwargs_from_typed_payload(data, "action"),
            actor_id=_require_non_null_string(data, "actor_id"),
            world_id=_require_non_null_string(data, "world_id"),
            space_id=_require_non_null_string(data, "space_id"),
            action_type=_str_from_data(data, "action_type", "generic"),
            resource_effects=[
                ResourceEffect.from_dict(re_data)
                for re_data in _nested_list_from_data(data, "resource_effects")
            ],
            prerequisites=[
                ActionPrerequisite.from_dict(p_data)
                for p_data in _nested_list_from_data(data, "prerequisites")
            ],
            outcome_description=_str_from_data(data, "outcome_description", ""),
            state_changes=_dict_from_data(data, "state_changes"),
        )

    def add_resource_effect(self, effect: ResourceEffect) -> None:
        """Add a resource effect to this action."""
        self.resource_effects.append(effect)

    def add_prerequisite(self, prerequisite: ActionPrerequisite) -> None:
        """Add a prerequisite to this action."""
        self.prerequisites.append(prerequisite)

    def set_state_change(self, key: str, value: Any) -> None:
        """Set a state change for this action."""
        _require_non_empty(key, "State change key cannot be empty")
        self.state_changes[key] = value
