"""The payload copy is bounded (review of PLAN 1.4.5, finding 1).

``_deep_plain_copy`` copies what ``from_dict`` reads into plain dicts and
lists. A structure that contains itself, or nests deeper than the parser
accepts, used to overflow the stack with ``RecursionError``; it is now a
``ValueError``, the only exception besides ``TypeError`` that ``from_dict`` may
raise. The bound is the parser's: anything ``parse_serialized_payload``
accepts is copied.
"""

import json

import pytest

from ometeotl_core.model.actions import ActionPrerequisite
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.base import MAX_PAYLOAD_DEPTH, _deep_plain_copy
from ometeotl_core.validation import MAX_PAYLOAD_DEPTH as PARSER_MAX_DEPTH
from ometeotl_core.validation.syntactic import parse_serialized_payload


def _nested(levels):
    """A dict nesting ``levels`` containers, the outermost one included."""
    value = {}
    for _ in range(levels - 1):
        value = {"k": value}
    return value


def _self_referencing():
    value = {}
    value["self"] = value
    return value


def test_the_parser_and_the_copy_share_one_bound():
    """One constant: the parser re-exports the model's bound."""
    assert PARSER_MAX_DEPTH is MAX_PAYLOAD_DEPTH


def test_the_deepest_payload_the_parser_accepts_is_copied():
    """A payload at the parser's limit parses, and its copy succeeds."""
    data, _ = parse_serialized_payload(json.dumps(_nested(MAX_PAYLOAD_DEPTH)), "json")

    assert _deep_plain_copy(data) == data


def test_one_level_more_is_a_value_error():
    """One level past the bound is refused, naming the value."""
    with pytest.raises(ValueError, match="'attributes' is nested deeper than"):
        _deep_plain_copy(_nested(MAX_PAYLOAD_DEPTH + 1), "'attributes'")


@pytest.mark.parametrize("container", [dict, list])
def test_a_value_that_contains_itself_is_a_value_error(container):
    """A dict or list that contains itself is refused, not a RecursionError."""
    value = container()
    if container is dict:
        value["self"] = value
    else:
        value.append(value)

    with pytest.raises(ValueError, match="contains itself"):
        _deep_plain_copy(value)


def test_from_dict_refuses_a_self_referencing_field():
    """Every from_dict reading a dict field (_dict_from_data) inherits the bound."""
    payload = Actor(id="a1").to_dict()
    payload["attributes"] = _self_referencing()

    with pytest.raises(ValueError, match="attributes"):
        Actor.from_dict(payload)


def test_from_dict_refuses_a_self_referencing_required_value():
    """ActionPrerequisite.from_dict copies required_value through the same copy."""
    payload = {"field_name": "fuel", "required_value": _self_referencing()}

    with pytest.raises(ValueError, match="contains itself"):
        ActionPrerequisite.from_dict(payload)


def test_a_bounded_copy_is_still_independent():
    """The copy shares no container with the value it copies."""
    original = {"a": [{"b": 1}]}
    copied = _deep_plain_copy(original)

    copied["a"][0]["b"] = 2
    assert original == {"a": [{"b": 1}]}
