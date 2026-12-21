"""Base model object class for all objects in the Ometeotl/ometeotl_core framework."""

from __future__ import annotations

import bisect
import copy
import json
import math
import numbers
import types

# collections.abc.Mapping, not typing.Mapping: isinstance() against the typing
# alias is several times slower, and these checks run once per payload node.
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import (
    Any,
    Callable,
    ClassVar,
    Collection,
    Dict,
    Iterable,
    List,
    Optional,
    SupportsIndex,
    TypeVar,
)


# NEW: Decorator for auto-generating add/remove methods
def relation_methods(method_name: str, rel_key: str):
    """Decorator to generate add/remove pairs."""

    def decorator(cls):
        def add_method(self, target_id: ObjectId) -> None:
            self._manage_relation(rel_key, target_id, add=True)

        def remove_method(self, target_id: ObjectId) -> None:
            self._manage_relation(rel_key, target_id, add=False)

        add_method.__name__ = f"add_{method_name}"
        remove_method.__name__ = f"remove_{method_name}"
        add_method.__doc__ = f"Adds {method_name} relation."
        remove_method.__doc__ = f"Removes {method_name} relation."

        setattr(cls, add_method.__name__, add_method)
        setattr(cls, remove_method.__name__, remove_method)
        return cls

    return decorator


SchemaVersion = str
ObjectId = str
RelationMap = Dict[str, List[ObjectId]]
JsonMap = Dict[str, Any]
# The version every export is written in. 1.1 adds the world's clock and
# history (F-39) and the role of a resource effect (F-40) to 1.0.
SUPPORTED_SCHEMA_VERSION = "1.1"
# Versions an import still reads. A 1.0 payload lacks only fields that have
# defaults (clock 0, empty history, role ``occupies``), so it is read as 1.1.
READABLE_SCHEMA_VERSIONS: tuple[str, ...] = ("1.0", "1.1")
MutationGuard = Callable[[], None]
# Guard of a store an owner gates behind a token: raises if the token is refused.
TokenMutationGuard = Callable[[Optional[str]], None]
_ModelT = TypeVar("_ModelT")

# Immutable JSON scalars: safe to share between a model and its copies/exports.
_ATOMIC_JSON_TYPES = frozenset({str, int, float, bool, type(None)})

# Deepest container nesting accepted in a payload. Canonical exports stay far
# below it; the limit keeps every recursive consumer (copy, canonicalization,
# reconstruction, export) well inside the interpreter's recursion limit. The
# parser (``validation.syntactic``) and the copies below share it.
MAX_PAYLOAD_DEPTH = 100


def _no_mutation_guard() -> None:
    """Default guard: every direct mutation is allowed."""


def _guard_for_copy(guard: MutationGuard, memo: dict[int, Any]) -> MutationGuard:
    """Return the guard a deep copy must carry.

    A guard is usually a bound method of the owning ``World``. Deep-copying it
    naively copies that whole world once per copied object. The owner is
    followed only when it is itself part of the current copy (so a copied
    world keeps guarding its own copied objects); otherwise the copy is
    detached and freely mutable.
    """
    rebound = _rebind_guard_for_copy(guard, memo)
    return _no_mutation_guard if rebound is None else rebound


def _rebind_guard_for_copy(guard: Any, memo: dict[int, Any]) -> Any:
    """Return *guard* bound to the copy of its owner, or None.

    None means the owner is not part of the current deep copy: the copy must
    be detached rather than carry (and copy) the original owner.
    """
    owner = getattr(guard, "__self__", None)
    if isinstance(guard, types.MethodType) and id(owner) in memo:
        return types.MethodType(guard.__func__, memo[id(owner)])
    return None


def _wrap_mutable_value(value: Any, mutation_guard: MutationGuard) -> Any:
    """Return *value* wrapped so direct mutations go through *mutation_guard*.

    A guarded container already bound to this guard is returned as is. One
    bound to another guard belongs to another owner: it is copied, never
    re-bound in place, so two owners cannot share (and re-guard) the same
    nested state.
    """
    if isinstance(value, (GuardedJsonDict, GuardedJsonList)) and value.is_guarded_by(
        mutation_guard
    ):
        return value
    if isinstance(value, dict):
        return GuardedJsonDict(value, mutation_guard)
    if isinstance(value, list):
        return GuardedJsonList(value, mutation_guard)
    return value


def _write_past_guard(container: Any, key: str, value: Any) -> None:
    """Write ``container[key] = value`` without going through its guard.

    Only for an owner that has just checked its authority token: a guarded
    container carries no token, so a direct write raises in authority mode
    even for the authority. A new mutable value joins the container's guard.
    Same rule as the stores writing their containers through ``dict``
    methods (no "unlocked" window another thread could use).
    """
    if isinstance(container, GuardedJsonDict):
        guard = container._mutation_guard  # pylint: disable=protected-access
        dict.__setitem__(container, key, _wrap_mutable_value(value, guard))
    else:
        container[key] = value


def _delete_past_guard(container: Any, key: str) -> None:
    """Delete ``container[key]`` without going through its guard.

    Same rule as :func:`_write_past_guard`: only for an owner that has just
    checked its authority token.
    """
    if isinstance(container, GuardedJsonDict):
        dict.__delitem__(container, key)
    else:
        del container[key]


def _edit_relation_ids(ids: List[ObjectId], target_id: ObjectId, *, add: bool) -> bool:
    """Add *target_id* to the relation list *ids* or remove it, in place.

    The one rule for a relation list: an id appears once, and an added id
    goes in sorted position (relations export sorted). Returns whether the
    list changed. Deleting a key left empty is the caller's: the owner
    decides whether the write goes through its guard.
    """
    if add:
        if target_id in ids:
            return False
        bisect.insort(ids, target_id)
        return True
    if target_id not in ids:
        return False
    ids.remove(target_id)
    return True


