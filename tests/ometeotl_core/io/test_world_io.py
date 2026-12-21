"""Tests for the world-level IO layer."""

import json

import pytest
import yaml

from ometeotl_core.io import (
    LLMViewBuilder,
    LLMViewContext,
    world_from_json,
    world_from_mapping,
    world_from_yaml,
    world_to_json,
    world_to_llm_view,
    world_to_yaml,
)
from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.base import ModelObject
from ometeotl_core.model.goals import Goal
from ometeotl_core.model.perception import (
    PerceivedComponentLink,
    PerceivedMembership,
    PerceivedRelation,
    PerceivedSpace,
    Perception,
)
from ometeotl_core.model.resources import Resource
from ometeotl_core.model.space_relations import SpaceRelation
from ometeotl_core.model.spaces import Space, SpaceObjectMembership
from ometeotl_core.model.strategies import Strategy, StrategyNode
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    StructuralValidator,
    SyntacticValidator,
    ValidationException,
    ValidationPipeline,
)
from tests.ometeotl_core._artifact_utils import (
    write_json_artifact,
    write_text_artifact,
)


def _build_world() -> World:
    world = World(id="world-io-1")
    world.label = "IO Fixture"
    world.add_space(Space(id="zone-a"))
    world.add_space(Space(id="zone-b"))
    world.place_object("actor-1", "zone-a", role="occupies")
    world.add_space_relation(
        SpaceRelation(
            source_space_id="zone-a",
            target_space_id="zone-b",
            relation_type="adjacent_to",
        )
    )

    actor = Actor(id="actor-registered")
    actor.label = "Registered Actor"
    resource = Resource(id="resource-registered")
    resource.kind = "material"
    world.register_object(actor)
    world.register_object(resource)
    return world


def _build_strategy() -> Strategy:
    strategy = Strategy(
        id="strategy-io-1",
        actor_id="actor-1",
        goal_id="goal-1",
        root_node_id="node-1",
        nodes=[
            StrategyNode(
                node_id="node-1",
                action_id="action-1",
            )
        ],
    )
    strategy.add_relation("action", "action-1")
    return strategy


def _build_goal() -> Goal:
    goal = Goal(
        id="goal-io-1",
        actor_id="actor-1",
        kind="final",
        priority=0.5,
        status="active",
        target_condition={"kind": "sample"},
    )
    goal.add_relation("actor", "actor-1")
    goal.add_relation("target_space", "zone-a")
    return goal


def _build_perception() -> Perception:
    return Perception(
        id="perception-io-1",
        actor_id="actor-1",
        source_id="world-io-1",
        perceived_spaces={
            "zone-a": PerceivedSpace(
                space=Space(id="zone-a"),
                epistemic_status="certain",
            )
        },
        perceived_memberships=[
            PerceivedMembership(
                membership=SpaceObjectMembership(
                    object_id="actor-1",
                    space_id="zone-a",
                ),
                epistemic_status="believed",
            )
        ],
        perceived_relations=[
            PerceivedRelation(
                relation=SpaceRelation(
                    source_space_id="zone-a",
                    target_space_id="zone-b",
                    relation_type="adjacent_to",
                ),
                epistemic_status="hypothesis",
            )
        ],
        perceived_component_links=[
            PerceivedComponentLink(
                link_id="link-1",
                composite_id="actor-1",
                component_id="actor-2",
                epistemic_status="projected",
            )
        ],
    )


def test_world_to_json_is_deterministic():
    """Repeated JSON exports of the same world should match exactly."""
    world = _build_world()

    first = world_to_json(world)
    second = world_to_json(world)

    assert first == second
    assert json.loads(first)["id"] == "world-io-1"

    artifact_path = write_text_artifact(
        layer="io/world_export/json",
        name="world_to_json_deterministic",
        content=first,
        extension="json",
    )
    assert artifact_path.name == "world_to_json_deterministic.json"


