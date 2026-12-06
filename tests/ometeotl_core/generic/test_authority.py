"""Tests for ometeotl_core.generic.authority and world authority boundaries."""

import pytest

from ometeotl_core.generic.authority import (
    AuthorityCommandHandler,
    CommandEnvelope,
)
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.resources import Resource
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    LEVEL_FULL,
    PROFILE_ENFORCE_DOMAIN,
    PROFILE_ENFORCE_STRUCTURE,
)


def test_world_authority_mode_blocks_direct_mutations():
    """Direct mutations are blocked when authority mode is enabled."""
    world = World(id="world-auth-1")
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        world.add_space(Space(id="forbidden"))


def test_world_authority_mode_allows_authorized_mutations():
    """Mutations succeed with the expected authority token."""
    world = World(id="world-auth-2")
    world.enable_authority_mode("secret")
    world.add_space(Space(id="allowed"), authority_token="secret")

    assert world.get_space("allowed") is not None


def test_world_local_mode_mutations_do_not_require_authority_token():
    """Local usage keeps direct mutation behavior by default."""
    world = World(id="world-local-1")
    world.add_space(Space(id="local-zone"))
    world.place_object("actor-local", "local-zone")

    assert world.get_space("local-zone") is not None
    assert "actor-local" in world.space_object_graph.list_objects_in_space("local-zone")


def test_authority_handler_applies_allowlisted_commands():
    """Allowlisted commands are accepted via the authority boundary."""
    world = World(id="world-cmd-1")
    handler = AuthorityCommandHandler(world)
    try:
        add_space_result = handler.submit(
            CommandEnvelope(
                command_id="c-1",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-1").to_dict()},
            )
        )
        assert add_space_result.accepted is True
        assert add_space_result.validation["summary"]["warning"] >= 0

        place_result = handler.submit(
            CommandEnvelope(
                command_id="c-2",
                actor_id="system",
                command_type="place_object",
                sequence=2,
                payload={
                    "object_id": "actor-42",
                    "space_id": "zone-1",
                },
            )
        )
        assert place_result.accepted is True
        assert place_result.validation["summary"]["warning"] >= 1
    finally:
        handler.close()

    assert "actor-42" in world.space_object_graph.list_objects_in_space("zone-1")


def test_authority_handler_soft_gate_reports_validation_without_rejecting():
    """Soft-gate validation warnings do not reject otherwise valid commands."""
    world = World(id="world-cmd-soft-1")
    handler = AuthorityCommandHandler(world)
    try:
        register = handler.submit(
            CommandEnvelope(
                command_id="soft-1",
                actor_id="system",
                command_type="register_object",
                sequence=1,
                payload={
                    "object": {
                        "id": "actor-soft-1",
                        "object_type": "actor",
                    }
                },
            )
        )
    finally:
        handler.close()

    assert register.accepted is True
    assert register.validation["summary"]["warning"] >= 0
    assert register.validation["summary"]["total"] >= 1


def test_authority_handler_hardening_profile_can_reject_on_validation_error():
    """Hardened profile blocks commands when strict stages report errors."""
    world = World(id="world-cmd-hard-1")
    handler = AuthorityCommandHandler(
        world,
        validation_policy_profile=PROFILE_ENFORCE_STRUCTURE,
        validation_block_on_error=True,
        validation_completeness_level=LEVEL_FULL,
    )
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="hard-1",
                actor_id="system",
                command_type="register_object",
                sequence=1,
                payload={
                    "object": {
                        "id": "actor-hard-1",
                        "object_type": "actor",
                    }
                },
            )
        )
    finally:
        handler.close()

    assert result.accepted is False
    assert result.reason == "Validation policy rejected command"
    assert result.validation["summary"]["error"] >= 1
    assert world.model_registry.get("actor-hard-1") is None


def test_authority_handler_enforce_domain_rejects_spatially_invalid_place_object():
    """Domain hardening should reject place_object when referenced space is invalid."""
    world = World(id="world-cmd-domain-1")
    world.register_object(Actor(id="actor-domain-1"))
    world.add_space(Space(id="zone-domain-1"))
    handler = AuthorityCommandHandler(
        world,
        validation_policy_profile=PROFILE_ENFORCE_DOMAIN,
        validation_block_on_error=True,
        validation_completeness_level=LEVEL_FULL,
    )
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="domain-1",
                actor_id="system",
                command_type="place_object",
                sequence=1,
                payload={
                    "object_id": "actor-domain-1",
                    "space_id": "zone-missing-domain",
                },
            )
        )
    finally:
        handler.close()

    assert result.accepted is False
    assert result.reason == "Validation policy rejected command"
    assert result.validation["summary"]["error"] >= 1


