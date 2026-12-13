"""Id-keyed containers checked at construction (PLAN 1.4.3 review).

``Perception``, ``SpaceObjectGraph`` and ``GoalDecompositionTree`` check, when
built, that each entry is filed under its own id, the rule ``from_dict``
enforces. A malformed container is refused with ``TypeError`` before any id is
read, not with an ``AttributeError`` on the first missing ``.id``; a key that
differs from its object's id stays a ``ValueError``.
"""

import pytest

from ometeotl_core.model.goals import Goal, GoalDecompositionTree
from ometeotl_core.model.perception import PerceivedSpace, Perception
from ometeotl_core.model.spaces import Space, SpaceObjectGraph


def _goal(goal_id: str = "root") -> Goal:
    return Goal(id=goal_id, actor_id="actor-1", kind="final", target_condition={})


def _perception(perceived_spaces):
    return Perception(
        id="p", actor_id="a", source_id="w", perceived_spaces=perceived_spaces
    )


def _space_graph(spaces):
    return SpaceObjectGraph(spaces=spaces)


def _goal_tree(goals):
    return GoalDecompositionTree(root_goal_id="root", goals=goals)


BUILDERS = {
    "perception": (_perception, lambda sid: PerceivedSpace(space=Space(id=sid))),
    "space graph": (_space_graph, lambda sid: Space(id=sid)),
    "goal tree": (_goal_tree, _goal),
}


@pytest.mark.parametrize("name", BUILDERS)
@pytest.mark.parametrize("container", [None, [], "root", 3])
def test_a_container_that_is_not_a_mapping_is_a_type_error(name, container):
    build, _ = BUILDERS[name]
    with pytest.raises(TypeError, match="entries must be a mapping"):
        build(container)


@pytest.mark.parametrize("name", BUILDERS)
@pytest.mark.parametrize("value", [{}, None, "root", object()])
def test_an_entry_of_the_wrong_type_is_a_type_error(name, value):
    build, _ = BUILDERS[name]
    with pytest.raises(TypeError, match="'root' must be a"):
        build({"root": value})


@pytest.mark.parametrize("name", BUILDERS)
def test_a_key_that_differs_from_the_id_stays_a_value_error(name):
    build, make = BUILDERS[name]
    with pytest.raises(ValueError, match="key does not match"):
        build({"other": make("root")})


@pytest.mark.parametrize("name", BUILDERS)
def test_a_well_keyed_container_is_accepted(name):
    build, make = BUILDERS[name]
    build({"root": make("root")})


def test_a_perceived_space_without_a_space_is_a_value_error():
    perceived = PerceivedSpace(space=None)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="key does not match"):
        _perception({"root": perceived})
