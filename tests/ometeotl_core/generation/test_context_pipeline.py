"""Tests for contextual generation pipeline."""

from dataclasses import fields
from typing import Any, cast

import pytest

from ometeotl_core.generation import (
    ContextualGenerationPipeline,
    GenerationContext,
    GenerationPlacement,
)
from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.goals import Goal
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.resources import Resource
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.strategies import Strategy
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    SEVERITY_ERROR,
    SpatialValidator,
    ValidationContext,
    ValidationIssue,
    ValidationPipeline,
    ValidationResult,
)
from tests.ometeotl_core._artifact_utils import write_json_artifact


class _AlwaysPassValidator:
    @property
    def name(self) -> str:
        return "always_pass"

    def validate(self, obj, context: ValidationContext) -> ValidationResult:
        return ValidationResult(stage=context.stage, policy_mode=context.policy_mode)


class _AlwaysFailValidator:
    @property
    def name(self) -> str:
        return "always_fail"

    def validate(self, obj, context: ValidationContext) -> ValidationResult:
        return ValidationResult(
            stage=context.stage,
            policy_mode=context.policy_mode,
            issues=[
                ValidationIssue(
                    code="GEN-FAIL",
                    severity=SEVERITY_ERROR,
                    message="Synthetic validation failure for pipeline testing",
                    object_id=str(getattr(obj, "id", "")),
                )
            ],
        )


def test_pipeline_generates_world_with_registered_objects_and_placements():
    pipeline = ContextualGenerationPipeline()
    world_context = GenerationContext(
        kind="world",
        id="world-gen-1",
        label="Generated World",
        spaces=[GenerationContext(kind="space", id="zone-a")],
        actors=[GenerationContext(kind="actor", id="actor-a", label="Alice")],
        resources=[GenerationContext(kind="resource", id="resource-a")],
        placements=[GenerationPlacement(object_id="actor-a", space_id="zone-a")],
    )

    result = pipeline.generate(world_context)

    assert isinstance(result.generated, World)
    assert result.generated.get_space("zone-a") is not None
    assert result.generated.model_registry.get("actor-a") is not None
    assert result.generated.model_registry.get("resource-a") is not None
    assert "actor-a" in result.generated.space_object_graph.list_objects_in_space(
        "zone-a"
    )


def test_pipeline_world_registers_goals_strategies_and_actions():
    """A world context no longer drops its goals, strategies and actions."""
    world_context = GenerationContext(
        kind="world",
        id="world-gen-full",
        spaces=[GenerationContext(kind="space", id="zone-a")],
        actors=[GenerationContext(kind="actor", id="actor-a")],
        goals=[
            GenerationContext(
                kind="goal", id="goal-a", metadata={"actor_id": "actor-a"}
            )
        ],
        strategies=[
            GenerationContext(
                kind="strategy",
                id="strategy-a",
                metadata={"actor_id": "actor-a", "goal_id": "goal-a"},
            )
        ],
        actions=[
            GenerationContext(
                kind="action",
                id="action-a",
                metadata={
                    "actor_id": "actor-a",
                    "world_id": "world-gen-full",
                    "space_id": "zone-a",
                },
            )
        ],
    )

    world = ContextualGenerationPipeline().generate(world_context).generated

    assert isinstance(world.model_registry.get("goal-a"), Goal)
    assert isinstance(world.model_registry.get("strategy-a"), Strategy)
    assert isinstance(world.model_registry.get("action-a"), Action)
    restored = World.from_dict(world.to_dict())
    assert isinstance(restored.model_registry.get("goal-a"), Goal)
    assert isinstance(restored.model_registry.get("action-a"), Action)


def test_pipeline_world_rejects_an_invalid_nested_goal():
    """A nested goal without actor fails loudly instead of being skipped."""
    world_context = GenerationContext(
        kind="world",
        id="world-gen-bad-goal",
        goals=[GenerationContext(kind="goal", id="goal-orphan")],
    )

    with pytest.raises(ValueError, match="actor_id"):
        ContextualGenerationPipeline().generate(world_context)