def test_authority_handler_soft_gate_off_skips_validation_blocking():
    """Disabling soft gate should keep command flow non-blocking."""
    world = World(id="world-cmd-soft-off-1")
    handler = AuthorityCommandHandler(
        world,
        validation_soft_gate=False,
        validation_policy_profile=PROFILE_ENFORCE_STRUCTURE,
        validation_block_on_error=True,
        validation_completeness_level=LEVEL_FULL,
    )
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="soft-off-1",
                actor_id="system",
                command_type="register_object",
                sequence=1,
                payload={
                    "object": {
                        "id": "actor-soft-off-1",
                        "object_type": "actor",
                    }
                },
            )
        )
    finally:
        handler.close()

    assert result.accepted is True
    assert result.validation["summary"]["total"] == 0
    assert world.model_registry.get("actor-soft-off-1") is not None


def test_authority_handler_audit_includes_validation_summary():
    """Accepted audit entries should include soft-gate validation summaries."""
    world = World(id="world-cmd-soft-2")
    handler = AuthorityCommandHandler(world)
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="soft-2",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-soft-1").to_dict()},
            )
        )
        audit = handler.audit_log
    finally:
        handler.close()

    assert result.accepted is True
    assert len(audit) == 1
    assert audit[0].validation_summary["total"] >= 1


def test_authority_handler_rejects_unknown_actor():
    """Unknown actors are rejected before command application."""
    world = World(id="world-cmd-2")
    world.register_object(Actor(id="actor-known"))
    handler = AuthorityCommandHandler(world)
    try:
        result_unknown = handler.submit(
            CommandEnvelope(
                command_id="c-3",
                actor_id="actor-unknown",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-2").to_dict()},
            )
        )
        assert result_unknown.accepted is False

        result_known = handler.submit(
            CommandEnvelope(
                command_id="c-4",
                actor_id="actor-known",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-3").to_dict()},
            )
        )
        assert result_known.accepted is True
    finally:
        handler.close()
        world.unregister_object("actor-known")


def test_authority_handler_rejects_duplicate_and_out_of_order_sequence():
    """Idempotency and sequence ordering are enforced."""
    world = World(id="world-cmd-3")
    handler = AuthorityCommandHandler(world)
    try:
        first = handler.submit(
            CommandEnvelope(
                command_id="c-5",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-4").to_dict()},
            )
        )
        duplicate = handler.submit(
            CommandEnvelope(
                command_id="c-5",
                actor_id="system",
                command_type="add_space",
                sequence=2,
                payload={"space": Space(id="zone-5").to_dict()},
            )
        )
        out_of_order = handler.submit(
            CommandEnvelope(
                command_id="c-6",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-6").to_dict()},
            )
        )
    finally:
        handler.close()

    assert first.accepted is True
    assert duplicate.accepted is False
    assert out_of_order.accepted is False


def test_authority_handler_close_restores_local_mutations():
    """Closing the handler removes the lock so local app flows continue to work."""
    world = World(id="world-cmd-4")
    handler = AuthorityCommandHandler(world)
    handler.close()

    world.add_space(Space(id="zone-after-close"))
    assert world.get_space("zone-after-close") is not None


def test_authority_handler_rejects_submit_after_close():
    """Closed handlers must reject new commands instead of mutating world."""
    world = World(id="world-cmd-close-1")
    handler = AuthorityCommandHandler(world)
    handler.close()

    result = handler.submit(
        CommandEnvelope(
            command_id="close-1",
            actor_id="system",
            command_type="add_space",
            sequence=1,
            payload={"space": Space(id="zone-closed").to_dict()},
        )
    )

    assert result.accepted is False
    assert "closed" in result.reason.lower()
    assert world.get_space("zone-closed") is None


def test_authority_handler_rejects_global_registry_bypass():
    """Global registry writes do not satisfy authoritative actor checks."""
    from ometeotl_core.model.registry import MinimalModelRegistry

    MinimalModelRegistry.clear()
    MinimalModelRegistry.register(Actor(id="global-only-actor"))

    world = World(id="world-cmd-5")
    handler = AuthorityCommandHandler(world)
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="c-7",
                actor_id="global-only-actor",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-7").to_dict()},
            )
        )
        assert result.accepted is False
    finally:
        handler.close()
        MinimalModelRegistry.clear()