def _deep_plain_copy(value: Any, where: str = "value", _depth: int = 1) -> Any:
    """Return an independent copy made of plain dicts and lists.

    Dicts and lists nested deeper than ``MAX_PAYLOAD_DEPTH`` (counting *value*
    as level 1, as the parser does) are refused, and so is a structure that
    contains itself, which nests without end: ``ValueError`` instead of a
    ``RecursionError``. Anything ``parse_serialized_payload`` accepts is copied.

    Args:
        value: the value to copy.
        where: names the value in the error message.

    Raises:
        ValueError: the value nests too deeply or contains itself.
    """
    if type(value) in _ATOMIC_JSON_TYPES:
        return value
    if isinstance(value, (dict, list)) and _depth > MAX_PAYLOAD_DEPTH:
        raise ValueError(
            f"{where} is nested deeper than {MAX_PAYLOAD_DEPTH} levels "
            "or contains itself"
        )
    if isinstance(value, dict):
        return {
            key: _deep_plain_copy(item, where, _depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_deep_plain_copy(item, where, _depth + 1) for item in value]
    try:
        return copy.deepcopy(value)
    except RecursionError as exc:
        raise ValueError(f"{where} is nested too deeply to copy") from exc


def _too_deep(depth: int) -> ValueError:
    return ValueError(
        f"A value nested deeper than {MAX_PAYLOAD_DEPTH} levels cannot be "
        "exported (no import would read it back), or contains itself"
    )


def _canonical_json_value(value: Any, _depth: int = 1) -> Any:
    """Return a plain, deterministically ordered copy of a JSON-like value.

    Dicts and lists nested deeper than ``MAX_PAYLOAD_DEPTH`` raise
    ``ValueError``, as ``_deep_plain_copy`` does on import: an export never
    writes what an import refuses, and a value that contains itself fails
    with a well-defined error, not a ``RecursionError``.
    """
    if type(value) in _ATOMIC_JSON_TYPES:
        return value
    if isinstance(value, Mapping):
        return _canonical_json_map(value, _depth)
    if isinstance(value, (list, tuple)):
        if _depth > MAX_PAYLOAD_DEPTH:
            raise _too_deep(_depth)
        items = (
            (
                item
                if type(item) in _ATOMIC_JSON_TYPES
                else _canonical_json_value(item, _depth + 1)
            )
            for item in value
        )
        return list(items) if isinstance(value, list) else tuple(items)
    return value


def _canonical_json_map(
    mapping: Mapping[str, Any] | None,
    _depth: int = 1,
) -> JsonMap:
    """Return a deterministically ordered plain dict, canonical at every depth.

    The result shares no mutable container with *mapping*: exports never alias
    live model state and never leak guarded container types. Keys are sorted
    at every level; keys that cannot be ordered against each other keep their
    insertion order. Nesting deeper than ``MAX_PAYLOAD_DEPTH`` (counting
    *mapping* as level 1) raises ``ValueError`` (``_canonical_json_value``).
    """
    # Depth first: an empty mapping one level too deep is refused on import
    # (``_deep_plain_copy``), so the export must refuse it too.
    if _depth > MAX_PAYLOAD_DEPTH:
        raise _too_deep(_depth)
    if not mapping:
        return {}
    source = mapping if isinstance(mapping, Mapping) else dict(mapping)
    try:
        keys = sorted(source)
    except TypeError:
        keys = list(source)
    return {
        key: (
            item
            if type(item := source[key]) in _ATOMIC_JSON_TYPES
            else _canonical_json_value(item, _depth + 1)
        )
        for key in keys
    }


def _canonical_json(value: Any) -> str:
    """Return deterministic JSON string for a value (for sorting and hashing).

    Raises:
        ValueError: If *value* is not JSON-serializable, or nested too deeply
            for ``json.dumps`` to walk (a bare ``RecursionError`` would escape
            every caller that falls back on ``ValueError``).
    """
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"))
    except RecursionError as exc:
        raise ValueError(
            "Value is nested too deeply for deterministic serialization"
        ) from exc
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Value must be JSON-serializable for deterministic serialization"
        ) from exc


class GuardedJsonDict(dict[str, Any]):
    """Dict wrapper that can reject direct mutations under authority mode."""

    def __init__(
        self,
        initial: Mapping[str, Any] | None,
        mutation_guard: MutationGuard,
    ):
        super().__init__()
        self._mutation_guard = mutation_guard
        for key, value in dict(initial or {}).items():
            super().__setitem__(key, _wrap_mutable_value(value, mutation_guard))

    def set_mutation_guard(self, mutation_guard: MutationGuard) -> None:
        self._mutation_guard = mutation_guard
        for key, value in list(super().items()):
            super().__setitem__(key, _wrap_mutable_value(value, mutation_guard))

    def is_guarded_by(self, mutation_guard: MutationGuard) -> bool:
        """Return True when this container already answers to *mutation_guard*."""
        return bool(self._mutation_guard == mutation_guard)

    def _assert_mutation_allowed(self) -> None:
        self._mutation_guard()

    def __setitem__(self, key: str, value: Any) -> None:
        self._assert_mutation_allowed()
        super().__setitem__(key, _wrap_mutable_value(value, self._mutation_guard))

    def __delitem__(self, key: str) -> None:
        self._assert_mutation_allowed()
        super().__delitem__(key)

    def clear(self) -> None:
        self._assert_mutation_allowed()
        super().clear()

    def pop(self, key: str, *default: Any) -> Any:
        """Remove *key* with plain ``dict.pop`` semantics.

        A missing key raises ``KeyError`` unless a default is given, exactly
        like the plain dict an unregistered object carries.
        """
        self._assert_mutation_allowed()
        return super().pop(key, *default)

    def popitem(self) -> tuple[str, Any]:
        self._assert_mutation_allowed()
        return super().popitem()

    def setdefault(self, key: str, default: Any = None) -> Any:
        self._assert_mutation_allowed()
        wrapped_default = _wrap_mutable_value(default, self._mutation_guard)
        return super().setdefault(key, wrapped_default)

    def update(self, *args: Any, **kwargs: Any) -> None:
        self._assert_mutation_allowed()
        other = dict(*args, **kwargs)
        for key, value in other.items():
            super().__setitem__(
                key,
                _wrap_mutable_value(value, self._mutation_guard),
            )

    def __ior__(self, other: Any) -> "GuardedJsonDict":  # type: ignore[override,misc]
        """Guard ``d |= other``: ``dict.__ior__`` would write past the guard."""
        self.update(other)
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> dict[str, Any]:
        return {
            copy.deepcopy(key, memo): copy.deepcopy(value, memo)
            for key, value in self.items()
        }

    def __reduce__(self) -> tuple[Any, tuple[dict[str, Any]]]:
        """Pickle as a plain ``dict``, like ``__deepcopy__``.

        The guard belongs to the owner, not to the content: an owner that is
        pickled with it guards it again when it is unpickled. (The default
        protocol would also restore the items before ``_mutation_guard``, and
        the guarded ``__setitem__`` would fail.)
        """
        return (dict, (dict(self),))