def test_copy_with_carries_every_field_and_shares_no_container():
    """A copy keeps all fields, so a field added later cannot be lost."""
    original = GenerationContext(
        kind="world",
        id="ctx-copy",
        label="Original",
        attributes={"a": 1},
        relations={"r": ["x"]},
        spaces=[GenerationContext(kind="space", id="zone-a")],
        placements=[GenerationPlacement(object_id="o", space_id="zone-a")],
        rules={"rule": True},
        constraints={"c": 1},
        operation="partial_update",
        target_id="target",
        registration_policy="if_available",
        validate=True,
        validation_mode="strict",
        stage_modes={"structural": "strict"},
    )

    copy = original.copy_with()
    changed = original.copy_with(label="Changed")

    for item in fields(GenerationContext):
        assert getattr(copy, item.name) == getattr(original, item.name), item.name
        value = getattr(original, item.name)
        if isinstance(value, (dict, list)):
            assert getattr(copy, item.name) is not value, item.name
    assert changed.label == "Changed"
    assert changed.attributes == {"a": 1}
    copy.attributes["b"] = 2
    assert original.attributes == {"a": 1}
    with pytest.raises(TypeError):
        original.copy_with(not_a_field=1)


def test_pipeline_generates_actor_with_label_promoted_to_attributes():
    pipeline = ContextualGenerationPipeline()
    actor_context = GenerationContext(
        kind="actor", id="actor-gen-1", label="Generated Actor"
    )

    result = pipeline.generate(actor_context)

    assert isinstance(result.generated, Actor)
    assert result.generated.label == "Generated Actor"


def test_pipeline_generates_goal_from_metadata():
    pipeline = ContextualGenerationPipeline()
    goal_context = GenerationContext(
        kind="goal",
        id="goal-gen-1",
        metadata={
            "actor_id": "actor-1",
            "kind": "final",
            "priority": 0.7,
            "status": "active",
            "target_condition": {"state": "safe"},
        },
    )

    result = pipeline.generate(goal_context)

    assert isinstance(result.generated, Goal)
    assert result.generated.actor_id == "actor-1"
    assert result.generated.priority == 0.7
    assert result.generated.target_condition == {"state": "safe"}


def test_pipeline_generates_goal_preserving_zero_priority():
    pipeline = ContextualGenerationPipeline()
    goal_context = GenerationContext(
        kind="goal",
        id="goal-gen-priority-zero",
        metadata={
            "actor_id": "actor-1",
            "kind": "intermediate",
            "priority": 0.0,
        },
    )

    result = pipeline.generate(goal_context)

    assert isinstance(result.generated, Goal)
    assert result.generated.priority == 0.0


def test_pipeline_generates_strategy_with_default_single_node():
    pipeline = ContextualGenerationPipeline()
    strategy_context = GenerationContext(
        kind="strategy",
        id="strategy-gen-1",
        metadata={
            "actor_id": "actor-1",
            "goal_id": "goal-1",
            "root_node_id": "node-root",
            "action_id": "action-1",
        },
    )

    result = pipeline.generate(strategy_context)

    assert isinstance(result.generated, Strategy)
    assert result.generated.actor_id == "actor-1"
    assert result.generated.root_node_id == "node-root"
    assert len(result.generated.nodes) == 1
    assert result.generated.nodes[0].action_id == "action-1"


def test_pipeline_generates_action_from_metadata():
    pipeline = ContextualGenerationPipeline()
    action_context = GenerationContext(
        kind="action",
        id="action-gen-1",
        metadata={
            "actor_id": "actor-1",
            "world_id": "world-1",
            "space_id": "zone-a",
            "action_type": "move",
        },
    )

    result = pipeline.generate(action_context)

    assert isinstance(result.generated, Action)
    assert result.generated.actor_id == "actor-1"
    assert result.generated.world_id == "world-1"
    assert result.generated.space_id == "zone-a"
    assert result.generated.action_type == "move"


