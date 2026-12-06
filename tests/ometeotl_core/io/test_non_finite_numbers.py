"""NaN and the infinities are refused by every export and every entry point.

JSON has no representation for them and NaN breaks round-trip equality, so a
world holding one cannot be exported, and no third-party payload may bring
one in.
"""

import math

import pytest

from ometeotl_core.io import (
    world_from_json,
    world_from_mapping,
    world_from_yaml,
    world_to_json,
    world_to_yaml,
)
from ometeotl_core.io.importers import _parse_world_payload
from ometeotl_core.model.world import World
from ometeotl_core.validation.base import ValidationContext
from ometeotl_core.validation.syntactic import (
    MAX_PAYLOAD_DEPTH,
    NonFiniteNumberError,
    SyntacticValidator,
    UnsafePayloadError,
    check_payload_shape,
    parse_serialized_payload,
)

NON_FINITE = {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}


def _world_with(value: float) -> World:
    world = World(id="w")
    world.state["metrics"] = {"history": [1.0, value]}
    return world


# --- Export -----------------------------------------------------------------


@pytest.mark.parametrize("value", NON_FINITE.values(), ids=NON_FINITE)
@pytest.mark.parametrize("export", [world_to_json, world_to_yaml])
def test_export_refuses_non_finite_numbers(export, value):
    with pytest.raises(ValueError, match="non-finite number"):
        export(_world_with(value))


@pytest.mark.parametrize("export", [world_to_json, world_to_yaml])
def test_export_keeps_finite_floats(export):
    text = export(_world_with(-1.5e300))
    assert "1.5e+300" in text


def test_json_export_does_not_mask_other_value_errors():
    """Only the out-of-range float error is translated."""
    world = World(id="w")
    world.state["bad"] = {1, 2}  # not JSON-serializable: a TypeError, kept

    with pytest.raises(TypeError):
        world_to_json(world)


def test_finite_world_round_trips_through_both_formats():
    world = _world_with(0.1)

    assert world_from_json(world_to_json(world)).world.to_dict() == world.to_dict()
    assert world_from_yaml(world_to_yaml(world)).world.to_dict() == world.to_dict()


# --- Import -----------------------------------------------------------------

JSON_TEXTS = {
    "NaN": '{"a": [1, NaN]}',
    "Infinity": '{"a": {"b": Infinity}}',
    "-Infinity": '{"a": -Infinity}',
    "overflow": '{"a": 1e400}',
    "root": "NaN",
}
YAML_TEXTS = {
    ".nan": "a: [1, .nan]",
    ".inf": "a:\n  b: .inf",
    "-.inf": "a: -.inf",
    "explicit tag": "a: !!float .NaN",
    "overflow": "a: 1.0e+400",
}


@pytest.mark.parametrize("text", JSON_TEXTS.values(), ids=JSON_TEXTS)
def test_json_parser_refuses_non_finite_numbers(text):
    with pytest.raises(ValueError, match="non-finite number"):
        parse_serialized_payload(text, "json")


@pytest.mark.parametrize("text", YAML_TEXTS.values(), ids=YAML_TEXTS)
def test_yaml_parser_refuses_non_finite_numbers(text):
    with pytest.raises(ValueError, match="non-finite number"):
        parse_serialized_payload(text, "yaml")


@pytest.mark.parametrize("text", JSON_TEXTS.values(), ids=JSON_TEXTS)
def test_auto_parser_does_not_fall_back_to_yaml_on_refused_json(text):
    """YAML would read ``NaN`` or ``1e400`` as strings: no second chance."""
    with pytest.raises(NonFiniteNumberError):
        parse_serialized_payload(text)


def test_auto_parser_does_not_fall_back_to_yaml_on_too_deep_json():
    text = "[" * (MAX_PAYLOAD_DEPTH + 1) + "]" * (MAX_PAYLOAD_DEPTH + 1)
    with pytest.raises(UnsafePayloadError, match="nested deeper"):
        parse_serialized_payload(text)