class GuardedJsonList(list[Any]):
    """List wrapper that can reject direct mutations under authority mode."""

    def __init__(
        self,
        initial: List[Any] | None,
        mutation_guard: MutationGuard,
    ):
        super().__init__(
            _wrap_mutable_value(value, mutation_guard) for value in (initial or [])
        )
        self._mutation_guard = mutation_guard

    def set_mutation_guard(self, mutation_guard: MutationGuard) -> None:
        self._mutation_guard = mutation_guard
        for index, value in enumerate(list(self)):
            super().__setitem__(index, _wrap_mutable_value(value, mutation_guard))

    def is_guarded_by(self, mutation_guard: MutationGuard) -> bool:
        """Return True when this container already answers to *mutation_guard*."""
        return bool(self._mutation_guard == mutation_guard)

    def _assert_mutation_allowed(self) -> None:
        self._mutation_guard()

    def __setitem__(self, index: SupportsIndex | slice, value: Any) -> None:
        self._assert_mutation_allowed()
        if isinstance(index, slice):
            wrapped_values = [
                _wrap_mutable_value(item, self._mutation_guard) for item in list(value)
            ]
            super().__setitem__(index, wrapped_values)
            return
        super().__setitem__(
            index,
            _wrap_mutable_value(value, self._mutation_guard),
        )

    def __delitem__(self, index: SupportsIndex | slice) -> None:
        self._assert_mutation_allowed()
        super().__delitem__(index)

    def append(self, value: Any) -> None:
        self._assert_mutation_allowed()
        super().append(_wrap_mutable_value(value, self._mutation_guard))

    def clear(self) -> None:
        self._assert_mutation_allowed()
        super().clear()

    def extend(self, values: Iterable[Any]) -> None:
        self._assert_mutation_allowed()
        super().extend(
            _wrap_mutable_value(value, self._mutation_guard) for value in values
        )

    def insert(self, index: SupportsIndex, value: Any) -> None:
        self._assert_mutation_allowed()
        super().insert(
            index,
            _wrap_mutable_value(value, self._mutation_guard),
        )

    def pop(self, index: SupportsIndex = -1) -> Any:
        self._assert_mutation_allowed()
        return super().pop(index)

    def remove(self, value: Any) -> None:
        self._assert_mutation_allowed()
        super().remove(value)

    def reverse(self) -> None:
        self._assert_mutation_allowed()
        super().reverse()

    def sort(self, *args: Any, **kwargs: Any) -> None:
        self._assert_mutation_allowed()
        super().sort(*args, **kwargs)

    def __iadd__(self, values: Iterable[Any]) -> "GuardedJsonList":  # type: ignore[misc]
        self._assert_mutation_allowed()
        super().extend(
            _wrap_mutable_value(value, self._mutation_guard) for value in values
        )
        return self

    def __imul__(self, count: SupportsIndex) -> "GuardedJsonList":  # type: ignore[misc]
        """Guard ``lst *= n``: ``list.__imul__`` would write past the guard."""
        self._assert_mutation_allowed()
        super().__imul__(count)
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> list[Any]:
        return [copy.deepcopy(value, memo) for value in self]

    def __reduce__(self) -> tuple[Any, tuple[list[Any]]]:
        """Pickle as a plain ``list``: see ``GuardedJsonDict.__reduce__``."""
        return (list, (list(self),))


class TokenGuardedStore:
    """Mutable store an owner can put behind its authority token.

    The owner (a ``World``) attaches a guard that raises unless it receives
    the authority token while authority mode is on. Mutating methods take an
    ``authority_token`` argument and check it first.

    The containers named in ``_GUARDED_CONTAINERS`` are public attributes, so
    they are wrapped as well: a direct edit reaches the guard without a token
    and is refused in authority mode. The store's own mutating methods
    therefore write to them through the plain ``dict`` / ``list`` methods,
    once their token check has passed.
    """

    _GUARDED_CONTAINERS: ClassVar[tuple[str, ...]] = ()
    # Containers the store derives an index from. They stay wrapped even with
    # no owner, from assignment on, so every direct edit reaches
    # ``_container_edited`` and the index knows it is stale: a check of the
    # list's identity and length misses an edit that keeps the length.
    _OBSERVED_CONTAINERS: ClassVar[tuple[str, ...]] = ()
    _mutation_guard: Optional[TokenMutationGuard] = None

    def __setattr__(self, name: str, value: Any) -> None:
        if name in self._OBSERVED_CONTAINERS:
            value = _wrap_mutable_value(value, self._assert_container_mutation_allowed)
        object.__setattr__(self, name, value)

    def set_mutation_guard(self, guard: Optional[TokenMutationGuard]) -> None:
        """Attach the owner's guard, or detach it with None.

        The guard is expected to raise when a mutation is not allowed.
        """
        self._mutation_guard = guard
        for name in self._GUARDED_CONTAINERS:
            value = getattr(self, name)
            if guard is None and name not in self._OBSERVED_CONTAINERS:
                value = dict(value) if isinstance(value, dict) else list(value)
            else:
                value = _wrap_mutable_value(
                    value, self._assert_container_mutation_allowed
                )
            setattr(self, name, value)

    def _assert_mutation_allowed(self, authority_token: Optional[str]) -> None:
        if self._mutation_guard is not None:
            self._mutation_guard(authority_token)

    def _assert_container_mutation_allowed(self) -> None:
        """Guard of the public containers: a direct edit carries no token."""
        self._assert_mutation_allowed(None)
        self._container_edited()

    def _container_edited(self) -> None:
        """Hook: a public container was edited directly (once allowed)."""

    def __deepcopy__(self, memo: dict[int, Any]) -> Any:
        """Deep-copy the store without following the owner's guard.

        Same rule as ``ModelObject.__deepcopy__``: the guard is a bound method
        of the owning world, so copying it would copy that whole world. The
        copy stays guarded only when its owner is part of the same copy.
        """
        clone = type(self).__new__(type(self))
        memo[id(self)] = clone
        for name, value in vars(self).items():
            if name != "_mutation_guard":
                object.__setattr__(clone, name, copy.deepcopy(value, memo))
        clone._observe_containers()
        guard = _rebind_guard_for_copy(self._mutation_guard, memo)
        if guard is not None:
            clone.set_mutation_guard(guard)
        return clone

    def _observe_containers(self) -> None:
        """Wrap the observed containers again after a copy or an unpickle.

        A guarded container copies and pickles to a plain one; left plain,
        the index would miss its direct edits.
        """
        for name in self._OBSERVED_CONTAINERS:
            setattr(self, name, getattr(self, name))

    def __copy__(self) -> Any:
        """Shallow copy: the same entries and guard, containers of its own.

        Defined so that ``copy.copy`` does not go through ``__getstate__``,
        which drops the guard for pickling. The copy is guarded by the same
        owner and holds the same entries, but not the same public containers:
        an index belongs to one store, and a container shared by two would
        report a direct edit to one of them only, leaving the other answering
        from a stale index. The copy rebuilds its index on its first query.
        """
        clone = type(self).__new__(type(self))
        clone.__dict__.update(vars(self))
        for name in {*self._GUARDED_CONTAINERS, *self._OBSERVED_CONTAINERS}:
            value = getattr(self, name)
            object.__setattr__(
                clone, name, dict(value) if isinstance(value, dict) else list(value)
            )
        clone._observe_containers()
        if self._mutation_guard is not None:
            clone.set_mutation_guard(self._mutation_guard)
        clone._container_edited()
        return clone

    def __getstate__(self) -> dict[str, Any]:
        """Pickle the content without the owner's guard.

        Same rule as ``__deepcopy__``: the guard is a bound method of the
        owning world, so pickling it would pickle that whole world. An
        unpickled store is detached; a world unpickled with it guards it
        again (``World.__setstate__``).
        """
        state = dict(vars(self))
        state.pop("_mutation_guard", None)
        return state

    def __setstate__(self, state: dict[str, Any]) -> None:
        for name, value in state.items():
            object.__setattr__(self, name, value)
        self._observe_containers()


