"""The generated world the generation-roundtrip tests start from.

``build_generated_world`` runs the whole generation chain once and returns a
fresh world on every call, so no test shares mutable state with another: a world
with two spaces, two actors, a resource and two placements, then the goals,
actions and strategies of both actors registered INTO it, and one perception per
actor. Validation is requested on every context and a real
``ValidationPipeline`` is configured, so each result carries a verdict.

Perceptions are generated through the pipeline too, but they are not world
objects: ``Perception`` is not a ``ModelObject``, the registry cannot hold it and
the world export does not carry it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ometeotl_core.generation import (
    ContextualGenerationPipeline,
    GenerationContext,
    GenerationPlacement,
    GenerationResult,
)
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    CompletenessValidator,
    EpistemicValidator,
    SpatialValidator,
    StructuralValidator,
    ValidationPipeline,
)

WORLD_ID = "world-roundtrip-1"

# What the registry of the generated world must hold, with each object's class.
EXPECTED_TYPES = {
    "action-blue-hold": "Action",
    "action-red-advance": "Action",
    "goal-blue-control": "Goal",
    "goal-red-control": "Goal",
    "player-blue": "Actor",
    "player-red": "Actor",
    "strategy-blue-hold": "Strategy",
    "strategy-red-advance": "Strategy",
    "supply-depot": "Resource",
}

# Validation as a context requests it: strict, with one stage relaxed.
STAGE_MODES = {"spatial": "strict", "completeness": "warn_only"}
VALIDATORS = ["structural", "completeness", "spatial"]
EFFECTIVE_MODES = {
    "structural": "strict",
    "completeness": "warn_only",
    "spatial": "strict",
}


def validated(**fields: Any) -> GenerationContext:
    """Return a context that requests validation, with its own stage-mode dict."""
    return GenerationContext(
        validate=True,
        validation_mode="strict",
        stage_modes=dict(STAGE_MODES),
        **fields,
    )


@dataclass
class GeneratedWorld:
    """A world built by the pipeline, with the pipelines and results behind it."""

    world: World
    pipeline: ContextualGenerationPipeline
    perception_pipeline: ContextualGenerationPipeline
    results: dict[str, GenerationResult] = field(default_factory=dict)
    perception_results: dict[str, GenerationResult] = field(default_factory=dict)

    @property
    def perceptions(self) -> dict[str, Perception]:
        """The generated perceptions, by id."""
        return {
            perception_id: result.generated
            for perception_id, result in self.perception_results.items()
        }


def goal_context(goal_id: str, actor_id: str, space_id: str) -> GenerationContext:
    """A validated, registered goal of *actor_id* targeting control of *space_id*."""
    return validated(
        kind="goal",
        id=goal_id,
        registration_policy="require",
        metadata={
            "actor_id": actor_id,
            "kind": "final",
            "priority": 1.0,
            "target_condition": {"control": space_id},
        },
    )


def action_context(
    action_id: str, actor_id: str, space_id: str, action_type: str
) -> GenerationContext:
    """A validated, registered action of *actor_id* in *space_id*."""
    return validated(
        kind="action",
        id=action_id,
        registration_policy="require",
        metadata={
            "actor_id": actor_id,
            "world_id": WORLD_ID,
            "space_id": space_id,
            "action_type": action_type,
        },
    )


def strategy_context(
    strategy_id: str, actor_id: str, goal_id: str, action_id: str
) -> GenerationContext:
    """A validated, registered one-node strategy playing *action_id*."""
    return validated(
        kind="strategy",
        id=strategy_id,
        registration_policy="require",
        metadata={
            "actor_id": actor_id,
            "goal_id": goal_id,
            "root_node_id": f"node-{strategy_id}",
            "action_id": action_id,
        },
    )


def perception_context(
    perception_id: str,
    actor_id: str,
    spaces: dict[str, str],
    placements: list[tuple[str, str, str]],
) -> GenerationContext:
    """Perceive *spaces* ({id: status}) and *placements* (object, space, status)."""
    return validated(
        kind="perception",
        id=perception_id,
        metadata={
            "actor_id": actor_id,
            "source_id": WORLD_ID,
            "timestamp": 1,
            "perceived_spaces": {
                space_id: {
                    "space": {"id": space_id, "object_type": "space"},
                    "epistemic_status": status,
                }
                for space_id, status in spaces.items()
            },
            "perceived_memberships": [
                {
                    "membership": {
                        "object_id": object_id,
                        "space_id": space_id,
                        "role": "occupies",
                    },
                    "epistemic_status": status,
                }
                for object_id, space_id, status in placements
            ],
        },
    )


def build_generated_world() -> GeneratedWorld:
    """Run the whole generation chain once and return what it produced.

    A world with two spaces, two actors, a resource and two placements, then the
    goals, actions and strategies of both actors registered INTO it, and one
    perception per actor. Validation is requested on every context and a real
    ``ValidationPipeline`` is configured, so each result carries a verdict.
    """
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(
            [StructuralValidator(), CompletenessValidator(), SpatialValidator()]
        )
    )
    perception_pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline([EpistemicValidator()])
    )

    world_result = pipeline.generate(
        validated(
            kind="world",
            id=WORLD_ID,
            label="Roundtrip Test World",
            spaces=[
                GenerationContext(kind="space", id="zone-north", label="Northern Zone"),
                GenerationContext(kind="space", id="zone-south", label="Southern Zone"),
            ],
            actors=[
                GenerationContext(kind="actor", id="player-red", label="Player Red"),
                GenerationContext(kind="actor", id="player-blue", label="Player Blue"),
            ],
            resources=[GenerationContext(kind="resource", id="supply-depot")],
            placements=[
                GenerationPlacement(object_id="player-red", space_id="zone-north"),
                GenerationPlacement(object_id="player-blue", space_id="zone-south"),
            ],
        )
    )
    world = world_result.generated
    assert isinstance(world, World)
    generated = GeneratedWorld(
        world=world,
        pipeline=pipeline,
        perception_pipeline=perception_pipeline,
        results={WORLD_ID: world_result},
    )

    for context in (
        goal_context("goal-red-control", "player-red", "zone-north"),
        goal_context("goal-blue-control", "player-blue", "zone-south"),
        action_context("action-red-advance", "player-red", "zone-north", "move"),
        action_context("action-blue-hold", "player-blue", "zone-south", "hold"),
        strategy_context(
            "strategy-red-advance",
            "player-red",
            "goal-red-control",
            "action-red-advance",
        ),
        strategy_context(
            "strategy-blue-hold",
            "player-blue",
            "goal-blue-control",
            "action-blue-hold",
        ),
    ):
        generated.results[context.id] = pipeline.generate(context, world=world)

    # Red perceives its own zone for certain, the other one by hearsay, and sees
    # only itself. Blue's placement is a fact of the world that red never gets.
    for context in (
        perception_context(
            "perception-red-1",
            "player-red",
            {"zone-north": "certain", "zone-south": "believed"},
            [("player-red", "zone-north", "certain")],
        ),
        perception_context(
            "perception-blue-1",
            "player-blue",
            {"zone-south": "certain"},
            [("player-blue", "zone-south", "certain")],
        ),
    ):
        generated.perception_results[context.id] = perception_pipeline.generate(
            context, world=world
        )
    return generated
