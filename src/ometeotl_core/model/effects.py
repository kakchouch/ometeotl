"""Single effect semantics for actions (F-40).

An action declares effects (``state_changes`` and ``resource_effects``). This
module is the only place that says what those declarations *mean*: it turns an
:class:`~ometeotl_core.model.actions.Action` into ordered, neutral
:class:`EffectDelta` values with resolved space ids, and defines how the
outcome of a delta sequence is read back (``applied`` and its metadata).

Two consumers apply the deltas to different targets: the projection onto a
perception and (later) the objective transition on the real world. Neither
interprets an effect on its own; each only implements :class:`DeltaApplier`
for its own target. What counts as a known space and which resources are
stocks are injected, so this module knows neither a ``Perception`` nor a
``World``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import (
    Any,
    Callable,
    Container,
    Iterable,
    Mapping,
    NamedTuple,
    Optional,
    Protocol,
)

from .actions import Action, ResourceEffect
from .actors import Actor
from .base import (
    JsonMap,
    ModelObject,
    ObjectId,
    _deep_plain_copy,
    _require_finite,
)
from .registry import reconstruct_model_object
from .resources import Resource
from .space_relations import (
    SpaceRelation,
    checked_space_relation,
    require_no_relation_cycle,
    space_relation_key,
)
from .spaces import Space

DELTA_MEMBERSHIP_REMOVE = "membership_remove"
DELTA_MEMBERSHIP_ADD = "membership_add"
DELTA_STOCK = "stock_delta"
DELTA_CONTEXT_UPDATE = "context_update"
DELTA_OBJECT_STATE = "object_state_update"
DELTA_OBJECT_CREATE = "object_create"
DELTA_COMPONENT_LINK_REMOVE = "component_link_remove"
DELTA_COMPONENT_LINK_ADD = "component_link_add"
DELTA_SPACE_CREATE = "space_create"
DELTA_SPACE_RELATION_REMOVE = "space_relation_remove"
DELTA_SPACE_RELATION_ADD = "space_relation_add"

VALID_DELTA_KINDS: frozenset[str] = frozenset(
    {
        DELTA_MEMBERSHIP_REMOVE,
        DELTA_MEMBERSHIP_ADD,
        DELTA_STOCK,
        DELTA_CONTEXT_UPDATE,
        DELTA_OBJECT_STATE,
        DELTA_OBJECT_CREATE,
        DELTA_COMPONENT_LINK_REMOVE,
        DELTA_COMPONENT_LINK_ADD,
        DELTA_SPACE_CREATE,
        DELTA_SPACE_RELATION_REMOVE,
        DELTA_SPACE_RELATION_ADD,
    }
)

_COMPONENT_LINK_KINDS = frozenset(
    {DELTA_COMPONENT_LINK_REMOVE, DELTA_COMPONENT_LINK_ADD}
)
_SPACE_RELATION_KINDS = frozenset(
    {DELTA_SPACE_RELATION_REMOVE, DELTA_SPACE_RELATION_ADD}
)

#: Keys of ``Action.state_changes`` this layer gives a meaning to.
CONTEXT_UPDATES_KEY = "context_updates"
OBJECT_STATE_UPDATES_KEY = "object_state_updates"
CREATED_OBJECTS_KEY = "created_objects"
COMPONENT_LINKS_KEY = "component_links"
CREATED_SPACES_KEY = "created_spaces"
SPACE_RELATIONS_KEY = "space_relations"

#: Effect type of the plan built from an action's ``state_changes``.
STATE_CHANGES_EFFECT_TYPE = "state_changes"

#: Role of the memberships an effect adds or removes when it names none.
DEFAULT_MEMBERSHIP_ROLE = "occupies"


@dataclass(frozen=True)
class EffectDelta:
    """One neutral change an effect asks of its target.

    ``membership_remove`` / ``membership_add`` use ``resource_id`` (the object),
    ``space_id`` and ``role``. ``stock_delta`` uses ``resource_id`` and the
    signed ``quantity``; stock is keyed by resource, not by space.
    ``context_update`` uses ``updates`` (ordered key/value pairs).
    ``object_state_update`` uses ``resource_id`` (the object whose ``state`` is
    written) and ``updates``: each top-level key is set to its value, no key is
    ever deleted. ``object_create`` uses ``resource_id`` (the new id),
    ``created`` (the object, rebuilt and checked once, when planned) and
    ``updates`` (its canonical payload, for reading). ``component_link_add``
    / ``component_link_remove`` use ``resource_id`` (the composite actor) and
    ``related_id`` (the component). ``space_create`` uses ``resource_id``,
    ``created`` (the space) and ``updates``, as ``object_create`` does.
    ``space_relation_add`` / ``space_relation_remove`` use ``resource_id``
    (the source space), ``related_id`` (the target space) and
    ``relation_type``, in the canonical form of the relation; an addition
    carries the relation's metadata in ``updates``.

    ``after_removal`` marks a ``membership_add`` that only applies when the
    ``membership_remove`` before it, in the same plan, removed something: an
    object that is not there cannot move.

    A delta owns its values: context updates are deep-copied from the action
    when planned, so editing the action afterwards does not change the plan.
    A delta that carries mapping values is therefore not hashable. The
    ``created`` object is the one the world registers when the step commits:
    every reader of the plan gets that object, not a copy, and must not edit
    it. It takes no part in comparisons: ``updates`` says what it is.
    """

    kind: str
    resource_id: Optional[ObjectId] = None
    space_id: Optional[ObjectId] = None
    role: Optional[str] = None
    quantity: float = 0.0
    updates: tuple[tuple[str, Any], ...] = ()
    after_removal: bool = False
    related_id: Optional[ObjectId] = None
    created: Optional[ModelObject] = field(default=None, compare=False, repr=False)
    relation_type: Optional[str] = None

    def __post_init__(self) -> None:
        if self.kind not in VALID_DELTA_KINDS:
            raise ValueError(f"Unknown effect delta kind: {self.kind}")
        if self.kind == DELTA_CONTEXT_UPDATE:
            return
        if self.kind == DELTA_OBJECT_STATE:
            _require_delta_string(self.resource_id, self.kind, "resource_id")
            for key, _value in self.updates:
                _require_delta_string(key, self.kind, "update key")
            return
        if self.kind in (DELTA_OBJECT_CREATE, DELTA_SPACE_CREATE):
            _require_delta_string(self.resource_id, self.kind, "resource_id")
            kind_of = Space if self.kind == DELTA_SPACE_CREATE else ModelObject
            if not isinstance(self.created, kind_of) or (
                self.created.id != self.resource_id
            ):
                raise ValueError(
                    f"A {self.kind} delta carries the "
                    f"{kind_of.__name__} {self.resource_id!r}"
                )
            return
        if self.kind in _SPACE_RELATION_KINDS:
            _require_delta_string(self.resource_id, self.kind, "resource_id")
            _require_delta_string(self.related_id, self.kind, "related_id")
            _require_delta_string(self.relation_type, self.kind, "relation_type")
            return
        if self.kind in _COMPONENT_LINK_KINDS:
            _require_delta_string(self.resource_id, self.kind, "resource_id")
            _require_delta_string(self.related_id, self.kind, "related_id")
            if self.resource_id == self.related_id:
                raise ValueError(f"A {self.kind} delta joins two different actors")
            return
        _require_delta_string(self.resource_id, self.kind, "resource_id")
        if self.kind == DELTA_STOCK:
            _require_finite(self.quantity, "EffectDelta quantity")
            return
        _require_delta_string(self.space_id, self.kind, "space_id")
        _require_delta_string(self.role, self.kind, "role")


def _require_delta_string(value: Any, kind: str, field_name: str) -> None:
    """A membership or stock delta must name what it changes."""
    if not isinstance(value, str) or not value:
        raise ValueError(f"A {kind} delta needs a non-empty {field_name}")


@dataclass(frozen=True)
class EffectPlan:
    """The ordered deltas of one declared effect, with what is needed to read
    its outcome.

    ``effect_index`` is the position in ``Action.resource_effects`` (``None``
    for the ``state_changes`` plan). ``space_id`` is the space the effect is
    reported against (source for consume, target for produce and transfer).
    """

    effect_index: Optional[int]
    effect_type: str
    resource_id: Optional[ObjectId]
    quantity: float
    is_stock: bool
    space_id: Optional[ObjectId]
    source_space_id: Optional[ObjectId]
    target_space_id: Optional[ObjectId]
    deltas: tuple[EffectDelta, ...]

    def __post_init__(self) -> None:
        _require_finite(self.quantity, "EffectPlan quantity")
        if (
            self.effect_type != STATE_CHANGES_EFFECT_TYPE
            and self.effect_type not in _SEMANTICS
        ):
            raise ValueError(f"Unknown effect type: {self.effect_type}")


@dataclass(frozen=True)
class EffectOutcome:
    """What applying an :class:`EffectPlan` achieved, as recorded by callers."""

    space_id: Optional[ObjectId]
    applied: bool
    metadata: JsonMap


class DeltaApplier(Protocol):
    """Applies deltas to one target (a projected perception, a world...)."""

    def remove_membership(self, delta: EffectDelta) -> int:
        """Remove matching memberships and return how many were removed."""

    def add_membership(self, delta: EffectDelta) -> bool:
        """Add the membership; return False when it was already present."""

    def apply_stock_delta(self, delta: EffectDelta) -> None:
        """Accumulate the signed quantity of a stock resource."""

    def update_context(self, delta: EffectDelta) -> None:
        """Merge the delta's updates into the target context."""

    def update_object_state(self, delta: EffectDelta) -> None:
        """Set the delta's keys in the state of the object it names.

        Added with object state writes (AM-5). Only an action declaring
        ``object_state_updates`` yields such a delta; an applier without this
        method gets a ``TypeError`` for it, never a write passed over.
        """

    def create_object(self, delta: EffectDelta) -> bool:
        """Create the object the delta's payload describes; False if the
        target cannot hold objects (it reports the creation as not applied).

        Added with object creation (AM-6), like the two methods below; an
        applier without them gets a ``TypeError`` for such a delta.
        """

    def remove_component_link(self, delta: EffectDelta) -> int:
        """Remove the component link; return how many links were removed."""

    def add_component_link(self, delta: EffectDelta) -> bool:
        """Add the component link; return False when it was already present."""

    def create_space(self, delta: EffectDelta) -> bool:
        """Create the space the delta carries; False if the target cannot.

        Added with space creation (AM-7), like the two methods below; an
        applier without them gets a ``TypeError`` for such a delta.
        """

    def remove_space_relation(self, delta: EffectDelta) -> int:
        """Remove the space relation; return how many relations were removed."""

    def add_space_relation(self, delta: EffectDelta) -> bool:
        """Add the space relation; return False when nothing changed."""