def _default_schema_version() -> str:
    return SUPPORTED_SCHEMA_VERSION


def _is_readable_schema_version(value: Any) -> bool:
    """Whether an import can read a payload written in *value* (F-8)."""
    return str(value) in READABLE_SCHEMA_VERSIONS


def _validate_schema_version(value: Any) -> str:
    """Validate the schema version of a payload and return the current one.

    A payload in an older readable version is migrated on import: what it
    lacks takes its default, so the object built from it is current and
    exports in ``SUPPORTED_SCHEMA_VERSION``.

    Raises:
        ValueError: If the version is not one an import can read.
    """
    version = str(value or _default_schema_version())
    if not _is_readable_schema_version(version):
        raise ValueError(
            "Unsupported schema_version: "
            f"{version}. Expected one of {list(READABLE_SCHEMA_VERSIONS)}"
        )
    return SUPPORTED_SCHEMA_VERSION


def _require_mapping_payload(data: Any) -> Mapping[str, Any]:
    """Reject a deserialization payload that is not a mapping.

    Payloads come from files, commands or model output: a list or a scalar
    where an object is expected must fail with a well-defined ``TypeError``,
    not with an ``AttributeError`` deep inside ``from_dict``.
    """
    if type(data) is dict or isinstance(data, Mapping):
        return data
    raise TypeError(f"Expected a mapping payload, got {type(data).__name__}")


def _require_finite(value: Any, name: str) -> None:
    """Reject NaN, the infinities and ints beyond float range.

    The project refuses non-finite numbers everywhere (``NaN`` has no JSON
    form and breaks equality), so a value type checks its numbers when it is
    built, not only when it is imported. A value that is no number at all is
    not this check's concern (the type annotation and the consumers' own
    checks are), so it passes.

    Raises:
        ValueError: If *value* is NaN, an infinity or an int beyond float range.
    """
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    except TypeError:
        return
    if not finite:
        raise ValueError(f"{name} must be a finite number, got {value!r}")


def _finite_float(value: Any, name: str) -> float:
    """Return *value* as a float after checking it is a finite real number.

    The strict reader for numbers that arrive in a payload or cross an adapter
    boundary: unlike ``float()``, it refuses the string ``"1.5"`` and ``True``
    instead of converting them, so a hostile payload cannot smuggle a number
    in under another type.

    Raises:
        TypeError: If *value* is a ``bool`` or not a real number.
        ValueError: If *value* is NaN, an infinity or too large for a float.
    """
    value_type = type(value)
    if value_type is not float and value_type is not int:
        # Slow path: numpy scalars, Fraction... and everything that is no number.
        if isinstance(value, bool) or not isinstance(value, numbers.Real):
            raise TypeError(f"{name} must be a real number, got {value_type.__name__}")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} is too large for a float") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite (no NaN or Infinity), got {number}")
    return number


def _payload_bool(data: Any, key: str, owner: str, default: bool = False) -> bool:
    """Read an optional boolean field, refusing anything that is not a ``bool``.

    ``bool("false")`` is ``True``: coercing would turn a string, a number or a
    null into the opposite of what the payload says.

    Raises:
        TypeError: If *data* is not a mapping, or the field is present and is
            not a ``bool``.
    """
    payload = _require_mapping_payload(data)
    if key not in payload:
        return default
    value = payload[key]
    if not isinstance(value, bool):
        raise TypeError(
            f"{owner}: '{key}' must be a boolean, got {type(value).__name__}"
        )
    return value


