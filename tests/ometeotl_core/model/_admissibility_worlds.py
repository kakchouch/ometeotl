"""Shared world and action builders for the admissibility tests (F-37)."""

from ometeotl_core.model import (
    Action,
    ActionPrerequisite,
    Actor,
    DefaultActionAdmissibilityTool,
    Resource,
    Space,
    World,
)


def build_world():
    """A world with two spaces, an actor, two resources and what they hold.

    ``alice`` is in ``s1``, valid from 0 to 10, tagged ``scout``, and carries a
    few attributes. ``wood`` (5) is in ``s1``; ``stone`` (9) is in ``s2``.
    """
    world = World(id="w")
    world.add_space(Space(id="s1"))
    world.add_space(Space(id="s2"))

    alice = Actor(id="alice")
    alice.attributes["validity"] = {"start": 0, "end": 10}
    alice.add_tag("scout")
    alice.attributes["can_fly"] = True
    alice.attributes["grounded"] = False
    alice.attributes["level"] = 3
    alice.attributes["rank"] = "captain"
    world.add_object_to_space(alice, "s1")

    wood = Resource(id="wood")
    wood.attributes["quantity"] = 5
    world.add_object_to_space(wood, "s1")
    stone = Resource(id="stone")
    stone.attributes["quantity"] = 9
    world.add_object_to_space(stone, "s2")
    return world


def make_action(prerequisites=(), *, actor_id="alice", space_id="s1", action_id="a1"):
    """An action of *actor_id* in *space_id* with the given prerequisites."""
    return Action(
        id=action_id,
        actor_id=actor_id,
        world_id="w",
        space_id=space_id,
        prerequisites=list(prerequisites),
    )


def need(prerequisite_type, field_name, required_value=None):
    """Shorthand for an ActionPrerequisite."""
    return ActionPrerequisite(prerequisite_type, field_name, required_value)


def evaluate(world, *prerequisites, tool=None, time=5, **action_kwargs):
    """Evaluate an action with *prerequisites* at *time* with the default tool."""
    tool = tool or DefaultActionAdmissibilityTool()
    return tool.evaluate(
        make_action(prerequisites, **action_kwargs), world, interaction_time=time
    )