def test_world_json_roundtrip_preserves_graph_and_registry():
    """JSON import/export should preserve world structure and registered types."""
    world = _build_world()
    json_text = world_to_json(world)

    result = world_from_json(json_text)

    assert result.parsed_format == "json"
    assert result.validation.valid is True
    assert result.world.id == world.id
    assert result.world.get_space("zone-a") is not None
    assert "actor-1" in result.world.space_object_graph.list_objects_in_space("zone-a")
    assert result.world.model_registry.get("actor-registered") is not None
    assert isinstance(
        result.world.model_registry.get("actor-registered"),
        Actor,
    )
    assert isinstance(
        result.world.model_registry.get("resource-registered"),
        Resource,
    )

    artifact_path = write_text_artifact(
        layer="io/world_export/json",
        name="world_json_roundtrip",
        content=json_text,
        extension="json",
    )
    assert artifact_path.name == "world_json_roundtrip.json"


def test_world_yaml_roundtrip_preserves_canonical_payload():
    """YAML import/export should reconstruct the same canonical world payload."""
    world = _build_world()

    yaml_text = world_to_yaml(world)
    result = world_from_yaml(yaml_text)

    assert result.parsed_format == "yaml"
    assert yaml.safe_load(yaml_text) == world.to_dict()
    assert result.world.to_dict() == world.to_dict()

    artifact_path = write_text_artifact(
        layer="io/world_export/yaml",
        name="world_yaml_roundtrip",
        content=yaml_text,
        extension="yaml",
    )
    assert artifact_path.name == "world_yaml_roundtrip.yaml"


def test_world_from_json_rejects_invalid_payload():
    """Invalid JSON should fail before reconstruction."""
    with pytest.raises(ValueError):
        world_from_json('{"id": "world-io-1",}')


def test_world_from_mapping_raises_validation_exception_for_structural_errors():
    """Structurally invalid mappings should be rejected explicitly."""
    with pytest.raises(ValidationException) as exc_info:
        world_from_mapping({"id": "broken-world", "relations": []})

    assert exc_info.value.result.valid is False
    assert exc_info.value.result.summary["error"] >= 1


def test_world_from_json_aggregates_all_stage_issues_before_raising():
    """All validation stages must run to completion before a ValidationException is raised.

    A syntactically valid JSON that fails structural validation must produce a
    ValidationResult that records execution of both the syntactic and the structural
    stages. Before the fix, the first failing stage raised early and the aggregated
    result was never returned to the caller.
    """
    structurally_invalid_json = '{"id": "broken-world", "relations": []}'
    with pytest.raises(ValidationException) as exc_info:
        world_from_json(structurally_invalid_json, raise_on_error=True)

    result = exc_info.value.result
    assert result.valid is False
    executed = result.metadata["executed_validators"]
    assert "syntactic" in executed, "Syntactic stage must have run"
    assert "structural" in executed, "Structural stage must have run"
    assert result.summary["error"] >= 1


def test_world_from_json_returns_result_without_raising_when_raise_on_error_false():
    """raise_on_error=False must suppress ValidationException and return the result.

    The payload must still be one a world can be rebuilt from: a field of the
    wrong type (``"relations": []``) now fails the reconstruction, which raises
    whatever ``raise_on_error`` says, since there is no world to return.
    """
    structurally_invalid_json = '{"id": "broken-world"}'  # no object_type
    result = world_from_json(structurally_invalid_json, raise_on_error=False)
    assert result.validation.valid is False
    assert result.validation.summary["error"] >= 1
    assert result.world.id == "broken-world"
    with pytest.raises(ValidationException, match="reconstruction"):
        world_from_json('{"id": "broken-world", "relations": []}', raise_on_error=False)


def test_world_from_mapping_skips_syntactic_subclass_validator():
    """Native mapping imports should skip any syntactic-validator subclass."""

    class CustomSyntacticValidator(SyntacticValidator):
        @property
        def name(self) -> str:
            return "syntactic_custom"

    pipeline = ValidationPipeline(
        validators=[
            CustomSyntacticValidator(),
            StructuralValidator(),
        ]
    )

    with pytest.raises(ValidationException) as exc_info:
        world_from_mapping(
            {"id": "broken-world", "relations": []},
            validation_pipeline=pipeline,
            raise_on_error=True,
        )

    executed = exc_info.value.result.metadata["executed_validators"]
    assert "syntactic_custom" not in executed
    assert "structural" in executed