def resolve_known_space_id(
    known_space_ids: Container[ObjectId],
    candidate_space_id: Optional[ObjectId],
    *,
    fallback_space_id: ObjectId,
) -> Optional[ObjectId]:
    """Return the candidate if known, else the fallback if known, else None."""
    if candidate_space_id and candidate_space_id in known_space_ids:
        return candidate_space_id
    if fallback_space_id in known_space_ids:
        return fallback_space_id
    return None


def effect_membership_role(effect: ResourceEffect) -> str:
    """The role of the membership *effect* adds or removes (F-40)."""
    return effect.role or DEFAULT_MEMBERSHIP_ROLE


def _remove_delta(effect: ResourceEffect, space_id: ObjectId) -> EffectDelta:
    return EffectDelta(
        kind=DELTA_MEMBERSHIP_REMOVE,
        resource_id=effect.resource_id,
        space_id=space_id,
        role=effect_membership_role(effect),
    )


def _add_delta(
    effect: ResourceEffect, space_id: ObjectId, *, after_removal: bool = False
) -> EffectDelta:
    return EffectDelta(
        kind=DELTA_MEMBERSHIP_ADD,
        resource_id=effect.resource_id,
        space_id=space_id,
        role=effect_membership_role(effect),
        after_removal=after_removal,
    )


