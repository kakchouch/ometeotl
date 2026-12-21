"""
This module defines the World class.

World inherits from Space and represents the root semantic space of the
model. It provides the primary ontological layer in which the simulation
is grounded. A world may operate as a standalone space or support the
existence of other derived or nested spaces.

Objects directly supported by a world are treated as minimal objects and
    must be registered in the world-scoped registry.

A world also carries its clock and the history of the steps applied to it
(F-39, :mod:`ometeotl_core.model.history`).
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

from .actors import detect_composition_cycle, require_component_link
from .base import (
    JsonMap,
    ModelObject,
    ObjectId,
    _base_kwargs_from_typed_payload,
    _context_payload,
    _delete_past_guard,
    _dict_from_data,
    _edit_relation_ids,
    _finite_float,
    _generate_from_context,
    _optional_field,
    _plain_json_mapping,
    _require_non_empty,
    _require_text,
    _write_past_guard,
)
from .history import TransitionRecord, WorldHistory
from .registry import WorldModelRegistry
from .resources import Resource
from .space_relations import SpaceRelation, SpaceRelationGraph
from .spaces import (
    Space,
    SpaceObjectGraph,
    SpaceObjectMembership,
)

SpaceId = str


@dataclass
class World(Space):
    """
    World inherits from Space and represents the root semantic space of the
    model. It provides the primary ontological layer in which the simulation
    is grounded. A world may operate as a standalone space or support the
    existence of other derived or nested spaces.

    Objects directly supported by a world are treated as minimal objects and
    must be registered in the world-scoped registry.
    """

    object_type: str = "world"
    is_root_world: bool = True
    space_object_graph: SpaceObjectGraph = field(default_factory=SpaceObjectGraph)
    space_relation_graph: SpaceRelationGraph = field(default_factory=SpaceRelationGraph)
    model_registry: WorldModelRegistry = field(default_factory=WorldModelRegistry)
    # The clock and the records of the steps applied to the world (F-39).
    history: WorldHistory = field(default_factory=WorldHistory)
    # Runtime access control, not content: neither is exported, so neither
    # takes part in equality (two copies of one world differ by token only).
    _authority_mode_enabled: bool = field(
        default=False, init=False, repr=False, compare=False
    )
    _authority_token: Optional[str] = field(
        default=None, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        super().__post_init__()
        self.object_type = "world"
        self.attributes["kind"] = "world"
        self.attributes["is_root_world"] = self.is_root_world
        self._bind_guards()

    def _bind_guards(self) -> None:
        """Put the stores, the world's own containers and every object the
        world holds behind this world's guard."""
        self.model_registry.set_mutation_guard(self._assert_mutation_allowed)
        self.space_object_graph.set_mutation_guard(self._assert_mutation_allowed)
        self.space_relation_graph.set_mutation_guard(self._assert_mutation_allowed)
        self.history.set_mutation_guard(self._assert_mutation_allowed)
        self.set_mutation_guard(self._assert_bound_object_mutation_allowed)
        self._bind_existing_objects()

    def __getstate__(self) -> dict[str, Any]:
        """Pickle the world, refused in authority mode.

        The pickle would carry the authority token, a secret, to wherever it
        is stored or sent. Disable authority mode first, or export the world
        (``world_to_json``), which never writes the token.

        Raises:
            TypeError: If authority mode is enabled.
        """
        if self._authority_mode_enabled:
            raise TypeError(
                f"Cannot pickle world {self.id!r} in authority mode: the pickle"
                " would carry its authority token. Disable authority mode"
                " first, or export the world (world_to_json)."
            )
        return super().__getstate__()

    def __setstate__(self, state: dict[str, Any]) -> None:
        """Restore a pickled world and guard its content again.

        Every object and store was pickled without its guard; the world binds
        them to itself, as at construction.
        """
        self.__dict__.update(state)
        self._bind_guards()

    def _assert_bound_object_mutation_allowed(self) -> None:
        self._assert_mutation_allowed(None)

    def _bind_existing_objects(self) -> None:
        for space in self.space_object_graph.spaces.values():
            space.set_mutation_guard(self._assert_bound_object_mutation_allowed)
        for obj_id in self.model_registry.all_ids():
            obj = self.model_registry.get(obj_id)
            if obj is not None:
                obj.set_mutation_guard(self._assert_bound_object_mutation_allowed)

    def enable_authority_mode(self, token: str) -> None:
        """Enable authoritative mutation mode.

        When enabled, mutating world APIs only accept calls that carry the
        expected authority token. This creates an explicit server-side
        boundary while keeping backward compatibility for local/in-process use
        when authority mode is disabled.
        """
        _require_non_empty(token, "Authority token cannot be empty")
        if not isinstance(token, str):
            raise TypeError("Authority token must be a string")
        if self._authority_mode_enabled:
            raise RuntimeError("Authority mode is already enabled for this world")
        self._authority_mode_enabled = True
        self._authority_token = token

    def disable_authority_mode(self, authority_token: Optional[str] = None) -> None:
        """Disable authoritative mutation mode.

        While authority mode is enabled the matching token is required:
        otherwise any holder of the world could drop the boundary and then
        mutate it directly. Calling this on a world that is not in authority
        mode is a no-op and needs no token.

        Raises:
            PermissionError: If authority mode is enabled and the token does
                not match.
        """
        if self._authority_mode_enabled and not self._is_authority_token(
            authority_token
        ):
            raise PermissionError(
                "Authority mode can only be disabled with the authority token"
            )
        self._authority_mode_enabled = False
        self._authority_token = None

    def _is_authority_token(self, candidate: Optional[str]) -> bool:
        """Compare *candidate* to the authority token in constant time."""
        expected = self._authority_token
        if expected is None or not isinstance(candidate, str):
            return False
        # surrogatepass: any str must compare, never raise an encoding error.
        return hmac.compare_digest(
            candidate.encode("utf-8", "surrogatepass"),
            expected.encode("utf-8", "surrogatepass"),
        )

    def check_authority_token(self, authority_token: Optional[str]) -> None:
        """Raise unless *authority_token* may mutate this world now.

        Lets a tool that will write several times refuse before any work,
        rather than at its first write.

        Raises:
            PermissionError: In authority mode, without the right token.
        """
        self._assert_mutation_allowed(authority_token)

    def release_mutation_guard(self) -> None:
        """A world released by its owner goes back to guarding itself."""
        self.set_mutation_guard(self._assert_bound_object_mutation_allowed)

    def _assert_mutation_allowed(self, authority_token: Optional[str]) -> None:
        if not self._authority_mode_enabled:
            return
        if not self._is_authority_token(authority_token):
            raise PermissionError(
                "World mutation denied: use the authoritative command interface"
            )

    # --- Sub-space management -----------------------------------------------

    def add_space(self, space: Space, authority_token: Optional[str] = None) -> None:
        """Add a sub-space to this world's space object graph."""
        self._assert_mutation_allowed(authority_token)
        self.space_object_graph.add_space(space, authority_token=authority_token)
        space.set_mutation_guard(self._assert_bound_object_mutation_allowed)

    def get_space(self, space_id: SpaceId) -> Optional[Space]:
        """Retrieve a sub-space by ID, or None if it does not exist."""
        return self.space_object_graph.get_space(space_id)

    def add_space_relation(
        self,
        relation: SpaceRelation,
        authority_token: Optional[str] = None,
    ) -> None:
        """Add a directional or symmetric relation between two sub-spaces."""
        self._assert_mutation_allowed(authority_token)
        self.space_relation_graph.add_relation(
            relation, authority_token=authority_token
        )

    # --- Object placement ---------------------------------------------------

    def place_object(
        self,
        object_id: ObjectId,
        space_id: SpaceId,
        role: str = "occupies",
        authority_token: Optional[str] = None,
    ) -> None:
        """Declare the presence of an object in a given sub-space.

        The target space must have been added to this world beforehand via
        ``add_space``.
        """
        self._assert_mutation_allowed(authority_token)
        membership = SpaceObjectMembership(
            object_id=object_id,
            space_id=space_id,
            role=role,
        )
        self.space_object_graph.add_object_membership(
            membership, authority_token=authority_token
        )

    # --- Registry operations ------------------------------------------------

    def register_object(
        self,
        obj: ModelObject,
        authority_token: Optional[str] = None,
    ) -> None:
        """Register a minimal object in this world-scoped registry."""
        self._assert_mutation_allowed(authority_token)
        self.model_registry.register(obj, authority_token=authority_token)
        obj.set_mutation_guard(self._assert_bound_object_mutation_allowed)

    def unregister_object(
        self,
        obj_id: ObjectId,
        authority_token: Optional[str] = None,
    ) -> None:
        """Remove an object from this world-scoped registry.

        The object stops being world-owned: its mutation guard is released, so
        it no longer keeps a reference to this world and can be edited again.
        An object that is also one of this world's sub-spaces stays guarded.
        """
        self._assert_mutation_allowed(authority_token)
        obj = self.model_registry.get(obj_id)
        self.model_registry.unregister(obj_id, authority_token=authority_token)
        if obj is not None and self.space_object_graph.spaces.get(obj_id) is not obj:
            obj.release_mutation_guard()

    def is_space_abstract(self, space_id: SpaceId) -> bool:
        """Check whether a sub-space is marked as abstract.

        Returns True if the space exists and has ``is_abstract == True``,
        False otherwise.
        """
        space = self.get_space(space_id)
        return space.is_abstract if space is not None else False

    # --- Convenience Wrappers ------------------------------------------------
    def add_object_to_space(
        self,
        obj,
        space_id,
        role="occupies",
        authority_token: Optional[str] = None,
    ) -> None:
        """Register an object and place it in a sub-space in one step.

        This is a convenience method that ensures the object is registered
        before being placed in the specified sub-space.

        Both steps happen or neither does: an unknown sub-space is refused
        before the object is registered.
        """
        self._assert_mutation_allowed(authority_token)
        self.space_object_graph.require_space(space_id)
        self.register_object(obj, authority_token=authority_token)
        self.place_object(
            obj.id,
            space_id,
            role=role,
            authority_token=authority_token,
        )

    # --- Writes of the objective transition (F-38) ---------------------------

    def set_resource_quantity(
        self,
        resource_id: ObjectId,
        quantity: float,
        authority_token: Optional[str] = None,
    ) -> None:
        """Set the stock quantity of a registered resource.

        The quantity is a finite number of at least 0, read strictly (a
        ``bool`` or a string is refused). In authority mode it needs the
        token; it is the only way to change the attribute then, since the
        resource's own attributes refuse a direct edit.

        Raises:
            PermissionError: In authority mode, without the token.
            ValueError: If *resource_id* is not a registered ``Resource``, or
                the quantity is negative or not finite.
            TypeError: If the quantity is not a real number.
        """
        self._assert_mutation_allowed(authority_token)
        resource = self.model_registry.get(resource_id)
        if not isinstance(resource, Resource):
            raise ValueError(
                f"{resource_id!r} is not a resource registered in the world"
            )
        value = _finite_float(quantity, f"Quantity of resource {resource_id!r}")
        if value < 0:
            raise ValueError(f"Quantity of resource {resource_id!r} cannot be negative")
        _write_past_guard(resource.attributes, "quantity", value)

    def update_context(
        self,
        updates: Mapping[str, Any],
        authority_token: Optional[str] = None,
    ) -> None:
        """Merge plain-JSON *updates* into the world's context.

        The values are copied; what no export could write (a set, an object,
        NaN) is refused before anything is written.

        Raises:
            PermissionError: In authority mode, without the token.
            TypeError / ValueError: If *updates* is not a mapping of plain JSON.
        """
        self._assert_mutation_allowed(authority_token)
        for key, value in _plain_json_mapping(updates, "context updates").items():
            _write_past_guard(self.context, key, value)

    def state_owner(self, object_id: ObjectId) -> Optional[ModelObject]:
        """The object whose ``state`` a write to *object_id* targets, or None.

        The world itself for its own id, else a registered object, else one of
        the world's sub-spaces: all are objects the world holds (F-40).
        """
        if object_id == self.id:
            return self
        owner = self.model_registry.get(object_id)
        if owner is None:
            owner = self.get_space(object_id)
        return owner

    def set_object_state(
        self,
        object_id: ObjectId,
        updates: Mapping[str, Any],
        authority_token: Optional[str] = None,
    ) -> None:
        """Set top-level keys of the ``state`` of an object the world holds.

        The values are copied; no key is deleted. Everything is checked before
        the first key is written. In authority mode it needs the token; it is
        the only way to change a held object's state then, since the state
        refuses a direct edit.

        Raises:
            PermissionError: In authority mode, without the token.
            ValueError: If *object_id* is neither the world, a registered
                object nor a sub-space, or a key is empty.
            TypeError / ValueError: If *updates* is not a mapping of plain JSON.
        """
        self._assert_mutation_allowed(authority_token)
        owner = self.state_owner(object_id)
        if owner is None:
            raise ValueError(f"The world holds no object {object_id!r}")
        plain = _plain_json_mapping(updates, f"State updates of {object_id!r}")
        for key in plain:
            _require_text(key, f"State key of {object_id!r}")
        for key, value in plain.items():
            _write_past_guard(owner.state, key, value)

    def set_component_link(
        self,
        composite_id: ObjectId,
        component_id: ObjectId,
        linked: bool,
        authority_token: Optional[str] = None,
    ) -> None:
        """Add (*linked*) or remove the component link between two actors.

        A link is added only between two registered actors, to a
        ``composite`` one, and never one that closes a cycle (A-7); a link is
        removed from a registered actor, whatever its component has become.
        Adding a link already there, or removing one that is not, changes
        nothing. In authority mode it needs the token; it is the only way to
        change an actor's component links then.

        Raises:
            PermissionError: In authority mode, without the token.
            ValueError: If the link breaks a composition rule.
        """
        self._assert_mutation_allowed(authority_token)
        registry = self.model_registry
        require_component_link(composite_id, component_id, registry.get, adding=linked)
        relations = registry.get(composite_id).relations
        ids = list(relations.get("component", ()))
        if not _edit_relation_ids(ids, component_id, add=linked):
            return
        if linked and detect_composition_cycle(composite_id, component_id, registry):
            raise ValueError(
                f"Linking {component_id!r} as a component of {composite_id!r} "
                "would close a cycle"
            )
        if ids:
            _write_past_guard(relations, "component", ids)
        else:
            _delete_past_guard(relations, "component")

    # --- Clock and history (F-39) -------------------------------------------

    @property
    def clock(self) -> int:
        """The number of the current step: how many steps were recorded."""
        return self.history.clock

    def record_step(
        self,
        record: TransitionRecord,
        authority_token: Optional[str] = None,
    ) -> None:
        """Record the current step and advance the clock by one.

        The record is for the current step (``record.step == clock``). Only
        the objective transition is expected to call this, once it has applied
        the step (F-38); in authority mode it needs the authority token.
        """
        self._assert_mutation_allowed(authority_token)
        self.history.record_step(record, authority_token=authority_token)

    def set_history_limit(
        self,
        max_records: Optional[int],
        authority_token: Optional[str] = None,
    ) -> None:
        """Keep at most *max_records* records (``None``: all of them).

        The oldest records beyond the bound are dropped and counted in
        ``history.dropped_records``, which the export carries.
        """
        self._assert_mutation_allowed(authority_token)
        self.history.set_max_records(max_records, authority_token=authority_token)

    # --- Serialization ------------------------------------------------------

    def to_dict(self) -> JsonMap:
        """Canonical serialization of the world.

        Extends the base Space serialization with sub-space graph data
        (SpaceObjectGraph and SpaceRelationGraph), the registry, and the clock
        and history (F-39). Satisfies F-1, F-2, F-3.
        """
        base = super().to_dict()
        base["space_object_graph"] = self.space_object_graph.to_dict()
        base["space_relation_graph"] = self.space_relation_graph.to_dict()
        base["model_registry"] = self.model_registry.to_dict()
        base["history"] = self.history.to_dict()
        return base

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "World":
        """Reconstruct a World from its canonical dictionary representation."""
        base_kwargs = _base_kwargs_from_typed_payload(data, "world")
        attributes = _dict_from_data(base_kwargs, "attributes")
        is_root_world = bool(attributes.get("is_root_world", True))
        return cls(
            **base_kwargs,
            is_root_world=is_root_world,
            space_object_graph=SpaceObjectGraph.from_dict(
                data.get("space_object_graph") or {}
            ),
            space_relation_graph=SpaceRelationGraph.from_dict(
                data.get("space_relation_graph") or {}
            ),
            model_registry=WorldModelRegistry.from_dict(
                data.get("model_registry") or {}
            ),
            # Absent before schema 1.1: clock 0 and an empty history (F-39).
            # A value that is not a mapping is refused, never read as "none".
            history=WorldHistory.from_dict(_optional_field(data, "history")),
        )

    @classmethod
    def from_context(cls, context: Mapping[str, Any]) -> "World":
        """Build a world from contextual payload via generation pipeline."""
        from ometeotl_core.generation import GenerationContext, GenerationPlacement
        from ometeotl_core.generation.context import _base_context_kwargs

        payload, world_id = _context_payload(context, cls.__name__)

        def _parse_contexts(raw_contexts: Any, kind: str) -> list[GenerationContext]:
            parsed: list[GenerationContext] = []
            for entry in raw_contexts or []:
                if isinstance(entry, GenerationContext):
                    parsed.append(entry)
                    continue
                if not isinstance(entry, Mapping):
                    raise TypeError(
                        f"World.from_context expected mapping for nested '{kind}' context"
                    )
                nested_payload = dict(entry)
                nested_id = str(nested_payload.get("id") or "")
                if not nested_id:
                    raise ValueError(
                        f"World.from_context requires non-empty nested '{kind}' id"
                    )
                parsed.append(
                    GenerationContext(
                        kind=str(nested_payload.get("kind") or kind),
                        id=nested_id,
                        **_base_context_kwargs(nested_payload),
                        metadata=dict(nested_payload.get("metadata") or {}),
                    )
                )
            return parsed

        placements: list[GenerationPlacement] = []
        for entry in payload.get("placements") or []:
            if isinstance(entry, GenerationPlacement):
                placements.append(entry)
                continue
            if not isinstance(entry, Mapping):
                raise TypeError("World.from_context expected mapping for 'placements'")
            placement_payload = dict(entry)
            object_id = str(placement_payload.get("object_id") or "").strip()
            space_id = str(placement_payload.get("space_id") or "").strip()
            if not object_id or not space_id:
                raise ValueError(
                    "World.from_context placements require non-empty 'object_id' and 'space_id'"
                )
            placements.append(
                GenerationPlacement(
                    object_id=object_id,
                    space_id=space_id,
                    role=str(placement_payload.get("role") or "occupies"),
                    metadata=dict(placement_payload.get("metadata") or {}),
                )
            )

        generation_context = GenerationContext(
            kind="world",
            id=world_id,
            **_base_context_kwargs(payload),
            metadata=dict(payload.get("metadata") or {}),
            spaces=_parse_contexts(payload.get("spaces"), "space"),
            actors=_parse_contexts(payload.get("actors"), "actor"),
            resources=_parse_contexts(payload.get("resources"), "resource"),
            placements=placements,
        )
        return _generate_from_context(cls, generation_context)