def test_world_json_and_yaml_exports_describe_same_payload():
    """JSON and YAML exports should encode the same canonical mapping."""
    world = _build_world()

    json_text = world_to_json(world)
    yaml_text = world_to_yaml(world)
    json_payload = json.loads(json_text)
    yaml_payload = yaml.safe_load(yaml_text)

    assert json_payload == yaml_payload == world.to_dict()

    json_artifact = write_text_artifact(
        layer="io/world_export/json",
        name="world_export_payload_equivalence",
        content=json_text,
        extension="json",
    )
    yaml_artifact = write_text_artifact(
        layer="io/world_export/yaml",
        name="world_export_payload_equivalence",
        content=yaml_text,
        extension="yaml",
    )
    assert json_artifact.name == "world_export_payload_equivalence.json"
    assert yaml_artifact.name == "world_export_payload_equivalence.yaml"


def test_world_to_llm_view_summarizes_members_and_space_hierarchy():
    """The world view reports registry members, sub-spaces, placements, relations."""
    world = _build_world()

    view = world_to_llm_view(world)

    assert view["id"] == "world-io-1"
    assert view["type"] == "world"
    assert view["members_summary"] == {
        "total_actors": 1,
        "total_spaces": 2,
        "total_resources": 1,
        "total_placements": 1,
        "total_space_relations": 1,
    }
    assert view["members"] == {
        "actors": ["actor-registered"],
        "spaces": ["zone-a", "zone-b"],
        "resources": ["resource-registered"],
    }
    assert view["placements"] == [
        {"space_id": "zone-a", "object_id": "actor-1", "role": "occupies"}
    ]
    assert view["space_relations"] == [
        {
            "source_space_id": "zone-a",
            "target_space_id": "zone-b",
            "relation_type": "adjacent_to",
        }
    ]

    artifact_path = write_json_artifact(
        layer="io/llm_export",
        name="world_llm_view_members_summary",
        payload=view,
    )
    assert artifact_path.name == "world_llm_view_members_summary.json"


def test_world_to_llm_view_sorts_member_ids_deterministically():
    """LLM export must sort registry member IDs regardless of registration order."""
    world = World(id="world-io-sorted-members")
    world.register_object(Actor(id="actor-z"))
    world.register_object(Actor(id="actor-a"))
    world.register_object(Resource(id="resource-z"))
    world.register_object(Resource(id="resource-a"))
    world.register_object(Space(id="space-z"))
    world.register_object(Space(id="space-a"))

    view = world_to_llm_view(world)

    assert view["members"]["actors"] == ["actor-a", "actor-z"]
    assert view["members"]["resources"] == ["resource-a", "resource-z"]
    assert view["members"]["spaces"] == ["space-a", "space-z"]

    artifact_path = write_json_artifact(
        layer="io/llm_export",
        name="world_llm_view_sorted_members",
        payload=view,
    )
    assert artifact_path.name == "world_llm_view_sorted_members.json"


def test_model_objects_expose_to_llm_view_directly():
    """Model objects should expose the LLM view through the shared base API."""
    world = _build_world()
    actor = world.model_registry.get("actor-registered")

    assert actor is not None

    world_view = world.to_llm_view()
    actor_view = actor.to_llm_view()

    assert world_view["type"] == "world"
    assert world_view["members_summary"]["total_actors"] == 1
    assert actor_view["type"] == "actor"
    assert actor_view["kind"] == "generic"