def _stock_delta(resource_id: ObjectId, quantity: float) -> EffectDelta:
    return EffectDelta(kind=DELTA_STOCK, resource_id=resource_id, quantity=quantity)


def _consume_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    source_space_id: Optional[ObjectId],
    _target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        return (_stock_delta(effect.resource_id, -effect.quantity),)
    if source_space_id is None:
        return ()
    return (_remove_delta(effect, source_space_id),)


def _produce_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    _source_space_id: Optional[ObjectId],
    target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        return (_stock_delta(effect.resource_id, effect.quantity),)
    if target_space_id is None:
        return ()
    return (_add_delta(effect, target_space_id),)


def _transfer_deltas(
    effect: ResourceEffect,
    is_stock: bool,
    source_space_id: Optional[ObjectId],
    target_space_id: Optional[ObjectId],
) -> tuple[EffectDelta, ...]:
    if is_stock:
        # A side that is not known contributes nothing to the stock; when
        # neither is, a zero delta still records the resource.
        deltas = []
        if source_space_id is not None:
            deltas.append(_stock_delta(effect.resource_id, -effect.quantity))
        if target_space_id is not None:
            deltas.append(_stock_delta(effect.resource_id, effect.quantity))
        if source_space_id is None and target_space_id is None:
            deltas.append(_stock_delta(effect.resource_id, 0.0))
        return tuple(deltas)
    if source_space_id is None or target_space_id is None:
        return ()
    return (
        _remove_delta(effect, source_space_id),
        _add_delta(effect, target_space_id, after_removal=True),
    )


