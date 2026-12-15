"""Tests for ometeotl_core.model.projection."""

import pytest

from ometeotl_core.model.actions import (
    Action,
    ActionPrerequisite,
    ResourceEffect,
)
from ometeotl_core.model.perception import (
    PerceivedComponentLink,
    PerceivedMembership,
    PerceivedSpace,
    Perception,
)
from ometeotl_core.model.projection import (
    VALID_PROJECTED_PERCEPTION_CHANGE_TYPES,
    ActionProjection,
    DefaultProjectionTool,
    ProjectedPerceptionChange,
    ProjectedPerceptionState,
    ProjectionAssumption,
    ProjectionBatch,
    project_actions,
)
from ometeotl_core.model.resources import Resource
from ometeotl_core.model.sensor import Sensor
from ometeotl_core.model.spaces import Space, SpaceObjectMembership
from ometeotl_core.model.world import World


def _build_projection_action() -> Action:
    return Action(
        id="action-proj-1",
        actor_id="actor-1",
        world_id="world-1",
        space_id="space-1",
        action_type="consume",
        resource_effects=[
            ResourceEffect(
                resource_id="energy-1",
                effect_type="consume",
                quantity=2.0,
                source_id="space-1",
            )
        ],
        prerequisites=[
            ActionPrerequisite(
                prerequisite_type="capability",
                field_name="can_consume",
                required_value=True,
            )
        ],
    )


def test_projection_builds_assumptions_from_action_perception_and_resources():
    """Projection produces assumption sets without building strategy nodes."""
    action = _build_projection_action()
    perception = Perception(
        id="perception-proj-1",
        actor_id="actor-1",
        source_id="world-1",
    )
    perception.perceived_memberships.append(
        PerceivedMembership(
            membership=SpaceObjectMembership(
                object_id="energy-1",
                space_id="space-1",
                role="occupies",
            )
        )
    )
    resource = Resource(id="energy-1")

    projection = DefaultProjectionTool().project_action(
        action,
        perception,
        resources=[resource],
    )

    assumption_ids = {assumption.assumption_id for assumption in projection.assumptions}

    assert projection.status == "projected"
    assert projection.metadata["projection_basis"] == "perception"
    assert projection.resource_ids == ["energy-1"]
    assert projection.projected_state is not None
    assert projection.projected_state.source_perception_id == perception.id
    assert projection.projected_state.generating_action_id == action.id
    assert f"{action.id}:actor_binding" in assumption_ids
    assert f"{action.id}:source_context" in assumption_ids
    assert f"{action.id}:effect:0:energy-1:consume" in assumption_ids
    assert f"{action.id}:prerequisite:0:capability:can_consume" in assumption_ids


def test_projection_blocks_on_actor_mismatch():
    """Projection rejects actions evaluated through another actor's perception."""
    action = _build_projection_action()
    perception = Perception(
        id="perception-proj-2",
        actor_id="actor-2",
        source_id="world-1",
    )

    projection = DefaultProjectionTool().project_action(action, perception)

    assert projection.status == "blocked"
    actor_assumption = next(
        assumption
        for assumption in projection.assumptions
        if assumption.assumption_type == "actor_binding"
    )
    assert actor_assumption.satisfied is False


def test_projection_marks_missing_required_resources_partial():
    """Missing required consume/transfer resources are surfaced as partial projections."""
    action = _build_projection_action()
    perception = Perception(
        id="perception-proj-3",
        actor_id="actor-1",
        source_id="world-1",
    )

    projection = DefaultProjectionTool().project_action(action, perception)

    assert projection.status == "partial"
    resource_assumption = next(
        assumption
        for assumption in projection.assumptions
        if assumption.assumption_type == "resource_effect"
    )
    assert resource_assumption.satisfied is False


def test_projection_batch_round_trip_serialization():
    """Projection batches stay deterministic under serialization round-trips."""
    action = _build_projection_action()
    perception = Perception(
        id="perception-proj-4",
        actor_id="actor-1",
        source_id="world-1",
    )
    batch = project_actions([action], perception, resources=[Resource(id="energy-1")])

    payload = batch.to_dict()
    restored = ProjectionBatch.from_dict(payload)

    assert restored.to_dict() == payload
    assert (
        ActionProjection.from_dict(payload["projections"][0]).to_dict()
        == payload["projections"][0]
    )