def test_pipeline_generates_perception_from_context_metadata():
    pipeline = ContextualGenerationPipeline()
    perception_context = GenerationContext(
        kind="perception",
        id="perception-gen-1",
        metadata={
            "actor_id": "actor-1",
            "source_id": "world-1",
            "timestamp": 42,
            "perceived_spaces": {
                "zone-a": {
                    "space": {"id": "zone-a", "object_type": "space"},
                    "epistemic_status": "certain",
                }
            },
            "perceived_memberships": [
                {
                    "membership": {
                        "object_id": "actor-1",
                        "space_id": "zone-a",
                        "role": "occupies",
                    },
                    "epistemic_status": "believed",
                }
            ],
            "perceived_relations": [
                {
                    "relation": {
                        "source_space_id": "zone-a",
                        "target_space_id": "zone-b",
                        "relation_type": "adjacent_to",
                    },
                    "epistemic_status": "hypothesis",
                }
            ],
            "perceived_component_links": [
                {
                    "link_id": "link-1",
                    "composite_id": "actor-1",
                    "component_id": "actor-2",
                    "epistemic_status": "projected",
                }
            ],
        },
    )

    result = pipeline.generate(perception_context)

    assert isinstance(result.generated, Perception)
    assert result.generated.actor_id == "actor-1"
    assert result.generated.source_id == "world-1"
    assert result.generated.timestamp == 42
    assert sorted(result.generated.perceived_spaces.keys()) == ["zone-a"]
    assert len(result.generated.perceived_memberships) == 1
    assert len(result.generated.perceived_relations) == 1
    assert len(result.generated.perceived_component_links) == 1


def test_generation_audit_writes_local_lab_artifact():
    """Write a stable generation snapshot under local_lab for audit review."""
    pipeline = ContextualGenerationPipeline()

    generated_world = pipeline.generate(
        GenerationContext(
            kind="world",
            id="world-audit-1",
            spaces=[GenerationContext(kind="space", id="zone-a")],
            actors=[GenerationContext(kind="actor", id="actor-a", label="Alice")],
            resources=[GenerationContext(kind="resource", id="resource-a")],
            placements=[GenerationPlacement(object_id="actor-a", space_id="zone-a")],
        )
    ).generated
    generated_strategy = pipeline.generate(
        GenerationContext(
            kind="strategy",
            id="strategy-audit-1",
            metadata={
                "actor_id": "actor-a",
                "goal_id": "goal-a",
                "root_node_id": "node-root",
                "action_id": "action-a",
            },
        )
    ).generated
    generated_perception = pipeline.generate(
        GenerationContext(
            kind="perception",
            id="perception-audit-1",
            metadata={
                "actor_id": "actor-a",
                "source_id": "world-audit-1",
                "perceived_spaces": {
                    "zone-a": {
                        "space": {"id": "zone-a", "object_type": "space"},
                        "epistemic_status": "certain",
                    }
                },
            },
        )
    ).generated

    payload = {
        "world": generated_world.to_dict(),
        "strategy": generated_strategy.to_dict(),
        "perception": generated_perception.to_dict(),
    }
    artifact_path = write_json_artifact(
        layer="generation",
        name="generation_snapshot",
        payload=payload,
    )

    assert artifact_path.name == "generation_snapshot.json"


def test_pipeline_validation_requested_without_pipeline_records_diagnostic():
    pipeline = ContextualGenerationPipeline()
    actor_context = GenerationContext(
        kind="actor",
        id="actor-validate-missing-pipeline",
        validate=True,
    )

    result = pipeline.generate(actor_context)

    assert result.validation is None
    assert any(
        "Validation requested but no validation pipeline is configured" in item
        for item in result.diagnostics
    )


def test_pipeline_validation_success_with_configured_pipeline():
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_AlwaysPassValidator()])
    )
    actor_context = GenerationContext(
        kind="actor",
        id="actor-validate-pass",
        validate=True,
    )

    result = pipeline.generate(actor_context)

    assert result.validation is not None
    assert result.validation.valid is True
    assert result.validation.metadata["executed_validators"] == ["always_pass"]
    assert not any("failed validation" in item for item in result.diagnostics)


def test_pipeline_validation_failure_emits_diagnostic_and_result():
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_AlwaysFailValidator()])
    )
    actor_context = GenerationContext(
        kind="actor",
        id="actor-validate-fail",
        validate=True,
    )

    result = pipeline.generate(actor_context)

    assert result.validation is not None
    assert result.validation.valid is False
    assert result.validation.summary["error"] == 1
    assert any("failed validation" in item for item in result.diagnostics)


