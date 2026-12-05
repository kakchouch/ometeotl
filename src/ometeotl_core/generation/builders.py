"""Object builders for contextual generation."""

from __future__ import annotations

from typing import Any, Mapping

from ometeotl_core.model.actions import Action
from ometeotl_core.model.actors import Actor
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

from .context import GenerationContext


def _base_kwargs(context: GenerationContext) -> dict[str, Any]:
    return {
        "id": context.id,
        "attributes": context.merged_attributes(),
        "relations": context.normalized_relations(),
        "state": dict(context.state),
        "context": context.merged_context(),
        "provenance": dict(context.provenance),
    }


def _generation_value(
    context: GenerationContext,
    key: str,
    default: Any = None,
) -> Any:
    """Return one generation parameter: metadata first, then context.

    An empty value counts as absent at each step, which is what every
    string- or container-valued parameter of the builders below expects.
    """
    return context.metadata.get(key) or context.context.get(key) or default


def build_space(context: GenerationContext) -> Space:
    return Space(**_base_kwargs(context))


def build_actor(context: GenerationContext) -> Actor:
    return Actor(**_base_kwargs(context))


def build_resource(context: GenerationContext) -> Resource:
    return Resource(**_base_kwargs(context))


def build_goal(context: GenerationContext) -> Goal:
    actor_id = str(_generation_value(context, "actor_id", ""))
    kind = str(_generation_value(context, "kind", "final"))
    priority_val = context.metadata.get("priority")
    if priority_val is None:
        priority_val = context.context.get("priority")
    if priority_val is None:
        priority_val = 1.0
    priority = float(priority_val)
    status = str(_generation_value(context, "status", "active"))
    horizon = dict(_generation_value(context, "horizon", {}))
    target_condition = dict(_generation_value(context, "target_condition", {}))
    if not actor_id:
        raise ValueError(
            "Goal generation requires actor_id in context.metadata or context.context"
        )

    return Goal(
        **_base_kwargs(context),
        actor_id=actor_id,
        kind=kind,
        priority=priority,
        status=status,
        horizon=horizon,
        target_condition=target_condition,
    )


def build_strategy(context: GenerationContext) -> Strategy:
    actor_id = str(_generation_value(context, "actor_id", ""))
    root_node_id = str(_generation_value(context, "root_node_id", "root"))
    goal_id_raw = _generation_value(context, "goal_id")
    projection_policy = str(
        _generation_value(context, "projection_policy", "perception_first")
    )
    action_id = str(_generation_value(context, "action_id", f"action-{context.id}"))

    if not actor_id:
        raise ValueError(
            "Strategy generation requires actor_id in context.metadata or context.context"
        )

    node = StrategyNode(node_id=root_node_id, action_id=action_id)
    strategy = Strategy(
        **_base_kwargs(context),
        actor_id=actor_id,
        goal_id=str(goal_id_raw) if goal_id_raw else None,
        root_node_id=root_node_id,
        nodes=[node],
        projection_policy=projection_policy,
    )
    strategy.add_relation("action", action_id)
    return strategy


def build_action(context: GenerationContext) -> Action:
    actor_id = str(_generation_value(context, "actor_id", ""))
    world_id = str(_generation_value(context, "world_id", ""))
    space_id = str(_generation_value(context, "space_id", ""))
    action_type = str(_generation_value(context, "action_type", "generic"))

    if not actor_id or not world_id or not space_id:
        raise ValueError(
            "Action generation requires actor_id, world_id, and space_id in metadata/context"
        )

    return Action(
        **_base_kwargs(context),
        actor_id=actor_id,
        world_id=world_id,
        space_id=space_id,
        action_type=action_type,
    )


def _as_mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _require_non_empty_string(value: Any, field_name: str) -> str:
    normalized = str(value or "").strip()
    if not normalized:
        raise ValueError(
            f"Perception generation requires non-empty '{field_name}' in perceived_component_links"
        )
    return normalized


