"""Tests for ometeotl_core.model.base."""

import copy

import pytest

from ometeotl_core.model.base import (
    GuardedJsonDict,
    GuardedJsonList,
    ModelObject,
    _canonical_json,
    _canonical_json_map,
    _dict_from_data,
    _finite_float,
    _nested_list_from_data,
    _nested_mapping_from_data,
    _no_mutation_guard,
    _payload_bool,
    _str_from_data,
    _wrap_mutable_value,
)
from ometeotl_core.model.world import World


def test_model_object_instantiation():
    """Verify that the base model object instantiates correctly."""
    obj = ModelObject(id="obj-1", object_type="generic")

    assert obj.id == "obj-1"
    assert obj.object_type == "generic"
    assert isinstance(obj.attributes, dict)
    assert isinstance(obj.relations, dict)
    assert isinstance(obj.state, dict)
    assert isinstance(obj.context, dict)
    assert isinstance(obj.provenance, dict)


def test_model_object_add_relation():
    """Verify that a simple relation can be added without duplicates."""
    obj = ModelObject(id="obj-1", object_type="generic")

    obj.add_relation("linkedto", "obj-2")
    obj.add_relation("linkedto", "obj-2")

    assert "linkedto" in obj.relations
    assert obj.relations["linkedto"] == ["obj-2"]


def test_empty_relation_name_raises():
    """Verify that a relation without a name is rejected."""
    obj = ModelObject(id="obj-1", object_type="generic")

    with pytest.raises(ValueError):
        obj.add_relation("", "obj-2")


def test_empty_target_id_raises():
    """Verify that a relation without a target is rejected."""
    obj = ModelObject(id="obj-1", object_type="generic")

    with pytest.raises(ValueError):
        obj.add_relation("linkedto", "")


def test_model_object_from_dict_null_optional_maps_defaults_empty():
    """ModelObject.from_dict should treat null optional maps as empty dicts."""
    obj = ModelObject.from_dict(
        {
            "id": "obj-null-1",
            "object_type": "generic",
            "attributes": None,
            "relations": None,
            "state": None,
            "context": None,
            "provenance": None,
        }
    )
    assert obj.attributes == {}
    assert obj.relations == {}
    assert obj.state == {}
    assert obj.context == {}
    assert obj.provenance == {}


def test_model_object_from_dict_null_required_raises():
    """ModelObject.from_dict should reject null required identity fields."""
    with pytest.raises(ValueError):
        ModelObject.from_dict({"id": None, "object_type": "generic"})
    with pytest.raises(ValueError):
        ModelObject.from_dict({"id": "obj-1", "object_type": None})


def test_model_object_from_dict_rejects_unsupported_schema_version():
    """Schema version mismatches must be rejected (F-8)."""
    with pytest.raises(ValueError):
        ModelObject.from_dict(
            {
                "id": "obj-schema-1",
                "object_type": "generic",
                "schema_version": "2.0",
            }
        )


def test_str_from_data_empty_string_uses_default() -> None:
    """_str_from_data should treat empty strings like missing values."""
    payload = {"status": ""}
    assert _str_from_data(payload, "status", "active") == "active"


def test_str_from_data_zero_is_preserved() -> None:
    """_str_from_data should preserve non-empty falsy values by coercion."""
    payload = {"priority": 0}
    assert _str_from_data(payload, "priority", "1") == "0"


def test_dict_from_data_returns_copied_default_mapping() -> None:
    """_dict_from_data should return a copy of default mapping, not alias it."""
    default_map = {"k": "v"}
    extracted = _dict_from_data({}, "metadata", default_map)
    extracted["k"] = "changed"
    assert default_map == {"k": "v"}
    assert extracted == {"k": "changed"}


def test_dict_from_data_invalid_value_falls_back_to_default_copy() -> None:
    """_dict_from_data should use default mapping for non-mapping input."""
    default_map = {"safe": True}
    extracted = _dict_from_data({"metadata": 42}, "metadata", default_map)
    assert extracted == {"safe": True}
    assert extracted is not default_map


# ---------------------------------------------------------------------------
# Guarded containers: every in-place mutation goes through the guard
# ---------------------------------------------------------------------------


def _denying_guard() -> None:
    raise PermissionError("denied")


def test_guarded_dict_in_place_union_goes_through_guard():
    """``d |= other`` must not write past the mutation guard."""
    guarded = GuardedJsonDict({"a": 1}, _denying_guard)

    with pytest.raises(PermissionError):
        guarded |= {"b": 2}

    assert dict(guarded) == {"a": 1}


def test_guarded_dict_in_place_union_wraps_nested_values_when_allowed():
    """An allowed ``|=`` behaves like update and keeps nested values guarded."""
    guarded = GuardedJsonDict({"a": 1}, _no_mutation_guard)

    guarded |= {"nested": {"k": [1]}}

    assert guarded == {"a": 1, "nested": {"k": [1]}}
    assert isinstance(guarded, GuardedJsonDict)
    assert isinstance(guarded["nested"], GuardedJsonDict)
    assert isinstance(guarded["nested"]["k"], GuardedJsonList)