def test_pipeline_registers_generated_goal_when_world_context_is_required():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-registry-1")
    world.register_object(Actor(id="actor-1"))

    goal_context = GenerationContext(
        kind="goal",
        id="goal-registered-1",
        registration_policy="require",
        metadata={
            "actor_id": "actor-1",
            "kind": "final",
            "target_condition": {"state": "safe"},
        },
    )

    result = pipeline.generate(goal_context, world=world)

    assert world.model_registry.get("goal-registered-1") is result.generated
    assert any("Registered generated goal" in item for item in result.diagnostics)


def test_pipeline_registers_generated_strategy_and_action_when_world_available():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-registry-2")
    world.add_space(Space(id="zone-a"))

    strategy_result = pipeline.generate(
        GenerationContext(
            kind="strategy",
            id="strategy-registered-1",
            registration_policy="if_available",
            metadata={
                "actor_id": "actor-1",
                "goal_id": "goal-1",
                "action_id": "action-1",
            },
        ),
        world=world,
    )
    action_result = pipeline.generate(
        GenerationContext(
            kind="action",
            id="action-registered-1",
            registration_policy="if_available",
            metadata={
                "actor_id": "actor-1",
                "world_id": world.id,
                "space_id": "zone-a",
                "action_type": "move",
            },
        ),
        world=world,
    )

    assert (
        world.model_registry.get("strategy-registered-1") is strategy_result.generated
    )
    assert world.model_registry.get("action-registered-1") is action_result.generated


def test_pipeline_registers_generated_actor_and_resource_when_world_available():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-registry-actor-resource")

    actor_result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-registered-policy",
            registration_policy="if_available",
        ),
        world=world,
    )
    resource_result = pipeline.generate(
        GenerationContext(
            kind="resource",
            id="resource-registered-policy",
            registration_policy="if_available",
        ),
        world=world,
    )

    assert isinstance(actor_result.generated, Actor)
    assert isinstance(resource_result.generated, Resource)
    assert world.model_registry.get("actor-registered-policy") is actor_result.generated
    assert (
        world.model_registry.get("resource-registered-policy")
        is resource_result.generated
    )


def test_pipeline_registration_policy_require_without_world_raises():
    pipeline = ContextualGenerationPipeline()

    with pytest.raises(ValueError):
        pipeline.generate(
            GenerationContext(
                kind="goal",
                id="goal-missing-world",
                registration_policy="require",
                metadata={"actor_id": "actor-1", "kind": "final"},
            )
        )


def test_pipeline_registration_policy_require_rejects_non_model_generated(monkeypatch):
    import ometeotl_core.generation.pipeline as pipeline_module

    pipeline = ContextualGenerationPipeline()
    world = World(id="world-registry-non-model-require")
    world.register_object(Actor(id="actor-1"))

    def _fake_build(_context: GenerationContext):
        return {"id": "not-a-model-object"}

    monkeypatch.setattr(pipeline_module, "build_from_context", _fake_build)

    with pytest.raises(TypeError, match="Registration policy 'require' failed"):
        pipeline.generate(
            GenerationContext(
                kind="goal",
                id="goal-non-model-require",
                registration_policy="require",
                metadata={"actor_id": "actor-1", "kind": "final"},
            ),
            world=world,
        )


def test_pipeline_registration_if_available_without_world_adds_diagnostic():
    pipeline = ContextualGenerationPipeline()
    result = pipeline.generate(
        GenerationContext(
            kind="goal",
            id="goal-skip-world",
            registration_policy="if_available",
            metadata={"actor_id": "actor-1", "kind": "final"},
        )
    )

    assert any("Skipped registration" in item for item in result.diagnostics)