def test_world_model_registry_direct_mutation_blocked_in_authority_mode():
    """Direct model_registry mutation is blocked when authority mode is enabled."""
    world = World(id="world-cmd-9")
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            world.model_registry.register(Actor(id="actor-direct-bypass"))
    finally:
        handler.close()


def test_world_model_registry_clear_blocked_in_authority_mode():
    """Clearing the registry is also a direct mutation and must be blocked."""
    world = World(id="world-cmd-9b")
    world.register_object(Actor(id="actor-clear-guarded"))
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            world.model_registry.clear()
    finally:
        handler.close()


def test_authority_mode_blocks_direct_registered_object_attribute_mutation():
    """Registered objects cannot bypass authority by mutating attribute dicts."""
    world = World(id="world-cmd-attr-1")
    actor = Actor(id="actor-guarded-1")
    world.register_object(actor)
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            actor.attributes["label"] = "forbidden"
    finally:
        handler.close()

    actor.attributes["label"] = "allowed"
    assert actor.attributes["label"] == "allowed"


def test_authority_mode_blocks_nested_registered_object_list_mutation():
    """Nested mutable values exposed through attributes are also guarded."""
    world = World(id="world-cmd-attr-2")
    actor = Actor(id="actor-guarded-2")
    world.register_object(actor)
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            actor.attributes["roles"].append("intruder")
    finally:
        handler.close()

    actor.attributes["roles"].append("member")
    assert actor.roles == ["member"]


def test_authority_mode_blocks_direct_subspace_attribute_mutation():
    """Spaces attached to an authoritative world cannot be mutated directly."""
    world = World(id="world-cmd-attr-3")
    space = Space(id="zone-guarded")
    world.add_space(space)
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            space.attributes["label"] = "forbidden"
    finally:
        handler.close()

    space.attributes["label"] = "allowed"
    assert space.attributes["label"] == "allowed"


def test_unregistered_actor_id_does_not_reset_sequence_history():
    """Sequence history must survive unregister/register cycles for same actor ID."""
    world = World(id="world-cmd-10")
    world.register_object(Actor(id="actor-reuse"))
    handler = AuthorityCommandHandler(world)
    try:
        first = handler.submit(
            CommandEnvelope(
                command_id="c-14",
                actor_id="actor-reuse",
                command_type="add_space",
                sequence=5,
                payload={"space": Space(id="zone-14").to_dict()},
            )
        )
        unregister = handler.submit(
            CommandEnvelope(
                command_id="c-15",
                actor_id="system",
                command_type="unregister_object",
                sequence=1,
                payload={"object_id": "actor-reuse"},
            )
        )
        register_again = handler.submit(
            CommandEnvelope(
                command_id="c-16",
                actor_id="system",
                command_type="register_object",
                sequence=2,
                payload={
                    "object": {
                        "id": "actor-reuse",
                        "object_type": "actor",
                    }
                },
            )
        )
        replay = handler.submit(
            CommandEnvelope(
                command_id="c-17",
                actor_id="actor-reuse",
                command_type="add_space",
                sequence=2,
                payload={"space": Space(id="zone-15").to_dict()},
            )
        )
    finally:
        handler.close()

    assert first.accepted is True
    assert unregister.accepted is True
    assert register_again.accepted is True
    assert replay.accepted is False


def test_authority_handler_supports_custom_command_handlers():
    """Custom command handlers can be registered without subclassing."""

    def custom_ping_handler(command, world, authority_token):
        return {
            "echo": str(command.payload.get("value") or ""),
            "world_id": world.id,
            "token_used": bool(authority_token),
        }

    world = World(id="world-cmd-11")
    world.register_object(Actor(id="actor-custom"))
    handler = AuthorityCommandHandler(
        world,
        custom_command_handlers={"custom_ping": custom_ping_handler},
    )
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="c-18",
                actor_id="actor-custom",
                command_type="custom_ping",
                sequence=1,
                payload={"value": "pong"},
            )
        )
    finally:
        handler.close()

    assert result.accepted is True
    assert result.applied == {
        "echo": "pong",
        "world_id": "world-cmd-11",
        "token_used": True,
    }