def _written_keys_mapping(raw: Any, where: str, kind: str) -> dict[str, Any]:
    """A copy of a ``{key: value}`` write declaration, checked.

    The one rule of the context and object state writes: a declaration that
    is not a mapping (``None`` included), declares no key, or has a key that
    is not a non-empty string raises. A write that does not say what it
    writes must not pass for one that writes nothing.
    """
    if not isinstance(raw, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(raw).__name__}")
    if not raw:
        raise ValueError(f"{where} declares no key")
    for key in raw:
        _require_delta_string(key, kind, "update key")
    return _deep_plain_copy(dict(raw), where)


def _context_delta(raw: Any) -> EffectDelta:
    """The ``context_update`` delta of ``context_updates``, in declared order."""
    where = f"state_changes[{CONTEXT_UPDATES_KEY!r}]"
    updates = _written_keys_mapping(raw, where, DELTA_CONTEXT_UPDATE)
    return EffectDelta(kind=DELTA_CONTEXT_UPDATE, updates=tuple(updates.items()))


def _object_state_deltas(raw: Any) -> list[EffectDelta]:
    """One ``object_state_update`` delta per object, by object id, keys sorted.

    ``raw`` is ``{object_id: {key: value}}``; a malformed declaration
    raises, as a malformed context update does. So does an object entry with
    no key, whose object would otherwise never be checked.
    """
    where = f"state_changes[{OBJECT_STATE_UPDATES_KEY!r}]"
    if not isinstance(raw, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(raw).__name__}")
    for object_id in raw:
        _require_delta_string(object_id, DELTA_OBJECT_STATE, "object id")
    deltas = []
    for object_id in sorted(raw):
        copied = _written_keys_mapping(
            raw[object_id], f"{where}[{object_id!r}]", DELTA_OBJECT_STATE
        )
        deltas.append(
            EffectDelta(
                kind=DELTA_OBJECT_STATE,
                resource_id=object_id,
                updates=tuple(sorted(copied.items())),
            )
        )
    return deltas


def is_stock_resource_object(obj: Any) -> bool:
    """Whether *obj* is a stock: a ``Resource`` whose ``resource_mode`` is stock."""
    return isinstance(obj, Resource) and obj.resource_mode == "stock"


def rebuild_created_object(payload: Mapping[str, Any], where: str) -> ModelObject:
    """Rebuild a created object by the rules of an import (F-40).

    The registry's reconstruction (``from_dict`` rules: ``TypeError`` /
    ``ValueError`` only). A space is refused: ``created_objects`` holds
    objects. So is an actor that carries ``component`` relations: a link
    between actors is declared in ``component_links``, where the composition
    rules apply. Another object keeps its ``component`` relations, as an
    import would; the step still refuses one that closes a cycle.
    """
    if not isinstance(payload, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(payload).__name__}")
    obj = reconstruct_model_object(payload)
    if isinstance(obj, Space):
        raise ValueError(f"{where} is a space: {CREATED_OBJECTS_KEY} holds objects")
    if isinstance(obj, Actor) and obj.relations.get("component"):
        raise ValueError(
            f"{where} is an actor that carries component links: declare them in "
            f"{COMPONENT_LINKS_KEY!r}"
        )
    return obj