def test_pipeline_partial_update_merges_attributes_state_and_relations():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-1")
    actor = Actor(id="actor-update-1")
    actor.set_attribute("existing", "value")
    actor.add_relation("resource", "resource-a")
    world.register_object(actor)

    result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-1",
            operation="partial_update",
            attributes={"new": "value"},
            state={"mood": "focused"},
            relations={"resource": ["resource-b"]},
        ),
        world=world,
    )

    assert result.generated is actor
    assert actor.attributes["existing"] == "value"
    assert actor.attributes["new"] == "value"
    assert actor.state["mood"] == "focused"
    assert actor.relations["resource"] == ["resource-a", "resource-b"]


def test_pipeline_corrective_update_replaces_specified_relations():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-2")
    actor = Actor(id="actor-update-2")
    actor.add_relation("resource", "resource-a")
    actor.add_relation("resource", "resource-b")
    world.register_object(actor)

    result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-2",
            operation="corrective_update",
            relations={"resource": ["resource-c"]},
        ),
        world=world,
    )

    assert result.generated is actor
    assert actor.relations["resource"] == ["resource-c"]


def test_pipeline_partial_update_preserves_falsy_non_string_context_keys():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-falsy-keys")
    actor_zero = Actor(id="actor-update-falsy-key-zero")
    actor_false = Actor(id="actor-update-falsy-key-false")
    world.register_object(actor_zero)
    world.register_object(actor_false)

    zero_result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-falsy-key-zero",
            operation="partial_update",
            context=cast(dict[str, Any], {0: "zero-key", "": "ignored-empty"}),
        ),
        world=world,
    )

    false_result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-falsy-key-false",
            operation="partial_update",
            context=cast(dict[str, Any], {False: "false-key"}),
        ),
        world=world,
    )

    assert zero_result.generated is actor_zero
    assert false_result.generated is actor_false
    assert cast(dict[Any, Any], actor_zero.context)[0] == "zero-key"
    assert "" not in actor_zero.context
    assert cast(dict[Any, Any], actor_false.context)[False] == "false-key"


def test_pipeline_partial_update_context_is_blocked_by_authority_mode():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-authority-1")
    actor = Actor(id="actor-update-authority-1")
    world.register_object(actor)
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        pipeline.generate(
            GenerationContext(
                kind="actor",
                id="actor-update-authority-1",
                operation="partial_update",
                context={"risk": "high"},
            ),
            world=world,
        )


def test_pipeline_corrective_update_context_is_blocked_by_authority_mode():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-authority-2")
    actor = Actor(id="actor-update-authority-2")
    world.register_object(actor)
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        pipeline.generate(
            GenerationContext(
                kind="actor",
                id="actor-update-authority-2",
                operation="corrective_update",
                context={"risk": "high"},
            ),
            world=world,
        )


def test_pipeline_update_operation_requires_existing_target():
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-update-3")

    with pytest.raises(ValueError):
        pipeline.generate(
            GenerationContext(
                kind="actor",
                id="missing-actor",
                operation="partial_update",
                attributes={"new": "value"},
            ),
            world=world,
        )


def test_pipeline_perception_generation_rejects_component_link_missing_link_id():
    pipeline = ContextualGenerationPipeline()

    with pytest.raises(ValueError):
        pipeline.generate(
            GenerationContext(
                kind="perception",
                id="perception-invalid-link-id",
                metadata={
                    "actor_id": "actor-1",
                    "source_id": "world-1",
                    "perceived_component_links": [
                        {
                            "composite_id": "actor-1",
                            "component_id": "actor-2",
                            "epistemic_status": "projected",
                        }
                    ],
                },
            )
        )


def test_pipeline_perception_generation_rejects_component_link_missing_component_id():
    pipeline = ContextualGenerationPipeline()

    with pytest.raises(ValueError):
        pipeline.generate(
            GenerationContext(
                kind="perception",
                id="perception-invalid-component-id",
                metadata={
                    "actor_id": "actor-1",
                    "source_id": "world-1",
                    "perceived_component_links": [
                        {
                            "link_id": "link-1",
                            "composite_id": "actor-1",
                            "epistemic_status": "projected",
                        }
                    ],
                },
            )
        )


