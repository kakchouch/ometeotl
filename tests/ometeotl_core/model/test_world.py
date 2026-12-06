"""Tests for ometeotl_core.model.world."""

import copy

import pytest

from ometeotl_core.model.actors import Actor
from ometeotl_core.model.registry import MinimalModelRegistry
from ometeotl_core.model.resources import Resource
from ometeotl_core.model.space_relations import SpaceRelation
from ometeotl_core.model.spaces import Space
from ometeotl_core.model.world import World


def test_world_instantiation():
    """Verify that a world instantiates correctly."""
    world = World(id="world-0")

    assert world.id == "world-0"
    assert world.object_type == "world"
    assert world.kind == "world"
    assert world.is_root_world is True


def test_world_add_subspace():
    """Verify that a sub-space can be added to a world and retrieved by ID."""
    world = World(id="world-1")
    sub = Space(id="zone-a")

    world.add_space(sub)

    assert world.get_space("zone-a") is sub
    assert world.get_space("zone-b") is None


def test_world_add_duplicate_subspace_raises():
    """Verify that adding a sub-space with a duplicate ID raises ValueError."""
    world = World(id="world-2")
    sub = Space(id="zone-a")
    world.add_space(sub)

    with pytest.raises(ValueError):
        world.add_space(Space(id="zone-a"))


def test_world_place_object_in_subspace():
    """Verify that an object can be placed in a sub-space."""
    world = World(id="world-3")
    sub = Space(id="zone-b")
    world.add_space(sub)
    world.place_object("actor-1", "zone-b", role="occupies")

    members = world.space_object_graph.list_objects_in_space("zone-b")
    assert "actor-1" in members


def test_world_place_object_unknown_space_raises():
    """Verify that placing an object in an unknown space raises ValueError."""
    world = World(id="world-4")

    with pytest.raises(ValueError):
        world.place_object("actor-1", "nonexistent-space")


def test_world_add_space_relation():
    """Verify that a space relation can be added between two sub-spaces."""
    world = World(id="world-5")
    world.add_space(Space(id="s1"))
    world.add_space(Space(id="s2"))

    world.add_space_relation(
        SpaceRelation(
            source_space_id="s1",
            target_space_id="s2",
            relation_type="adjacent_to",
        )
    )

    neighbors = world.space_relation_graph.neighbors_of("s1")
    assert "s2" in neighbors


def test_world_register_and_unregister_object():
    """Verify that objects are tracked only in the world-scoped registry."""
    MinimalModelRegistry.clear()
    world = World(id="world-6")
    actor = Actor(id="actor-reg-1")

    world.register_object(actor)
    assert world.model_registry.exists("actor-reg-1")
    assert not MinimalModelRegistry.exists("actor-reg-1")

    world.unregister_object("actor-reg-1")
    assert not world.model_registry.exists("actor-reg-1")
    assert not MinimalModelRegistry.exists("actor-reg-1")

    MinimalModelRegistry.clear()


def test_object_register_and_place():
    """Test that _object_register_and_place registers and places the object in one step."""
    world = World(id="test-world")
    space = Space(id="test-space")
    world.add_space(space)
    actor = Actor(id="test-actor")

    world.add_object_to_space(actor, "test-space", role="occupies")

    # Check registration
    assert world.model_registry.exists("test-actor")
    # Check placement
    members = world.space_object_graph.list_objects_in_space("test-space")
    assert "test-actor" in members


def test_world_to_dict_contains_required_fields():
    """Verify that World.to_dict() exports all mandatory canonical fields."""
    world = World(id="world-7")
    payload = world.to_dict()

    required = {
        "id",
        "object_type",
        "schema_version",
        "attributes",
        "relations",
        "state",
        "context",
        "provenance",
        "space_object_graph",
        "space_relation_graph",
    }
    assert required.issubset(payload.keys())
    assert payload["object_type"] == "world"
    assert payload["attributes"]["kind"] == "world"
    assert payload["attributes"]["is_root_world"] is True