def rebuild_created_space(payload: Mapping[str, Any], where: str) -> Space:
    """Rebuild a created space by the rules of an import (F-40, AM-7).

    The registry's reconstruction, as for a created object; the payload must
    describe a space (``object_type`` ``space``), not a world nor any other
    object.
    """
    if not isinstance(payload, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(payload).__name__}")
    space = reconstruct_model_object(payload)
    if type(space) is not Space:  # pylint: disable=unidiomatic-typecheck
        raise ValueError(
            f"{where} is not a space: {CREATED_SPACES_KEY} holds spaces, "
            f"got a {space.object_type!r}"
        )
    return space


def _creation_deltas(
    raw: Any, key: str, kind: str, rebuild: Callable[[Any, str], ModelObject]
) -> list[EffectDelta]:
    """One creation delta per payload of ``state_changes[key]``, by id.

    ``raw`` is a list of complete payloads; each is rebuilt now, so a payload
    no import would accept is refused when the action is planned.
    """
    where = f"state_changes[{key!r}]"
    if not isinstance(raw, (list, tuple)):
        raise TypeError(f"{where} must be a list, got {type(raw).__name__}")
    created: dict[str, ModelObject] = {}
    for index, payload in enumerate(raw):
        obj = rebuild(payload, f"{where}[{index}]")
        if obj.id in created:
            raise ValueError(f"{where} creates {obj.id!r} twice")
        created[obj.id] = obj
    return [
        EffectDelta(
            kind=kind,
            resource_id=object_id,
            updates=tuple(sorted(created[object_id].to_dict().items())),
            created=created[object_id],
        )
        for object_id in sorted(created)
    ]


def _space_relations(
    raw: Any, where: str, *, adding: bool
) -> dict[tuple, SpaceRelation]:
    """The relations of one list of ``space_relations``, by canonical key.

    Each entry is a ``SpaceRelation.to_dict`` payload; its type must be known
    and a self-relation reflexive (the graph's own rule function). A relation
    listed twice is kept once; an addition listed twice with different
    metadata is refused, since nothing says which one the action means. The
    additions must also coexist with each other: an action that adds a
    relation and its forbidden inverse is refused on its own.
    """
    if not isinstance(raw, (list, tuple)):
        raise TypeError(f"{where} must be a list, got {type(raw).__name__}")
    relations: dict[tuple, SpaceRelation] = {}
    for index, payload in enumerate(raw):
        if not isinstance(payload, Mapping):
            raise TypeError(
                f"{where}[{index}] must be a mapping, got {type(payload).__name__}"
            )
        relation = checked_space_relation(SpaceRelation.from_dict(payload), ())
        key = space_relation_key(relation)
        if adding and key in relations and relations[key] != relation:
            raise ValueError(f"{where} adds {key} twice, with different metadata")
        relations.setdefault(key, relation)
    if adding:
        # One linear pass for the cycles, not one search per addition.
        for relation in relations.values():
            checked_space_relation(relation, relations.keys(), cycles=False)
        require_no_relation_cycle(relations.keys())
    return relations


def _space_relation_deltas(raw: Any) -> list[EffectDelta]:
    """The removals, then the additions, of ``space_relations``, by key.

    ``raw`` is ``{"add": [relation, ...], "remove": [relation, ...]}``. A
    relation both added and removed by one action says nothing: it is
    refused. Whether the additions coexist with the world's relations is
    checked against the world (one action) and on the joint result (the
    step).
    """
    where = f"state_changes[{SPACE_RELATIONS_KEY!r}]"
    if not isinstance(raw, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(raw).__name__}")
    unknown = sorted(str(key) for key in raw if key not in ("add", "remove"))
    if unknown:
        raise ValueError(f"{where} has unknown keys {unknown}: only 'add', 'remove'")
    added = _space_relations(raw.get("add", ()), f"{where}['add']", adding=True)
    removed = _space_relations(
        raw.get("remove", ()), f"{where}['remove']", adding=False
    )
    both = sorted(added.keys() & removed.keys())
    if both:
        raise ValueError(f"{where} both adds and removes {both}")

    def delta(kind: str, relation: SpaceRelation, metadata: Mapping) -> EffectDelta:
        return EffectDelta(
            kind,
            resource_id=relation.source_space_id,
            related_id=relation.target_space_id,
            relation_type=relation.relation_type,
            updates=tuple(sorted(metadata.items())),
        )

    return [
        *(delta(DELTA_SPACE_RELATION_REMOVE, removed[k], {}) for k in sorted(removed)),
        *(
            delta(DELTA_SPACE_RELATION_ADD, added[k], added[k].metadata)
            for k in sorted(added)
        ),
    ]


