"""Integration test: a concrete 2-actor game world.

Goals, strategies, projected perception states, and utility ranking end to end.

The full generation roundtrip (context → pipeline → generated objects → IO export
→ to_llm_view() → parse → validate) lives in ``test_generation_roundtrip.py``.
"""

from ometeotl_core.game.utility import StrategyRanker, WeightedSumUtility
from ometeotl_core.generation import (
    ContextualGenerationPipeline,
    GenerationContext,
    GenerationPlacement,
)
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.goals import Goal
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.projection import ProjectedPerceptionState
from ometeotl_core.model.strategies import Strategy, StrategyNode, StrategyOutcomeBranch
from ometeotl_core.model.world import World
from tests.ometeotl_core._artifact_utils import write_json_artifact


def _make_terminal_strategy(
    *,
    strategy_id: str,
    actor_id: str,
    goal_id: str,
    root_node_id: str,
    action_id: str,
    perception_id: str,
    world_id: str,
    **ctx_values: float,
) -> Strategy:
    """Build a single-node strategy with one terminal branch carrying a projected state."""
    return Strategy(
        id=strategy_id,
        actor_id=actor_id,
        goal_id=goal_id,
        root_node_id=root_node_id,
        nodes=[
            StrategyNode(
                node_id=root_node_id,
                action_id=action_id,
                outcome_branches=[
                    StrategyOutcomeBranch(
                        branch_id=f"{root_node_id}:terminal",
                        label="outcome",
                        child_node_id=None,
                        projected_state=ProjectedPerceptionState(
                            source_perception_id=f"p-source-{actor_id}",
                            generating_action_id=action_id,
                            perception=Perception(
                                id=perception_id,
                                actor_id=actor_id,
                                source_id=world_id,
                                context=dict(ctx_values),
                            ),
                        ),
                    )
                ],
            )
        ],
    )


