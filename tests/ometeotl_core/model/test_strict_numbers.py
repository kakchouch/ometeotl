"""Numbers read from a payload are finite real numbers, never converted text.

``ResourceEffect.quantity``, ``Goal.priority`` and ``UtilityFrame.value`` used a
bare ``float(...)``, which turns ``"1.5"`` into a number and lets ``"nan"`` and
``"inf"`` through. Effect quantities become stock deltas (F-40), so a NaN there
would reach the projected context and, later, the world.
"""

import math

import pytest

from ometeotl_core.model.actions import ResourceEffect
from ometeotl_core.model.goals import Goal
from ometeotl_core.model.utility import UtilityFrame

_TEXT_OR_FLAG = ["1.5", "nan", True, [1.0], {"v": 1}]
_NON_FINITE = [float("nan"), float("inf"), -float("inf"), 10**400]


def _effect(quantity):
    """A resource effect payload carrying the given quantity."""
    return {"resource_id": "r", "effect_type": "consume", "quantity": quantity}


def _goal(priority):
    """A goal payload carrying the given priority."""
    return {"id": "g", "actor_id": "a", "priority": priority}


def _frame(value):
    """A utility frame payload carrying the given value."""
    return {"value": value, "framework_id": "f"}


@pytest.mark.parametrize("bad", _TEXT_OR_FLAG)
@pytest.mark.parametrize("payload", [_effect, _goal])
def test_text_or_flag_is_refused_with_type_error(payload, bad):
    """A string, a flag or a container is not a number."""
    cls = ResourceEffect if payload is _effect else Goal
    with pytest.raises(TypeError):
        cls.from_dict(payload(bad))


@pytest.mark.parametrize("bad", _NON_FINITE)
@pytest.mark.parametrize("payload", [_effect, _goal])
def test_non_finite_number_is_refused_with_value_error(payload, bad):
    """NaN, the infinities and ints beyond float range are refused."""
    cls = ResourceEffect if payload is _effect else Goal
    with pytest.raises(ValueError):
        cls.from_dict(payload(bad))


@pytest.mark.parametrize("bad", ["1.5", True, {"v": 1}])
def test_utility_value_text_is_refused(bad):
    """A scalar or vector utility value must be numbers."""
    with pytest.raises(TypeError):
        UtilityFrame.from_dict(_frame(bad))
    with pytest.raises(TypeError):
        UtilityFrame.from_dict(_frame([1.0, bad]))


@pytest.mark.parametrize("bad", _NON_FINITE)
def test_utility_value_non_finite_is_refused(bad):
    """A non-finite utility value, scalar or in a vector, is refused."""
    with pytest.raises(ValueError):
        UtilityFrame.from_dict(_frame(bad))
    with pytest.raises(ValueError):
        UtilityFrame.from_dict(_frame([1.0, bad]))


def test_valid_numbers_and_defaults_still_import():
    """Ints and floats import as floats; a missing number keeps its default."""
    assert ResourceEffect.from_dict(_effect(2)).quantity == 2.0
    assert ResourceEffect.from_dict(_effect(None)).quantity == 1.0
    assert Goal.from_dict(_goal(0.25)).priority == 0.25
    assert Goal.from_dict(_goal(None)).priority == 1.0
    assert UtilityFrame.from_dict(_frame([1, 2.5])).value == [1.0, 2.5]
    assert UtilityFrame.from_dict(_frame(None)).value == 0.0


@pytest.mark.parametrize("bad", _NON_FINITE)
def test_resource_effect_construction_refuses_non_finite_quantity(bad):
    """The rule checked on import is checked at construction too."""
    with pytest.raises(ValueError):
        ResourceEffect("r", "consume", quantity=bad)


def test_roundtrip_keeps_quantity():
    """A valid quantity survives to_dict / from_dict unchanged."""
    effect = ResourceEffect("r", "transfer", 3.5, source_id="s1", target_id="s2")
    again = ResourceEffect.from_dict(effect.to_dict())
    assert again == effect
    assert math.isfinite(again.quantity)