def test_pipeline_perception_generation_rejects_membership_missing_payload():
    pipeline = ContextualGenerationPipeline()

    with pytest.raises(ValueError, match="requires 'membership' payload"):
        pipeline.generate(
            GenerationContext(
                kind="perception",
                id="perception-invalid-membership-missing",
                metadata={
                    "actor_id": "actor-1",
                    "source_id": "world-1",
                    "perceived_memberships": [
                        {
                            "epistemic_status": "certain",
                        }
                    ],
                },
            )
        )


def test_pipeline_perception_generation_rejects_membership_empty_mapping():
    pipeline = ContextualGenerationPipeline()

    with pytest.raises(ValueError, match="requires non-empty 'membership' mapping"):
        pipeline.generate(
            GenerationContext(
                kind="perception",
                id="perception-invalid-membership-empty",
                metadata={
                    "actor_id": "actor-1",
                    "source_id": "world-1",
                    "perceived_memberships": [
                        {
                            "membership": {},
                            "epistemic_status": "certain",
                        }
                    ],
                },
            )
        )


# ---------------------------------------------------------------------------
# Validation gates what reaches the world
# ---------------------------------------------------------------------------


def _failing_pipeline() -> ContextualGenerationPipeline:
    return ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_AlwaysFailValidator()])
    )


def _passing_pipeline() -> ContextualGenerationPipeline:
    return ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_AlwaysPassValidator()])
    )


def test_pipeline_does_not_register_an_object_that_failed_validation():
    """An invalid generated object must not enter the world registry."""
    world = World(id="world-gate-1")

    result = _failing_pipeline().generate(
        GenerationContext(
            kind="actor",
            id="actor-invalid-1",
            validate=True,
            registration_policy="require",
        ),
        world=world,
    )

    assert result.validation is not None
    assert result.validation.valid is False
    assert world.model_registry.exists("actor-invalid-1") is False
    assert any("Nothing was committed" in item for item in result.diagnostics)


def test_pipeline_registers_an_object_once_validation_passed():
    """Validation and registration cooperate on the success path."""
    world = World(id="world-gate-2")

    result = _passing_pipeline().generate(
        GenerationContext(
            kind="actor",
            id="actor-valid-1",
            validate=True,
            registration_policy="require",
        ),
        world=world,
    )

    assert result.validation is not None
    assert result.validation.valid is True
    assert world.model_registry.get("actor-valid-1") is result.generated
    assert result.diagnostics.index("stage: validation") < next(
        index
        for index, item in enumerate(result.diagnostics)
        if "Registered generated actor" in item
    )


@pytest.mark.parametrize("operation", ["partial_update", "corrective_update"])
def test_pipeline_update_is_not_applied_when_validation_fails(operation):
    """A rejected update leaves its target exactly as it was."""
    world = World(id="world-gate-3")
    actor = Actor(id="actor-update-invalid", attributes={"existing": "value"})
    actor.add_relation("resource", "resource-a")
    world.register_object(actor)
    before = actor.to_dict()

    result = _failing_pipeline().generate(
        GenerationContext(
            kind="actor",
            id="actor-update-invalid",
            operation=operation,
            attributes={"new": "value"},
            state={"mood": "focused"},
            context={"risk": "high"},
            provenance={"source": "update"},
            relations={"resource": ["resource-b"]},
            validate=True,
        ),
        world=world,
    )

    assert result.validation is not None
    assert result.validation.valid is False
    assert result.generated is actor
    assert actor.to_dict() == before
    assert any("Nothing was committed" in item for item in result.diagnostics)


def test_pipeline_update_is_applied_once_validation_passed():
    """A validated update reaches its target, with the same result as before."""
    world = World(id="world-gate-4")
    actor = Actor(id="actor-update-valid", attributes={"existing": "value"})
    actor.add_relation("resource", "resource-a")
    world.register_object(actor)

    result = _passing_pipeline().generate(
        GenerationContext(
            kind="actor",
            id="actor-update-valid",
            operation="corrective_update",
            attributes={"new": "value"},
            state={"mood": "focused"},
            relations={"resource": ["resource-b"]},
            validate=True,
        ),
        world=world,
    )

    assert result.validation is not None
    assert result.validation.valid is True
    assert result.generated is actor
    assert actor.attributes["existing"] == "value"
    assert actor.attributes["new"] == "value"
    assert actor.state["mood"] == "focused"
    assert actor.relations["resource"] == ["resource-b"]