def test_world_to_dict_roundtrip():
    """Verify that a world can be serialized and reconstructed without loss."""
    world = World(id="world-8")
    world.label = "Test World"
    world.add_space(Space(id="s1"))
    world.add_space(Space(id="s2"))
    world.place_object("actor-x", "s1", role="occupies")
    world.add_space_relation(
        SpaceRelation(
            source_space_id="s1",
            target_space_id="s2",
            relation_type="adjacent_to",
        )
    )

    restored = World.from_dict(world.to_dict())

    assert restored.id == "world-8"
    assert restored.object_type == "world"
    assert restored.kind == "world"
    assert restored.is_root_world is True
    assert restored.label == "Test World"
    assert restored.get_space("s1") is not None
    assert restored.get_space("s2") is not None
    assert "actor-x" in restored.space_object_graph.list_objects_in_space("s1")
    assert "s2" in restored.space_relation_graph.neighbors_of("s1")


def test_world_spaces_where_object_exists():
    """Verify that a world can report all sub-spaces for one object."""
    world = World(id="world-9")
    world.add_space(Space(id="phys"))
    world.add_space(Space(id="info"))
    world.place_object("actor-multi", "phys")
    world.place_object("actor-multi", "info")

    spaces = world.space_object_graph.spaces_where_object_exists("actor-multi")
    space_ids = [space.id for space in spaces]
    assert "phys" in space_ids
    assert "info" in space_ids


def test_world_to_dict_roundtrip_preserves_registered_objects():
    """World roundtrip preserves registered object instances and their types."""
    world = World(id="world-10")
    actor = Actor(id="actor-rt-1")
    resource = Resource(id="resource-rt-1")
    actor.label = "Registered Actor"
    resource.kind = "material"

    world.register_object(actor)
    world.register_object(resource)

    restored = World.from_dict(world.to_dict())

    restored_actor = restored.model_registry.get("actor-rt-1")
    restored_resource = restored.model_registry.get("resource-rt-1")

    assert isinstance(restored_actor, Actor)
    assert isinstance(restored_resource, Resource)
    assert restored_actor is not None
    assert restored_actor.label == "Registered Actor"
    assert restored_resource is not None
    assert restored_resource.kind == "material"

    restored.enable_authority_mode("secret")
    try:
        with pytest.raises(PermissionError):
            restored_actor.attributes["label"] = "forbidden"
    finally:
        restored.disable_authority_mode("secret")


def test_world_from_dict_null_optional_maps_defaults_empty():
    """World.from_dict should handle null optional maps and graph payloads."""
    world = World.from_dict(
        {
            "id": "w-null",
            "attributes": None,
            "relations": None,
            "state": None,
            "context": None,
            "provenance": None,
            "space_object_graph": None,
            "space_relation_graph": None,
        }
    )

    assert world.attributes.get("kind") == "world"
    assert world.relations == {}
    assert world.state == {}
    assert world.context == {}
    assert world.provenance == {}
    assert world.space_object_graph.spaces == {}
    assert world.space_relation_graph.relations == []


def test_world_from_context_builds_nested_world_with_structural_validation():
    world = World.from_context(
        {
            "id": "world-ctx-1",
            "label": "World from context",
            "spaces": [
                {
                    "id": "space-ctx-1",
                    "kind": "space",
                    "label": "Zone 1",
                    "attributes": {"is_abstract": False},
                }
            ],
            "actors": [
                {
                    "id": "actor-ctx-10",
                    "kind": "actor",
                    "attributes": {"composition_mode": "standalone"},
                }
            ],
            "resources": [
                {
                    "id": "resource-ctx-10",
                    "kind": "resource",
                    "attributes": {"kind": "material"},
                }
            ],
            "placements": [
                {
                    "object_id": "actor-ctx-10",
                    "space_id": "space-ctx-1",
                    "role": "occupies",
                }
            ],
            "validate": False,
        }
    )

    assert isinstance(world, World)
    assert world.id == "world-ctx-1"
    assert world.label == "World from context"
    assert world.get_space("space-ctx-1") is not None
    assert world.model_registry.exists("actor-ctx-10")
    assert world.model_registry.exists("resource-ctx-10")
    assert "actor-ctx-10" in world.space_object_graph.list_objects_in_space(
        "space-ctx-1"
    )


def test_world_from_context_requires_non_empty_id():
    with pytest.raises(ValueError, match="requires non-empty 'id'"):
        World.from_context({"spaces": [{"id": "s1", "kind": "space"}]})


def test_world_from_context_rejects_empty_placement_object_id():
    with pytest.raises(
        ValueError,
        match="placements require non-empty 'object_id' and 'space_id'",
    ):
        World.from_context(
            {
                "id": "world-invalid-placement-1",
                "placements": [{"object_id": "", "space_id": "space-1"}],
                "validate": False,
            }
        )


