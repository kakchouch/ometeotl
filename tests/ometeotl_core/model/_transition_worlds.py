"""Shared worlds and actions for the objective transition tests (F-38)."""

from ometeotl_core.model import (
    Action,
    ActionPrerequisite,
    Actor,
    ConflictPolicy,
    PolicyDecision,
    Resource,
    ResourceEffect,
    Space,
    World,
)

TOKEN = "authority-token"


def build_world():
    """Two spaces, two actors in s1, a stock of 5 fuel and a crate (flow) in s1.

    ``alice`` and ``bob`` declare no validity: they exist at any time.
    """
    world = World(id="w")
    world.add_space(Space(id="s1"))
    world.add_space(Space(id="s2"))
    for actor_id in ("alice", "bob"):
        world.add_object_to_space(Actor(id=actor_id), "s1")
    fuel = Resource(id="fuel")
    fuel.attributes["quantity"] = 5
    world.add_object_to_space(fuel, "s1")
    crate = Resource(id="crate")
    crate.attributes["resource_mode"] = "flow"
    world.add_object_to_space(crate, "s1")
    return world


def act(action_id, actor_id="alice", effects=(), **kwargs):
    """An action of *actor_id* in s1 (unless ``space_id`` says otherwise)."""
    return Action(
        id=action_id,
        actor_id=actor_id,
        world_id=kwargs.pop("world_id", "w"),
        space_id=kwargs.pop("space_id", "s1"),
        resource_effects=list(effects),
        **kwargs,
    )


def consume(resource_id, quantity=1.0, **kwargs):
    """A consume effect."""
    return ResourceEffect(resource_id, "consume", quantity, **kwargs)


def produce(resource_id, quantity=1.0, **kwargs):
    """A produce effect."""
    return ResourceEffect(resource_id, "produce", quantity, **kwargs)


def transfer(resource_id, source_id, target_id, quantity=1.0, **kwargs):
    """A transfer effect."""
    return ResourceEffect(
        resource_id,
        "transfer",
        quantity,
        source_id=source_id,
        target_id=target_id,
        **kwargs,
    )


def need(prerequisite_type, field_name, required_value=None):
    """An action prerequisite."""
    return ActionPrerequisite(prerequisite_type, field_name, required_value)


def holders(world, space_id, role="occupies"):
    """The ids of the objects *space_id* holds with *role*."""
    return sorted(
        membership.object_id
        for membership in world.space_object_graph.object_memberships
        if membership.space_id == space_id and membership.role == role
    )


class KeepEveryone(ConflictPolicy):
    """Rejects nothing and adds nothing: leaves collisions to the order."""

    def resolve(self, conflicts, actions, world):
        return PolicyDecision()


class Settle(ConflictPolicy):
    """Keeps every action and adds the given resolution actions."""

    def __init__(self, *resolutions):
        self._resolutions = resolutions

    @property
    def name(self):
        return "settle"

    def resolve(self, conflicts, actions, world):
        return PolicyDecision(resolutions=self._resolutions)