def test_two_actor_game_world_goals_strategies_and_utility_ranking():
    """2-actor game: wires goals, strategies, and utility ranking end to end.

    Scenario:
      - Arena world: zone-north and zone-south
      - Player Red occupies zone-north, Player Blue occupies zone-south
      - Each actor has a final goal and two competing strategies
      - Utility = gain * 1.0 + risk * (-0.5)
        - Red aggressive  (gain=8, risk=6): score 5.0
        - Red defensive   (gain=4, risk=2): score 3.0  → Red prefers aggressive
        - Blue aggressive (gain=7, risk=6): score 4.0
        - Blue defensive  (gain=5, risk=1): score 4.5  → Blue prefers defensive
    """
    pipeline = ContextualGenerationPipeline()

    # World with 2 actors and 2 zones
    world = pipeline.generate(
        GenerationContext(
            kind="world",
            id="world-arena-1",
            label="Arena",
            spaces=[
                GenerationContext(kind="space", id="zone-north"),
                GenerationContext(kind="space", id="zone-south"),
            ],
            actors=[
                GenerationContext(kind="actor", id="player-red", label="Player Red"),
                GenerationContext(kind="actor", id="player-blue", label="Player Blue"),
            ],
            placements=[
                GenerationPlacement(object_id="player-red", space_id="zone-north"),
                GenerationPlacement(object_id="player-blue", space_id="zone-south"),
            ],
        )
    ).generated
    assert isinstance(world, World)

    # Goals via pipeline, registered in world registry
    red_goal = pipeline.generate(
        GenerationContext(
            kind="goal",
            id="goal-red-control",
            registration_policy="require",
            metadata={
                "actor_id": "player-red",
                "kind": "final",
                "priority": 1.0,
                "target_condition": {"control": "zone-north"},
            },
        ),
        world=world,
    ).generated
    blue_goal = pipeline.generate(
        GenerationContext(
            kind="goal",
            id="goal-blue-control",
            registration_policy="require",
            metadata={
                "actor_id": "player-blue",
                "kind": "final",
                "priority": 1.0,
                "target_condition": {"control": "zone-south"},
            },
        ),
        world=world,
    ).generated
    assert isinstance(red_goal, Goal)
    assert isinstance(blue_goal, Goal)
    assert world.model_registry.get("goal-red-control") is red_goal
    assert world.model_registry.get("goal-blue-control") is blue_goal

    red_actor = world.model_registry.get("player-red")
    blue_actor = world.model_registry.get("player-blue")
    assert isinstance(red_actor, Actor)
    assert isinstance(blue_actor, Actor)

    # Strategies with projected perception states for utility evaluation
    red_aggressive = _make_terminal_strategy(
        strategy_id="strategy-red-aggressive",
        actor_id="player-red",
        goal_id="goal-red-control",
        root_node_id="node-red-agg",
        action_id="action-red-agg",
        perception_id="p-red-agg",
        world_id="world-arena-1",
        gain=8.0,
        risk=6.0,
    )
    red_defensive = _make_terminal_strategy(
        strategy_id="strategy-red-defensive",
        actor_id="player-red",
        goal_id="goal-red-control",
        root_node_id="node-red-def",
        action_id="action-red-def",
        perception_id="p-red-def",
        world_id="world-arena-1",
        gain=4.0,
        risk=2.0,
    )
    blue_aggressive = _make_terminal_strategy(
        strategy_id="strategy-blue-aggressive",
        actor_id="player-blue",
        goal_id="goal-blue-control",
        root_node_id="node-blue-agg",
        action_id="action-blue-agg",
        perception_id="p-blue-agg",
        world_id="world-arena-1",
        gain=7.0,
        risk=6.0,
    )
    blue_defensive = _make_terminal_strategy(
        strategy_id="strategy-blue-defensive",
        actor_id="player-blue",
        goal_id="goal-blue-control",
        root_node_id="node-blue-def",
        action_id="action-blue-def",
        perception_id="p-blue-def",
        world_id="world-arena-1",
        gain=5.0,
        risk=1.0,
    )

    # Utility ranking: gain * 1.0 + risk * (-0.5)
    utility = WeightedSumUtility("arena-strategy", {"gain": 1.0, "risk": -0.5})
    ranker = StrategyRanker(utility)

    red_ranked = ranker.rank_strategies(
        [red_aggressive, red_defensive], actor=red_actor
    )
    blue_ranked = ranker.rank_strategies(
        [blue_aggressive, blue_defensive], actor=blue_actor
    )

    # Red: aggressive (8 - 3 = 5.0) beats defensive (4 - 1 = 3.0)
    assert [r.strategy.id for r in red_ranked] == [
        "strategy-red-aggressive",
        "strategy-red-defensive",
    ]
    assert red_ranked[0].utility_frame.value == 5.0
    assert red_ranked[1].utility_frame.value == 3.0

    # Blue: defensive (5 - 0.5 = 4.5) beats aggressive (7 - 3 = 4.0)
    assert [r.strategy.id for r in blue_ranked] == [
        "strategy-blue-defensive",
        "strategy-blue-aggressive",
    ]
    assert blue_ranked[0].utility_frame.value == 4.5
    assert blue_ranked[1].utility_frame.value == 4.0

    # to_llm_view() on top-ranked strategies for each actor
    red_top_view = red_ranked[0].strategy.to_llm_view()
    blue_top_view = blue_ranked[0].strategy.to_llm_view()
    assert red_top_view["type"] == "strategy"
    assert blue_top_view["type"] == "strategy"

    # Artifact
    artifact_path = write_json_artifact(
        layer="integration",
        name="two_actor_game_scenario",
        payload={
            "world": world.to_dict(),
            "goals": {
                "player-red": red_goal.to_dict(),
                "player-blue": blue_goal.to_dict(),
            },
            "strategy_llm_views": {
                "red_top": red_top_view,
                "blue_top": blue_top_view,
            },
            "utility_ranking": {
                "player-red": [
                    {"strategy": r.strategy.id, "utility": r.utility_frame.value}
                    for r in red_ranked
                ],
                "player-blue": [
                    {"strategy": r.strategy.id, "utility": r.utility_frame.value}
                    for r in blue_ranked
                ],
            },
        },
    )
    assert artifact_path.name == "two_actor_game_scenario.json"
