"""Tests for ometeotl_core.validation.syntactic."""

import pytest

from ometeotl_core.validation.base import ValidationContext
from ometeotl_core.validation.syntactic import (
    MAX_PAYLOAD_DEPTH,
    SyntacticValidator,
    check_payload_shape,
    parse_serialized_payload,
)


def test_syntactic_validator_accepts_valid_json_payload():
    """Valid JSON should parse cleanly."""
    validator = SyntacticValidator()

    result = validator.validate(
        '{"id":"obj-1","object_type":"generic"}',
        ValidationContext(),
    )

    assert result.valid is True
    assert result.metadata["parsed_format"] == "json"


def test_syntactic_validator_accepts_valid_yaml_payload():
    """Valid YAML should parse cleanly when requested."""
    validator = SyntacticValidator()
    context = ValidationContext(metadata={"format": "yaml"})

    result = validator.validate("id: obj-1\nobject_type: generic\n", context)

    assert result.valid is True
    assert result.metadata["parsed_format"] == "yaml"


def test_syntactic_validator_rejects_invalid_json_payload():
    """Invalid JSON must produce a syntactic error."""
    validator = SyntacticValidator()
    context = ValidationContext(metadata={"format": "json"})

    result = validator.validate('{"id": "obj-1",}', context)

    assert result.valid is False
    assert result.summary["error"] == 1
    assert result.errors[0].code == "SYN-PARSE-FAILED"


def test_syntactic_validator_rejects_unsupported_input_type():
    """Unsupported input types should return structured syntactic issues."""
    validator = SyntacticValidator()

    result = validator.validate(42, ValidationContext())

    assert result.valid is False
    assert result.errors[0].code == "SYN-UNSUPPORTED-INPUT"


# ---------------------------------------------------------------------------
# parse_serialized_payload: the single safe parser for third-party text
# ---------------------------------------------------------------------------


def _yaml_alias_bomb(levels: int = 8, width: int = 9) -> str:
    """A few hundred bytes of YAML that expand to width**levels leaves."""
    lines = ["a0: &a0 [" + ",".join(['"x"'] * width) + "]"]
    for level in range(1, levels):
        references = ",".join(f"*a{level - 1}" for _ in range(width))
        lines.append(f"a{level}: &a{level} [{references}]")
    return "\n".join(lines) + "\n"


def test_parse_serialized_payload_parses_json_and_yaml():
    """Explicit hints parse their format; auto prefers JSON, then YAML."""
    assert parse_serialized_payload('{"a": 1}', "json") == ({"a": 1}, "json")
    assert parse_serialized_payload("a: 1\n", "yaml") == ({"a": 1}, "yaml")
    assert parse_serialized_payload('{"a": 1}', "auto") == ({"a": 1}, "json")
    assert parse_serialized_payload("a: 1\n", "auto") == ({"a": 1}, "yaml")


def test_parse_serialized_payload_rejects_unsupported_format_hint():
    """An unknown format hint is a ValueError, not a silent fallback."""
    with pytest.raises(ValueError, match="unsupported format hint"):
        parse_serialized_payload("{}", "xml")


@pytest.mark.parametrize("format_hint", ["json", "yaml", "auto"])
def test_parse_serialized_payload_reports_extreme_nesting_as_value_error(format_hint):
    """Text nested deeper than the parser survives must not leak RecursionError."""
    text = "[" * 5_000 + "]" * 5_000

    with pytest.raises(ValueError):
        parse_serialized_payload(text, format_hint)


def test_parse_serialized_payload_enforces_the_depth_limit():
    """Nesting up to the limit parses; one level more is refused."""
    at_limit = "[" * MAX_PAYLOAD_DEPTH + "]" * MAX_PAYLOAD_DEPTH
    beyond = "[" * (MAX_PAYLOAD_DEPTH + 1) + "]" * (MAX_PAYLOAD_DEPTH + 1)

    parsed, _ = parse_serialized_payload(at_limit, "json")

    assert isinstance(parsed, list)
    with pytest.raises(ValueError, match="nested deeper"):
        parse_serialized_payload(beyond, "json")


def test_parse_serialized_payload_rejects_yaml_alias_bomb():
    """A tiny document that expands to tens of millions of nodes is refused."""
    bomb = _yaml_alias_bomb()

    assert len(bomb) < 1_000
    with pytest.raises(ValueError, match="Shared references"):
        parse_serialized_payload(bomb, "yaml")


def test_parse_serialized_payload_rejects_self_referencing_yaml():
    """A document that contains itself is refused."""
    with pytest.raises(ValueError, match="self-referencing"):
        parse_serialized_payload("root: &a\n  self: *a\n", "yaml")


def test_parse_serialized_payload_accepts_ordinary_yaml_anchors():
    """Reusing a small anchored block stays legal."""
    text = "defaults: &d {kind: zone, size: 1}\nitems: [*d, *d, *d]\n"

    parsed, parsed_format = parse_serialized_payload(text, "yaml")

    assert parsed_format == "yaml"
    assert parsed["items"] == [{"kind": "zone", "size": 1}] * 3


