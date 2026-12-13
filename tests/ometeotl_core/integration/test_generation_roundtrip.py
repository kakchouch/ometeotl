"""Integration tests: the generation roundtrip, closed end to end.

The chain under test, with every link asserted in full rather than sampled::

    context -> ContextualGenerationPipeline (validated, registered) -> World
      -> JSON / YAML text -> world_from_* -> the same World
      -> to_llm_view() -> JSON text -> parse_serialized_payload -> the same view

plus the language-model path (``LLMGenerationAdapter`` with a deterministic fake
text generator: no provider, no network) and the hostile or failing inputs the
same chain has to survive: a response that tries to steer the pipeline, an
unsafe response, a response yielding an invalid object, a tampered export.

Perceptions are generated through the pipeline too, but they are not world
objects: ``Perception`` is not a ``ModelObject``, the registry cannot hold it and
the world export does not carry it. They roundtrip through their own
``to_dict`` / ``from_dict`` and their own LLM view.

Every test builds its own world with ``build_generated_world`` (see
``_generated_world.py``): nothing mutable is shared between tests.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest

from ometeotl_core.generation import ContextualGenerationPipeline, LLMGenerationAdapter
from ometeotl_core.io import (
    actor_to_llm_view,
    world_from_json,
    world_from_mapping,
    world_from_yaml,
    world_to_json,
    world_to_llm_view,
    world_to_mapping,
    world_to_yaml,
)
from ometeotl_core.io.llm_export import EPISTEMIC_DISTINCTIONS
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.perception import Perception
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    MAX_PAYLOAD_DEPTH,
    UnsafePayloadError,
    ValidationException,
    parse_serialized_payload,
)
from tests.ometeotl_core._artifact_utils import write_json_artifact, write_text_artifact
from tests.ometeotl_core.integration._generated_world import (
    EFFECTIVE_MODES,
    EXPECTED_TYPES,
    VALIDATORS,
    WORLD_ID,
    action_context,
    build_generated_world,
    goal_context,
    perception_context,
    validated,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _registry_types(world: World) -> dict[str, str]:
    """Map each registered id to the class name of its object."""
    return {
        object_id: type(world.model_registry.get(object_id)).__name__
        for object_id in world.model_registry.all_ids()
    }


def _export_texts(world: World) -> tuple[str, str]:
    """The JSON and YAML exports of *world*: what 'unchanged' is measured on."""
    return world_to_json(world), world_to_yaml(world)


def _through_text(value: Any) -> Any:
    """Serialize *value* as a model would receive it, then parse it back."""
    text = json.dumps(value, sort_keys=True, allow_nan=False)
    parsed, parsed_format = parse_serialized_payload(text, "json")
    assert parsed_format == "json"
    return parsed


def _view_corpus(
    world: World, perceptions: Mapping[str, Perception]
) -> dict[str, dict[str, Any]]:
    """Every LLM view of a generated world: the world, its objects, perceptions."""
    views = {"world": world_to_llm_view(world)}
    for object_id in world.model_registry.all_ids():
        views[object_id] = world.model_registry.get(object_id).to_llm_view()
    for perception_id, perception in perceptions.items():
        views[perception_id] = perception.to_llm_view()
    return views


def _context_from_prompt(prompt: str) -> dict[str, Any]:
    """Read back the context JSON the adapter rendered into *prompt*."""
    _, marker, serialized = prompt.partition("Context: ")
    assert marker, "the prompt does not carry the context JSON"
    parsed, _ = parse_serialized_payload(serialized, "json")
    return parsed


def _text_generator_never_called(prompt: str) -> str:
    """A text generator for flows where the response is handed over directly."""
    raise AssertionError(f"the model must not be called, got a prompt: {prompt}")


def _yaml_mapping_parser(text: str) -> Mapping[str, Any]:
    """A response parser an integrator may plug in: YAML, through the guarded one."""
    parsed, _ = parse_serialized_payload(text, "yaml")
    if not isinstance(parsed, Mapping):
        raise ValueError("response must decode to a mapping")
    return parsed


def _scribble(node: Any) -> None:
    """Write into every container of a view, as a careless consumer might."""
    if isinstance(node, dict):
        for child in list(node.values()):
            _scribble(child)
        node["scribble"] = True
    elif isinstance(node, list):
        for child in list(node):
            _scribble(child)
        node.append("scribble")


# ---------------------------------------------------------------------------
# 1. Generation: validated, registered INTO the world
# ---------------------------------------------------------------------------


def test_chain_validates_and_registers():
    """Each generated object passed its requested validation, then entered the world."""
    generated = build_generated_world()
    world = generated.world

    assert _registry_types(world) == EXPECTED_TYPES
    assert sorted(space.id for space in world.space_object_graph.spaces.values()) == [
        "zone-north",
        "zone-south",
    ]
    assert "player-red" in world.space_object_graph.list_objects_in_space("zone-north")
    assert "player-blue" in world.space_object_graph.list_objects_in_space("zone-south")

    for object_id, result in generated.results.items():
        validation = result.validation
        assert validation is not None, object_id
        assert validation.valid, (object_id, validation.issues)
        assert validation.metadata["executed_validators"] == VALIDATORS
        assert validation.metadata["effective_stage_modes"] == EFFECTIVE_MODES
        assert "stage: validation" in result.diagnostics
        assert not any("failed validation" in item for item in result.diagnostics)
        assert result.repair_suggestions == []

    for object_id in EXPECTED_TYPES:
        result = generated.results.get(object_id)
        if result is None:  # actors and the resource come with the world context
            continue
        assert world.model_registry.get(object_id) is result.generated
        assert any(
            f"Registered generated {result.generated.object_type} '{object_id}'" in item
            for item in result.diagnostics
        )
        # The spatial stage was handed the world: it raised no "no world" warning.
        assert result.validation.warnings == [], object_id

    # Perceptions are validated by their own (epistemic) pipeline but are not
    # world objects: the registry holds ModelObjects only.
    assert sorted(generated.perceptions) == ["perception-blue-1", "perception-red-1"]
    for perception_id, result in generated.perception_results.items():
        assert isinstance(result.generated, Perception)
        assert result.validation is not None and result.validation.valid
        assert result.validation.metadata["executed_validators"] == ["epistemic"]
        assert not world.model_registry.exists(perception_id)
        assert perception_id not in world_to_json(world)


# ---------------------------------------------------------------------------
# 2. IO export and reimport: full fidelity, fixpoint, determinism
# ---------------------------------------------------------------------------


def test_json_roundtrip_is_exact():
    """JSON: reimport equals the original, the text is a fixpoint, export is stable."""
    generated = build_generated_world()
    world = generated.world
    json_text = world_to_json(world)

    assert world_to_json(world) == json_text  # F-1: the same text, twice
    assert json.loads(json_text) == world.to_dict()

    imported = world_from_json(json_text)
    assert imported.parsed_format == "json"
    assert imported.validation.valid is True
    assert imported.validation.errors == []
    restored = imported.world

    assert restored is not world
    assert restored.id == WORLD_ID
    assert restored.get_space("zone-north") is not None
    assert restored.get_space("zone-south") is not None
    assert restored.to_dict() == world.to_dict()
    assert world_to_json(restored) == json_text  # re-export is byte-identical
    assert _registry_types(restored) == EXPECTED_TYPES
    for object_id in EXPECTED_TYPES:
        original = world.model_registry.get(object_id)
        copy = restored.model_registry.get(object_id)
        assert copy is not original
        assert copy.to_dict() == original.to_dict(), object_id
    for space_id in ("zone-north", "zone-south"):
        assert restored.space_object_graph.list_objects_in_space(
            space_id
        ) == world.space_object_graph.list_objects_in_space(space_id)

    native = world_from_mapping(world_to_mapping(world))
    assert native.parsed_format == "native"
    assert native.world.to_dict() == world.to_dict()

    # The restored world owns its data: editing it leaves the original alone.
    snapshot = world.to_dict()
    restored.model_registry.get("goal-red-control").set_attribute("touched", True)
    assert world.to_dict() == snapshot

    write_text_artifact(
        layer="integration",
        name="generation_roundtrip_world",
        content=json_text,
        extension="json",
    )


def test_yaml_roundtrip_is_exact():
    """YAML: same guarantees, and JSON and YAML describe the very same world."""
    generated = build_generated_world()
    world = generated.world
    yaml_text = world_to_yaml(world)
    json_text = world_to_json(world)

    assert world_to_yaml(world) == yaml_text
    imported = world_from_yaml(yaml_text)
    assert imported.parsed_format == "yaml"
    assert imported.validation.valid is True
    restored = imported.world

    assert restored.to_dict() == world.to_dict()
    assert world_to_yaml(restored) == yaml_text
    assert _registry_types(restored) == EXPECTED_TYPES
    assert world_from_json(json_text).world.to_dict() == restored.to_dict()
    assert (
        parse_serialized_payload(yaml_text, "yaml")[0]
        == parse_serialized_payload(json_text, "json")[0]
    )
    assert world_to_json(restored) == json_text

    write_text_artifact(
        layer="integration",
        name="generation_roundtrip_world",
        content=yaml_text,
        extension="yaml",
    )


# ---------------------------------------------------------------------------
# 3. LLM views: serialize, parse, compare; reality and perception stay apart
# ---------------------------------------------------------------------------


def test_llm_views_survive_the_parser():
    """Each view equals itself once serialized and parsed, before and after reimport."""
    generated = build_generated_world()
    world = generated.world
    perceptions = generated.perceptions
    views = _view_corpus(world, perceptions)

    assert sorted(views) == sorted(
        ["world", *EXPECTED_TYPES, "perception-blue-1", "perception-red-1"]
    )
    for name, view in views.items():
        assert _through_text(view) == view, name
        # F-5: every view names the five epistemic distinctions.
        assert view["epistemic"]["distinctions"] == list(EPISTEMIC_DISTINCTIONS), name
    for object_id, class_name in EXPECTED_TYPES.items():
        assert views[object_id]["type"] == class_name.lower(), object_id
        assert views[object_id]["epistemic"]["status"] == "certain", object_id
    assert views["player-red"]["kind"] == "generic"
    assert views["world"]["type"] == "world"
    assert views["perception-red-1"]["type"] == "perception"

    world_view = views["world"]
    assert world_view["members"]["actors"] == ["player-blue", "player-red"]
    assert world_view["members"]["resources"] == ["supply-depot"]
    assert world_view["members_summary"]["total_actors"] == 2
    assert world_view["members_summary"]["total_resources"] == 1

    # Deterministic, down to the order of the keys.
    again = _view_corpus(world, perceptions)
    assert again == views
    assert json.dumps(again) == json.dumps(views)

    # No information lost by the export/import of the world and the perceptions.
    restored = world_from_json(world_to_json(world)).world
    restored_perceptions = {
        perception_id: Perception.from_dict(_through_text(perception.to_dict()))
        for perception_id, perception in perceptions.items()
    }
    restored_views = _view_corpus(restored, restored_perceptions)
    assert restored_views == views
    assert json.dumps(restored_views) == json.dumps(views)

    write_json_artifact(
        layer="integration", name="generation_roundtrip_llm_views", payload=views
    )


def test_views_never_alias_the_world():
    """A consumer writing into a view cannot change the world or a perception."""
    generated = build_generated_world()
    world = generated.world
    texts = _export_texts(world)
    perception_dicts = {
        perception_id: perception.to_dict()
        for perception_id, perception in generated.perceptions.items()
    }

    for view in _view_corpus(world, generated.perceptions).values():
        _scribble(view)

    assert _export_texts(world) == texts
    assert {
        perception_id: perception.to_dict()
        for perception_id, perception in generated.perceptions.items()
    } == perception_dicts


def test_perception_view_keeps_p5():
    """The perception view carries what was perceived, with its status, and no more."""
    generated = build_generated_world()
    world = generated.world
    red = generated.perceptions["perception-red-1"]
    blue = generated.perceptions["perception-blue-1"]
    red_view = _through_text(red.to_llm_view())
    blue_view = _through_text(blue.to_llm_view())

    assert red_view["epistemic"]["has_perception"] is True
    assert red_view["epistemic"]["status"] == "mixed"
    assert red_view["reality"] == {
        "id": "perception-red-1",
        "actor_id": "player-red",
        "source_id": WORLD_ID,
        "timestamp": 1,
    }
    perceived = red_view["perception"]
    assert {
        space_id: entry["epistemic_status"]
        for space_id, entry in perceived["perceived_spaces"].items()
    } == {"zone-north": "certain", "zone-south": "believed"}
    assert [
        (
            m["membership"]["object_id"],
            m["membership"]["space_id"],
            m["epistemic_status"],
        )
        for m in perceived["perceived_memberships"]
    ] == [("player-red", "zone-north", "certain")]
    assert red_view["epistemic_statuses"] == {
        "believed": [{"kind": "space", "id": "zone-south"}],
        "certain": [
            {"kind": "space", "id": "zone-north"},
            {"kind": "membership", "object_id": "player-red", "space_id": "zone-north"},
        ],
    }

    # Reality did not leak: the world holds blue's placement and blue's zone is
    # perceived by red, but red never perceived blue there.
    assert "player-blue" in world.space_object_graph.list_objects_in_space("zone-south")
    assert "player-blue" not in json.dumps(red_view)
    assert "player-red" not in json.dumps(blue_view)
    assert "zone-north" not in json.dumps(blue_view)
    assert sorted(blue_view["perception"]["perceived_spaces"]) == ["zone-south"]

    # Reality and perception are separate blocks, joined only on request.
    red_actor = world.model_registry.get("player-red")
    assert isinstance(red_actor, Actor)
    bare = red_actor.to_llm_view()
    assert bare["perception"] is None
    assert bare["epistemic"]["has_perception"] is False
    assert world_to_llm_view(world)["perception"] is None
    attached = actor_to_llm_view(red_actor, perception=red)
    assert attached["perception"] == red.to_llm_view()
    assert attached["epistemic"]["status"] == "mixed"
    assert attached["epistemic"]["has_perception"] is True
    assert attached["reality"] == bare["reality"]


def test_perception_text_roundtrip():
    """A perception, not being a world object, roundtrips through its own text."""
    generated = build_generated_world()
    for perception in generated.perceptions.values():
        parsed = _through_text(perception.to_dict())
        restored = Perception.from_dict(parsed)

        assert restored.to_dict() == perception.to_dict()
        assert restored.to_llm_view() == perception.to_llm_view()
        assert _through_text(restored.to_dict()) == parsed


# ---------------------------------------------------------------------------
# 4. The language-model path: prompt -> fake model -> refined object -> export
# ---------------------------------------------------------------------------


def test_hybrid_refines_a_goal():
    """generate_hybrid: a model shown the world view refines a goal that roundtrips."""
    generated = build_generated_world()
    world = generated.world
    shown_to_model = world_to_llm_view(world)
    prompts: list[str] = []

    def fake_model(prompt: str) -> str:
        prompts.append(prompt)
        metadata = _context_from_prompt(prompt)["metadata"]
        rivals = [
            actor_id
            for actor_id in shown_to_model["members"]["actors"]
            if actor_id != metadata["actor_id"]
        ]
        return json.dumps(
            {
                "label": "Reach the south",
                "attributes": {"rivals": rivals},
                "metadata": {
                    **metadata,
                    "priority": 0.9,
                    "target_condition": {
                        **metadata["target_condition"],
                        "hold_turns": 3,
                    },
                },
            }
        )

    base_metadata = {
        "actor_id": "player-blue",
        "kind": "intermediate",
        "priority": 0.5,
        "target_condition": {"control": "zone-south"},
    }
    result = generated.pipeline.generate_hybrid(
        goal_context("goal-blue-reach", "player-blue", "zone-south").copy_with(
            metadata=dict(base_metadata)
        ),
        llm_adapter=LLMGenerationAdapter(text_generator=fake_model),
        world=world,
    )

    assert len(prompts) == 1
    assert _context_from_prompt(prompts[0]) == {
        "kind": "goal",
        "id": "goal-blue-reach",
        "attributes": {},
        "relations": {},
        "state": {},
        "context": {},
        "metadata": base_metadata,
    }
    assert result.diagnostics[:4] == [
        "stage: text_generation",
        "stage: parsing",
        "stage: instantiation (create)",
        "stage: validation",
    ]
    assert result.validation is not None and result.validation.valid
    goal = world.model_registry.get("goal-blue-reach")
    assert goal is result.generated
    assert goal.priority == 0.9
    assert goal.target_condition == {"control": "zone-south", "hold_turns": 3}
    assert goal.attributes["rivals"] == ["player-red"]
    assert goal.attributes["label"] == "Reach the south"

    json_text, yaml_text = _export_texts(world)
    for restored in (
        world_from_json(json_text).world,
        world_from_yaml(yaml_text).world,
    ):
        assert restored.to_dict() == world.to_dict()
        refined = restored.model_registry.get("goal-blue-reach")
        assert type(refined) is type(goal)
        assert refined.priority == 0.9
        assert refined.target_condition == {"control": "zone-south", "hold_turns": 3}
        assert refined.attributes["rivals"] == ["player-red"]
        assert refined.attributes["label"] == "Reach the south"
    assert world_to_json(world_from_json(json_text).world) == json_text

    write_json_artifact(
        layer="integration",
        name="generation_roundtrip_hybrid",
        payload={
            "prompt": prompts[0],
            "diagnostics": result.diagnostics,
            "goal": goal.to_dict(),
            "goal_llm_view": _through_text(goal.to_llm_view()),
        },
    )


def test_text_response_updates_an_actor():
    """generate_from_text_response: a wrapped JSON response updates an actor."""
    generated = build_generated_world()
    world = generated.world
    red = world.model_registry.get("player-red")
    red_view = red.to_llm_view()
    others_before = {
        object_id: world.model_registry.get(object_id).to_dict()
        for object_id in world.model_registry.all_ids()
        if object_id != "player-red"
    }
    attributes_before = dict(red.attributes)
    raw_response = (
        "Here is the refinement:\n```json\n"
        + json.dumps(
            {
                "label": f"{red.attributes['label']} (advisor)",
                "attributes": {"stance": "defensive", "was_kind": red_view["kind"]},
                "state": {"morale": 0.5},
            }
        )
        + "\n```"
    )

    result = generated.pipeline.generate_from_text_response(
        validated(kind="actor", id="player-red", operation="partial_update"),
        raw_response=raw_response,
        llm_adapter=LLMGenerationAdapter(text_generator=_text_generator_never_called),
        world=world,
    )

    assert result.validation is not None and result.validation.valid
    assert result.generated is red
    assert red.attributes["stance"] == "defensive"
    assert red.attributes["was_kind"] == "generic"
    assert red.attributes["label"] == "Player Red (advisor)"
    assert red.state == {"morale": 0.5}
    # An update merges: what the response did not mention is untouched.
    for key, value in attributes_before.items():
        if key != "label":
            assert red.attributes[key] == value
    assert {
        object_id: world.model_registry.get(object_id).to_dict()
        for object_id in others_before
    } == others_before

    restored = world_from_json(world_to_json(world)).world
    assert restored.to_dict() == world.to_dict()
    restored_red = restored.model_registry.get("player-red")
    assert restored_red.attributes["stance"] == "defensive"
    assert restored_red.attributes["label"] == "Player Red (advisor)"
    assert restored_red.state == {"morale": 0.5}
    assert world_to_yaml(world_from_yaml(world_to_yaml(world)).world) == world_to_yaml(
        world
    )

    write_json_artifact(
        layer="integration",
        name="generation_roundtrip_text_update",
        payload={
            "diagnostics": result.diagnostics,
            "actor": red.to_dict(),
            "actor_llm_view": _through_text(red.to_llm_view()),
        },
    )


# ---------------------------------------------------------------------------
# 5. Hostile and failing paths along the same chain
# ---------------------------------------------------------------------------


def test_response_cannot_steer_pipeline():
    """Control keys in a response are dropped and reported; nothing else changes."""
    generated = build_generated_world()
    world = generated.world
    before = _export_texts(world)
    red_before = world.model_registry.get("player-red").to_dict()

    def steering_model(prompt: str) -> str:
        del prompt
        return json.dumps(
            {
                "label": "Scout, refined",
                "attributes": {"role": "scout"},
                "operation": "partial_update",
                "target_id": "player-red",
                "validate": False,
                "validation_mode": "warn_only",
                "registration_policy": "none",
                "stage_modes": {"structural": "warn_only"},
            }
        )

    result = generated.pipeline.generate_hybrid(
        validated(
            kind="actor",
            id="scout-1",
            label="Scout",
            registration_policy="require",
        ),
        llm_adapter=LLMGenerationAdapter(text_generator=steering_model),
        world=world,
    )

    assert (
        "Ignored LLM override(s) for pipeline control field(s): operation, "
        "registration_policy, stage_modes, target_id, validate, validation_mode"
    ) in result.diagnostics
    # The content was taken; the control fields were not.
    assert result.generated.id == "scout-1"
    assert result.generated.attributes["role"] == "scout"
    assert result.generated.attributes["label"] == "Scout, refined"
    assert "stage: instantiation (create)" in result.diagnostics
    assert result.validation is not None and result.validation.valid
    assert result.validation.policy_mode == "strict"
    assert result.validation.metadata["effective_stage_modes"] == EFFECTIVE_MODES
    assert world.model_registry.get("scout-1") is result.generated
    assert world.model_registry.get("player-red").to_dict() == red_before

    world.unregister_object("scout-1")
    assert _export_texts(world) == before

    write_json_artifact(
        layer="integration",
        name="generation_roundtrip_steering",
        payload={
            "diagnostics": result.diagnostics,
            "scout": result.generated.to_dict(),
        },
    )


_UNSAFE_RESPONSES: dict[str, tuple[str, Any]] = {
    "nan": ('{"label": "Hostile", "attributes": {"power": NaN}}', None),
    "inf": ('{"label": "Hostile", "attributes": {"power": 1e400}}', None),
    "deep": (
        '{"label": "Hostile", "attributes": '
        + '{"a": ' * (MAX_PAYLOAD_DEPTH + 20)
        + "1"
        + "}" * (MAX_PAYLOAD_DEPTH + 20)
        + "}",
        None,
    ),
    # Deep enough to exhaust the interpreter's stack while it is parsed.
    "huge": (
        '{"label": "Hostile", "attributes": '
        + '{"a": ' * 100_000
        + "1"
        + "}" * 100_000
        + "}",
        None,
    ),
    "alias": ("label: Hostile\nattributes: &a\n  again: *a\n", _yaml_mapping_parser),
}


@pytest.mark.parametrize("case", sorted(_UNSAFE_RESPONSES))
def test_unsafe_response_falls_back(case):
    """An unsafe response is refused with a diagnostic; the base context is built."""
    raw_response, parser = _UNSAFE_RESPONSES[case]
    generated = build_generated_world()
    world = generated.world
    before = _export_texts(world)
    base = validated(
        kind="actor", id="scout-2", label="Base scout", registration_policy="require"
    )

    result = generated.pipeline.generate_from_text_response(
        base,
        raw_response=raw_response,
        llm_adapter=LLMGenerationAdapter(
            text_generator=_text_generator_never_called, response_parser=parser
        ),
        world=world,
    )

    assert any(
        "LLM refinement parsing failed; falling back to base context" in item
        for item in result.diagnostics
    )
    # Exactly what the deterministic pipeline builds from the base context.
    expected = ContextualGenerationPipeline().generate(
        base.copy_with(registration_policy="none")
    )
    assert result.generated.to_dict() == expected.generated.to_dict()
    assert "Hostile" not in json.dumps(result.generated.to_dict())
    assert result.validation is not None and result.validation.valid

    assert world.model_registry.get("scout-2") is result.generated
    world.unregister_object("scout-2")
    assert _export_texts(world) == before

    write_json_artifact(
        layer="integration",
        name=f"generation_roundtrip_unsafe_{case}",
        payload={"case": case, "diagnostics": result.diagnostics},
    )


@pytest.mark.parametrize("case", sorted(_UNSAFE_RESPONSES))
def test_unsafe_response_raises_strict(case):
    """With the fallback off, an unsafe response raises UnsafePayloadError."""
    raw_response, parser = _UNSAFE_RESPONSES[case]
    generated = build_generated_world()
    world = generated.world
    before = _export_texts(world)

    def hostile_model(prompt: str) -> str:
        del prompt
        return raw_response

    with pytest.raises(UnsafePayloadError):
        generated.pipeline.generate_hybrid(
            validated(
                kind="actor",
                id="scout-3",
                label="Base scout",
                registration_policy="require",
            ),
            llm_adapter=LLMGenerationAdapter(
                text_generator=hostile_model, response_parser=parser
            ),
            fallback_to_base=False,
            world=world,
        )

    assert not world.model_registry.exists("scout-3")
    assert _export_texts(world) == before


_INVALID_ACTIONS = {
    "ghost": ("zone-atlantis", "SPATIAL-UNKNOWN-SPACE"),
    "absent": ("zone-south", "SPATIAL-ACTOR-NOT-IN-SPACE"),
}


@pytest.mark.parametrize("case", sorted(_INVALID_ACTIONS))
def test_invalid_object_commits_nothing(case):
    """A response yielding an object that fails validation changes nothing."""
    space_id, expected_code = _INVALID_ACTIONS[case]
    generated = build_generated_world()
    world = generated.world
    before = _export_texts(world)

    def model(prompt: str) -> str:
        metadata = _context_from_prompt(prompt)["metadata"]
        return json.dumps(
            {"label": "Flank", "metadata": {**metadata, "space_id": space_id}}
        )

    result = generated.pipeline.generate_hybrid(
        action_context("action-red-flank", "player-red", "zone-north", "move"),
        llm_adapter=LLMGenerationAdapter(text_generator=model),
        world=world,
    )

    assert not any("falling back" in item for item in result.diagnostics)
    assert result.generated.space_id == space_id  # the response was applied
    assert result.validation is not None
    assert result.validation.valid is False
    assert [issue.code for issue in result.validation.errors] == [expected_code]
    assert len(result.repair_suggestions) == 1
    assert expected_code in result.repair_suggestions[0]
    assert any(
        "Nothing was committed for 'action-red-flank'" in item
        for item in result.diagnostics
    )
    assert not world.model_registry.exists("action-red-flank")
    assert _export_texts(world) == before

    write_json_artifact(
        layer="integration",
        name=f"generation_roundtrip_invalid_{case}",
        payload={
            "diagnostics": result.diagnostics,
            "repair_suggestions": result.repair_suggestions,
            "validation": result.validation.summary,
        },
    )


def _ghost_space(payload: dict[str, Any]) -> None:
    """A placement pointing to a space the world does not have."""
    payload["space_object_graph"]["object_memberships"][0]["space_id"] = "zone-ghost"


def _rekeyed_registry(payload: dict[str, Any]) -> None:
    """A registry entry filed under another id than its own."""
    objects = payload["model_registry"]["objects"]
    objects["goal-imposter"] = objects.pop("goal-red-control")


def _tampered_json(mutate: Any) -> Any:
    def build(world_text: str) -> str:
        payload = json.loads(world_text)
        mutate(payload)
        return json.dumps(payload)

    return build


def _nan_priority(world_text: str) -> str:
    """A NaN written straight into the text, which json.dumps would never emit."""
    assert '"priority": 1.0' in world_text
    return world_text.replace('"priority": 1.0', '"priority": NaN')


def _yaml_alias(world_text: str) -> str:
    """A self-referencing YAML document in place of the export."""
    del world_text
    return "id: world-x\nattributes: &a\n  again: *a\n"


_TAMPERED_EXPORTS = {
    "ghost": (_tampered_json(_ghost_space), world_from_json, ValidationException),
    "rekey": (_tampered_json(_rekeyed_registry), world_from_json, ValidationException),
    "nan": (_nan_priority, world_from_json, UnsafePayloadError),
    "alias": (_yaml_alias, world_from_yaml, UnsafePayloadError),
}


@pytest.mark.parametrize("case", sorted(_TAMPERED_EXPORTS))
def test_tampered_export_is_refused(case):
    """A tampered export is refused with the importer's documented failure."""
    tamper, load, expected = _TAMPERED_EXPORTS[case]
    world = build_generated_world().world
    tampered = tamper(world_to_json(world))

    # The reconstruction failure is raised even with raise_on_error=False: there
    # is no world to return.
    with pytest.raises(expected) as caught:
        load(tampered, raise_on_error=False)

    outcome: dict[str, Any] = {"case": case, "raised": type(caught.value).__name__}
    if expected is ValidationException:
        codes = [issue.code for issue in caught.value.result.issues]
        assert codes == ["IO-RECONSTRUCTION-FAILED"]
        outcome["codes"] = codes
    else:
        assert "non-finite" in str(caught.value) or "self-referencing" in str(
            caught.value
        )
    write_json_artifact(
        layer="integration", name=f"generation_roundtrip_tamper_{case}", payload=outcome
    )