def space_relation_of(delta: EffectDelta) -> SpaceRelation:
    """The relation a space relation delta adds or removes."""
    return SpaceRelation(
        source_space_id=str(delta.resource_id),
        target_space_id=str(delta.related_id),
        relation_type=str(delta.relation_type),
        metadata=_deep_plain_copy(dict(delta.updates), "space relation metadata"),
    )


def _created_object_deltas(raw: Any) -> list[EffectDelta]:
    """One ``object_create`` delta per created object, by id."""
    return _creation_deltas(
        raw, CREATED_OBJECTS_KEY, DELTA_OBJECT_CREATE, rebuild_created_object
    )


def _created_space_deltas(raw: Any) -> list[EffectDelta]:
    """One ``space_create`` delta per created space, by id."""
    return _creation_deltas(
        raw, CREATED_SPACES_KEY, DELTA_SPACE_CREATE, rebuild_created_space
    )


def _component_link_pairs(raw: Any, where: str) -> set[tuple[str, str]]:
    """The ``[composite, component]`` pairs of one list of ``component_links``."""
    if not isinstance(raw, (list, tuple)):
        raise TypeError(f"{where} must be a list, got {type(raw).__name__}")
    pairs = set()
    for index, pair in enumerate(raw):
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise TypeError(f"{where}[{index}] must be a [composite, component] pair")
        composite, component = pair
        _require_delta_string(composite, COMPONENT_LINKS_KEY, "composite id")
        _require_delta_string(component, COMPONENT_LINKS_KEY, "component id")
        pairs.add((composite, component))
    return pairs


def _component_link_deltas(raw: Any) -> list[EffectDelta]:
    """The removals, then the additions, of ``component_links``, each sorted.

    ``raw`` is ``{"add": [[composite, component], ...], "remove": [...]}``. A
    link both added and removed by one action says nothing: it is refused.
    """
    where = f"state_changes[{COMPONENT_LINKS_KEY!r}]"
    if not isinstance(raw, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(raw).__name__}")
    unknown = sorted(str(key) for key in raw if key not in ("add", "remove"))
    if unknown:
        raise ValueError(f"{where} has unknown keys {unknown}: only 'add', 'remove'")
    added = _component_link_pairs(raw.get("add", ()), f"{where}['add']")
    removed = _component_link_pairs(raw.get("remove", ()), f"{where}['remove']")
    both = sorted(added & removed)
    if both:
        raise ValueError(f"{where} both adds and removes {both}")
    return [
        *(
            EffectDelta(DELTA_COMPONENT_LINK_REMOVE, resource_id=a, related_id=b)
            for a, b in sorted(removed)
        ),
        *(
            EffectDelta(DELTA_COMPONENT_LINK_ADD, resource_id=a, related_id=b)
            for a, b in sorted(added)
        ),
    ]


def created_spaces(plans: Iterable[EffectPlan]) -> dict[str, Space]:
    """The spaces the ``space_create`` deltas of *plans* create, by id.

    The spaces the deltas carry, not copies: none is rebuilt.
    """
    return {
        str(delta.resource_id): delta.created
        for plan in plans
        for delta in plan.deltas
        if delta.kind == DELTA_SPACE_CREATE
    }


def created_objects(plans: Iterable[EffectPlan]) -> dict[str, ModelObject]:
    """The objects the ``object_create`` deltas of *plans* create, by id.

    The objects the deltas carry, not copies: none is rebuilt.
    """
    return {
        str(delta.resource_id): delta.created
        for plan in plans
        for delta in plan.deltas
        if delta.kind == DELTA_OBJECT_CREATE
    }