def test_strategy_goal_and_perception_expose_direct_llm_views():
    """Strategy, goal, and perception objects should expose direct LLM views."""
    strategy = _build_strategy()
    goal = _build_goal()
    perception = _build_perception()

    strategy_view = strategy.to_llm_view()
    goal_view = goal.to_llm_view()
    perception_view = perception.to_llm_view()

    assert strategy_view["type"] == "strategy"
    assert strategy_view["structure"]["action"] == ["action-1"]
    assert strategy_view["reality"]["relations"]["action"] == ["action-1"]
    assert strategy_view["perception"] is None
    assert strategy_view["epistemic"]["has_perception"] is False

    assert goal_view["type"] == "goal"
    assert goal_view["structure"]["actor"] == ["actor-1"]
    assert goal_view["structure"]["target_space"] == ["zone-a"]
    assert goal_view["reality"]["relations"]["actor"] == ["actor-1"]
    assert goal_view["perception"] is None
    assert goal_view["epistemic"]["status"] == "certain"

    assert perception_view["type"] == "perception"
    assert perception_view["reality"]["actor_id"] == "actor-1"
    assert (
        perception_view["perception"]["perceived_spaces"]["zone-a"]["epistemic_status"]
        == "certain"
    )
    assert perception_view["epistemic_statuses"]["certain"][0]["kind"] == "space"
    assert perception_view["epistemic_statuses"]["believed"][0]["kind"] == "membership"
    assert perception_view["epistemic_statuses"]["hypothesis"][0]["kind"] == "relation"
    assert (
        perception_view["epistemic_statuses"]["projected"][0]["kind"]
        == "component_link"
    )
    assert perception_view["epistemic"]["has_perception"] is True


def test_perception_llm_view_is_stable_across_insertion_order():
    """Perception LLM export must be deterministic across insertion orders."""
    perception_a = Perception(
        id="perception-order-a",
        actor_id="actor-1",
        source_id="world-1",
        perceived_spaces={
            "zone-b": PerceivedSpace(
                space=Space(id="zone-b"), epistemic_status="certain"
            ),
            "zone-a": PerceivedSpace(
                space=Space(id="zone-a"), epistemic_status="certain"
            ),
        },
        perceived_memberships=[
            PerceivedMembership(
                membership=SpaceObjectMembership(
                    object_id="actor-2",
                    space_id="zone-b",
                    role="occupies",
                ),
                epistemic_status="believed",
            ),
            PerceivedMembership(
                membership=SpaceObjectMembership(
                    object_id="actor-1",
                    space_id="zone-a",
                    role="occupies",
                ),
                epistemic_status="believed",
            ),
        ],
        perceived_relations=[
            PerceivedRelation(
                relation=SpaceRelation(
                    source_space_id="zone-b",
                    target_space_id="zone-c",
                    relation_type="adjacent_to",
                ),
                epistemic_status="hypothesis",
            ),
            PerceivedRelation(
                relation=SpaceRelation(
                    source_space_id="zone-a",
                    target_space_id="zone-b",
                    relation_type="adjacent_to",
                ),
                epistemic_status="hypothesis",
            ),
        ],
        perceived_component_links=[
            PerceivedComponentLink(
                link_id="link-z",
                composite_id="actor-z",
                component_id="actor-2",
                epistemic_status="projected",
            ),
            PerceivedComponentLink(
                link_id="link-a",
                composite_id="actor-a",
                component_id="actor-1",
                epistemic_status="projected",
            ),
        ],
    )

    perception_b = Perception(
        id="perception-order-a",
        actor_id="actor-1",
        source_id="world-1",
        perceived_spaces={
            "zone-a": PerceivedSpace(
                space=Space(id="zone-a"), epistemic_status="certain"
            ),
            "zone-b": PerceivedSpace(
                space=Space(id="zone-b"), epistemic_status="certain"
            ),
        },
        perceived_memberships=[
            PerceivedMembership(
                membership=SpaceObjectMembership(
                    object_id="actor-1",
                    space_id="zone-a",
                    role="occupies",
                ),
                epistemic_status="believed",
            ),
            PerceivedMembership(
                membership=SpaceObjectMembership(
                    object_id="actor-2",
                    space_id="zone-b",
                    role="occupies",
                ),
                epistemic_status="believed",
            ),
        ],
        perceived_relations=[
            PerceivedRelation(
                relation=SpaceRelation(
                    source_space_id="zone-a",
                    target_space_id="zone-b",
                    relation_type="adjacent_to",
                ),
                epistemic_status="hypothesis",
            ),
            PerceivedRelation(
                relation=SpaceRelation(
                    source_space_id="zone-b",
                    target_space_id="zone-c",
                    relation_type="adjacent_to",
                ),
                epistemic_status="hypothesis",
            ),
        ],
        perceived_component_links=[
            PerceivedComponentLink(
                link_id="link-a",
                composite_id="actor-a",
                component_id="actor-1",
                epistemic_status="projected",
            ),
            PerceivedComponentLink(
                link_id="link-z",
                composite_id="actor-z",
                component_id="actor-2",
                epistemic_status="projected",
            ),
        ],
    )

    view_a = perception_a.to_llm_view()
    view_b = perception_b.to_llm_view()

    assert view_a["perception"] == view_b["perception"]
    assert view_a["epistemic_statuses"] == view_b["epistemic_statuses"]