def test_pipeline_validated_update_still_respects_authority_mode():
    """Validating on a copy must not open a way around authority mode."""
    world = World(id="world-gate-5")
    actor = Actor(id="actor-update-locked")
    world.register_object(actor)
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        _passing_pipeline().generate(
            GenerationContext(
                kind="actor",
                id="actor-update-locked",
                operation="partial_update",
                attributes={"new": "value"},
                validate=True,
            ),
            world=world,
        )

    assert "new" not in actor.attributes


def test_pipeline_validates_the_updated_state_not_the_previous_one():
    """The validator sees the object as it would be after the update."""
    seen: list[dict[str, Any]] = []

    class _RecordingValidator:
        @property
        def name(self) -> str:
            return "recording"

        def validate(self, obj, context: ValidationContext) -> ValidationResult:
            seen.append(dict(obj.attributes))
            return ValidationResult(
                stage=context.stage, policy_mode=context.policy_mode
            )

    world = World(id="world-gate-6")
    world.register_object(Actor(id="actor-update-seen"))
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_RecordingValidator()])
    )

    pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-seen",
            operation="partial_update",
            attributes={"new": "value"},
            validate=True,
        ),
        world=world,
    )

    assert len(seen) == 1
    assert seen[0]["new"] == "value"


def test_generation_context_reads_a_bare_string_relation_as_one_target():
    """A single target given as a string is not split into characters."""
    context = GenerationContext(
        kind="actor",
        id="actor-relation-string",
        relations={"goal": "goal-1", "resource": ["r-2", "r-1", "", None, "r-1"]},
    )

    assert context.normalized_relations() == {
        "goal": ["goal-1"],
        "resource": ["r-1", "r-2"],
    }
    assert Actor.from_context(
        {
            "id": "actor-relation-string",
            "relations": {"goal": "goal-1"},
            "validate": False,
        }
    ).relations["goal"] == ["goal-1"]


def test_pipeline_hands_the_world_to_every_validation_stage():
    """World-aware validators (spatial, temporal...) read the world from the context."""
    seen: list[tuple[str, Any]] = []

    class _ContextRecorder:
        @property
        def name(self) -> str:
            return "context_recorder"

        def validate(self, obj, context: ValidationContext) -> ValidationResult:
            seen.append((context.world_id, context.metadata.get("world")))
            return ValidationResult(
                stage=context.stage, policy_mode=context.policy_mode
            )

    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[_ContextRecorder()])
    )
    world = World(id="world-validation-context")
    world.register_object(Actor(id="actor-update-context"))

    # Create and update both run their validation against the target world.
    pipeline.generate(
        GenerationContext(kind="actor", id="actor-create-context", validate=True),
        world=world,
    )
    pipeline.generate(
        GenerationContext(
            kind="actor",
            id="actor-update-context",
            operation="partial_update",
            attributes={"new": "value"},
            validate=True,
        ),
        world=world,
    )
    assert seen == [("world-validation-context", world)] * 2

    # With no world there is nothing to hand over.
    seen.clear()
    pipeline.generate(
        GenerationContext(kind="actor", id="actor-alone-context", validate=True)
    )
    assert seen == [("", None)]


def test_pipeline_spatial_validation_gates_an_action_in_an_unknown_space():
    """The stock SpatialValidator, now fed the world, refuses a misplaced action."""
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[SpatialValidator()])
    )
    world = World(id="world-spatial-gate")
    world.add_space(Space(id="zone-a"))
    world.add_object_to_space(Actor(id="actor-1"), "zone-a")
    action_metadata = {"actor_id": "actor-1", "world_id": world.id}

    placed = pipeline.generate(
        GenerationContext(
            kind="action",
            id="action-placed",
            validate=True,
            registration_policy="require",
            metadata={**action_metadata, "space_id": "zone-a"},
        ),
        world=world,
    )
    misplaced = pipeline.generate(
        GenerationContext(
            kind="action",
            id="action-misplaced",
            validate=True,
            registration_policy="require",
            metadata={**action_metadata, "space_id": "zone-nowhere"},
        ),
        world=world,
    )

    assert placed.validation is not None and placed.validation.valid
    assert placed.validation.warnings == []
    assert world.model_registry.get("action-placed") is placed.generated
    assert misplaced.validation is not None and not misplaced.validation.valid
    assert [issue.code for issue in misplaced.validation.errors] == [
        "SPATIAL-UNKNOWN-SPACE"
    ]
    assert not world.model_registry.exists("action-misplaced")