# ---------------------------------------------------------------------------
# 6. Defects this chain exposed (fixed, except the strict xfail: a schema decision)
# ---------------------------------------------------------------------------


def test_world_view_lists_sub_spaces():
    """The world view reports the sub-spaces the world holds, and who is where.

    It used to list registry members only: a world with two sub-spaces
    reported ``total_spaces == 0`` and no placement at all.
    """
    world = build_generated_world().world
    view = world_to_llm_view(world)

    assert view["members"]["spaces"] == ["zone-north", "zone-south"]
    assert view["members_summary"]["total_spaces"] == 2
    placed = {(item["object_id"], item["space_id"]) for item in view["placements"]}
    expected = {
        (membership.object_id, membership.space_id)
        for membership in world.space_object_graph.object_memberships
    }
    assert placed == expected and expected
    assert view["members_summary"]["total_placements"] == len(expected)
    reread, _ = parse_serialized_payload(json.dumps(view), "json")
    assert reread == view


@pytest.mark.xfail(
    strict=True,
    reason=(
        "goal_view, strategy_view and the generic view (actions) only read the "
        "attributes/state/relations maps: the typed fields (actor_id, "
        "target_condition, goal_id, space_id, action_type...) are in to_dict() "
        "but not in the LLM view. What the view shows for them is a schema "
        "decision."
    ),
)
@pytest.mark.parametrize(
    ("object_id", "typed_values"),
    [
        ("goal-red-control", ["player-red", "zone-north"]),
        ("strategy-red-advance", ["player-red", "goal-red-control"]),
        ("action-red-advance", ["player-red", "zone-north", "move"]),
    ],
    ids=["goal", "strategy", "action"],
)
def test_view_carries_typed_fields(object_id, typed_values):
    """An object's LLM view tells a model whose it is and what it targets."""
    world = build_generated_world().world
    view_text = json.dumps(world.model_registry.get(object_id).to_llm_view())

    for value in typed_values:
        assert value in view_text


