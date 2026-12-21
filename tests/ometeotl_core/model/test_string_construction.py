"""The string rule of ``from_dict`` is also checked at construction.

``from_dict`` reads ids and names without converting them: ``3`` is refused,
not read as ``"3"``. A constructor that accepted ``3`` would build an object
whose export its own import refuses.
"""

import pytest

from ometeotl_core.generic.authority import CommandEnvelope
from ometeotl_core.model.actions import Action, ActionPrerequisite, ResourceEffect
from ometeotl_core.model.base import ModelObject
from ometeotl_core.model.goals import Goal
from ometeotl_core.model.perception import (
    PerceivedComponentLink,
    PerceivedMembership,
    PerceivedRelation,
    PerceivedSpace,
    Perception,
)
from ometeotl_core.model.projection import (
    ActionProjection,
    ProjectedPerceptionChange,
    ProjectedPerceptionState,
    ProjectionAssumption,
    ProjectionBatch,
)
from ometeotl_core.model.space_relations import SpaceRelation
from ometeotl_core.model.spaces import Space, SpaceObjectMembership
from ometeotl_core.model.strategies import Strategy, StrategyNode, StrategyOutcomeBranch
from ometeotl_core.model.utility import UtilityFrame
from ometeotl_core.validation.base import ValidationIssue
from ometeotl_foundations.networks.adjacency_graph import AdjacencyGraph
from ometeotl_foundations.networks.adjacency_network_space import (
    AdjacencyNetworkSpace,
)


def _perception():
    return Perception(id="p", actor_id="a", source_id="w")


# class -> (valid keyword arguments, fields read as required strings,
#           fields read as optional strings: null reads as the default)
CASES = {
    CommandEnvelope: (
        {"command_id": "c", "actor_id": "a", "command_type": "t"},
        ("command_id", "actor_id", "command_type"),
        ("issued_at",),
    ),
    ResourceEffect: (
        {"resource_id": "r", "effect_type": "consume"},
        ("resource_id",),
        ("effect_type",),
    ),
    ActionPrerequisite: (
        {"prerequisite_type": "resource", "field_name": "wood"},
        ("field_name",),
        ("prerequisite_type",),
    ),
    Action: (
        {"id": "x", "actor_id": "a", "world_id": "w", "space_id": "s"},
        ("actor_id", "world_id", "space_id"),
        ("action_type", "outcome_description"),
    ),
    Goal: ({"id": "g", "actor_id": "a"}, ("actor_id",), ("kind", "status")),
    PerceivedSpace: ({"space": Space(id="s")}, (), ("epistemic_status",)),
    PerceivedMembership: (
        {"membership": SpaceObjectMembership(object_id="o", space_id="s")},
        (),
        ("epistemic_status",),
    ),
    PerceivedRelation: (
        {"relation": SpaceRelation("a", "b", "adjacent_to")},
        (),
        ("epistemic_status",),
    ),
    PerceivedComponentLink: (
        {"link_id": "l", "composite_id": "c", "component_id": "d"},
        ("link_id", "composite_id", "component_id"),
        ("epistemic_status",),
    ),
    Perception: (
        {"id": "p", "actor_id": "a", "source_id": "w"},
        ("id", "actor_id", "source_id"),
        (),
    ),
    ProjectionAssumption: (
        {"assumption_id": "x", "assumption_type": "t", "description": "d"},
        ("assumption_id", "assumption_type", "description"),
        ("epistemic_status", "rationale"),
    ),
    ProjectedPerceptionChange: (
        {"change_id": "c", "change_type": "t"},
        ("change_id", "change_type"),
        (),
    ),
    ProjectedPerceptionState: (
        {
            "source_perception_id": "p",
            "generating_action_id": "x",
            "perception": _perception(),
        },
        ("source_perception_id", "generating_action_id"),
        (),
    ),
    ActionProjection: (
        {
            "action_id": "x",
            "actor_id": "a",
            "source_perception_id": "p",
            "source_id": "w",
        },
        ("action_id", "actor_id", "source_perception_id", "source_id"),
        ("status",),
    ),
    ProjectionBatch: (
        {"actor_id": "a", "source_perception_id": "p", "source_id": "w"},
        ("actor_id", "source_perception_id", "source_id"),
        (),
    ),
    SpaceRelation: (
        {
            "source_space_id": "a",
            "target_space_id": "b",
            "relation_type": "adjacent_to",
        },
        ("source_space_id", "target_space_id", "relation_type"),
        (),
    ),
    SpaceObjectMembership: (
        {"object_id": "o", "space_id": "s"},
        ("object_id", "space_id"),
        ("role",),
    ),
    StrategyOutcomeBranch: ({"branch_id": "b"}, ("branch_id",), ("label",)),
    StrategyNode: ({"node_id": "n", "action_id": "x"}, ("node_id", "action_id"), ()),
    Strategy: (
        {"id": "s", "actor_id": "a", "root_node_id": "n"},
        ("actor_id", "root_node_id"),
        ("projection_policy",),
    ),
    UtilityFrame: ({"value": 1.0, "framework_id": "f"}, (), ("framework_id",)),
    ModelObject: ({"id": "o", "object_type": "thing"}, ("id", "object_type"), ()),
    ValidationIssue: (
        {"code": "C", "severity": "error", "message": "m"},
        (),
        ("code", "severity", "message", "object_id", "path", "suggestion"),
    ),
}