def test_world_from_context_rejects_empty_placement_space_id():
    with pytest.raises(
        ValueError,
        match="placements require non-empty 'object_id' and 'space_id'",
    ):
        World.from_context(
            {
                "id": "world-invalid-placement-2",
                "placements": [{"object_id": "actor-1", "space_id": ""}],
                "validate": False,
            }
        )


def test_world_from_context_forwards_validate_flag(monkeypatch):
    import ometeotl_core.generation as generation_module

    class _DummyPipeline:
        def __init__(self, *, validation_pipeline):
            del validation_pipeline

        def generate(self, generation_context):
            assert generation_context.validate is False

            class _Result:
                generated = World(id="world-ctx-forward-1")
                validation = None

            return _Result()

    monkeypatch.setattr(
        generation_module,
        "ContextualGenerationPipeline",
        _DummyPipeline,
    )

    world = World.from_context({"id": "world-ctx-forward-1", "validate": False})

    assert isinstance(world, World)
    assert world.id == "world-ctx-forward-1"


# ---------------------------------------------------------------------------
# Authority boundary on the world itself
# ---------------------------------------------------------------------------


def test_disable_authority_mode_requires_the_token():
    """Authority mode cannot be dropped without the token that enabled it."""
    world = World(id="world-disable-1")
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        world.disable_authority_mode()
    with pytest.raises(PermissionError):
        world.disable_authority_mode("wrong")
    with pytest.raises(PermissionError):
        world.add_space(Space(id="still-locked"))

    world.disable_authority_mode("secret")
    world.add_space(Space(id="unlocked"))

    assert world.get_space("unlocked") is not None


def test_disable_authority_mode_is_a_noop_when_not_enabled():
    """A world that is not locked needs no token to stay unlocked."""
    world = World(id="world-disable-2")

    world.disable_authority_mode()
    world.add_space(Space(id="free"))

    assert world.get_space("free") is not None


def test_enable_authority_mode_rejects_non_string_token():
    """Tokens are compared as text; anything else is refused up front."""
    with pytest.raises(TypeError):
        World(id="world-token-type").enable_authority_mode(12345)


def test_authority_token_comparison_accepts_non_ascii_tokens():
    """The constant-time comparison must work for any text token."""
    world = World(id="world-token-unicode")
    world.enable_authority_mode("clé-secrète")

    world.add_space(Space(id="ok"), authority_token="clé-secrète")
    with pytest.raises(PermissionError):
        world.add_space(Space(id="ko"), authority_token="cle-secrete")
    with pytest.raises(PermissionError):
        world.add_space(Space(id="ko"), authority_token=None)

    assert world.get_space("ok") is not None
    assert world.get_space("ko") is None


def test_unregister_object_releases_the_world_guard():
    """An unregistered object stops being world-owned and world-referencing."""
    world = World(id="world-unregister-guard")
    actor = Actor(id="actor-1", attributes={"profile": {"k": 1}})
    world.register_object(actor)
    world.enable_authority_mode("secret")

    world.unregister_object("actor-1", authority_token="secret")
    actor.attributes["profile"]["k"] = 2

    assert actor.attributes["profile"]["k"] == 2
    assert getattr(actor._mutation_guard, "__self__", None) is not world


def test_unregister_keeps_the_guard_of_an_object_that_is_still_a_sub_space():
    """A space removed from the registry is still guarded as a sub-space."""
    world = World(id="world-unregister-space")
    zone = Space(id="zone")
    world.add_space(zone)
    world.register_object(zone)
    world.enable_authority_mode("secret")

    world.unregister_object("zone", authority_token="secret")

    with pytest.raises(PermissionError):
        zone.attributes["kind"] = "changed"


# ---------------------------------------------------------------------------
# Deep copy of a world
# ---------------------------------------------------------------------------