def test_authority_handler_register_object_preserves_concrete_subtypes():
    """Authority registration keeps actor/resource concrete runtime types."""
    world = World(id="world-cmd-13")
    handler = AuthorityCommandHandler(world)
    try:
        register_actor = handler.submit(
            CommandEnvelope(
                command_id="c-22",
                actor_id="system",
                command_type="register_object",
                sequence=1,
                payload={
                    "object": {
                        "id": "actor-poly",
                        "object_type": "actor",
                        "attributes": {"roles": ["leader"]},
                    }
                },
            )
        )
        register_resource = handler.submit(
            CommandEnvelope(
                command_id="c-23",
                actor_id="system",
                command_type="register_object",
                sequence=2,
                payload={
                    "object": {
                        "id": "resource-poly",
                        "object_type": "resource",
                        "attributes": {"resource_mode": "flow"},
                    }
                },
            )
        )
    finally:
        handler.close()

    actor_obj = world.model_registry.get("actor-poly")
    resource_obj = world.model_registry.get("resource-poly")

    assert register_actor.accepted is True
    assert register_resource.accepted is True
    assert isinstance(actor_obj, Actor)
    assert isinstance(resource_obj, Resource)
    assert actor_obj.roles == ["leader"]
    assert resource_obj.resource_mode == "flow"


def test_authority_handler_add_space_preserves_concrete_space_subtypes():
    """add_space should preserve specialized Space subclasses like World."""
    world = World(id="world-cmd-14")
    handler = AuthorityCommandHandler(world)
    try:
        nested_world_payload = World(id="nested-world").to_dict()
        add_space = handler.submit(
            CommandEnvelope(
                command_id="c-24",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": nested_world_payload},
            )
        )
    finally:
        handler.close()

    nested = world.get_space("nested-world")
    assert add_space.accepted is True
    assert isinstance(nested, World)


def test_authority_handler_accepts_custom_object_factories():
    """Custom object factories allow extension without core edits."""

    def custom_actor_factory(payload):
        return Actor(id=str(payload.get("id") or ""))

    world = World(id="world-cmd-15")
    handler = AuthorityCommandHandler(
        world,
        object_factories={"custom_actor": custom_actor_factory},
    )
    try:
        register_custom = handler.submit(
            CommandEnvelope(
                command_id="c-25",
                actor_id="system",
                command_type="register_object",
                sequence=1,
                payload={
                    "object": {
                        "id": "actor-custom-type",
                        "object_type": "custom_actor",
                    }
                },
            )
        )
    finally:
        handler.close()

    obj = world.model_registry.get("actor-custom-type")
    assert register_custom.accepted is True
    assert isinstance(obj, Actor)


def test_command_envelope_from_dict_rejects_invalid_sequence_values():
    """Deserialization reports invalid sequence values explicitly."""
    with pytest.raises(ValueError):
        CommandEnvelope.from_dict(
            {
                "command_id": "cx-1",
                "actor_id": "a-1",
                "command_type": "add_space",
                "sequence": "not-an-int",
            }
        )


def test_authority_handler_tracker_capacity_rejects_new_actor_without_reset():
    """Tracker capacity rejects new actors instead of evicting old actor state."""
    world = World(id="world-cmd-8")
    world.register_object(Actor(id="actor-a"))
    world.register_object(Actor(id="actor-b"))
    handler = AuthorityCommandHandler(world, sequence_tracker_max_actors=1)
    try:
        accepted_a = handler.submit(
            CommandEnvelope(
                command_id="c-11",
                actor_id="actor-a",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-11").to_dict()},
            )
        )
        rejected_b = handler.submit(
            CommandEnvelope(
                command_id="c-12",
                actor_id="actor-b",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-12").to_dict()},
            )
        )
        replay_a = handler.submit(
            CommandEnvelope(
                command_id="c-13",
                actor_id="actor-a",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-13").to_dict()},
            )
        )
    finally:
        handler.close()

    assert accepted_a.accepted is True
    assert rejected_b.accepted is False
    assert replay_a.accepted is False