class _WorldFlagGate:
    """Refuses when the world it is handed carries ``attributes['flag'] == 'bad'``.

    Records, per call, whether that world is the object under validation and
    what the registry of that world holds for the object's id.
    """

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return "world_flag_gate"

    def validate(self, obj, context: ValidationContext) -> ValidationResult:
        world = context.metadata["world"]
        self.calls.append(
            {
                "world_is_obj": world is obj,
                "registered": world.model_registry.get(obj.id),
            }
        )
        issues = []
        if world.attributes.get("flag") == "bad":
            issues.append(
                ValidationIssue(
                    code="TEST-BAD-FLAG",
                    severity=SEVERITY_ERROR,
                    message="world flag is bad",
                )
            )
        return ValidationResult(
            issues=issues, stage=context.stage, policy_mode=context.policy_mode
        )


@pytest.mark.parametrize("operation", ["partial_update", "corrective_update"])
def test_a_world_update_is_validated_against_the_updated_copy(operation):
    """Updating the world: validators see the updated copy, not the old world."""
    gate = _WorldFlagGate()
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[gate])
    )
    world = World(id="world-self-update")

    refused = pipeline.generate(
        GenerationContext(
            kind="world",
            id=world.id,
            operation=operation,
            attributes={"flag": "bad"},
            validate=True,
        ),
        world=world,
    )
    assert refused.validation is not None and not refused.validation.valid
    assert "flag" not in world.attributes
    assert gate.calls[-1]["world_is_obj"] is True

    accepted = pipeline.generate(
        GenerationContext(
            kind="world",
            id=world.id,
            operation=operation,
            attributes={"flag": "good"},
            validate=True,
        ),
        world=world,
    )
    assert accepted.validation is not None and accepted.validation.valid
    assert world.attributes["flag"] == "good"


def test_an_object_update_is_validated_against_the_world_before_it():
    """Updating a registered object: the world handed over still holds the old one.

    Documented behaviour: the candidate is the updated copy, while looking its
    id up in the world finds the version before the update.
    """
    gate = _WorldFlagGate()
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(validators=[gate])
    )
    world = World(id="world-object-update")
    actor = Actor(id="actor-before-update")
    world.register_object(actor)

    result = pipeline.generate(
        GenerationContext(
            kind="actor",
            id=actor.id,
            operation="partial_update",
            attributes={"rank": "high"},
            validate=True,
        ),
        world=world,
    )
    assert result.validation is not None and result.validation.valid
    call = gate.calls[-1]
    assert call["world_is_obj"] is False
    assert call["registered"] is actor
    assert actor.attributes["rank"] == "high"


@pytest.mark.parametrize("kind", ["space", "world", "perception"])
def test_require_on_an_unregistrable_created_kind_is_refused_upfront(kind):
    """Nothing is built and the world is unchanged when 'require' cannot hold."""
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-require")
    before = world.to_dict()

    with pytest.raises(ValueError, match="'require' cannot be honoured"):
        pipeline.generate(
            GenerationContext(
                kind=kind, id=f"{kind}-required", registration_policy="require"
            ),
            world=world,
        )
    assert world.to_dict() == before


def test_require_on_an_update_of_the_world_is_honoured_by_the_target():
    """An update target already lives in the world: 'require' does not refuse it."""
    pipeline = ContextualGenerationPipeline()
    world = World(id="world-require-update")

    result = pipeline.generate(
        GenerationContext(
            kind="world",
            id=world.id,
            operation="partial_update",
            attributes={"note": "kept"},
            registration_policy="require",
        ),
        world=world,
    )
    assert result.generated is world
    assert world.attributes["note"] == "kept"
    assert not any("Skipped registration" in line for line in result.diagnostics)