def test_auto_world_import_does_not_turn_numbers_into_strings():
    """The importer has its own auto loop (non-mapping JSON gets a YAML try)."""
    text = '{"id": "w", "object_type": "world", "state": {"x": 1e400}}'
    with pytest.raises(NonFiniteNumberError):
        _parse_world_payload(text, "auto")
    assert _parse_world_payload("id: w", "auto") == ({"id": "w"}, "yaml")


def test_auto_parser_still_falls_back_to_yaml_on_a_json_syntax_error():
    assert parse_serialized_payload("a: 1.5") == ({"a": 1.5}, "yaml")
    with pytest.raises(NonFiniteNumberError):
        parse_serialized_payload("a: .inf")


def test_syntactic_validator_refuses_non_finite_json_text_in_auto_mode():
    result = SyntacticValidator().validate('{"a": NaN}', ValidationContext())

    assert result.valid is False
    assert "non-finite number" in result.issues[0].message


def test_parser_keeps_finite_floats():
    data, _ = parse_serialized_payload('{"a": [1.5, -2e300, 0.0]}', "json")
    assert data == {"a": [1.5, -2e300, 0.0]}


@pytest.mark.parametrize("value", NON_FINITE.values(), ids=NON_FINITE)
def test_shape_check_refuses_non_finite_numbers(value):
    with pytest.raises(ValueError, match="non-finite number"):
        check_payload_shape({"a": [{"b": (1, value)}]})
    with pytest.raises(ValueError, match="non-finite number"):
        check_payload_shape(value)


@pytest.mark.parametrize("value", NON_FINITE.values(), ids=NON_FINITE)
def test_shape_check_refuses_non_finite_mapping_keys(value):
    with pytest.raises(NonFiniteNumberError):
        check_payload_shape({"a": {value: 1}})


@pytest.mark.parametrize("text", [".nan: 1", "a:\n  .inf: 1", "[{-.inf: x}]"])
def test_yaml_parser_refuses_non_finite_mapping_keys(text):
    with pytest.raises(NonFiniteNumberError):
        parse_serialized_payload(text, "yaml")


def test_yaml_world_with_a_non_finite_key_is_refused_on_import():
    """Otherwise it would import, then fail both exports."""
    with pytest.raises(NonFiniteNumberError):
        world_from_yaml("id: w\nobject_type: world\nstate:\n  .nan: 1\n")


class _Float(float):
    """Float subclass, like numpy.float64: not an exact leaf type."""


@pytest.mark.parametrize("value", NON_FINITE.values(), ids=NON_FINITE)
def test_shape_check_refuses_non_finite_float_subclasses(value):
    with pytest.raises(NonFiniteNumberError):
        check_payload_shape({"a": [_Float(value)]})
    check_payload_shape({"a": [_Float(1.5)]})


def test_world_import_refuses_non_finite_numbers():
    payload = World(id="w").to_dict()
    payload["state"] = {"x": math.nan}

    with pytest.raises(ValueError, match="non-finite number"):
        world_from_mapping(payload)
    with pytest.raises(ValueError, match="non-finite number"):
        world_from_json('{"id": "w", "object_type": "world", "state": {"x": NaN}}')


def test_syntactic_validator_reports_non_finite_numbers_with_their_own_code():
    result = SyntacticValidator().validate({"a": math.inf}, ValidationContext())

    assert result.valid is False
    issue = result.issues[0]
    assert issue.code == "SYN-NON-FINITE-NUMBER"
    assert "non-finite number" in issue.message
    assert "finite number or null" in issue.suggestion


def test_syntactic_validator_keeps_the_structure_code_for_other_shapes():
    cyclic: list = []
    cyclic.append(cyclic)

    result = SyntacticValidator().validate(cyclic, ValidationContext())

    assert result.issues[0].code == "SYN-UNSAFE-STRUCTURE"


def test_unsafe_payload_errors_are_value_errors():
    """Existing ``except ValueError`` callers keep catching them."""
    assert issubclass(NonFiniteNumberError, UnsafePayloadError)
    assert issubclass(UnsafePayloadError, ValueError)