def test_parse_serialized_payload_keeps_date_like_yaml_scalars_as_strings():
    """YAML must not produce values JSON cannot represent, nor crash on them."""
    text = "since: 2024-01-01\nimpossible: 2024-13-45\nat: 2024-01-01T10:00:00Z\n"

    parsed, _ = parse_serialized_payload(text, "yaml")

    assert parsed == {
        "since": "2024-01-01",
        "impossible": "2024-13-45",
        "at": "2024-01-01T10:00:00Z",
    }


def test_parse_serialized_payload_wraps_scalar_conversion_errors():
    """An integer too long to convert is reported as a parse error."""
    with pytest.raises(ValueError):
        parse_serialized_payload("n: " + "9" * 5000 + "\n", "yaml")


def test_parse_serialized_payload_never_builds_arbitrary_objects():
    """The YAML loader stays a safe loader."""
    with pytest.raises(ValueError):
        parse_serialized_payload("x: !!python/object/apply:os.getcwd []\n", "yaml")


# ---------------------------------------------------------------------------
# check_payload_shape
# ---------------------------------------------------------------------------


def test_check_payload_shape_accepts_plain_trees_and_scalars():
    """Ordinary data, whatever its size, is never refused."""
    check_payload_shape(None)
    check_payload_shape("text")
    check_payload_shape({"a": [1, 2, {"b": [None, True]}], "c": {}})
    check_payload_shape([{"k": index} for index in range(5_000)])


def test_check_payload_shape_rejects_cycles():
    """Direct and indirect self-references are refused."""
    direct: list = []
    direct.append(direct)
    indirect: dict = {"child": {}}
    indirect["child"]["parent"] = indirect

    for payload in (direct, indirect):
        with pytest.raises(ValueError, match="self-referencing"):
            check_payload_shape(payload)


def test_check_payload_shape_handles_depth_far_beyond_the_recursion_limit():
    """The check is iterative: extreme depth is refused, not crashed on."""
    root: dict = {}
    cursor = root
    for _ in range(50_000):
        cursor["n"] = {}
        cursor = cursor["n"]

    with pytest.raises(ValueError, match="nested deeper"):
        check_payload_shape(root)


def test_check_payload_shape_limits_only_the_growth_caused_by_sharing():
    """Sharing is measured by the nodes it adds, against a configurable cap."""
    shared = list(range(10))
    payload = [shared] * 20

    check_payload_shape(payload)
    check_payload_shape(payload, max_alias_expansion_nodes=209)
    with pytest.raises(ValueError, match="Shared references"):
        check_payload_shape(payload, max_alias_expansion_nodes=208)


def test_check_payload_shape_depth_limit_is_configurable():
    """max_depth counts container levels."""
    payload = [[[["leaf"]]]]

    check_payload_shape(payload, max_depth=4)
    with pytest.raises(ValueError, match="nested deeper than 3"):
        check_payload_shape(payload, max_depth=3)


# ---------------------------------------------------------------------------
# SyntacticValidator reports issues instead of raising
# ---------------------------------------------------------------------------


def test_syntactic_validator_reports_extreme_nesting_as_issue():
    """Unparseable nesting is a SYN-PARSE-FAILED issue, not an exception."""
    context = ValidationContext(metadata={"format": "json"})

    result = SyntacticValidator().validate("[" * 5_000 + "]" * 5_000, context)

    assert result.valid is False
    assert result.errors[0].code == "SYN-PARSE-FAILED"


def test_syntactic_validator_reports_alias_bomb_as_issue():
    """An alias bomb is a SYN-PARSE-FAILED issue, not a stalled process."""
    context = ValidationContext(metadata={"format": "yaml"})

    result = SyntacticValidator().validate(_yaml_alias_bomb(), context)

    assert result.valid is False
    assert result.errors[0].code == "SYN-PARSE-FAILED"


def test_syntactic_validator_accepts_date_like_yaml_scalar():
    """A date-like scalar, even an impossible one, is plain valid YAML text."""
    context = ValidationContext(metadata={"format": "yaml"})

    result = SyntacticValidator().validate("d: 2024-13-45\n", context)

    assert result.valid is True


def test_syntactic_validator_flags_unsafe_native_structure():
    """A self-referencing native payload is reported, not walked forever."""
    loop: dict = {}
    loop["self"] = loop

    result = SyntacticValidator().validate(loop, ValidationContext())

    assert result.valid is False
    assert result.errors[0].code == "SYN-UNSAFE-STRUCTURE"


def test_syntactic_validator_keeps_info_for_plain_native_structure():
    """A plain native payload keeps its informational verdict."""
    result = SyntacticValidator().validate({"id": "x"}, ValidationContext())

    assert result.valid is True
    assert result.infos[0].code == "SYN-INFO-NATIVE-PAYLOAD"
    assert result.metadata["input_kind"] == "native"