def test_require_policy_not_ignored():
    """'require' on a perception, which no registry can hold, must not pass silently.

    It used to return success with nothing registered and no diagnostic.
    The refusal comes before anything is built, so the world is unchanged.
    """
    generated = build_generated_world()
    before = world_to_json(generated.world)

    with pytest.raises(ValueError, match="'require' cannot be honoured"):
        generated.perception_pipeline.generate(
            perception_context(
                "perception-red-2",
                "player-red",
                {"zone-north": "certain"},
                [],
            ).copy_with(registration_policy="require"),
            world=generated.world,
        )
    assert world_to_json(generated.world) == before


def test_if_available_policy_reports_an_unregistrable_kind():
    """'if_available' on a perception succeeds, and says nothing was registered."""
    generated = build_generated_world()
    result = generated.perception_pipeline.generate(
        perception_context(
            "perception-red-3", "player-red", {"zone-north": "certain"}, []
        ).copy_with(registration_policy="if_available"),
        world=generated.world,
    )
    assert any(
        "Skipped registration for perception 'perception-red-3'" in line
        for line in result.diagnostics
    )
    assert generated.world.model_registry.get("perception-red-3") is None


def test_equal_model_objects_compare_equal():
    """Two actors holding the same data are equal.

    The mutation guard (a bound method of its own instance) used to take part
    in ``__eq__``: ``Actor(id='a') == Actor(id='a')`` was False.
    """
    assert Actor(id="actor-eq") == Actor(id="actor-eq")
    assert Actor(id="actor-eq") != Actor(id="actor-other")


def test_restored_world_equals_the_original():
    """A JSON or YAML round trip gives back an equal world, authority mode or not.

    Registries compared by identity and the authority token made two worlds
    with the same content unequal.
    """
    world = build_generated_world().world
    from_json = world_from_json(world_to_json(world)).world
    from_yaml = world_from_yaml(world_to_yaml(world)).world

    assert from_json == world and from_yaml == world
    assert world.model_registry.get("goal-red-control") == from_json.model_registry.get(
        "goal-red-control"
    )
    world.enable_authority_mode("token-for-equality")
    assert from_json == world

    from_json.model_registry.unregister("goal-red-control")
    assert from_json != world