def test_space_and_resource_expose_direct_llm_views():
    """Space and resource objects should also use the shared direct LLM view API."""
    space = Space(id="space-llm-1")
    resource = Resource(id="resource-llm-1")
    resource.kind = "material"

    space_view = space.to_llm_view()
    resource_view = resource.to_llm_view()

    assert space_view["type"] == "space"
    assert space_view["reality"]["attributes"]["kind"] == "abstract"
    assert space_view["perception"] is None
    assert space_view["epistemic"]["status"] == "certain"

    assert resource_view["type"] == "resource"
    assert resource_view["reality"]["attributes"]["kind"] == "material"
    assert resource_view["perception"] is None
    assert resource_view["epistemic"]["has_perception"] is False


def test_action_and_generic_model_object_expose_direct_llm_views():
    """Action and plain model objects should use the generic LLM fallback."""
    action = Action(
        id="action-llm-1",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
    )
    generic = ModelObject(
        id="generic-llm-1",
        object_type="custom-object",
    )
    generic.set_attribute("label", "Generic Object")

    action_view = action.to_llm_view()
    generic_view = generic.to_llm_view()

    assert action_view["type"] == "action"
    assert action_view["reality"]["attributes"] == {}
    assert action_view["reality"]["relations"] == {}
    assert action_view["perception"] is None
    assert action_view["epistemic"]["has_perception"] is False

    assert generic_view["type"] == "custom-object"
    assert generic_view["reality"]["attributes"]["label"] == "Generic Object"
    assert generic_view["perception"] is None
    assert generic_view["epistemic"]["status"] == "certain"


def test_llm_export_audit_writes_local_lab_artifact():
    """Write a stable LLM export snapshot under local_lab for audit review."""
    world = _build_world()
    strategy = _build_strategy()
    goal = _build_goal()
    perception = _build_perception()

    payload = {
        "world": world.to_llm_view(),
        "strategy": strategy.to_llm_view(),
        "goal": goal.to_llm_view(),
        "perception": perception.to_llm_view(),
    }
    artifact_path = write_json_artifact(
        layer="io/llm_export",
        name="llm_export_snapshot",
        payload=payload,
    )

    assert artifact_path.name == "llm_export_snapshot.json"


# ---------------------------------------------------------------------------
# Hostile input: every failure is a ValueError the caller can handle
# ---------------------------------------------------------------------------


_MALFORMED_WORLD_JSON = {
    "graph is a number": '{"id":"w","object_type":"world","space_object_graph":5}',
    "spaces is a list": (
        '{"id":"w","object_type":"world","space_object_graph":{"spaces":[1]}}'
    ),
    "space entry is a number": (
        '{"id":"w","object_type":"world","space_object_graph":{"spaces":{"s":5}}}'
    ),
    "membership is a number": (
        '{"id":"w","object_type":"world",'
        '"space_object_graph":{"object_memberships":[5]}}'
    ),
    "relations is a string": (
        '{"id":"w","object_type":"world","space_relation_graph":{"relations":"abc"}}'
    ),
    "registry objects is a list": (
        '{"id":"w","object_type":"world","model_registry":{"objects":[1]}}'
    ),
    "registry object is a string": (
        '{"id":"w","object_type":"world","model_registry":{"objects":{"a":"x"}}}'
    ),
}