def test_projection_builds_successor_perceived_state_from_previous_perception():
    """Projected perceptions carry forward and mutate the prior perceived state."""
    world = World(id="world-proj-state-1")
    world.add_space(Space(id="space-1"))
    world.place_object("energy-1", "space-1")
    perception = Sensor().sense(world, "actor-1")

    action = _build_projection_action()
    action.state_changes = {"context_updates": {"next_focus": "regroup"}}

    projection = DefaultProjectionTool().project_action(
        action,
        perception,
        resources=[
            Resource(
                id="energy-1",
                attributes={"resource_mode": "discrete"},
            )
        ],
    )

    assert projection.projected_state is not None
    successor = projection.projected_state.perception

    assert successor.id == f"projection-{perception.id}-{action.id}"
    assert successor.context["next_focus"] == "regroup"
    assert successor.memberships_for_object("energy-1") == []
    assert all(
        perceived_space.epistemic_status == "projected"
        for perceived_space in successor.perceived_spaces.values()
    )


def test_projected_perception_state_round_trip_serialization():
    """Projected successor states remain deterministic under serialization."""
    state = ProjectedPerceptionState(
        source_perception_id="perception-1",
        generating_action_id="action-1",
        perception=Perception(
            id="projection-1",
            actor_id="actor-1",
            source_id="w-1",
        ),
        changes=[
            ProjectedPerceptionChange(
                change_id="action-1:state_changes",
                change_type="state_changes",
                subject_id="action-1",
                applied=True,
                metadata={"state_changes": {"context_updates": {"a": 1}}},
            )
        ],
        metadata={"projection_basis": "perception"},
    )

    payload = state.to_dict()
    restored = ProjectedPerceptionState.from_dict(payload)

    assert restored.to_dict() == payload


def test_projection_assumption_from_dict_rejects_non_boolean_satisfied():
    """Projection assumptions should reject non-boolean satisfied payloads."""
    with pytest.raises(TypeError, match="ProjectionAssumption.satisfied"):
        ProjectionAssumption.from_dict(
            {
                "assumption_id": "assumption-1",
                "assumption_type": "actor_binding",
                "description": "Actor binding must remain explicit.",
                "satisfied": "false",
            }
        )


# ---------------------------------------------------------------------------
# Phase C: Projected component links (Phase C)
# ---------------------------------------------------------------------------


def test_projection_appends_component_link_as_projected():
    """Component links appended to a projection are marked as projected."""
    from ometeotl_core.model.projection import (
        _append_projected_component_link,
    )

    perception = Perception(id="perc-1", actor_id="actor-1", source_id="world-1")
    action = _build_projection_action()

    added = _append_projected_component_link(
        perception,
        composite_id="a-1",
        component_id="a-2",
        generating_action_id=action.id,
    )

    assert added is True
    assert len(perception.perceived_component_links) == 1
    link = perception.perceived_component_links[0]
    assert link.composite_id == "a-1"
    assert link.component_id == "a-2"
    assert link.epistemic_status == "projected"
    assert link.noise_metadata["projection_action_id"] == action.id


def test_projection_removes_component_link():
    """Component links can be removed from a projection."""
    from ometeotl_core.model.projection import (
        _append_projected_component_link,
        _remove_projected_component_link,
    )

    perception = Perception(id="perc-1", actor_id="actor-1", source_id="world-1")
    action = _build_projection_action()

    _append_projected_component_link(
        perception,
        composite_id="a-1",
        component_id="a-2",
        generating_action_id=action.id,
    )
    _append_projected_component_link(
        perception,
        composite_id="a-1",
        component_id="a-3",
        generating_action_id=action.id,
    )

    removed = _remove_projected_component_link(
        perception, composite_id="a-1", component_id="a-2"
    )

    assert removed == 1
    assert len(perception.perceived_component_links) == 1
    assert perception.perceived_component_links[0].component_id == "a-3"