def _state_changes_plan(action: Action) -> EffectPlan:
    """The ``state_changes`` plan of *action*.

    Creations come first (objects, then spaces), so the rest of the action
    can write, place and link what it creates; then the context update, the
    object state writes, the component link removals and additions, the
    space relation removals and additions. An id is created once by an
    action, as an object or as a space.
    """
    deltas: list[EffectDelta] = []
    if CREATED_OBJECTS_KEY in action.state_changes:
        deltas.extend(_created_object_deltas(action.state_changes[CREATED_OBJECTS_KEY]))
    if CREATED_SPACES_KEY in action.state_changes:
        spaces = _created_space_deltas(action.state_changes[CREATED_SPACES_KEY])
        both = sorted({d.resource_id for d in deltas} & {d.resource_id for d in spaces})
        if both:
            raise ValueError(f"state_changes creates {both} as objects and as spaces")
        deltas.extend(spaces)
    if CONTEXT_UPDATES_KEY in action.state_changes:
        deltas.append(_context_delta(action.state_changes[CONTEXT_UPDATES_KEY]))
    if OBJECT_STATE_UPDATES_KEY in action.state_changes:
        deltas.extend(
            _object_state_deltas(action.state_changes[OBJECT_STATE_UPDATES_KEY])
        )
    if COMPONENT_LINKS_KEY in action.state_changes:
        deltas.extend(_component_link_deltas(action.state_changes[COMPONENT_LINKS_KEY]))
    if SPACE_RELATIONS_KEY in action.state_changes:
        deltas.extend(_space_relation_deltas(action.state_changes[SPACE_RELATIONS_KEY]))
    return EffectPlan(
        effect_index=None,
        effect_type=STATE_CHANGES_EFFECT_TYPE,
        resource_id=None,
        quantity=0.0,
        is_stock=False,
        space_id=None,
        source_space_id=None,
        target_space_id=None,
        deltas=tuple(deltas),
    )


class _KnownSpaces:
    """The spaces a target knows, plus those the planned action creates."""

    def __init__(self, known: Container[ObjectId], created: Container[ObjectId]):
        self._known = known
        self._created = created

    def __contains__(self, space_id: object) -> bool:
        return space_id in self._created or space_id in self._known


def plan_action_effects(
    action: Action,
    *,
    known_space_ids: Container[ObjectId],
    is_stock_resource: Callable[[ObjectId], bool],
) -> tuple[EffectPlan, ...]:
    """Turn an action's declared effects into ordered plans of neutral deltas.

    The ``state_changes`` plan (when the action has state changes) comes first,
    then one plan per resource effect in declaration order. Effect types this
    layer does not know are skipped and leave no trace. What the action
    creates is known to its own resource effects: a created stock resource is
    a stock, a created space is a known space (F-38: the other actions of the
    step do not see them).

    Raises:
        TypeError / ValueError: If ``state_changes`` declares object state
            updates, created objects or spaces, component links or space
            relations it cannot plan: not ``{object_id: {key: value}}``, a
            payload no import would accept (or of the wrong kind), not
            ``{"add": [...], "remove": [...]}``, a relation of an unknown type.
    """
    plans: list[EffectPlan] = []
    if action.state_changes:
        plans.append(_state_changes_plan(action))
    created = created_objects(plans)
    known_space_ids = _KnownSpaces(known_space_ids, created_spaces(plans))

    def stock(resource_id: ObjectId) -> bool:
        if resource_id in created:
            return is_stock_resource_object(created[resource_id])
        return bool(is_stock_resource(resource_id))

    for idx, effect in enumerate(action.resource_effects):
        semantics = _SEMANTICS.get(effect.effect_type)
        if semantics is None:
            continue
        is_stock = stock(effect.resource_id)
        source_space_id = resolve_known_space_id(
            known_space_ids, effect.source_id, fallback_space_id=action.space_id
        )
        target_space_id = resolve_known_space_id(
            known_space_ids, effect.target_id, fallback_space_id=action.space_id
        )
        plans.append(
            EffectPlan(
                effect_index=idx,
                effect_type=effect.effect_type,
                resource_id=effect.resource_id,
                quantity=effect.quantity,
                is_stock=is_stock,
                space_id=(
                    source_space_id if semantics.reports_source else target_space_id
                ),
                source_space_id=source_space_id,
                target_space_id=target_space_id,
                deltas=semantics.build_deltas(
                    effect, is_stock, source_space_id, target_space_id
                ),
            )
        )
    return tuple(plans)


def _stock_outcome(plan: EffectPlan, **sides: Optional[ObjectId]) -> EffectOutcome:
    """A stock effect always applies; its metadata names the stock method."""
    return EffectOutcome(
        plan.space_id,
        True,
        {"quantity": plan.quantity, "method": DELTA_STOCK, **sides},
    )