@pytest.mark.parametrize(
    "payload",
    list(_MALFORMED_WORLD_JSON.values()),
    ids=list(_MALFORMED_WORLD_JSON),
)
def test_world_from_json_reports_malformed_nested_entries(payload):
    """A nested entry of the wrong type is a ValidationException, not a crash."""
    with pytest.raises(ValidationException) as exc_info:
        world_from_json(payload)

    result = exc_info.value.result
    assert result.valid is False
    assert "IO-RECONSTRUCTION-FAILED" in [issue.code for issue in result.errors]
    assert result.stage == "reconstruction"


def test_world_import_reconstruction_failure_raises_even_without_raise_on_error():
    """There is no world to return, so the failure cannot be swallowed."""
    payload = {"id": "w", "object_type": "world", "space_object_graph": 5}

    with pytest.raises(ValidationException) as exc_info:
        world_from_mapping(payload, raise_on_error=False)

    codes = [issue.code for issue in exc_info.value.result.errors]
    assert codes == ["IO-RECONSTRUCTION-FAILED"]


@pytest.mark.parametrize("importer", [world_from_json, world_from_yaml])
def test_world_import_rejects_extreme_nesting_with_value_error(importer):
    """Text nested beyond what the parser survives is a plain ValueError."""
    with pytest.raises(ValueError):
        importer("[" * 5_000 + "]" * 5_000)


def test_world_from_yaml_rejects_alias_bomb():
    """A few hundred bytes must not expand into tens of millions of nodes."""
    lines = [
        "id: w",
        "object_type: world",
        "attributes:",
        "  a0: &a0 [" + ",".join(['"x"'] * 9) + "]",
    ]
    for level in range(1, 8):
        references = ",".join(f"*a{level - 1}" for _ in range(9))
        lines.append(f"  a{level}: &a{level} [{references}]")

    with pytest.raises(ValueError, match="Shared references"):
        world_from_yaml("\n".join(lines) + "\n")


def test_world_from_yaml_rejects_self_referencing_document():
    """A world that contains itself is refused before any traversal."""
    document = "id: w\nobject_type: world\nattributes: &a\n  self: *a\n"

    with pytest.raises(ValueError, match="self-referencing"):
        world_from_yaml(document)


def test_world_from_mapping_rejects_self_referencing_mapping():
    """Native mappings get the same structural guard as parsed text."""
    payload: dict = {"id": "w", "object_type": "world"}
    payload["attributes"] = {"self": payload}

    with pytest.raises(ValueError, match="self-referencing"):
        world_from_mapping(payload)


def test_world_from_yaml_date_like_values_survive_json_export():
    """A YAML world with date-like scalars still exports as JSON."""
    document = (
        "id: w-dates\n"
        "object_type: world\n"
        "state:\n"
        "  since: 2024-01-01\n"
        "  at: 2024-01-01T10:00:00Z\n"
    )

    world = world_from_yaml(document).world
    exported = json.loads(world_to_json(world))

    assert world.state["since"] == "2024-01-01"
    assert exported["state"] == {"since": "2024-01-01", "at": "2024-01-01T10:00:00Z"}
    assert world_from_yaml(world_to_yaml(world)).world.state == world.state


def test_world_from_yaml_accepts_ordinary_anchors():
    """Anchors used to share a small block keep working."""
    document = (
        "id: w-anchors\n"
        "object_type: world\n"
        "attributes:\n"
        "  defaults: &d {size: 1}\n"
        "  zone_a: *d\n"
        "  zone_b: *d\n"
    )

    world = world_from_yaml(document).world
    world.attributes["zone_a"]["size"] = 2

    assert world.attributes["zone_b"] == {"size": 1}
    assert world.attributes["defaults"] == {"size": 1}


# ---------------------------------------------------------------------------
# LLM views: shape, flags and insulation
# ---------------------------------------------------------------------------