def build_perception(context: GenerationContext) -> Perception:
    actor_id = str(_generation_value(context, "actor_id", ""))
    source_id = str(_generation_value(context, "source_id", ""))
    timestamp = context.metadata.get("timestamp", context.context.get("timestamp"))

    if not actor_id or not source_id:
        raise ValueError(
            "Perception generation requires actor_id and source_id in metadata/context"
        )

    raw_spaces = _as_mapping(_generation_value(context, "perceived_spaces"))
    perceived_spaces: dict[str, PerceivedSpace] = {}
    for space_id, payload in sorted(raw_spaces.items()):
        if isinstance(payload, PerceivedSpace):
            perceived_spaces[str(space_id)] = payload
            continue

        payload_map = _as_mapping(payload)
        raw_space = payload_map.get("space")
        if isinstance(raw_space, Space):
            space = raw_space
        elif isinstance(raw_space, Mapping):
            space = Space.from_dict(raw_space)
        else:
            space = Space(id=str(raw_space or space_id))

        perceived_spaces[str(space_id)] = PerceivedSpace(
            space=space,
            epistemic_status=str(payload_map.get("epistemic_status") or "certain"),
            noise_metadata=dict(payload_map.get("noise_metadata") or {}),
        )

    raw_memberships = _generation_value(context, "perceived_memberships", [])
    perceived_memberships: list[PerceivedMembership] = []
    for payload in raw_memberships:
        if isinstance(payload, PerceivedMembership):
            perceived_memberships.append(payload)
            continue

        payload_map = _as_mapping(payload)
        raw_membership = payload_map.get("membership")
        if raw_membership is None:
            raise ValueError(
                "Perception generation requires 'membership' payload in perceived_memberships"
            )
        if isinstance(raw_membership, SpaceObjectMembership):
            membership = raw_membership
        else:
            membership_map = _as_mapping(raw_membership)
            if not membership_map:
                raise ValueError(
                    "Perception generation requires non-empty 'membership' mapping in perceived_memberships"
                )
            membership = SpaceObjectMembership.from_dict(membership_map)

        perceived_memberships.append(
            PerceivedMembership(
                membership=membership,
                epistemic_status=str(payload_map.get("epistemic_status") or "certain"),
                noise_metadata=dict(payload_map.get("noise_metadata") or {}),
            )
        )

    raw_relations = _generation_value(context, "perceived_relations", [])
    perceived_relations: list[PerceivedRelation] = []
    for payload in raw_relations:
        if isinstance(payload, PerceivedRelation):
            perceived_relations.append(payload)
            continue

        payload_map = _as_mapping(payload)
        raw_relation = payload_map.get("relation")
        if isinstance(raw_relation, SpaceRelation):
            relation = raw_relation
        else:
            relation_map = _as_mapping(raw_relation)
            relation = SpaceRelation.from_dict(relation_map)

        perceived_relations.append(
            PerceivedRelation(
                relation=relation,
                epistemic_status=str(payload_map.get("epistemic_status") or "certain"),
                noise_metadata=dict(payload_map.get("noise_metadata") or {}),
            )
        )

    raw_component_links = _generation_value(context, "perceived_component_links", [])
    perceived_component_links: list[PerceivedComponentLink] = []
    for payload in raw_component_links:
        if isinstance(payload, PerceivedComponentLink):
            perceived_component_links.append(payload)
            continue

        payload_map = _as_mapping(payload)
        perceived_component_links.append(
            PerceivedComponentLink(
                link_id=_require_non_empty_string(
                    payload_map.get("link_id"), "link_id"
                ),
                composite_id=_require_non_empty_string(
                    payload_map.get("composite_id"),
                    "composite_id",
                ),
                component_id=_require_non_empty_string(
                    payload_map.get("component_id"),
                    "component_id",
                ),
                epistemic_status=str(payload_map.get("epistemic_status") or "certain"),
                noise_metadata=dict(payload_map.get("noise_metadata") or {}),
            )
        )

    return Perception(
        id=context.id,
        actor_id=actor_id,
        source_id=source_id,
        timestamp=timestamp,
        perceived_spaces=perceived_spaces,
        perceived_memberships=perceived_memberships,
        perceived_relations=perceived_relations,
        perceived_component_links=perceived_component_links,
        context=context.merged_context(),
        provenance=dict(context.provenance),
    )


def build_world(context: GenerationContext) -> World:
    world = World(
        id=context.id,
        attributes=context.merged_attributes(),
        relations=context.normalized_relations(),
        state=dict(context.state),
        context=context.merged_context(),
        provenance=dict(context.provenance),
    )

    for space_context in context.spaces:
        world.add_space(build_space(space_context))

    for actor_context in context.actors:
        world.register_object(build_actor(actor_context))

    for resource_context in context.resources:
        world.register_object(build_resource(resource_context))

    # Goals, strategies and actions are registered after the actors and
    # resources they refer to. Before, a world context silently dropped them.
    for goal_context in context.goals:
        world.register_object(build_goal(goal_context))

    for strategy_context in context.strategies:
        world.register_object(build_strategy(strategy_context))

    for action_context in context.actions:
        world.register_object(build_action(action_context))

    for placement in context.placements:
        world.place_object(placement.object_id, placement.space_id, role=placement.role)

    return world


def build_from_context(context: GenerationContext) -> Any:
    kind = context.kind.lower().strip()
    if kind == "world":
        return build_world(context)
    if kind == "space":
        return build_space(context)
    if kind == "actor":
        return build_actor(context)
    if kind == "resource":
        return build_resource(context)
    if kind == "goal":
        return build_goal(context)
    if kind == "strategy":
        return build_strategy(context)
    if kind == "action":
        return build_action(context)
    if kind == "perception":
        return build_perception(context)
    raise ValueError(f"Unsupported generation kind: {context.kind}")