def _outcome_consume(plan: EffectPlan, removed: int, _added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(plan)
    return EffectOutcome(
        plan.space_id,
        removed > 0,
        {"quantity": plan.quantity, "removed_membership_count": removed},
    )


def _outcome_produce(plan: EffectPlan, _removed: int, added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(plan)
    return EffectOutcome(plan.space_id, added, {"quantity": plan.quantity})


def _outcome_transfer(plan: EffectPlan, removed: int, added: bool) -> EffectOutcome:
    if plan.is_stock:
        return _stock_outcome(
            plan,
            source_space_id=plan.source_space_id,
            target_space_id=plan.target_space_id,
        )
    return EffectOutcome(
        plan.space_id,
        removed > 0 and added,
        {
            "quantity": plan.quantity,
            "source_space_id": plan.source_space_id,
            "target_space_id": plan.target_space_id,
            "removed_membership_count": removed,
        },
    )


class _EffectSemantics(NamedTuple):
    """Everything one effect type means, in one place."""

    build_deltas: Callable[..., tuple[EffectDelta, ...]]
    reports_source: bool  # report the source space (else the target)
    outcome: Callable[[EffectPlan, int, bool], EffectOutcome]


_SEMANTICS: dict[str, _EffectSemantics] = {
    "consume": _EffectSemantics(_consume_deltas, True, _outcome_consume),
    "produce": _EffectSemantics(_produce_deltas, False, _outcome_produce),
    "transfer": _EffectSemantics(_transfer_deltas, False, _outcome_transfer),
}


#: The applier method of each delta kind added after the first four (AM-5,
#: AM-6, AM-7): an applier written before them has no such method.
_LATER_APPLIER_METHODS = {
    DELTA_OBJECT_STATE: "update_object_state",
    DELTA_OBJECT_CREATE: "create_object",
    DELTA_COMPONENT_LINK_REMOVE: "remove_component_link",
    DELTA_COMPONENT_LINK_ADD: "add_component_link",
    DELTA_SPACE_CREATE: "create_space",
    DELTA_SPACE_RELATION_REMOVE: "remove_space_relation",
    DELTA_SPACE_RELATION_ADD: "add_space_relation",
}


def _later_applier_method(applier: DeltaApplier, kind: str) -> Callable[..., Any]:
    """The applier's method for a later delta kind; a missing one raises."""
    name = _LATER_APPLIER_METHODS[kind]
    method = getattr(applier, name, None)
    if not callable(method):
        raise TypeError(
            f"{type(applier).__name__} cannot apply a {kind} delta: "
            f"it has no {name} method (DeltaApplier, F-40)"
        )
    return method


def apply_effect_plan(plan: EffectPlan, applier: DeltaApplier) -> EffectOutcome:
    """Apply a plan's deltas in order through ``applier`` and read its outcome.

    The conditional rule of a transfer lives here: a ``membership_add`` flagged
    ``after_removal`` is skipped (and counts as not added) unless the removal
    just before it removed at least one membership. The removed count of the
    outcome adds up every removal of the plan.

    A ``state_changes`` plan is applied when one of its deltas changed the
    target: a context or state write always does; a creation, a link
    addition or a link removal does when the applier says so (a target that
    holds no objects reports a creation as not applied).
    """
    removed = 0
    last_removed = 0
    added = False
    changed = False
    for delta in plan.deltas:
        if delta.kind == DELTA_MEMBERSHIP_REMOVE:
            last_removed = applier.remove_membership(delta)
            removed += last_removed
        elif delta.kind == DELTA_MEMBERSHIP_ADD:
            if delta.after_removal and last_removed <= 0:
                continue
            added = applier.add_membership(delta)
        elif delta.kind == DELTA_STOCK:
            applier.apply_stock_delta(delta)
        elif delta.kind == DELTA_CONTEXT_UPDATE:
            applier.update_context(delta)
            changed = True
        else:
            result = _later_applier_method(applier, delta.kind)(delta)
            changed = changed or delta.kind == DELTA_OBJECT_STATE or bool(result)

    if plan.effect_type == STATE_CHANGES_EFFECT_TYPE:
        return EffectOutcome(None, changed, {})
    return _SEMANTICS[plan.effect_type].outcome(plan, removed, added)