def test_guarded_list_in_place_repeat_goes_through_guard():
    """``lst *= n`` must not write past the mutation guard."""
    guarded = GuardedJsonList(["a"], _denying_guard)

    with pytest.raises(PermissionError):
        guarded *= 2

    assert list(guarded) == ["a"]


def test_guarded_list_in_place_repeat_when_allowed():
    """An allowed ``*=`` repeats the list and keeps the guarded type."""
    guarded = GuardedJsonList(["a"], _no_mutation_guard)

    guarded *= 2

    assert list(guarded) == ["a", "a"]
    assert isinstance(guarded, GuardedJsonList)


def test_guarded_dict_pop_matches_plain_dict_semantics():
    """pop() on a missing key raises unless a default is given, like dict."""
    guarded = GuardedJsonDict({"a": 1}, _no_mutation_guard)

    assert guarded.pop("a") == 1
    assert guarded.pop("missing", None) is None
    assert guarded.pop("missing", "fallback") == "fallback"
    with pytest.raises(KeyError):
        guarded.pop("missing")


def test_wrapping_a_container_owned_elsewhere_copies_it():
    """A container bound to another guard is copied, never re-bound in place."""

    def owner_a_denies() -> None:
        raise PermissionError("owner A denies")

    owned_by_a = GuardedJsonDict({"profile": {"k": 1}}, owner_a_denies)
    owned_by_b = GuardedJsonDict({}, _no_mutation_guard)

    owned_by_b["profile"] = owned_by_a["profile"]

    assert owned_by_b["profile"] is not owned_by_a["profile"]
    owned_by_b["profile"]["k"] = 2
    assert owned_by_a["profile"]["k"] == 1
    with pytest.raises(PermissionError):
        owned_by_a["profile"]["k"] = 3


def test_wrapping_a_container_with_its_own_guard_keeps_identity():
    """Re-wrapping with the same guard is a no-op, not a copy."""
    guarded = GuardedJsonDict({"a": {"b": 1}}, _no_mutation_guard)

    assert _wrap_mutable_value(guarded, _no_mutation_guard) is guarded


# ---------------------------------------------------------------------------
# Isolation: from_dict, to_dict and deepcopy never alias live state
# ---------------------------------------------------------------------------


def test_from_dict_does_not_alias_the_payload():
    """Mutating a rebuilt object never changes the payload it came from."""
    payload = {
        "id": "obj-alias-1",
        "object_type": "generic",
        "attributes": {"profile": {"k": [1]}},
        "state": {"s": {"n": 1}},
    }

    obj = ModelObject.from_dict(payload)
    obj.attributes["profile"]["k"].append(2)
    obj.state["s"]["n"] = 99

    assert payload["attributes"]["profile"]["k"] == [1]
    assert payload["state"]["s"]["n"] == 1


def test_from_dict_of_to_dict_shares_nothing_with_the_original():
    """A serialization round trip yields a fully independent object."""
    original = ModelObject(
        id="obj-alias-2",
        object_type="generic",
        attributes={"profile": {"k": [1]}},
    )

    clone = ModelObject.from_dict(original.to_dict())
    clone.attributes["profile"]["k"].append(2)

    assert original.attributes["profile"]["k"] == [1]


def test_to_dict_returns_plain_canonical_independent_containers():
    """to_dict output is plain, ordered at every depth, and insulated."""
    obj = ModelObject(
        id="obj-export-1",
        object_type="generic",
        attributes={"z": 1, "profile": {"b": [1, {"y": 1, "x": 2}], "a": 1}},
    )
    obj.set_mutation_guard(_denying_guard)

    exported = obj.to_dict()

    assert type(exported["attributes"]) is dict
    assert type(exported["attributes"]["profile"]) is dict
    assert type(exported["attributes"]["profile"]["b"]) is list
    assert list(exported["attributes"]) == ["profile", "z"]
    assert list(exported["attributes"]["profile"]) == ["a", "b"]
    assert list(exported["attributes"]["profile"]["b"][1]) == ["x", "y"]

    # The export is not guarded and does not leak back into the object.
    exported["attributes"]["profile"]["b"].append("mutated")
    assert obj.attributes["profile"]["b"] == [1, {"y": 1, "x": 2}]


def test_canonical_json_map_keeps_insertion_order_for_unorderable_keys():
    """Keys that cannot be compared keep their insertion order."""
    canonical = _canonical_json_map({"b": 1, 0: 2, "a": 3})

    assert list(canonical) == ["b", 0, "a"]


def test_deepcopy_detaches_the_copy_from_an_outside_guard_owner():
    """Copying a guarded object must neither copy nor keep the guard's owner."""

    class Owner:
        def __init__(self) -> None:
            self.copies = 0

        def guard(self) -> None:
            raise PermissionError("owner denies")

        def __deepcopy__(self, memo):
            self.copies += 1
            return self

    owner = Owner()
    obj = ModelObject(
        id="obj-copy-1",
        object_type="generic",
        attributes={"profile": {"k": 1}},
    )
    obj.set_mutation_guard(owner.guard)

    clone = copy.deepcopy(obj)

    assert owner.copies == 0
    assert clone._mutation_guard is _no_mutation_guard
    clone.attributes["profile"]["k"] = 2
    assert obj.attributes["profile"]["k"] == 1
    with pytest.raises(PermissionError):
        obj.attributes["profile"]["k"] = 3