def _require_json_safe(value: Any, where: str) -> None:
    """Check that *value* is plain JSON that every export can write.

    Allowed: ``str``, ``int``, finite ``float``, ``bool``, ``None``, and lists,
    tuples and string-keyed mappings of those. Call it on a value already
    bounded by :func:`_deep_plain_copy` (no cycle, bounded depth).

    Raises:
        TypeError: On a value of another type (a set, a model object...) or a
            mapping key that is not a string.
        ValueError: On NaN or an infinity.
    """
    value_type = type(value)
    if value_type is float:
        _require_finite(value, where)
        return
    if value_type in _ATOMIC_JSON_TYPES:
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    f"{where}: keys must be strings, got {type(key).__name__}"
                )
            _require_json_safe(item, f"{where}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _require_json_safe(item, f"{where}[{index}]")
        return
    raise TypeError(f"{where}: {value_type.__name__} is not a JSON value")


def _plain_json_mapping(value: Any, where: str) -> JsonMap:
    """A copy of the mapping *value* that every export can write.

    The one way a result, a record or a world write takes in free-form data
    (``details``, ``metadata``, context updates): copied, so the caller's
    object is never aliased, and checked to be plain JSON.

    Raises:
        TypeError: If *value* is not a mapping, or holds a set, an object...
        ValueError: On NaN, an infinity, a cycle or nesting too deep.
    """
    if not isinstance(value, Mapping):
        raise TypeError(f"{where} must be a mapping, got {type(value).__name__}")
    plain = _deep_plain_copy(dict(value), where)
    _require_json_safe(plain, where)
    return plain


def _require_text(value: Any, name: str, *, allow_empty: bool = False) -> None:
    """A text field is a ``str`` (``TypeError``), not empty unless allowed.

    For values built in code, where a number in place of a name is a mistake
    to report. Unlike ``_non_null_str`` (payload reads), a null value is a
    ``TypeError`` here and an empty one is refused unless allowed.
    """
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string, got {type(value).__name__}")
    if not value and not allow_empty:
        raise ValueError(f"{name} cannot be empty")


def _require_count(value: Any, name: str, *, minimum: int = 0) -> None:
    """A count or position is an ``int`` (a ``bool`` is not one) >= *minimum*."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer, got {type(value).__name__}")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}, got {value}")


def _optional_field(data: Any, key: str, default: Any = None) -> Any:
    """Read an optional field as it is: no conversion, *default* if absent.

    For fields whose constructor checks the type (a role, a count, a nested
    payload): converting here would hide the wrong type from that check.

    Raises:
        TypeError: If *data* is not a mapping.
    """
    return _require_mapping_payload(data).get(key, default)


def _optional_mapping_from_data(data: Any, key: str, owner: str) -> Mapping[str, Any]:
    """Read an optional mapping field as strictly as a constructor checks it.

    Absent or null is ``{}``; any other value that is not a mapping is refused,
    never read as "nothing" (``_nested_mapping_from_data`` reads an empty list
    as an empty mapping). Not copied: the constructor copies what it gets.

    Raises:
        TypeError: If *data* is not a mapping, or the field is neither null
            nor a mapping.
    """
    value = _optional_field(data, key)
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(
            f"{owner}: '{key}' must be a mapping, got {type(value).__name__}"
        )
    return value


def _normalize_optional_bool(value: Any, *, field_name: str) -> Optional[bool]:
    """Return a tri-state flag (``True``, ``False`` or ``None``) unchanged.

    ``None`` means undetermined and stays ``None``; anything that is not a
    ``bool`` is refused rather than coerced (``bool("false")`` is ``True``).

    Raises:
        TypeError: If *value* is neither a ``bool`` nor ``None``.
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    raise TypeError(f"{field_name} must be a bool or None")


def _require_matching_id(key: Any, object_id: ObjectId, label: str) -> None:
    """Reject an id-keyed payload entry whose key differs from its object's id.

    ``to_dict`` writes ``{id: object}`` mappings; a payload whose key and
    embedded id disagree is corrupt or hostile, and rebuilding it would
    register the object under an id the payload never claimed.

    Raises:
        ValueError: If ``str(key)`` is not *object_id*.
    """
    if object_id != str(key):
        raise ValueError(
            f"{label} key does not match serialized object id: {key} != {object_id}"
        )


def _require_id_keyed(
    entries: Any,
    value_type: type,
    label: str,
    id_of: Callable[[Any], ObjectId] = lambda value: value.id,
) -> None:
    """Check, at construction, an id-keyed mapping of model objects.

    The rule ``from_dict`` enforces through ``_require_matching_id``, preceded
    by the type checks that make reading an id safe: a constructor given a
    malformed container refuses it with ``TypeError`` instead of failing with
    an ``AttributeError`` on the first missing ``.id``.

    Args:
        entries: the mapping to check (``key -> object``).
        value_type: the type every value must have.
        label: names the entries in the error messages.
        id_of: reads the id a value must be filed under (``value.id``).

    Raises:
        TypeError: ``entries`` is not a mapping, or a value is not a
            ``value_type``.
        ValueError: a key differs from the id of its value.
    """
    if not isinstance(entries, Mapping):
        raise TypeError(
            f"{label} entries must be a mapping, got {type(entries).__name__}"
        )
    for key, value in entries.items():
        if not isinstance(value, value_type):
            raise TypeError(
                f"{label} '{key}' must be a {value_type.__name__}, "
                f"got {type(value).__name__}"
            )
        _require_matching_id(key, id_of(value), label)


def _required_field(data: Any, key: str, owner: str) -> Any:
    """Read a field a payload must carry, whatever its value.

    Unlike ``_require_non_null_value`` it does not refuse an explicit null:
    the caller's own validation decides what a null means. *owner* names the
    ``from_dict`` for the error message.

    Raises:
        TypeError: If *data* is not a mapping.
        ValueError: If *key* is absent.
    """
    payload = _require_mapping_payload(data)
    if key not in payload:
        raise ValueError(f"{owner}: missing required key {key!r}")
    return payload[key]


def _non_null_str(value: Any, name: str) -> str:
    """Return *value*, an identifier or name: a string, never null.

    Nothing is converted: ``str(None)`` would be ``"None"`` and ``str(3)``
    ``"3"``, so a payload could smuggle in an id its producer never wrote as
    one. An export always writes strings, so a canonical payload reads back.

    Raises:
        ValueError: If *value* is None.
        TypeError: If *value* is not a string.
    """
    if value is None:
        raise ValueError(f"{name} cannot be null")
    if not isinstance(value, str):
        raise TypeError(
            f"{name} must be a string, got {type(value).__name__}"
            f"{_non_string_hint(value)}"
        )
    return value


def _non_string_hint(value: Any) -> str:
    """How to fix a number or a boolean found where a string is expected.

    The usual source is a hand-written YAML scalar (``id: 3``). It is refused,
    not converted: the parser has already lost the text (``007`` reads as
    ``7``, ``1.10`` as ``1.1``), so the fix belongs in the file. The one
    wording of that advice, for ``from_dict`` and the validators alike.
    """
    if isinstance(value, (bool, int, float)):
        return (
            ". In YAML, quote an id or a name that reads as a number or a"
            ' boolean ("3", not 3)'
        )
    return ""


def _required_string(data: Any, key: str, owner: str) -> str:
    """Read an identifier or name field a payload must carry, null refused.

    Raises:
        TypeError: If *data* is not a mapping.
        ValueError: If *key* is absent or null.
    """
    return _non_null_str(_required_field(data, key, owner), f"{owner}: '{key}'")


def _require_non_null_value(data: Mapping[str, Any], key: str) -> Any:
    """Read a required field and reject explicit null values."""
    value = _require_mapping_payload(data).get(key)
    if value is None:
        raise ValueError(f"Field '{key}' cannot be null")
    return value


def _require_non_null_mapping(data: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """Read a required mapping field and reject non-mapping payloads."""
    value = _require_non_null_value(data, key)
    if not isinstance(value, Mapping):
        raise ValueError(f"Field '{key}' must be a mapping")
    return value


def _require_payload_strings(
    owner: Any,
    required: Iterable[str] = (),
    optional: Iterable[str] = (),
) -> None:
    """Apply, at construction, the string rule ``from_dict`` applies on import.

    ``from_dict`` reads ids and names with ``_require_non_null_string``
    (*required*) or ``_str_from_data`` (*optional*: null reads as the
    default), and converts nothing. Checking the same fields of *owner* with
    the same function keeps the library from building an object it then
    refuses to re-import.

    Raises:
        ValueError: If a required field is null.
        TypeError: If a field holds anything but a string.
    """
    owner_name = type(owner).__name__
    for field_name in required:
        _non_null_str(getattr(owner, field_name), f"{owner_name} {field_name}")
    for field_name in optional:
        value = getattr(owner, field_name)
        if value is not None:
            _non_null_str(value, f"{owner_name} {field_name}")


def _require_non_null_string(data: Mapping[str, Any], key: str) -> str:
    """Read a required string field; a null or a non-string is refused.

    Raises:
        ValueError: If the field is missing or null.
        TypeError: If it is not a string (no conversion, see ``_non_null_str``).
    """
    return _non_null_str(_require_non_null_value(data, key), f"Field '{key}'")


def _require_non_empty(value: Any, error_message: str) -> None:
    """Raise ValueError when a required value is empty/falsy."""
    if not value:
        raise ValueError(error_message)


def _validated_unit_interval(value: Any, error_message: str) -> float:
    """Validate and normalize a numeric value constrained to [0, 1]."""
    numeric_value = float(value)
    if not 0.0 <= numeric_value <= 1.0:
        raise ValueError(error_message)
    return numeric_value


def _require_in(
    value: Any,
    allowed_values: Collection[Any],
    error_message: str,
) -> None:
    """Raise ValueError when value is not present in the allowed set."""
    if isinstance(allowed_values, (str, bytes)):
        raise TypeError("allowed_values must be a non-string collection")
    if value not in allowed_values:
        raise ValueError(error_message)


def _relation_targets(name: Any, targets: Any) -> List[ObjectId]:
    """Normalize one relation's targets, rejecting non-list payloads.

    A bare string would otherwise be split into one target per character.
    """
    if isinstance(targets, (str, bytes)) or not isinstance(
        targets, (list, tuple, set, frozenset)
    ):
        raise ValueError(f"Relation '{name}' targets must be a list of object ids")
    return [_non_null_str(item, f"A target of relation '{name}'") for item in targets]


def _validated_model_object_kwargs(
    data: Mapping[str, Any],
) -> JsonMap:
    """Validate and normalize common ModelObject payload fields.

    Every returned container is an independent plain copy: the built object
    never aliases the payload it was built from.
    """
    return {
        "id": _require_non_null_string(data, "id"),
        "object_type": _require_non_null_string(data, "object_type"),
        "schema_version": _validate_schema_version(data.get("schema_version")),
        "attributes": _dict_from_data(data, "attributes"),
        "relations": {
            _non_null_str(key, "A relation name"): _relation_targets(key, value)
            for key, value in _dict_from_data(data, "relations").items()
        },
        "state": _dict_from_data(data, "state"),
        "context": _dict_from_data(data, "context"),
        "provenance": _dict_from_data(data, "provenance"),
    }


def _base_kwargs_from_typed_payload(
    data: Mapping[str, Any],
    default_object_type: str,
) -> JsonMap:
    """Build normalized base kwargs for a concrete ModelObject subtype."""
    payload = dict(_require_mapping_payload(data))
    payload["object_type"] = payload.get("object_type") or default_object_type
    return _validated_model_object_kwargs(payload)


def _dict_from_data(data: Mapping[str, Any], key: str, default: Any = None) -> JsonMap:
    """Extract a dict field from deserialized data, with null-safe defaults.

    This helper consolidates the common pattern of safely extracting dictionary
    fields during deserialization:
    - If the field is None or missing, returns an empty dict or the default
    - If the field is anything else that is not a Mapping, raises: a list or
      a string where a map belongs is a malformed payload, not "no entries"
    - Otherwise returns an independent plain copy of the value, so the object
      being built never aliases the payload (or the object that produced it)

    Usage example:
        metadata = _dict_from_data(data, "metadata")
        # replaces: metadata=dict(data.get("metadata") or {})

    Args:
        data: The source data mapping (typically from from_dict payload)
        key: The field name to extract
        default: Optional default value if field is None/missing/invalid

    Returns:
        A JsonMap (dict[str, Any]) with the extracted value or safe default

    Raises:
        TypeError: If *data* itself is not a mapping.
    """
    value = _require_mapping_payload(data).get(key)
    if value is None:
        return dict(default) if isinstance(default, Mapping) else {}
    if not isinstance(value, Mapping):
        raise TypeError(f"Field '{key}' must be a mapping, got {type(value).__name__}")

    # Level 1 is the mapping itself, so its items start at level 2.
    return {
        item_key: _deep_plain_copy(item, key, 2) for item_key, item in value.items()
    }


def _str_from_data(data: Mapping[str, Any], key: str, default: str = "") -> str:
    """Extract a string field from deserialized data, with null-safe defaults.

    This helper consolidates the common pattern of safely extracting string fields
    during deserialization:
    - If the field is None, missing or empty, returns the provided default
    - Otherwise the value must already be a string: nothing is converted

    Usage example:
        status = _str_from_data(data, "status", "active")
        # replaces: status=str(data.get("status") or "active")

    This pattern is used throughout the model layer for optional string fields
    that have meaningful defaults (F-1, canonical serialization).

    Args:
        data: The source data mapping (typically from from_dict payload)
        key: The field name to extract
        default: The default string value if field is None/missing

    Returns:
        A string with the extracted value or the provided default

    Raises:
        TypeError: If *data* itself is not a mapping.
    """
    value = _require_mapping_payload(data).get(key)
    if value is None or value == "":
        return default
    if not isinstance(value, str):
        raise TypeError(f"Field '{key}' must be a string, got {type(value).__name__}")
    return value


def _nested_mapping_from_data(data: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    """Read a mapping of nested payloads (id -> payload), without copying.

    A missing, null or empty value yields an empty mapping. Anything else that
    is not a mapping raises: a list where the canonical form expects a mapping
    must not be silently read as "no entries".

    Raises:
        TypeError: If *data* is not a mapping or the field has a wrong type.
    """
    value = _require_mapping_payload(data).get(key)
    if not value:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"Field '{key}' must be a mapping, got {type(value).__name__}")
    return value


def _nested_list_from_data(data: Mapping[str, Any], key: str) -> List[Any]:
    """Read a list of nested payloads or ids, as a new list.

    A missing, null or empty value yields an empty list. A string would be
    iterated character by character and a mapping key by key, so both raise.

    Raises:
        TypeError: If *data* is not a mapping or the field has a wrong type.
    """
    value = _require_mapping_payload(data).get(key)
    if not value:
        return []
    if not isinstance(value, (list, tuple)):
        raise TypeError(f"Field '{key}' must be a list, got {type(value).__name__}")
    return list(value)


def _first_node_on_cycle(
    successors: Mapping[ObjectId, Iterable[ObjectId]],
    start_nodes: Iterable[ObjectId],
) -> ObjectId | None:
    """Return a node that closes a cycle reachable from *start_nodes*, if any.

    Iterative depth-first search, so a long chain (a hierarchy thousands of
    levels deep in an imported payload) cannot exhaust the interpreter stack.
    Successor ids missing from *successors* are treated as leaves.
    """
    on_path, done = 1, 2
    state: dict[ObjectId, int] = {}
    for start in start_nodes:
        if start in state:
            continue
        state[start] = on_path
        stack = [(start, iter(successors.get(start, ())))]
        while stack:
            node_id, pending = stack[-1]
            successor = next(pending, None)
            if successor is None:
                state[node_id] = done
                stack.pop()
            elif state.get(successor) == on_path:
                return successor
            elif successor not in state:
                state[successor] = on_path
                stack.append((successor, iter(successors.get(successor, ()))))
    return None


def _context_payload(
    context: Mapping[str, Any],
    owner_name: str,
) -> tuple[JsonMap, ObjectId]:
    """Return a ``from_context`` payload copy together with its required id."""
    payload = dict(_require_mapping_payload(context))
    object_id = str(payload.get("id") or "")
    if not object_id:
        raise ValueError(f"{owner_name}.from_context requires non-empty 'id'")
    return payload, object_id


def _metadata_with_promoted_keys(
    payload: Mapping[str, Any],
    promoted_keys: Iterable[str],
) -> JsonMap:
    """Return payload metadata, promoting top-level keys it does not define."""
    metadata = dict(payload.get("metadata") or {})
    for key in promoted_keys:
        if key in payload and key not in metadata:
            metadata[key] = payload[key]
    return metadata


def _generate_from_context(cls: type[_ModelT], generation_context: Any) -> _ModelT:
    """Generate one object of type *cls* through the generation pipeline.

    Single implementation behind every ``from_context`` entry point: generate
    with structural validation, refuse an invalid result, check the type.

    The generation and validation layers import the model layer, so they are
    imported here, inside the function body; a module-level import would be
    circular.
    """
    from ometeotl_core.generation import ContextualGenerationPipeline
    from ometeotl_core.validation import (
        StructuralValidator,
        ValidationException,
        ValidationPipeline,
    )

    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[StructuralValidator()])
    )
    result = pipeline.generate(generation_context)
    if result.validation is not None and not result.validation.valid:
        raise ValidationException(result.validation)
    if not isinstance(result.generated, cls):
        raise TypeError(
            f"{cls.__name__}.from_context expected generated {cls.__name__}, "
            f"got {type(result.generated).__name__}"
        )
    return result.generated


