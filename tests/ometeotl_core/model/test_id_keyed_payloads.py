"""An id-keyed mapping in a payload must agree with the ids it holds."""

import pytest

from ometeotl_core.generation import GenerationContext
from ometeotl_core.generation.builders import build_perception
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.base import _require_matching_id
from ometeotl_core.model.goals import Goal, GoalDecompositionTree
from ometeotl_core.model.perception import PerceivedSpace, Perception
from ometeotl_core.model.registry import WorldModelRegistry
from ometeotl_core.model.sensor import NoiseRule, Sensor
from ometeotl_core.model.spaces import Space, SpaceObjectGraph
from ometeotl_core.model.world import World


def _goal_tree() -> GoalDecompositionTree:
    goal = Goal(id="g-1", actor_id="a-1", kind="final", target_condition={})
    return GoalDecompositionTree(root_goal_id="g-1", goals={"g-1": goal})


def _space_graph() -> SpaceObjectGraph:
    graph = SpaceObjectGraph()
    graph.add_space(Space(id="s-1"))
    return graph


def _perception() -> Perception:
    perception = Perception(id="p-1", actor_id="a-1", source_id="w-1")
    perception.perceived_spaces["s-1"] = PerceivedSpace(space=Space(id="s-1"))
    return perception


def _registry() -> WorldModelRegistry:
    registry = WorldModelRegistry()
    registry.register(Actor(id="a-1"))
    return registry


# name -> (builder of a valid object, name of the id-keyed field, from_dict)
CASES = {
    "registry": (_registry, "objects", WorldModelRegistry.from_dict),
    "space_graph": (_space_graph, "spaces", SpaceObjectGraph.from_dict),
    "goal_tree": (_goal_tree, "goals", GoalDecompositionTree.from_dict),
    "perception": (_perception, "perceived_spaces", Perception.from_dict),
}


def _rekey(mapping: dict, new_key: str) -> dict:
    """Return *mapping* with its only entry filed under *new_key*."""
    (value,) = mapping.values()
    return {new_key: value}


@pytest.mark.parametrize("name", CASES)
def test_matching_keys_round_trip(name):
    """A canonical payload, keys equal to ids, loads and re-serializes as is."""
    build, _, from_dict = CASES[name]
    payload = build().to_dict()
    assert from_dict(payload).to_dict() == payload


@pytest.mark.parametrize("name", CASES)
def test_mismatched_key_is_refused(name):
    """A key that differs from the id of the object under it raises ValueError."""
    build, field, from_dict = CASES[name]
    payload = build().to_dict()
    payload[field] = _rekey(payload[field], "other-id")
    with pytest.raises(ValueError, match="does not match serialized object id"):
        from_dict(payload)


def test_helper_compares_the_stringified_key():
    """The shared helper accepts an equal id and names both ids when refusing."""
    _require_matching_id("a", "a", "Thing")
    with pytest.raises(ValueError, match="Thing key does not match.*b != a"):
        _require_matching_id("b", "a", "Thing")


def test_perception_constructor_refuses_a_mismatched_key():
    """Perception(perceived_spaces=...) enforces the rule from_dict enforces."""
    with pytest.raises(ValueError, match="Perception perceived space key"):
        Perception(
            id="p",
            actor_id="a",
            source_id="w",
            perceived_spaces={"s1": PerceivedSpace(space=Space(id="alias"))},
        )


def test_build_perception_refuses_an_aliased_space():
    """build_perception fails when a space is filed under another key."""
    context = GenerationContext(
        kind="perception",
        id="p",
        metadata={
            "actor_id": "a",
            "source_id": "w",
            "perceived_spaces": {"s1": {"space": "s1_alias"}},
        },
    )
    with pytest.raises(ValueError, match="s1 != s1_alias"):
        build_perception(context)


def test_goal_tree_constructor_refuses_a_mismatched_key():
    """GoalDecompositionTree refuses a goal filed under another goal's key."""
    goal = Goal(id="g", actor_id="a", kind="final", target_condition={})
    with pytest.raises(ValueError, match="Goal tree goal key"):
        GoalDecompositionTree(root_goal_id="g", goals={"x": goal})


def test_goal_tree_validate_tree_catches_a_rekeyed_goal():
    """validate_tree catches a key changed after construction."""
    tree = _goal_tree()
    tree.goals["x"] = tree.goals.pop("g-1")
    with pytest.raises(ValueError, match="Goal tree goal key"):
        tree.validate_tree()


def test_space_graph_constructor_refuses_a_mismatched_key():
    """SpaceObjectGraph(spaces=...) refuses a space filed under another key."""
    with pytest.raises(ValueError, match="Space graph space key"):
        SpaceObjectGraph(spaces={"s1": Space(id="alias")})


class _RenamingNoise(NoiseRule):
    """A faulty rule: it renames the space it distorts."""

    def apply_to_space(self, space, actor_id):
        """Return the space under a new id."""
        space.id = "renamed"
        return space, {}

    def apply_to_membership(self, membership, actor_id):
        """Pass the membership through."""
        return membership, {}

    def apply_to_relation(self, relation, actor_id):
        """Pass the relation through."""
        return relation, {}


def test_sensor_refuses_a_noise_rule_that_renames_a_space():
    """Sensor.sense fails loudly instead of filing a space under a stale key."""
    world = World(id="w")
    world.add_space(Space(id="s1"))
    with pytest.raises(ValueError, match="Sensor perceived space key"):
        Sensor(noise_rules=[_RenamingNoise()]).sense(world, "a")


def test_sensed_perception_round_trips():
    """A perception the sensor built re-imports to the same canonical dict."""
    world = World(id="w")
    world.add_space(Space(id="s1"))
    world.add_space(Space(id="s2"))
    perception = Sensor().sense(world, "a", timestamp=1)
    assert Perception.from_dict(perception.to_dict()).to_dict() == perception.to_dict()