def test_projected_component_link_has_projected_epistemic_status():
    """Projected component links maintain epistemic_status = 'projected'."""
    from ometeotl_core.model.projection import (
        _mark_perception_as_projected,
    )

    perception = Perception(id="perc-1", actor_id="actor-1", source_id="world-1")

    # Add a component link with initial status
    perception.perceived_component_links.append(
        PerceivedComponentLink(
            link_id="link-1",
            composite_id="a-1",
            component_id="a-2",
            epistemic_status="certain",
        )
    )

    _mark_perception_as_projected(perception)

    assert perception.perceived_component_links[0].epistemic_status == "projected"


def test_projected_perception_state_round_trip_with_component_links():
    """Projected perception state serializes and reconstructs with component links."""
    perception = Perception(id="perc-1", actor_id="actor-1", source_id="world-1")
    perception.perceived_component_links.append(
        PerceivedComponentLink(
            link_id="link-1",
            composite_id="a-1",
            component_id="a-2",
            epistemic_status="projected",
        )
    )
    action = _build_projection_action()

    state = ProjectedPerceptionState(
        source_perception_id=perception.id,
        generating_action_id=action.id,
        perception=perception,
        changes=[
            ProjectedPerceptionChange(
                change_id="action-1:component_added",
                change_type="component_added",
                subject_id="a-1",
                metadata={"component_id": "a-2"},
            )
        ],
    )

    payload = state.to_dict()
    restored = ProjectedPerceptionState.from_dict(payload)

    assert len(restored.perception.perceived_component_links) == 1
    assert restored.perception.perceived_component_links[0].composite_id == "a-1"
    assert restored.perception.perceived_component_links[0].component_id == "a-2"


# ---------------------------------------------------------------------------
# Resource effects: every branch of the successor-perception projection
# ---------------------------------------------------------------------------


def _effects_perception() -> Perception:
    """Two perceived spaces; one item resource perceived in ``s1``."""
    perception = Perception(id="p-effects", actor_id="actor-1", source_id="world-1")
    for space_id in ("s1", "s2"):
        perception.perceived_spaces[space_id] = PerceivedSpace(space=Space(id=space_id))
    perception.perceived_memberships.append(
        PerceivedMembership(
            membership=SpaceObjectMembership(object_id="r-item", space_id="s1")
        )
    )
    return perception


def _effects_action(*effects: ResourceEffect) -> Action:
    return Action(
        id="act",
        actor_id="actor-1",
        world_id="world-1",
        space_id="s1",
        resource_effects=list(effects),
    )


def _item_resource() -> Resource:
    resource = Resource(id="r-item")
    resource.resource_mode = "unit"
    return resource


def _project_effects(action: Action, perception: Perception, *resources: Resource):
    projection = DefaultProjectionTool().project_action(
        action, perception, resources=list(resources)
    )
    assert projection.projected_state is not None
    return projection.projected_state


def _item_locations(perception: Perception) -> list[tuple[str, str]]:
    return sorted(
        (pm.membership.space_id, pm.epistemic_status)
        for pm in perception.perceived_memberships
        if pm.membership.object_id == "r-item"
    )


