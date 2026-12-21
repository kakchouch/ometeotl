"""LLM-oriented export for model objects.

This module provides utilities to convert model objects into views optimized
for consumption by language models, clearly distinguishing:
- reality (ontological state)
- perception (actor-specific views)
- epistemic status (certain, believed, hypothesis, projected, error)

Requirement F-5: A dedicated language-model view must explicitly distinguish
reality, perception, belief, hypothesis, and projection.

Axioms A-9, A-10: Each actor has partial, biased perception; decisions depend
on perception, not ontological reality.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Set

from ometeotl_core.model.base import _canonical_json_map
from ometeotl_core.model.perception import (
    _sort_key_perceived_component_link,
    _sort_key_perceived_membership,
    _sort_key_perceived_relation,
)

# F-5: the distinctions every language-model view must keep explicit.
EPISTEMIC_DISTINCTIONS: tuple[str, ...] = (
    "reality",
    "perception",
    "belief",
    "hypothesis",
    "projection",
)

# The fields of an object that its reality block reads (_build_reality_block).
# A view that builds its data by hand instead of from to_dict() reads exactly
# these, so a flag such as include_provenance never finds its field missing.
_REALITY_KEYS: tuple[str, ...] = (
    "attributes",
    "state",
    "relations",
    "provenance",
    "context",
)


@dataclass
class LLMViewContext:
    """Context for building LLM views, tracking circular references and options.

    Attributes:
        include_provenance: Include provenance metadata in output.
        include_context: Include context metadata in output.
        include_state: Include dynamic state in output.
        include_relations: Include relations to other objects (as IDs).
        include_attributes: Include descriptive attributes in output.
        seen_ids: Set of already-visited object IDs (for cycle detection).
        reference_style: How to handle cross-references: "id" (object IDs),
            "path" (hierarchical path), or "full" (inline object if not circular).
    """

    include_provenance: bool = False
    include_context: bool = False
    include_state: bool = True
    include_relations: bool = True
    include_attributes: bool = True
    seen_ids: Set[str] = field(default_factory=set)
    reference_style: str = "id"  # "id", "path", or "full"

    def copy(self) -> LLMViewContext:
        """Create a shallow copy of this context (seen_ids is shared)."""
        return LLMViewContext(
            include_provenance=self.include_provenance,
            include_context=self.include_context,
            include_state=self.include_state,
            include_relations=self.include_relations,
            include_attributes=self.include_attributes,
            seen_ids=self.seen_ids,
            reference_style=self.reference_style,
        )

    def mark_visited(self, obj_id: str) -> None:
        """Record that we've visited an object (for cycle detection)."""
        self.seen_ids.add(obj_id)

    def is_visited(self, obj_id: str) -> bool:
        """Check if an object has been visited."""
        return obj_id in self.seen_ids