# ---------------------------------------------------------------------------
# Hostile payloads fail with well-defined errors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("payload", [5, "text", ["id", "x"], None])
def test_from_dict_rejects_non_mapping_payload_with_type_error(payload):
    """A scalar or a list where an object is expected raises TypeError."""
    with pytest.raises(TypeError, match="Expected a mapping payload"):
        ModelObject.from_dict(payload)


def test_from_dict_rejects_string_relation_targets():
    """A bare string must not be split into one target per character."""
    with pytest.raises(ValueError, match="targets must be a list"):
        ModelObject.from_dict(
            {
                "id": "obj-rel-1",
                "object_type": "generic",
                "relations": {"linkedto": "abc"},
            }
        )


def test_nested_list_from_data_contract():
    """Empty values read as empty; a wrong non-empty type raises TypeError."""
    assert _nested_list_from_data({}, "items") == []
    assert _nested_list_from_data({"items": None}, "items") == []
    assert _nested_list_from_data({"items": ("a", "b")}, "items") == ["a", "b"]
    for wrong in ("abc", {"a": 1}, 5):
        with pytest.raises(TypeError, match="must be a list"):
            _nested_list_from_data({"items": wrong}, "items")
    with pytest.raises(TypeError, match="Expected a mapping payload"):
        _nested_list_from_data(["not", "a", "mapping"], "items")


def test_nested_mapping_from_data_contract():
    """Empty values read as empty; a wrong non-empty type raises TypeError."""
    nested = {"a": {"id": "a"}}

    assert _nested_mapping_from_data({}, "items") == {}
    assert _nested_mapping_from_data({"items": []}, "items") == {}
    assert _nested_mapping_from_data({"items": nested}, "items") is nested
    for wrong in ("abc", [1], 5):
        with pytest.raises(TypeError, match="must be a mapping"):
            _nested_mapping_from_data({"items": wrong}, "items")


class TestStrictPayloadReaders:
    """_finite_float and _payload_bool read; they never coerce."""

    @pytest.mark.parametrize("value", [1, 2.5, -0.0, 10**20])
    def test_finite_float_returns_a_float(self, value):
        """Plain numbers come back as floats."""
        result = _finite_float(value, "w")
        assert type(result) is float and result == value

    def test_finite_float_accepts_other_real_numbers(self):
        """A Fraction (or a numpy scalar) is a real number too."""
        from fractions import Fraction

        assert _finite_float(Fraction(1, 4), "w") == 0.25

    @pytest.mark.parametrize("value", ["1.5", "nan", True, False, None, [1], 1j])
    def test_finite_float_refuses_what_is_no_real_number(self, value):
        """``float("1.5")`` and ``float(True)`` would convert: refused instead."""
        with pytest.raises(TypeError, match="w must be a real number"):
            _finite_float(value, "w")

    @pytest.mark.parametrize(
        "value", [float("nan"), float("inf"), -float("inf"), 10**400]
    )
    def test_finite_float_refuses_non_finite_numbers(self, value):
        """NaN, the infinities and ints beyond float range are ValueError."""
        with pytest.raises(ValueError, match="^w "):
            _finite_float(value, "w")

    def test_payload_bool_reads_booleans_and_defaults(self):
        """A real boolean is returned; an absent key gives the default."""
        assert _payload_bool({"f": True}, "f", "Owner") is True
        assert _payload_bool({"f": False}, "f", "Owner", default=True) is False
        assert _payload_bool({}, "f", "Owner") is False
        assert _payload_bool({}, "f", "Owner", default=True) is True

    @pytest.mark.parametrize("value", ["false", "true", 0, 1, None, []])
    def test_payload_bool_refuses_what_is_no_boolean(self, value):
        """``bool("false")`` is True: anything but a bool is a TypeError."""
        with pytest.raises(TypeError, match="Owner: 'f' must be a boolean"):
            _payload_bool({"f": value}, "f", "Owner")

    def test_payload_bool_refuses_a_payload_that_is_no_mapping(self):
        """The payload itself is checked first."""
        with pytest.raises(TypeError):
            _payload_bool(["f"], "f", "Owner")


def test_canonical_json_turns_excessive_nesting_into_value_error():
    """Callers fall back on ValueError: a bare RecursionError must not escape."""
    deep: list = []
    for _ in range(100_000):
        deep = [deep]
    with pytest.raises(ValueError, match="nested too deeply"):
        _canonical_json(deep)


def test_model_objects_compare_by_content_not_by_guard():
    """The mutation guard is ownership, not content: it stays out of ``==``."""
    left = ModelObject(id="same", object_type="generic", attributes={"a": 1})
    right = ModelObject(id="same", object_type="generic", attributes={"a": 1})
    world = World(id="guard-owner")
    world.register_object(left)  # left now carries the world's guard

    assert left == right
    assert left != ModelObject(id="same", object_type="generic", attributes={"a": 2})