def test_authority_unregister_releases_slot_but_keeps_replay_floor():
    """Unregister frees active slot while keeping replay protection for same ID."""
    world = World(id="world-cmd-16")
    world.register_object(Actor(id="actor-a"))
    world.register_object(Actor(id="actor-b"))
    handler = AuthorityCommandHandler(world, sequence_tracker_max_actors=1)
    try:
        first = handler.submit(
            CommandEnvelope(
                command_id="c-26",
                actor_id="actor-a",
                command_type="add_space",
                sequence=10,
                payload={"space": Space(id="zone-18").to_dict()},
            )
        )
        unregistered = handler.submit(
            CommandEnvelope(
                command_id="c-27",
                actor_id="system",
                command_type="unregister_object",
                sequence=1,
                payload={"object_id": "actor-a"},
            )
        )
        accepted_b = handler.submit(
            CommandEnvelope(
                command_id="c-28",
                actor_id="actor-b",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-19").to_dict()},
            )
        )
        replay_a = handler.submit(
            CommandEnvelope(
                command_id="c-29",
                actor_id="actor-a",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-20").to_dict()},
            )
        )
    finally:
        handler.close()

    assert first.accepted is True
    assert unregistered.accepted is True
    assert accepted_b.accepted is True
    assert replay_a.accepted is False


def test_authority_handler_uses_bounded_audit_log():
    """Audit log keeps a bounded size to prevent unbounded growth."""
    world = World(id="world-cmd-6")
    handler = AuthorityCommandHandler(world, audit_log_maxlen=2)
    try:
        handler.submit(
            CommandEnvelope(
                command_id="c-8",
                actor_id="system",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-8").to_dict()},
            )
        )
        handler.submit(
            CommandEnvelope(
                command_id="c-9",
                actor_id="system",
                command_type="add_space",
                sequence=2,
                payload={"space": Space(id="zone-9").to_dict()},
            )
        )
        handler.submit(
            CommandEnvelope(
                command_id="c-10",
                actor_id="system",
                command_type="add_space",
                sequence=3,
                payload={"space": Space(id="zone-10").to_dict()},
            )
        )
    finally:
        handler.close()

    assert len(handler.audit_log) == 2


def test_authority_handler_rejects_invalid_limit_arguments():
    """Constructor rejects invalid bounded-memory configuration values."""
    world = World(id="world-cmd-7")

    with pytest.raises(ValueError):
        AuthorityCommandHandler(world, audit_log_maxlen=0)

    with pytest.raises(ValueError):
        AuthorityCommandHandler(world, processed_ids_maxlen=0)

    with pytest.raises(ValueError):
        AuthorityCommandHandler(world, sequence_tracker_max_actors=0)

    with pytest.raises(ValueError):
        AuthorityCommandHandler(
            world,
            processed_ids_maxlen=1,
            sequence_tracker_max_actors=2,
        )

    with pytest.raises(ValueError):
        AuthorityCommandHandler(world, sequence_history_max_actors=0)

    with pytest.raises(ValueError):
        AuthorityCommandHandler(
            world,
            sequence_tracker_max_actors=3,
            sequence_history_max_actors=2,
        )


def test_authority_sequence_history_is_bounded():
    """Sequence history growth is bounded by processed_ids_maxlen."""
    world = World(id="world-cap-2")
    world.register_object(Actor(id="actor-h1"))
    world.register_object(Actor(id="actor-h2"))
    world.register_object(Actor(id="actor-h3"))

    handler = AuthorityCommandHandler(
        world,
        processed_ids_maxlen=2,
        sequence_tracker_max_actors=2,
    )
    try:
        result_one = handler.submit(
            CommandEnvelope(
                command_id="hist-1",
                actor_id="actor-h1",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-h1").to_dict()},
            )
        )
        result_two = handler.submit(
            CommandEnvelope(
                command_id="hist-2",
                actor_id="actor-h1",
                command_type="unregister_object",
                sequence=2,
                payload={"object_id": "actor-h1"},
            )
        )
        result_three = handler.submit(
            CommandEnvelope(
                command_id="hist-3",
                actor_id="actor-h2",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-h2").to_dict()},
            )
        )
        result_four = handler.submit(
            CommandEnvelope(
                command_id="hist-4",
                actor_id="actor-h2",
                command_type="unregister_object",
                sequence=2,
                payload={"object_id": "actor-h2"},
            )
        )
        result_five = handler.submit(
            CommandEnvelope(
                command_id="hist-5",
                actor_id="actor-h3",
                command_type="add_space",
                sequence=1,
                payload={"space": Space(id="zone-h3").to_dict()},
            )
        )
    finally:
        handler.close()

    assert result_one.accepted is True
    assert result_two.accepted is True
    assert result_three.accepted is True
    assert result_four.accepted is True
    assert result_five.accepted is False