@dataclass
class ModelObject:
    """A base class for all objects in the model.

    It contains the common fields and methods that all objects share.
    It is voluntarily designed to be as simple as possible, and to be easily
    extendable by subclasses. It should not contain any logic that is specific
    to a particular object_type of object, but rather should be a generic
    container for data that can be used by subclasses. No specific hypothesis
    about the actors, resources, perceptions, objectifs should be included.
    """

    id: ObjectId
    object_type: str
    schema_version: SchemaVersion = field(default_factory=_default_schema_version)
    attributes: JsonMap = field(default_factory=dict)
    relations: RelationMap = field(default_factory=dict)
    state: JsonMap = field(default_factory=dict)
    context: JsonMap = field(default_factory=dict)
    provenance: JsonMap = field(default_factory=dict)
    # The guard is ownership, not content: it is bound to the owning world (or
    # to nothing), so letting it into __eq__ made two objects with identical
    # data unequal, and an object unequal to its own round trip.
    _mutation_guard: MutationGuard = field(
        default=_no_mutation_guard, init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        """Terminal hook for the cooperative __post_init__ chain.

        Every model object is current: a readable older ``schema_version``
        is migrated, an unknown one refused, as on import (F-8). An object
        therefore never exports one version next to another's fields. Ids,
        types and relations follow the string rule of ``from_dict``, so an
        export always re-imports.
        """
        self.schema_version = _validate_schema_version(self.schema_version)
        _require_payload_strings(self, ("id", "object_type"))
        if isinstance(self.relations, Mapping):
            for name, targets in self.relations.items():
                _non_null_str(name, "A relation name")
                _relation_targets(name, targets)

    def __deepcopy__(self, memo: dict[int, Any]) -> "ModelObject":
        """Deep-copy every field except the mutation guard.

        The guard is normally a bound method of the owning world. Following
        it would copy that entire world for each copied object: quadratic
        cost for a sensor pass, and a hidden copy of ontological reality
        carried by every perceived element. A copy is therefore detached
        (freely mutable) unless its owner is part of the same copy, in which
        case it is re-bound to the copied owner. See ``_guard_for_copy``.
        """
        clone: ModelObject = type(self).__new__(type(self))
        memo[id(self)] = clone
        guard: MutationGuard = _no_mutation_guard
        for name, value in vars(self).items():
            if name == "_mutation_guard":
                guard = _guard_for_copy(value, memo)
            else:
                object.__setattr__(clone, name, copy.deepcopy(value, memo))
        object.__setattr__(clone, "_mutation_guard", guard)
        if guard is not _no_mutation_guard:
            clone.set_mutation_guard(guard)
        return clone

    def __copy__(self) -> "ModelObject":
        """Shallow copy, sharing every attribute, the guard included.

        Defined so that ``copy.copy`` keeps its usual meaning instead of
        going through ``__getstate__``, which drops the guard for pickling.
        """
        clone: ModelObject = type(self).__new__(type(self))
        clone.__dict__.update(vars(self))
        return clone

    def __getstate__(self) -> dict[str, Any]:
        """Pickle every field except the mutation guard.

        Same rule as ``__deepcopy__``: the guard is a bound method of the
        owning world, so pickling it would pickle that whole world, and a
        hidden copy of reality with every object. An unpickled object is
        detached (freely mutable); a world unpickled with it guards it again
        (``World.__setstate__``).
        """
        state = dict(vars(self))
        state["_mutation_guard"] = _no_mutation_guard
        return state

    def set_mutation_guard(self, mutation_guard: MutationGuard) -> None:
        """Attach a guard used to reject unsanctioned direct mutations."""
        self._mutation_guard = mutation_guard
        self.attributes = _wrap_mutable_value(self.attributes, mutation_guard)
        self.relations = _wrap_mutable_value(self.relations, mutation_guard)
        self.state = _wrap_mutable_value(self.state, mutation_guard)
        self.context = _wrap_mutable_value(self.context, mutation_guard)
        self.provenance = _wrap_mutable_value(self.provenance, mutation_guard)

    def release_mutation_guard(self) -> None:
        """Detach this object from the owner that was guarding it.

        Called when the object leaves that owner (for instance when it is
        unregistered from a world): it becomes freely mutable again and keeps
        no reference to its former owner.
        """
        self.set_mutation_guard(_no_mutation_guard)

    def add_relation(self, name: str, target_id: ObjectId) -> None:
        """Add a relation to another object."""
        self._manage_relation(name, target_id, add=True)

    def remove_relation(self, name: str, target_id: ObjectId) -> None:
        """Remove a relation to another object."""
        self._manage_relation(name, target_id, add=False)

    def _manage_relation(
        self,
        rel_name: str,
        target_id: ObjectId,
        add: bool = True,
    ) -> None:
        """Generic add/remove for relations. Used by subclasses."""
        if not rel_name:
            raise ValueError("Relation name cannot be empty")
        if not target_id:
            raise ValueError("Target ID cannot be empty")

        if rel_name not in self.relations:
            if not add:
                return
            self.relations[rel_name] = []
        rel_list: List[ObjectId] = self.relations[rel_name]
        _edit_relation_ids(rel_list, target_id, add=add)
        if not rel_list:
            del self.relations[rel_name]

    def set_attribute(self, key: str, value: Any) -> None:
        """Set an attribute on the object."""
        if not key:
            raise ValueError("Attribute key cannot be empty")
        self.attributes[key] = value

    def set_state(self, key: str, value: Any) -> None:
        """Set a state value on the object."""
        if not key:
            raise ValueError("State key cannot be empty")
        self.state[key] = value

    def set_provenance(self, key: str, value: Any) -> None:
        """Set a provenance value on the object."""
        if not key:
            raise ValueError("Provenance key cannot be empty")
        self.provenance[key] = value

    def add_to_attribute_list(self, attr_name: str, item: Any) -> None:
        """Add an item to a list attribute, avoiding duplicates."""
        if not attr_name:
            raise ValueError("Attribute name cannot be empty")
        if item is None or (isinstance(item, str) and not item):
            raise ValueError("Item cannot be empty")
        lst = self.attributes.get(attr_name, [])
        if item not in lst:
            lst.append(item)
            # Sort if all strings
            if lst and all(isinstance(x, str) for x in lst):
                lst.sort()
            self.attributes[attr_name] = lst

    def remove_from_attribute_list(self, attr_name: str, item: Any) -> None:
        """Remove an item from a list attribute."""
        if not attr_name:
            raise ValueError("Attribute name cannot be empty")
        lst = self.attributes.get(attr_name, [])
        if item in lst:
            lst.remove(item)
            if not lst:
                self.attributes.pop(attr_name, None)
            else:
                self.attributes[attr_name] = lst

    def to_dict(self) -> JsonMap:
        """Convert the object to a dictionary representation."""
        return {
            "id": self.id,
            "object_type": self.object_type,
            "schema_version": self.schema_version,
            "attributes": _canonical_json_map(self.attributes),
            "relations": {
                key: sorted(str(value) for value in values)
                for key, values in sorted(self.relations.items())
            },
            "state": _canonical_json_map(self.state),
            "context": _canonical_json_map(self.context),
            "provenance": _canonical_json_map(self.provenance),
        }

    def to_llm_view(self) -> JsonMap:
        """Return a language-model-oriented view of this object.

        The implementation is intentionally centralized here so subclasses can
        inherit a consistent export surface while the specialized formatting
        remains in the dedicated IO layer.
        """
        from ometeotl_core.io.llm_export import LLMViewBuilder, LLMViewContext

        return LLMViewBuilder().view_for(self, context=LLMViewContext())

    def _base_kwargs(self) -> "JsonMap":
        """Return the base keyword arguments shared by all ModelObject subclasses.

        Intended for use inside subclass ``from_dict`` implementations to avoid
        repeating the eight common field assignments.
        """
        return {
            "id": self.id,
            "object_type": self.object_type,
            "schema_version": self.schema_version,
            "attributes": _deep_plain_copy(self.attributes),
            "relations": _deep_plain_copy(self.relations),
            "state": _deep_plain_copy(self.state),
            "context": _deep_plain_copy(self.context),
            "provenance": _deep_plain_copy(self.provenance),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ModelObject":
        return cls(**_validated_model_object_kwargs(data))
