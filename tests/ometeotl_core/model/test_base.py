"""Tests for ometeotl_core.model.base."""

import copy

import pytest

from ometeotl_core.model.base import (
    MAX_PAYLOAD_DEPTH,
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
from ometeotl_core.model.objects import GenericObject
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


@pytest.mark.parametrize("value", [0, 3, 1.5, True, ["a"], {"a": 1}])
def test_str_from_data_refuses_what_is_not_a_string(value) -> None:
    """_str_from_data no longer converts: ``0`` is not the string ``"0"``."""
    with pytest.raises(TypeError, match="must be a string"):
        _str_from_data({"priority": value}, "priority", "1")


def test_dict_from_data_returns_copied_default_mapping() -> None:
    """_dict_from_data should return a copy of default mapping, not alias it."""
    default_map = {"k": "v"}
    extracted = _dict_from_data({}, "metadata", default_map)
    extracted["k"] = "changed"
    assert default_map == {"k": "v"}
    assert extracted == {"k": "changed"}


@pytest.mark.parametrize("value", [42, "text", ["a"], True])
def test_dict_from_data_refuses_what_is_not_a_mapping(value) -> None:
    """A list or a string where a map belongs is malformed, not "no entries"."""
    with pytest.raises(TypeError, match="must be a mapping"):
        _dict_from_data({"metadata": value}, "metadata", {"safe": True})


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


# ---------------------------------------------------------------------------
# Export depth: the export refuses what no import would read back
# ---------------------------------------------------------------------------


def _nested(levels):
    value = 1
    for _ in range(levels):
        value = {"k": value}
    return value


def test_export_writes_a_map_as_deep_as_an_import_reads():
    """A field nested to the import limit exports and reads back."""
    obj = ModelObject(id="o", object_type="generic")
    obj.attributes["x"] = _nested(MAX_PAYLOAD_DEPTH - 1)

    assert ModelObject.from_dict(obj.to_dict()) == obj


@pytest.mark.parametrize("levels", [MAX_PAYLOAD_DEPTH, 5000])
def test_export_refuses_a_map_deeper_than_an_import_reads(levels):
    """ValueError, never a RecursionError, however deep."""
    obj = ModelObject(id="o", object_type="generic")
    obj.attributes["x"] = _nested(levels)

    with pytest.raises(ValueError, match="deeper than"):
        obj.to_dict()


def _wrapped(leaf, levels):
    value = leaf
    for _ in range(levels):
        value = {"k": value}
    return value


@pytest.mark.parametrize("leaf", [1, {}, [], {"k": 1}], ids=repr)
@pytest.mark.parametrize("levels", range(MAX_PAYLOAD_DEPTH - 3, MAX_PAYLOAD_DEPTH + 1))
def test_export_and_import_agree_on_the_depth_limit(leaf, levels):
    """Around the limit, whatever the leaf: an empty mapping one level too
    deep was exported, then refused by the import (code review)."""
    value = _wrapped(leaf, levels)
    try:
        ModelObject.from_dict(
            {"id": "o", "object_type": "generic", "attributes": value}
        )
        imports = True
    except ValueError:
        imports = False
    obj = ModelObject(id="o", object_type="generic")
    obj.attributes.update(value)
    try:
        obj.to_dict()
        exports = True
    except ValueError:
        exports = False

    assert exports is imports


def test_export_refuses_a_value_that_contains_itself():
    """A self-referencing list or dict fails with ValueError."""
    loop = []
    loop.append(loop)
    obj = ModelObject(id="o", object_type="generic")
    obj.state["loop"] = loop

    with pytest.raises(ValueError):
        obj.to_dict()


def test_every_metadata_export_shares_the_depth_rule():
    """Metadata maps go through the same canonical export."""
    from ometeotl_core.model.space_relations import SpaceRelation

    relation = SpaceRelation("a", "b", "adjacent_to", {"deep": _nested(5000)})

    with pytest.raises(ValueError, match="deeper than"):
        relation.to_dict()


# ---------------------------------------------------------------------------
# Reconstruction refuses what it used to convert or drop
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "change, error",
    [
        ({"id": 3}, TypeError),
        ({"id": None}, ValueError),
        ({"object_type": 7}, TypeError),
        ({"attributes": ["a"]}, TypeError),
        ({"state": "x"}, TypeError),
        ({"context": 1}, TypeError),
        ({"provenance": True}, TypeError),
        ({"relations": []}, TypeError),
        ({"relations": {"ally": [3]}}, TypeError),
        ({"relations": {"ally": [None]}}, ValueError),
    ],
)
def test_model_object_from_dict_refuses_a_converted_or_dropped_field(change, error):
    """An id 3 is not "3"; a list where a map belongs is not an empty map."""
    payload = {**ModelObject(id="o", object_type="generic").to_dict(), **change}

    with pytest.raises(error):
        ModelObject.from_dict(payload)


def test_model_object_from_dict_still_reads_absent_and_null_maps_as_empty():
    """Null and absent stay "no entries": only a wrong type is refused."""
    obj = ModelObject.from_dict(
        {"id": "o", "object_type": "generic", "attributes": None}
    )

    assert obj.attributes == {} and obj.state == {}


@pytest.mark.parametrize("value", [3, 1.5, True, False, 0])
def test_a_number_or_boolean_id_error_says_to_quote_it(value):
    """The usual source of a number where an id belongs is an unquoted YAML
    scalar: the error says how to fix the file."""
    with pytest.raises(TypeError, match=r"must be a string, got \w+\. In YAML, quote"):
        GenericObject.from_dict({"id": value, "object_type": "generic"})


@pytest.mark.parametrize("value", [["a"], {"a": 1}, b"a"])
def test_another_non_string_id_error_has_no_yaml_advice(value):
    with pytest.raises(TypeError) as exc_info:
        GenericObject.from_dict({"id": value, "object_type": "generic"})
    assert "must be a string" in str(exc_info.value)
    assert "YAML" not in str(exc_info.value)