def test_generic_llm_view_has_a_stable_shape():
    """An object without a dedicated view always exposes the same structure."""
    obj = ModelObject(
        id="generic-1",
        object_type="Widget",
        attributes={"b": 1, "a": {"y": 1, "x": 2}},
        relations={"linked": ["z", "a"], "empty": []},
    )

    view = obj.to_llm_view()

    assert view == {
        "id": "generic-1",
        "type": "widget",
        "attributes": {"a": {"x": 2, "y": 1}, "b": 1},
        "relations": {"empty": [], "linked": ["a", "z"]},
        "reality": {
            "attributes": {"a": {"x": 2, "y": 1}, "b": 1},
            "state": {},
            "relations": {"empty": [], "linked": ["a", "z"]},
        },
        "perception": None,
        "epistemic": {
            "status": "certain",
            "meaning": "Ontological model object",
            "distinctions": [
                "reality",
                "perception",
                "belief",
                "hypothesis",
                "projection",
            ],
            "has_perception": False,
        },
    }
    assert list(view) == [
        "id",
        "type",
        "attributes",
        "relations",
        "reality",
        "perception",
        "epistemic",
    ]


def test_space_llm_view_reports_abstract_flag_from_attributes():
    """The highlighted properties must agree with the space's attributes."""
    abstract = Space(id="abstract-zone")
    abstract.is_abstract = True

    abstract_view = abstract.to_llm_view()
    plain_view = Space(id="plain-zone").to_llm_view()

    assert abstract_view["attributes"]["is_abstract"] is True
    assert abstract_view["properties"] == {"is_abstract": True, "is_temporal": False}
    assert plain_view["properties"] == {"is_abstract": False, "is_temporal": False}


def test_llm_view_blocks_alias_neither_each_other_nor_the_model():
    """Editing one block of a view changes nothing else."""
    actor = Actor(id="actor-view-1", attributes={"profile": {"k": [1]}})

    view = actor.to_llm_view()
    view["attributes"]["profile"]["k"].append(2)

    assert view["reality"]["attributes"]["profile"]["k"] == [1]
    assert actor.attributes["profile"]["k"] == [1]


_VIEW_FLAGS = [
    {},
    {"include_attributes": False},
    {"include_state": False},
    {"include_relations": False},
    {"include_provenance": True},
    {"include_context": True},
    {"include_provenance": True, "include_context": True},
    {
        "include_attributes": False,
        "include_state": False,
        "include_relations": False,
    },
]
_REALITY_FIELDS = ("attributes", "state", "relations", "provenance", "context")


def _object_with_every_reality_field(cls, object_id):
    """An object whose five reality fields all hold something to show."""
    obj = cls(
        id=object_id,
        attributes={"x": 1},
        state={"s": 1},
        provenance={"p": 1},
        context={"c": 1},
    )
    obj.add_relation("goal", "goal-1")
    return obj


@pytest.mark.parametrize("flags", _VIEW_FLAGS)
def test_llm_view_flags_apply_to_top_level_and_reality_alike(flags):
    """One rule decides what a flag exposes, at the top level and in reality."""
    actor = _object_with_every_reality_field(Actor, "actor-view-2")

    view = LLMViewBuilder().actor_view(actor, context=LLMViewContext(**flags))
    top_level = {key: view[key] for key in _REALITY_FIELDS if key in view}

    assert top_level == view["reality"]
    assert ("attributes" in view) is flags.get("include_attributes", True)
    assert ("state" in view) is flags.get("include_state", True)
    assert ("provenance" in view) is flags.get("include_provenance", False)
    assert ("context" in view) is flags.get("include_context", False)