def test_deepcopy_world_rebinds_guards_to_the_copy():
    """A copied world guards its own copied objects, independently."""
    world = World(id="world-copy-1")
    world.add_space(Space(id="zone"))
    actor = Actor(id="actor-1", attributes={"profile": {"k": 1}})
    world.register_object(actor)
    world.enable_authority_mode("secret")

    clone = copy.deepcopy(world)
    cloned_actor = clone.model_registry.get("actor-1")

    assert clone is not world
    assert cloned_actor is not actor
    with pytest.raises(PermissionError):
        cloned_actor.attributes["profile"]["k"] = 2
    with pytest.raises(PermissionError):
        clone.get_space("zone").attributes["kind"] = "changed"
    with pytest.raises(PermissionError):
        clone.model_registry.register(Actor(id="intruder"))

    # Unlocking the copy leaves the original locked.
    clone.disable_authority_mode("secret")
    cloned_actor.attributes["profile"]["k"] = 2
    with pytest.raises(PermissionError):
        actor.attributes["profile"]["k"] = 3

    assert actor.attributes["profile"]["k"] == 1
    assert cloned_actor.attributes["profile"]["k"] == 2


def test_deepcopy_world_copies_each_object_once():
    """Copying a world is linear: no object is copied more than once."""

    class CountingSpace(Space):
        copies = 0

        def __deepcopy__(self, memo):
            type(self).copies += 1
            return super().__deepcopy__(memo)

    world = World(id="world-copy-2")
    for index in range(20):
        world.add_space(CountingSpace(id=f"zone-{index:02d}"))

    clone = copy.deepcopy(world)

    assert CountingSpace.copies == 20
    assert sorted(clone.space_object_graph.spaces) == sorted(
        world.space_object_graph.spaces
    )


def test_add_object_to_space_is_all_or_nothing():
    """An unknown sub-space must not leave the object registered."""
    world = World(id="world-atomic-1")
    world.add_space(Space(id="zone"))
    actor = Actor(id="actor-1")

    with pytest.raises(ValueError, match="does not exist in the graph"):
        world.add_object_to_space(actor, "missing-zone")

    assert world.model_registry.exists("actor-1") is False
    assert world.space_object_graph.object_memberships == []

    world.add_object_to_space(actor, "zone")

    assert world.model_registry.get("actor-1") is actor
    assert world.space_object_graph.list_objects_in_space("zone") == ["actor-1"]


def test_add_object_to_space_checks_authority_before_anything_else():
    """Without the token nothing is checked, registered or placed."""
    world = World(id="world-atomic-2")
    world.add_space(Space(id="zone"))
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        world.add_object_to_space(Actor(id="actor-1"), "missing-zone")
    with pytest.raises(PermissionError):
        world.add_object_to_space(Actor(id="actor-1"), "zone")

    world.add_object_to_space(Actor(id="actor-1"), "zone", authority_token="secret")

    assert world.model_registry.exists("actor-1") is True


def test_from_context_reports_a_wrongly_typed_generation_result(monkeypatch):
    """The shared from_context tail names the class that was asked for."""
    import ometeotl_core.generation as generation_module

    class _WrongTypePipeline:
        def __init__(self, *, validation_pipeline):
            del validation_pipeline

        def generate(self, generation_context):
            del generation_context

            class _Result:
                generated = Actor(id="not-a-world")
                validation = None

            return _Result()

    monkeypatch.setattr(
        generation_module, "ContextualGenerationPipeline", _WrongTypePipeline
    )

    with pytest.raises(
        TypeError, match="World.from_context expected generated World, got Actor"
    ):
        World.from_context({"id": "world-wrong-type"})


def test_unregistered_nested_world_guards_itself_again():
    """A world released by its parent keeps its own authority boundary."""
    parent = World(id="world-parent")
    child = World(id="world-child")
    parent.register_object(child)
    child.enable_authority_mode("child-secret")

    parent.unregister_object("world-child")

    assert child._mutation_guard == child._assert_bound_object_mutation_allowed
    with pytest.raises(PermissionError):
        child.attributes["kind"] = "changed"
    child.disable_authority_mode("child-secret")
    child.attributes["note"] = "editable again"
    assert child.attributes["note"] == "editable again"


def test_authority_token_comparison_never_raises_on_unencodable_text():
    """A token with lone surrogates is compared, not turned into an error."""
    world = World(id="world-token-surrogate")
    world.enable_authority_mode("secret")

    with pytest.raises(PermissionError):
        world.add_space(Space(id="ko"), authority_token="\ud800 not utf-8")

    odd = World(id="world-token-odd")
    odd.enable_authority_mode("\ud800 odd token")
    odd.add_space(Space(id="ok"), authority_token="\ud800 odd token")
    assert odd.get_space("ok") is not None