def test_projection_consume_removes_a_perceived_item():
    """Consuming a non-stock resource removes its perceived membership."""
    action = _effects_action(
        ResourceEffect(resource_id="r-item", effect_type="consume", source_id="s1")
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    (change,) = state.changes

    assert _item_locations(state.perception) == []
    assert change.change_type == "resource_consume"
    assert change.subject_id == "r-item"
    assert change.space_id == "s1"
    assert change.applied is True
    assert change.metadata == {"quantity": 1.0, "removed_membership_count": 1}


def test_projection_consume_of_an_unperceived_item_is_not_applied():
    """Nothing to remove: the change is recorded as not applied."""
    action = _effects_action(
        ResourceEffect(resource_id="r-item", effect_type="consume", source_id="s2")
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    (change,) = state.changes

    assert _item_locations(state.perception) == [("s1", "projected")]
    assert change.space_id == "s2"
    assert change.applied is False
    assert change.metadata == {"quantity": 1.0, "removed_membership_count": 0}


def test_projection_consume_and_produce_of_a_stock_accumulate_deltas():
    """Stock resources are projected as signed deltas, not memberships."""
    action = _effects_action(
        ResourceEffect(resource_id="r-stock", effect_type="consume", quantity=2.0),
        ResourceEffect(resource_id="r-stock", effect_type="produce", quantity=0.5),
    )

    state = _project_effects(action, _effects_perception(), Resource(id="r-stock"))
    consume, produce = state.changes

    assert state.perception.context["projected_stock_deltas"] == {"r-stock": -1.5}
    assert consume.change_type == "resource_consume"
    assert consume.applied is True
    assert consume.space_id == "s1"
    assert consume.metadata == {"quantity": 2.0, "method": "stock_delta"}
    assert produce.change_type == "resource_produce"
    assert produce.applied is True
    assert produce.metadata == {"quantity": 0.5, "method": "stock_delta"}


def test_projection_produce_adds_a_projected_item_once():
    """Producing a non-stock resource adds one projected membership."""
    action = _effects_action(
        ResourceEffect(resource_id="r-item", effect_type="produce", target_id="s2"),
        ResourceEffect(resource_id="r-item", effect_type="produce", target_id="s2"),
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    first, second = state.changes

    assert _item_locations(state.perception) == [
        ("s1", "projected"),
        ("s2", "projected"),
    ]
    assert first.change_type == "resource_produce"
    assert first.space_id == "s2"
    assert first.applied is True
    assert first.metadata == {"quantity": 1.0}
    assert second.applied is False


def test_projection_transfer_moves_a_perceived_item():
    """Transferring a non-stock resource moves its perceived membership."""
    action = _effects_action(
        ResourceEffect(
            resource_id="r-item",
            effect_type="transfer",
            source_id="s1",
            target_id="s2",
            quantity=3.0,
        )
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    (change,) = state.changes

    assert _item_locations(state.perception) == [("s2", "projected")]
    assert change.change_type == "resource_transfer"
    assert change.space_id == "s2"
    assert change.applied is True
    assert change.metadata == {
        "quantity": 3.0,
        "source_space_id": "s1",
        "target_space_id": "s2",
        "removed_membership_count": 1,
    }


def test_projection_transfer_of_an_unperceived_item_is_not_applied():
    """Without a perceived source membership nothing moves."""
    action = _effects_action(
        ResourceEffect(
            resource_id="r-item",
            effect_type="transfer",
            source_id="s2",
            target_id="s1",
        )
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    (change,) = state.changes

    assert _item_locations(state.perception) == [("s1", "projected")]
    assert change.applied is False
    assert change.metadata["removed_membership_count"] == 0


def test_projection_transfer_of_a_stock_between_known_spaces_is_neutral():
    """A stock moved between two perceived spaces nets to a zero delta."""
    action = _effects_action(
        ResourceEffect(
            resource_id="r-stock",
            effect_type="transfer",
            source_id="s1",
            target_id="s2",
            quantity=4.0,
        )
    )

    state = _project_effects(action, _effects_perception(), Resource(id="r-stock"))
    (change,) = state.changes

    assert state.perception.context["projected_stock_deltas"] == {"r-stock": 0.0}
    assert change.change_type == "resource_transfer"
    assert change.applied is True
    assert change.space_id == "s2"
    assert change.metadata == {
        "quantity": 4.0,
        "method": "stock_delta",
        "source_space_id": "s1",
        "target_space_id": "s2",
    }


def test_projection_ignores_unknown_effect_types():
    """An effect type the projection does not know records no change."""
    action = _effects_action(
        ResourceEffect(resource_id="r-item", effect_type="observe", source_id="s1")
    )

    state = _project_effects(action, _effects_perception(), _item_resource())

    assert state.changes == []
    assert _item_locations(state.perception) == [("s1", "projected")]


def test_projection_change_ids_are_unique_within_one_action():
    """Several effects of one type on one resource get distinct change ids."""
    action = _effects_action(
        ResourceEffect(resource_id="r-item", effect_type="produce", target_id="s1"),
        ResourceEffect(resource_id="r-item", effect_type="produce", target_id="s2"),
        ResourceEffect(
            resource_id="r-item",
            effect_type="transfer",
            source_id="s1",
            target_id="s2",
        ),
        ResourceEffect(resource_id="r-item", effect_type="consume", source_id="s2"),
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    change_ids = [change.change_id for change in state.changes]

    assert change_ids == [
        "act:resource_effect:0:r-item:produce",
        "act:resource_effect:1:r-item:produce",
        "act:resource_effect:2:r-item:transfer",
        "act:resource_effect:3:r-item:consume",
    ]
    assert len(set(change_ids)) == len(change_ids)


def test_projection_change_ids_survive_serialization_round_trip():
    """Unique ids keep every change distinguishable after to_dict/from_dict."""
    action = _effects_action(
        ResourceEffect(resource_id="r-stock", effect_type="produce", quantity=1.0),
        ResourceEffect(resource_id="r-stock", effect_type="produce", quantity=2.0),
    )

    state = _project_effects(action, _effects_perception(), Resource(id="r-stock"))
    restored = ProjectedPerceptionState.from_dict(state.to_dict())

    assert [change.metadata["quantity"] for change in restored.changes] == [1.0, 2.0]
    assert restored.to_dict() == state.to_dict()


def test_every_projected_change_type_is_declared_valid():
    """The declared set of change types covers what the projection emits."""
    action = Action(
        id="act-all",
        actor_id="actor-1",
        world_id="world-1",
        space_id="s1",
        state_changes={"context_updates": {"k": 1}},
        resource_effects=[
            ResourceEffect(resource_id="r-item", effect_type=effect_type)
            for effect_type in ("consume", "produce", "transfer")
        ],
    )

    state = _project_effects(action, _effects_perception(), _item_resource())
    emitted = {change.change_type for change in state.changes}

    assert emitted == {
        "state_changes",
        "resource_consume",
        "resource_produce",
        "resource_transfer",
    }
    assert emitted <= VALID_PROJECTED_PERCEPTION_CHANGE_TYPES


def _requirement_perception(*memberships):
    """A perception of space s1 holding the given (object, role) memberships."""
    return Perception(
        id="perception-req",
        actor_id="actor-1",
        source_id="world-1",
        perceived_spaces={"s1": PerceivedSpace(space=Space(id="s1"))},
        perceived_memberships=[
            PerceivedMembership(SpaceObjectMembership(object_id, "s1", role))
            for object_id, role in memberships
        ],
    )


def _requirement_action(effect):
    """An action of actor-1 in s1 with one resource effect."""
    return Action(
        id="act-req",
        actor_id="actor-1",
        world_id="world-1",
        space_id="s1",
        resource_effects=[effect],
    )


def _resource_assumption(projection):
    """The resource_effect assumption of a projection."""
    return next(
        assumption
        for assumption in projection.assumptions
        if assumption.assumption_type == "resource_effect"
    )


def test_requirement_uses_the_source_the_effect_plan_resolves():
    """An unperceived source falls back to the action's space, as the plan does."""
    perception = _requirement_perception(("crate", "occupies"))
    effect = ResourceEffect("crate", "consume", source_id="far-away")
    crate = Resource(id="crate")
    crate.attributes["resource_mode"] = "flow"
    projection = DefaultProjectionTool().project_action(
        _requirement_action(effect), perception, resources=[crate]
    )
    assert _resource_assumption(projection).satisfied is True
    assert projection.status == "projected"
    assert projection.projected_state.changes[0].applied is True


def test_a_stock_requirement_needs_no_membership():
    """A stock is drawn from its quantity: no membership is required."""
    perception = _requirement_perception()
    effect = ResourceEffect("fuel", "consume", quantity=2.0)
    projection = DefaultProjectionTool().project_action(
        _requirement_action(effect), perception, resources=[Resource(id="fuel")]
    )
    assert _resource_assumption(projection).satisfied is True
    assert projection.status == "projected"


def test_a_requirement_reads_the_role_the_effect_moves():
    """Consuming a 'controls' membership needs that membership, not presence."""
    effect = ResourceEffect("crate", "consume", role="controls")
    crate = Resource(id="crate")
    crate.attributes["resource_mode"] = "flow"
    present_only = DefaultProjectionTool().project_action(
        _requirement_action(effect),
        _requirement_perception(("crate", "occupies")),
        resources=[crate],
    )
    controlled = DefaultProjectionTool().project_action(
        _requirement_action(effect),
        _requirement_perception(("crate", "controls")),
        resources=[crate],
    )
    assert _resource_assumption(present_only).satisfied is False
    assert present_only.status == "partial"
    assert _resource_assumption(controlled).satisfied is True