@pytest.mark.parametrize("flags", _VIEW_FLAGS)
def test_world_llm_view_shows_what_any_object_view_shows(flags):
    """The world view builds its reality slice without to_dict(), yet every
    flag exposes the same fields as on an actor holding the same data: a
    field the slice reads but the world view leaves out vanishes silently."""
    world = _object_with_every_reality_field(World, "world-view-flags")
    actor = _object_with_every_reality_field(Actor, "actor-view-flags")

    world_view = LLMViewBuilder().world_view(world, context=LLMViewContext(**flags))
    actor_view = LLMViewBuilder().actor_view(actor, context=LLMViewContext(**flags))

    # Attributes differ by class defaults (kind, ...); which fields show does not.
    assert world_view["reality"].keys() == actor_view["reality"].keys()
    for key in world_view["reality"].keys() - {"attributes"}:
        assert world_view["reality"][key] == actor_view["reality"][key]
    assert {key: world_view[key] for key in _REALITY_FIELDS if key in world_view} == (
        world_view["reality"]
    )


def test_world_to_llm_view_shows_provenance_on_request():
    """The convenience export passes include_provenance through to the world."""
    world = World(id="world-view-provenance", provenance={"src": "x"})

    assert "provenance" not in world_to_llm_view(world)
    view = world_to_llm_view(world, include_provenance=True)

    assert view["provenance"] == {"src": "x"}
    assert view["reality"]["provenance"] == {"src": "x"}


def test_world_to_llm_view_lists_a_space_once_and_sorts_placements():
    """A space registered and in the space graph appears once, placements sorted."""
    world = World(id="world-io-space-once")
    zone = Space(id="zone")
    world.add_space(zone)
    world.register_object(zone)
    world.place_object("object-b", "zone")
    world.place_object("object-a", "zone", role="owns")
    world.place_object("object-a", "zone")

    view = world_to_llm_view(world)

    assert view["members"]["spaces"] == ["zone"]
    assert view["members_summary"]["total_spaces"] == 1
    assert [(item["object_id"], item["role"]) for item in view["placements"]] == [
        ("object-a", "occupies"),
        ("object-a", "owns"),
        ("object-b", "occupies"),
    ]
    assert view["space_relations"] == []


@pytest.mark.parametrize(
    ("load", "text"),
    [
        (world_from_json, '{"id": 5, "object_type": "world"}'),
        (world_from_json, '{"id": "w", "object_type": 7}'),
        (world_from_json, '{"object_type": 7}'),
        (world_from_yaml, "id: 3\nobject_type: world\n"),
    ],
    ids=["json int id", "json int type", "json int type no id", "yaml int id"],
)
def test_a_non_string_id_or_type_is_a_validation_issue_not_a_crash(load, text):
    """The validators read leniently and report: a hostile payload ends in a
    ValidationException at the import boundary, never in a raw TypeError."""
    with pytest.raises(ValidationException) as exc_info:
        load(text)
    codes = [issue.code for issue in exc_info.value.result.issues]
    assert "STR-FIELD-TYPE" in codes


def _yaml_with_registered_id(raw_id):
    """A world export whose registered actor's id is the raw YAML *raw_id*."""
    world = World(id="w")
    world.register_object(Actor(id="a"))
    text = world_to_yaml(world)
    assert text.count("      id: a\n") == 1
    return text.replace("      id: a\n", f"      id: {raw_id}\n")


@pytest.mark.parametrize(
    ("make_text", "raw_id"),
    [
        (lambda raw: f"id: {raw}\nobject_type: world\n", "3"),
        (lambda raw: f"id: {raw}\nobject_type: world\n", "007"),
        (lambda raw: f"id: {raw}\nobject_type: world\n", "yes"),
        (_yaml_with_registered_id, "7"),
        (_yaml_with_registered_id, "1.10"),
    ],
    ids=[
        "world int",
        "world leading zero",
        "world boolean",
        "object int",
        "object float",
    ],
)
def test_a_yaml_number_id_is_refused_with_how_to_fix_it(make_text, raw_id):
    """A hand-written unquoted id is refused, not converted (the parser has
    lost the text already), and the error says to quote it, whether the
    validator or an object's from_dict meets it first."""
    with pytest.raises(ValidationException) as exc_info:
        world_from_yaml(make_text(raw_id))
    messages = " ".join(issue.message for issue in exc_info.value.result.issues)
    assert (
        'quote an id or a name that reads as a number or a boolean ("3", not 3)'
        in messages
    )