class LLMViewBuilder:
    """Builder for language-model-oriented views of model objects.

    Converts model objects to structured dictionaries optimized for LLM
    consumption, emphasizing:
    - Epistemic clarity (certain vs. believed vs. hypothesis vs. projected vs. error)
    - Reality/perception separation
    - Deterministic structure
    - Explicit handling of circular references

    Usage:
        builder = LLMViewBuilder()
        view = builder.world_view(world, context=LLMViewContext())
    """

    def __init__(self) -> None:
        """Initialize the builder."""
        # Stateless builder; all export settings live in LLMViewContext.
        return

    def _build_base_view(
        self,
        obj_id: str,
        obj_type: str,
        data: Mapping[str, Any],
        context: LLMViewContext,
    ) -> dict[str, Any]:
        """Build the base view structure for any model object.

        Args:
            obj_id: The object's unique identifier.
            obj_type: The canonical type of the object (e.g., "actor", "world").
            data: The object's data (attributes, relations, state, etc.).
            context: LLMViewContext controlling what to include.

        Returns:
            A dictionary with id, type, and optionally attributes, state, relations.
        """
        # The top-level fields of a view are exactly the object's reality
        # slice: one implementation decides what each include_* flag exposes.
        view: dict[str, Any] = {
            "id": obj_id,
            "type": obj_type,
        }
        view.update(self._build_reality_block(data, context))
        return view

    def _build_reality_block(
        self,
        data: Mapping[str, Any],
        context: LLMViewContext,
    ) -> dict[str, Any]:
        """Build the ontological slice of a model object.

        Every call returns containers of its own, so the two places a view
        shows this slice never alias each other (nor the model).
        """
        reality: dict[str, Any] = {}

        if context.include_attributes:
            attributes = data.get("attributes", {})
            if attributes:
                reality["attributes"] = _canonical_json_map(attributes)

        if context.include_state:
            state = data.get("state", {})
            if state:
                reality["state"] = _canonical_json_map(state)

        if context.include_relations:
            relations = data.get("relations", {})
            if relations:
                # Format relations as ID references
                reality["relations"] = {
                    key: sorted(str(rel_id) for rel_id in rel_ids)
                    for key, rel_ids in sorted(relations.items())
                    if rel_ids
                }

        if context.include_provenance:
            provenance = data.get("provenance", {})
            if provenance:
                reality["provenance"] = _canonical_json_map(provenance)

        if context.include_context:
            ctx = data.get("context", {})
            if ctx:
                reality["context"] = _canonical_json_map(ctx)

        return reality

    def _build_epistemic_block(
        self,
        status: str,
        meaning: str,
        has_perception: bool = False,
    ) -> dict[str, Any]:
        return {
            "status": status,
            "meaning": meaning,
            "distinctions": list(EPISTEMIC_DISTINCTIONS),
            "has_perception": has_perception,
        }

    def _attach_standard_blocks(
        self,
        view: dict[str, Any],
        *,
        reality: Mapping[str, Any],
        epistemic_status: str,
        epistemic_meaning: str,
        has_perception: bool = False,
        perception: Any = None,
    ) -> dict[str, Any]:
        """Attach the standard LLM blocks to a view and return it."""
        view["reality"] = dict(reality)
        view["perception"] = perception
        view["epistemic"] = self._build_epistemic_block(
            status=epistemic_status,
            meaning=epistemic_meaning,
            has_perception=has_perception,
        )
        return view

    def _build_perception_payload(self, perception: Any) -> dict[str, Any]:
        """Build the raw perceived structures for LLM consumption."""
        return {
            "perceived_spaces": {
                space_id: space_view.to_dict()
                for space_id, space_view in sorted(
                    getattr(perception, "perceived_spaces", {}).items()
                )
            },
            "perceived_memberships": [
                membership.to_dict()
                for membership in sorted(
                    getattr(perception, "perceived_memberships", []),
                    key=_sort_key_perceived_membership,
                )
            ],
            "perceived_relations": [
                relation.to_dict()
                for relation in sorted(
                    getattr(perception, "perceived_relations", []),
                    key=_sort_key_perceived_relation,
                )
            ],
            "perceived_component_links": [
                link.to_dict()
                for link in sorted(
                    getattr(perception, "perceived_component_links", []),
                    key=_sort_key_perceived_component_link,
                )
            ],
        }

    def _build_epistemic_status_groups(
        self, perception: Any
    ) -> dict[str, list[dict[str, Any]]]:
        """Group perceived items by epistemic status for stable LLM output."""
        grouped: dict[str, list[dict[str, Any]]] = {}

        for space_id, space_view in sorted(
            getattr(perception, "perceived_spaces", {}).items()
        ):
            grouped.setdefault(space_view.epistemic_status, []).append(
                {"kind": "space", "id": space_id}
            )

        for membership in sorted(
            getattr(perception, "perceived_memberships", []),
            key=_sort_key_perceived_membership,
        ):
            grouped.setdefault(membership.epistemic_status, []).append(
                {
                    "kind": "membership",
                    "object_id": membership.membership.object_id,
                    "space_id": membership.membership.space_id,
                }
            )

        for relation in sorted(
            getattr(perception, "perceived_relations", []),
            key=_sort_key_perceived_relation,
        ):
            grouped.setdefault(relation.epistemic_status, []).append(
                {
                    "kind": "relation",
                    "source_space_id": relation.relation.source_space_id,
                    "target_space_id": relation.relation.target_space_id,
                }
            )

        for link in sorted(
            getattr(perception, "perceived_component_links", []),
            key=_sort_key_perceived_component_link,
        ):
            grouped.setdefault(link.epistemic_status, []).append(
                {
                    "kind": "component_link",
                    "composite_id": link.composite_id,
                    "component_id": link.component_id,
                }
            )

        return {status: grouped[status] for status in sorted(grouped)}

    def world_view(
        self,
        world: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a World object.

        The view includes:
        - World metadata (id, type, attributes)
        - Member objects (actors, spaces, resources) as ID references; the
          spaces are the registered ones and the sub-spaces of the space graph
        - World state and relations
        - Space hierarchy: object placements and space-to-space relations
        - Time: the clock and how many step records are kept (F-39)

        Args:
            world: The World object (expects to_dict() and model_registry).
            context: LLMViewContext controlling output. Defaults to sensible LLM-friendly defaults.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(world.id)

        # The view reads only the reality blocks. Exporting the whole world
        # for them would also export its registry, graphs and history, which
        # grows with every recorded step.
        world_dict = {key: getattr(world, key, None) or {} for key in _REALITY_KEYS}
        view = self._build_base_view(
            world.id,
            "world",
            world_dict,
            context,
        )
        self._attach_standard_blocks(
            view,
            reality=self._build_reality_block(world_dict, context),
            epistemic_status="certain",
            epistemic_meaning="Ontological world state",
        )

        # Member objects, grouped by type in one pass over the registry.
        member_ids: dict[str, list[str]] = {"actor": [], "space": [], "resource": []}
        registry = getattr(world, "model_registry", None)
        if registry is not None:
            for obj_id in registry.all_ids():  # already sorted
                obj = registry.get(obj_id)
                if obj is not None and obj.object_type in member_ids:
                    member_ids[obj.object_type].append(obj.id)

        # Sub-spaces live in the space graph, not the registry; a space may be
        # in both. Placements and space relations are the space hierarchy.
        space_graph = getattr(world, "space_object_graph", None)
        relation_graph = getattr(world, "space_relation_graph", None)
        space_ids = sorted(
            set(member_ids["space"])
            | set(space_graph.spaces if space_graph is not None else ())
        )
        placements = sorted(
            (
                {
                    "space_id": membership.space_id,
                    "object_id": membership.object_id,
                    "role": membership.role,
                }
                for membership in (
                    space_graph.object_memberships if space_graph is not None else ()
                )
            ),
            key=lambda item: (item["space_id"], item["object_id"], item["role"]),
        )
        space_relations = sorted(
            (
                {
                    "source_space_id": relation.source_space_id,
                    "target_space_id": relation.target_space_id,
                    "relation_type": relation.relation_type,
                }
                for relation in (
                    relation_graph.relations if relation_graph is not None else ()
                )
            ),
            key=lambda item: (
                item["source_space_id"],
                item["target_space_id"],
                item["relation_type"],
            ),
        )

        view["members"] = {
            "actors": member_ids["actor"],
            "spaces": space_ids,
            "resources": member_ids["resource"],
        }
        view["placements"] = placements
        view["space_relations"] = space_relations
        view["members_summary"] = {
            "total_actors": len(member_ids["actor"]),
            "total_spaces": len(space_ids),
            "total_resources": len(member_ids["resource"]),
            "total_placements": len(placements),
            "total_space_relations": len(space_relations),
        }
        history = getattr(world, "history", None)
        if history is not None:
            # The clock and how much of the past is kept (F-39); the records
            # themselves stay out of the world view.
            view["time"] = {
                "clock": history.clock,
                "recorded_steps": len(history.records),
                "dropped_records": history.dropped_records,
                "max_records": history.max_records,
            }

        return view

    def actor_view(
        self,
        actor: Any,
        context: Optional[LLMViewContext] = None,
        include_perception: Optional[Any] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of an Actor object.

        The view includes:
        - Actor metadata (id, type, kind, attributes)
        - Actor's capabilities (actions, resources)
        - Actor's objectives (goals, values, constraints)
        - Optional: Actor's perception (if provided)

        Args:
            actor: The Actor object.
            context: LLMViewContext controlling output.
            include_perception: Optional Perception object for this actor.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(actor.id)

        actor_dict = actor.to_dict()
        view = self._build_base_view(
            actor.id,
            "actor",
            actor_dict,
            context,
        )
        perception_view = (
            self.perception_view(include_perception, context)
            if include_perception is not None
            else None
        )
        self._attach_standard_blocks(
            view,
            reality=self._build_reality_block(actor_dict, context),
            epistemic_status="mixed" if include_perception is not None else "certain",
            epistemic_meaning=(
                "Actor reality plus an attached perception view"
                if include_perception is not None
                else "Ontological actor state"
            ),
            has_perception=include_perception is not None,
            perception=perception_view,
        )

        # Expose key actor properties
        kind = actor.attributes.get("kind", "generic")
        view["kind"] = str(kind)

        # Highlight key relations for actors
        if context.include_relations:
            relations = actor_dict.get("relations", {})
            view["capabilities"] = {
                "actions": relations.get("action", []),
                "resources": relations.get("resource", []),
            }
            view["objectives"] = {
                "goals": relations.get("goal", []),
                "values": relations.get("value", []),
            }
            view["constraints"] = relations.get("constraint", [])

        return view

    def strategy_view(
        self,
        strategy: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a Strategy object.

        The view includes:
        - Strategy metadata (id, type)
        - Action being modeled
        - Projected outcomes and branch information
        - Uncertainty/risk assessment

        Args:
            strategy: The Strategy object.
            context: LLMViewContext controlling output.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(strategy.id)

        strategy_dict = strategy.to_dict()
        view = self._build_base_view(
            strategy.id,
            "strategy",
            strategy_dict,
            context,
        )
        self._attach_standard_blocks(
            view,
            reality=self._build_reality_block(strategy_dict, context),
            epistemic_status="certain",
            epistemic_meaning="Ontological strategy structure",
        )

        # Highlight strategy structure
        if context.include_relations:
            relations = strategy_dict.get("relations", {})
            view["structure"] = {
                "action": relations.get("action", []),
                "outcome_branches": relations.get("outcome_branch", []),
                "assumptions": relations.get("projection_assumption", []),
            }

        # Expose the strategy tree with branch-level projected states
        raw_nodes = strategy_dict.get("nodes") or []
        if raw_nodes:
            view["tree"] = {
                "root_node_id": strategy_dict.get("root_node_id"),
                "nodes": [
                    {
                        "node_id": node["node_id"],
                        "action_id": node["action_id"],
                        "source_perception_id": node.get("source_perception_id"),
                        "branches": [
                            {
                                "branch_id": branch["branch_id"],
                                "label": branch.get("label"),
                                "child_node_id": branch.get("child_node_id"),
                                "probability": branch.get("probability"),
                                "projected_perception_id": (
                                    branch["projected_state"]["perception"]["id"]
                                    if branch.get("projected_state")
                                    else None
                                ),
                            }
                            for branch in (node.get("outcome_branches") or [])
                        ],
                    }
                    for node in raw_nodes
                ],
            }

        return view

    def goal_view(
        self,
        goal: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a Goal object.

        The view includes:
        - Goal metadata (id, type)
        - Goal description and scope
        - Goal's relation to actor and target space

        Args:
            goal: The Goal object.
            context: LLMViewContext controlling output.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(goal.id)

        goal_dict = goal.to_dict()
        view = self._build_base_view(
            goal.id,
            "goal",
            goal_dict,
            context,
        )
        self._attach_standard_blocks(
            view,
            reality=self._build_reality_block(goal_dict, context),
            epistemic_status="certain",
            epistemic_meaning="Ontological goal structure",
        )

        if context.include_relations:
            relations = goal_dict.get("relations", {})
            view["structure"] = {
                "actor": relations.get("actor", []),
                "target_space": relations.get("target_space", []),
                "related_goals": relations.get("parent_goal", []),
            }

        return view

    def perception_view(
        self,
        perception: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a Perception object.

        The view includes:
        - Epistemic status markers (certain, believed, hypothesis, projected, error)
        - Perceived spaces, memberships, relations
        - Perceived component links (for composite actors)
        - Noise/distortion metadata

        Args:
            perception: The Perception object.
            context: LLMViewContext controlling output.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(perception.id)

        perception_dict = perception.to_dict()
        view = self._build_base_view(
            perception.id,
            "perception",
            perception_dict,
            context,
        )
        perception_payload = self._build_perception_payload(perception)

        self._attach_standard_blocks(
            view,
            reality={
                "id": perception.id,
                "actor_id": perception_dict.get("actor_id"),
                "source_id": perception_dict.get("source_id"),
                "timestamp": perception_dict.get("timestamp"),
            },
            epistemic_status="mixed",
            epistemic_meaning="Perception groups reality into epistemic confidence levels",
            has_perception=True,
            perception=perception_payload,
        )

        view["epistemic_statuses"] = self._build_epistemic_status_groups(perception)
        view["epistemic_meanings"] = {
            "certain": "Directly observed, no uncertainty",
            "believed": "Inferred or remembered, probably true",
            "hypothesis": "Speculative, may or may not hold",
            "projected": "Anticipated based on a model but not observed",
            "error": "Identified as incorrect (diagnosed hallucination)",
        }
        return view

    def space_view(
        self,
        space: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a Space object.

        The view includes:
        - Space metadata (id, type, kind)
        - Space membership (member objects)
        - Space relations (connections to other spaces)
        - Dimensionality and metrics

        Args:
            space: The Space object.
            context: LLMViewContext controlling output.

        Returns:
            A dictionary suitable for LLM consumption.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(space.id)

        space_dict = space.to_dict()
        view = self._build_base_view(
            space.id,
            "space",
            space_dict,
            context,
        )
        self._attach_standard_blocks(
            view,
            reality=self._build_reality_block(space_dict, context),
            epistemic_status="certain",
            epistemic_meaning="Ontological space state",
        )

        # Highlight space properties. They live in the attributes map, not at
        # the top level of the serialized space.
        space_attributes = space_dict.get("attributes") or {}
        view["properties"] = {
            "is_abstract": bool(space_attributes.get("is_abstract", False)),
            "is_temporal": bool(space_attributes.get("is_temporal", False)),
        }

        if context.include_relations:
            relations = space_dict.get("relations", {})
            view["structure"] = {
                "members": relations.get("member", []),
                "parent_spaces": relations.get("parent_space", []),
                "child_spaces": relations.get("child_space", []),
            }

        return view

    def generic_view(
        self,
        obj: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build an LLM view of a model object that has no dedicated view.

        The reality block always carries its three keys so a consumer can
        rely on the shape whatever the object holds.
        """
        if context is None:
            context = LLMViewContext()

        context.mark_visited(obj.id)

        obj_dict = obj.to_dict()
        slices = {
            name: obj_dict.get(name) or {}
            for name in ("attributes", "state", "relations")
        }
        view: dict[str, Any] = {
            "id": obj.id,
            "type": str(obj.object_type).lower(),
        }
        view.update({name: value for name, value in slices.items() if value})
        return self._attach_standard_blocks(
            view,
            reality={
                name: _canonical_json_map(value) for name, value in slices.items()
            },
            epistemic_status="certain",
            epistemic_meaning="Ontological model object",
        )

    def view_for(
        self,
        obj: Any,
        context: Optional[LLMViewContext] = None,
    ) -> dict[str, Any]:
        """Build the view matching the object's type, or the generic view."""
        dedicated_views = {
            "world": self.world_view,
            "actor": self.actor_view,
            "space": self.space_view,
            "strategy": self.strategy_view,
            "goal": self.goal_view,
            "perception": self.perception_view,
        }
        build_view = dedicated_views.get(
            str(obj.object_type).lower(), self.generic_view
        )
        return build_view(obj, context=context)


# Convenience functions for common use cases


def actor_to_llm_view(
    actor: Any,
    perception: Optional[Any] = None,
    include_provenance: bool = False,
) -> dict[str, Any]:
    """Export an actor to an LLM view, optionally with perception.

    Args:
        actor: The Actor object to export.
        perception: Optional Perception of this actor.
        include_provenance: Whether to include provenance metadata.

    Returns:
        An LLM-friendly dictionary representation.
    """
    builder = LLMViewBuilder()
    context = LLMViewContext(include_provenance=include_provenance)
    return builder.actor_view(actor, context=context, include_perception=perception)


def world_to_llm_view(
    world: Any,
    include_provenance: bool = False,
) -> dict[str, Any]:
    """Export a world to an LLM view.

    Args:
        world: The World object to export.
        include_provenance: Whether to include provenance metadata.

    Returns:
        An LLM-friendly dictionary representation.
    """
    builder = LLMViewBuilder()
    context = LLMViewContext(include_provenance=include_provenance)
    return builder.world_view(world, context=context)


def perception_to_llm_view(
    perception: Any,
    include_provenance: bool = False,
) -> dict[str, Any]:
    """Export a perception to an LLM view.

    Args:
        perception: The Perception object to export.
        include_provenance: Whether to include provenance metadata.

    Returns:
        An LLM-friendly dictionary representation.
    """
    builder = LLMViewBuilder()
    context = LLMViewContext(include_provenance=include_provenance)
    return builder.perception_view(perception, context=context)