STRING_FIELDS = [
    pytest.param(cls, name, required, id=f"{cls.__name__}.{name}")
    for cls, (_, required_fields, optional_fields) in CASES.items()
    for required, names in ((True, required_fields), (False, optional_fields))
    for name in names
]


@pytest.mark.parametrize("cls", list(CASES), ids=lambda cls: cls.__name__)
def test_the_valid_arguments_build(cls):
    """The baseline of the cases below: only the field under test is wrong."""
    kwargs, _, _ = CASES[cls]
    cls(**kwargs)


@pytest.mark.parametrize(("cls", "name", "required"), STRING_FIELDS)
@pytest.mark.parametrize("value", [3, 1.5, True, ["a"], {"a": 1}])
def test_a_string_field_refuses_anything_but_a_string(cls, name, required, value):
    kwargs, _, _ = CASES[cls]
    with pytest.raises(TypeError, match="must be a string"):
        cls(**{**kwargs, name: value})


@pytest.mark.parametrize(("cls", "name", "required"), STRING_FIELDS)
def test_null_is_refused_only_where_the_import_refuses_it(cls, name, required):
    """An optional field may be null for the string rule: its import reads
    null as the default. A domain rule of the class may still refuse it."""
    kwargs, _, _ = CASES[cls]
    if required:
        with pytest.raises(ValueError, match="cannot be null"):
            cls(**{**kwargs, name: None})
        return
    try:
        cls(**{**kwargs, name: None})
    except TypeError as exc:  # pragma: no cover - the failure being tested
        pytest.fail(f"the string rule refused a null {name}: {exc}")
    except ValueError:
        pass


@pytest.mark.parametrize(
    "relations",
    [{5: ["a"]}, {"r": [5]}, {"r": "ab"}, {"r": [None]}],
    ids=["int name", "int target", "bare string", "null target"],
)
def test_model_object_relations_follow_the_import_rule(relations):
    with pytest.raises((TypeError, ValueError)):
        ModelObject(id="o", object_type="thing", relations=relations)


def test_model_object_relations_accept_any_collection_of_ids():
    """Lists, tuples and sets: what the import accepts."""
    ModelObject(
        id="o",
        object_type="thing",
        relations={"a": ["x"], "b": ("x",), "c": {"x"}, "d": frozenset()},
    )


def test_the_reported_cases_no_longer_build():
    """The code review's cases: each built, then refused its own export."""
    with pytest.raises(TypeError):
        SpaceObjectMembership(object_id=1, space_id="s")
    with pytest.raises(TypeError):
        SpaceRelation(source_space_id=1, target_space_id="b", relation_type="x")
    with pytest.raises(TypeError):
        AdjacencyGraph().add_node(1)
    with pytest.raises(TypeError):
        AdjacencyGraph().add_edge("a", 2)
    with pytest.raises(TypeError):
        AdjacencyNetworkSpace(space=Space(id="n")).add_node(1)
    with pytest.raises(TypeError):
        ModelObject(id="o", object_type="thing", relations={5: ["a"]})


def test_what_builds_re_imports():
    """The other side of the rule: a built object round-trips."""
    membership = SpaceObjectMembership(object_id="o", space_id="s", role=None)
    assert SpaceObjectMembership.from_dict(membership.to_dict()).role == "occupies"
    graph = AdjacencyGraph()
    graph.add_edge("a", "b")
    assert AdjacencyGraph.from_dict(graph.to_dict()).has_edge("a", "b")
