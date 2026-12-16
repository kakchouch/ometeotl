"""Tests for the token-gated writes the objective transition uses (F-38)."""

import pytest

from ometeotl_core.model import Actor, Resource, Space, World

TOKEN = "authority-token"


def build_world():
    """A world with a fuel stock of 5 in space s."""
    world = World(id="w")
    world.add_space(Space(id="s"))
    fuel = Resource(id="fuel")
    fuel.attributes["quantity"] = 5
    world.add_object_to_space(fuel, "s")
    world.add_object_to_space(Actor(id="alice"), "s")
    return world


def test_set_resource_quantity_writes_the_stock():
    """The quantity is stored as a float and read back by Resource.quantity."""
    world = build_world()
    world.set_resource_quantity("fuel", 2)
    assert world.model_registry.get("fuel").quantity == 2.0


@pytest.mark.parametrize(
    ("resource_id", "quantity", "error"),
    [
        ("ghost", 1, ValueError),
        ("alice", 1, ValueError),
        ("fuel", -1, ValueError),
        ("fuel", float("nan"), ValueError),
        ("fuel", "3", TypeError),
        ("fuel", True, TypeError),
    ],
)
def test_set_resource_quantity_refuses_bad_writes(resource_id, quantity, error):
    """Only a registered Resource, and a finite quantity of at least 0."""
    world = build_world()
    with pytest.raises(error):
        world.set_resource_quantity(resource_id, quantity)
    assert world.model_registry.get("fuel").quantity == 5.0


def test_update_context_merges_plain_json():
    """Values are copied: editing the source afterwards changes nothing."""
    world = build_world()
    source = {"phase": {"n": 1}}
    world.update_context(source)
    source["phase"]["n"] = 2
    assert world.context["phase"] == {"n": 1}


@pytest.mark.parametrize(
    ("updates", "error"),
    [(["x"], TypeError), ({"s": {1}}, TypeError), ({"n": float("inf")}, ValueError)],
)
def test_update_context_refuses_what_cannot_export(updates, error):
    """Nothing is written when one value cannot be exported."""
    world = build_world()
    with pytest.raises(error):
        world.update_context(updates)
    assert dict(world.context) == {}


def test_in_authority_mode_the_writes_need_the_token():
    """Without it nothing changes; with it the write passes the object's guard."""
    world = build_world()
    world.enable_authority_mode(TOKEN)
    with pytest.raises(PermissionError):
        world.set_resource_quantity("fuel", 1)
    with pytest.raises(PermissionError):
        world.update_context({"k": 1})
    with pytest.raises(PermissionError):
        world.check_authority_token(None)
    world.check_authority_token(TOKEN)
    world.set_resource_quantity("fuel", 1, authority_token=TOKEN)
    world.update_context({"k": {"n": 1}}, authority_token=TOKEN)
    assert world.model_registry.get("fuel").quantity == 1.0
    with pytest.raises(PermissionError):
        world.context["k"]["n"] = 2
    with pytest.raises(PermissionError):
        world.model_registry.get("fuel").attributes["quantity"] = 3