# ---------------------------------------------------------------------------
# Hostile payloads and the token boundary
# ---------------------------------------------------------------------------


def _deeply_nested_mapping(depth: int) -> dict:
    root: dict = {}
    cursor = root
    for _ in range(depth):
        cursor["n"] = {}
        cursor = cursor["n"]
    return root


def _self_referencing_mapping() -> dict:
    loop: dict = {"id": "loop", "object_type": "generic"}
    loop["attributes"] = {"self": loop}
    return loop


_MALFORMED_COMMANDS = {
    "relation is a string": ("add_space_relation", {"relation": "x"}),
    "relation is a number": ("add_space_relation", {"relation": 5}),
    "relation is a list": ("add_space_relation", {"relation": ["a", "b"]}),
    "space is a number": ("add_space", {"space": 5}),
    "object is a string": ("register_object", {"object": "abc"}),
    "nested graph is a number": (
        "register_object",
        {"object": {"id": "w2", "object_type": "world", "space_object_graph": 5}},
    ),
    "nested membership is a number": (
        "register_object",
        {
            "object": {
                "id": "w3",
                "object_type": "world",
                "space_object_graph": {"object_memberships": [5]},
            }
        },
    ),
    "relation targets are a string": (
        "register_object",
        {"object": {"id": "o1", "object_type": "generic", "relations": {"r": "abc"}}},
    ),
    "payload nested far too deep": (
        "register_object",
        {
            "object": {
                "id": "o2",
                "object_type": "generic",
                "attributes": _deeply_nested_mapping(3000),
            }
        },
    ),
    "payload references itself": (
        "register_object",
        {"object": _self_referencing_mapping()},
    ),
}


@pytest.mark.parametrize(
    ("command_type", "payload"),
    list(_MALFORMED_COMMANDS.values()),
    ids=list(_MALFORMED_COMMANDS),
)
def test_authority_handler_rejects_malformed_payload_without_raising(
    command_type, payload
):
    """A hostile payload is a rejected command, never a crashed authority."""
    world = World(id="world-hostile-1")
    handler = AuthorityCommandHandler(world)
    try:
        result = handler.submit(
            CommandEnvelope(
                command_id="c-hostile",
                actor_id="system",
                command_type=command_type,
                sequence=1,
                payload=payload,
            )
        )
        last_audit = handler.audit_log[-1]
    finally:
        handler.close()

    assert result.accepted is False
    assert result.reason.startswith("Invalid command payload")
    assert last_audit.accepted is False
    assert world.space_object_graph.spaces == {}
    assert world.space_relation_graph.relations == []
    assert world.model_registry.all_ids() == []


def test_authority_handler_still_accepts_a_valid_command_after_a_malformed_one():
    """A rejected hostile command leaves the handler fully usable."""
    world = World(id="world-hostile-2")
    handler = AuthorityCommandHandler(world)
    try:
        rejected = handler.submit(
            CommandEnvelope(
                command_id="c-1",
                actor_id="system",
                command_type="add_space_relation",
                sequence=1,
                payload={"relation": "x"},
            )
        )
        accepted = handler.submit(
            CommandEnvelope(
                command_id="c-2",
                actor_id="system",
                command_type="add_space",
                sequence=2,
                payload={"space": Space(id="zone-1").to_dict()},
            )
        )
    finally:
        handler.close()

    assert rejected.accepted is False
    assert accepted.accepted is True
    assert world.get_space("zone-1") is not None


def test_authority_handler_lock_cannot_be_dropped_without_its_token():
    """Holding the world is not enough to bypass the authority boundary."""
    world = World(id="world-lock-1")
    handler = AuthorityCommandHandler(world)
    try:
        with pytest.raises(PermissionError):
            world.disable_authority_mode()
        with pytest.raises(PermissionError):
            world.disable_authority_mode("guess")
        with pytest.raises(PermissionError):
            world.add_space(Space(id="bypass"))
    finally:
        handler.close()

    world.add_space(Space(id="after-close"))

    assert world.get_space("bypass") is None
    assert world.get_space("after-close") is not None


def test_authority_handler_tokens_are_unique_and_unguessable_in_length():
    """Each handler gets its own long random token."""
    first = AuthorityCommandHandler(World(id="world-token-1"))
    second = AuthorityCommandHandler(World(id="world-token-2"))
    try:
        assert first._authority_token != second._authority_token
        assert len(first._authority_token) >= 64
    finally:
        first.close()
        second.close()
