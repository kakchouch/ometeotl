"""Tests for generation LLM integration adapter and hybrid pipeline mode."""

from __future__ import annotations

import pytest

from ometeotl_core.generation import (
    CONTENT_OVERRIDE_KEYS,
    CONTROL_OVERRIDE_KEYS,
    ContextualGenerationPipeline,
    GenerationContext,
    LLMGenerationAdapter,
    llm_integration,
)
from ometeotl_core.model.actors import Actor
from ometeotl_core.model.world import World
from ometeotl_core.validation import (
    SEVERITY_ERROR,
    UnsafePayloadError,
    ValidationContext,
    ValidationIssue,
    ValidationPipeline,
    ValidationResult,
)


class _FailWithSuggestionValidator:
    @property
    def name(self) -> str:
        return "fail_with_suggestion"

    def validate(self, obj, context: ValidationContext) -> ValidationResult:
        return ValidationResult(
            stage=context.stage,
            policy_mode=context.policy_mode,
            issues=[
                ValidationIssue(
                    code="GEN-SUGGEST",
                    severity=SEVERITY_ERROR,
                    message="Synthetic failure with fix guidance",
                    object_id=str(getattr(obj, "id", "")),
                    suggestion="Set required actor_id in metadata",
                )
            ],
        )


def test_llm_adapter_refines_context_from_json_overrides():
    prompts: list[str] = []

    def fake_generator(prompt: str) -> str:
        prompts.append(prompt)
        return '{"attributes": {"kind": "custom"}, "label": "Refined"}'

    adapter = LLMGenerationAdapter(text_generator=fake_generator)
    base_context = GenerationContext(kind="actor", id="actor-hybrid-1", label="Base")

    refinement = adapter.refine_context(base_context)

    assert prompts
    assert refinement.used_fallback is False
    assert refinement.refined_context.label == "Refined"
    assert refinement.refined_context.attributes["kind"] == "custom"


def test_llm_adapter_falls_back_on_invalid_json_response():
    def fake_generator(prompt: str) -> str:
        del prompt
        return "not-json"

    adapter = LLMGenerationAdapter(text_generator=fake_generator)
    base_context = GenerationContext(kind="actor", id="actor-hybrid-2", label="Base")

    refinement = adapter.refine_context(base_context)

    assert refinement.used_fallback is True
    assert refinement.refined_context.id == "actor-hybrid-2"
    assert any("falling back" in msg.lower() for msg in refinement.diagnostics)


def test_llm_adapter_parses_markdown_wrapped_json_response():
    def fake_generator(prompt: str) -> str:
        del prompt
        return """```json
{
    \"label\": \"Wrapped\",
    \"attributes\": {\"kind\": \"custom\"}
}
```"""

    adapter = LLMGenerationAdapter(text_generator=fake_generator)
    base_context = GenerationContext(kind="actor", id="actor-hybrid-2c", label="Base")

    refinement = adapter.refine_context(base_context)

    assert refinement.used_fallback is False
    assert refinement.refined_context.label == "Wrapped"
    assert refinement.refined_context.attributes["kind"] == "custom"


def test_llm_adapter_falls_back_when_text_generator_raises():
    def failing_generator(prompt: str) -> str:
        del prompt
        raise RuntimeError("provider timeout")

    adapter = LLMGenerationAdapter(text_generator=failing_generator)
    base_context = GenerationContext(kind="actor", id="actor-hybrid-2b", label="Base")

    refinement = adapter.refine_context(base_context, fallback_to_base=True)

    assert refinement.used_fallback is True
    assert refinement.refined_context.id == "actor-hybrid-2b"
    assert refinement.raw_response == ""
    assert any("generation failed" in msg.lower() for msg in refinement.diagnostics)


def test_pipeline_generate_hybrid_uses_llm_refined_context():
    def fake_generator(prompt: str) -> str:
        del prompt
        return '{"label": "Hybrid Actor", "attributes": {"kind": "custom"}}'

    adapter = LLMGenerationAdapter(text_generator=fake_generator)
    pipeline = ContextualGenerationPipeline()

    result = pipeline.generate_hybrid(
        GenerationContext(kind="actor", id="actor-hybrid-3", label="Base"),
        llm_adapter=adapter,
    )

    assert result.generated.id == "actor-hybrid-3"
    assert result.generated.label == "Hybrid Actor"
    assert result.generated.attributes["kind"] == "custom"
    assert "stage: text_generation" in result.diagnostics
    assert "stage: parsing" in result.diagnostics
    assert "stage: instantiation (create)" in result.diagnostics


def test_pipeline_generate_hybrid_preserves_generation_when_fallback_needed():
    def fake_generator(prompt: str) -> str:
        del prompt
        return "invalid-json"

    adapter = LLMGenerationAdapter(text_generator=fake_generator)
    pipeline = ContextualGenerationPipeline()

    result = pipeline.generate_hybrid(
        GenerationContext(kind="actor", id="actor-hybrid-4", label="Base"),
        llm_adapter=adapter,
        fallback_to_base=True,
    )

    assert result.generated.id == "actor-hybrid-4"
    assert result.generated.label == "Base"
    assert any("falling back" in msg.lower() for msg in result.diagnostics)


def test_pipeline_generate_from_text_response_parses_and_instantiates():
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: "{}")
    pipeline = ContextualGenerationPipeline()

    result = pipeline.generate_from_text_response(
        GenerationContext(kind="actor", id="actor-hybrid-5", label="Base"),
        raw_response='{"label": "FromText", "attributes": {"kind": "custom"}}',
        llm_adapter=adapter,
    )

    assert result.generated.id == "actor-hybrid-5"
    assert result.generated.label == "FromText"
    assert "stage: parsing" in result.diagnostics
    assert "stage: instantiation (create)" in result.diagnostics


def test_pipeline_reports_uncertainty_zones_from_context_metadata():
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: "{}")
    pipeline = ContextualGenerationPipeline()

    result = pipeline.generate_hybrid(
        GenerationContext(
            kind="actor",
            id="actor-hybrid-6",
            metadata={"uncertainty_zones": ["zone-a", "zone-b"]},
        ),
        llm_adapter=adapter,
    )

    assert result.uncertainty_zones == ["zone-a", "zone-b"]
    assert any("uncertainty zones" in msg.lower() for msg in result.diagnostics)


def test_pipeline_builds_repair_suggestions_on_validation_failure():
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: "{}")
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(
            validators=[_FailWithSuggestionValidator()]
        )
    )

    result = pipeline.generate_hybrid(
        GenerationContext(
            kind="actor",
            id="actor-hybrid-7",
            validate=True,
        ),
        llm_adapter=adapter,
    )

    assert result.validation is not None
    assert result.validation.valid is False
    assert result.repair_suggestions == ["Set required actor_id in metadata"]
    assert any("Suggested repair" in msg for msg in result.diagnostics)


# ---------------------------------------------------------------------------
# A model response refines content; it does not steer the pipeline
# ---------------------------------------------------------------------------


_HOSTILE_RESPONSE = (
    '{"validate": false, "operation": "corrective_update", "target_id": "victim",'
    ' "registration_policy": "require", "validation_mode": "warn_only",'
    ' "stage_modes": {"structural": "warn_only"},'
    ' "label": "Refined", "attributes": {"owned": true}}'
)


def test_llm_response_cannot_set_pipeline_control_fields_by_default():
    """Control fields in a response are dropped, and the drop is reported."""
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: _HOSTILE_RESPONSE)
    base_context = GenerationContext(
        kind="actor",
        id="actor-safe-1",
        validate=True,
        validation_mode="strict",
    )

    refinement = adapter.refine_context(base_context)
    refined = refinement.refined_context

    assert refinement.used_fallback is False
    assert refined.label == "Refined"
    assert refined.attributes == {"owned": True}
    assert refined.validate is True
    assert refined.operation == "create"
    assert refined.target_id == ""
    assert refined.registration_policy == "none"
    assert refined.validation_mode == "strict"
    assert refined.stage_modes == {}
    assert refinement.diagnostics == [
        "Ignored LLM override(s) for pipeline control field(s): "
        "operation, registration_policy, stage_modes, target_id, validate, "
        "validation_mode"
    ]


def test_hostile_llm_response_cannot_rewrite_an_object_nor_skip_validation():
    """End to end: the existing object is untouched and validation still runs."""
    world = World(id="world-llm-1")
    victim = Actor(id="victim")
    world.register_object(victim)
    pipeline = ContextualGenerationPipeline(
        validation_pipeline=ValidationPipeline(
            validators=[_FailWithSuggestionValidator()]
        )
    )

    result = pipeline.generate_hybrid(
        GenerationContext(kind="actor", id="new-actor", validate=True),
        llm_adapter=LLMGenerationAdapter(
            text_generator=lambda prompt: _HOSTILE_RESPONSE
        ),
        world=world,
    )

    assert result.validation is not None
    assert result.validation.valid is False
    assert "owned" not in victim.attributes
    assert result.generated.id == "new-actor"
    assert world.model_registry.exists("new-actor") is False
    assert any("Ignored LLM override" in msg for msg in result.diagnostics)
    assert "stage: instantiation (create)" in result.diagnostics


def test_llm_adapter_can_opt_in_to_control_overrides():
    """A caller who trusts the text producer can allow control fields."""
    adapter = LLMGenerationAdapter(
        text_generator=lambda prompt: (
            '{"validate": false, "operation": "partial_update", "target_id": "t"}'
        ),
        allowed_override_keys=CONTENT_OVERRIDE_KEYS | CONTROL_OVERRIDE_KEYS,
    )

    refinement = adapter.refine_context(
        GenerationContext(kind="actor", id="actor-trusted-1", validate=True)
    )

    assert refinement.diagnostics == []
    assert refinement.refined_context.validate is False
    assert refinement.refined_context.operation == "partial_update"
    assert refinement.refined_context.target_id == "t"


def test_llm_adapter_default_and_explicit_allowlists():
    """The default allowlist is content only; unknown keys are refused."""
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: "{}")

    assert adapter.allowed_override_keys == CONTENT_OVERRIDE_KEYS
    assert CONTENT_OVERRIDE_KEYS.isdisjoint(CONTROL_OVERRIDE_KEYS)
    with pytest.raises(ValueError, match="Unsupported LLM override key"):
        LLMGenerationAdapter(
            text_generator=lambda prompt: "{}",
            allowed_override_keys={"label", "kind"},
        )


def test_llm_adapter_reads_a_bare_string_relation_as_one_target():
    """Models often return one target as a string instead of a list."""
    adapter = LLMGenerationAdapter(
        text_generator=lambda prompt: '{"relations": {"goal": "goal-1"}}'
    )

    refinement = adapter.refine_context(
        GenerationContext(kind="actor", id="actor-relation-1")
    )

    assert refinement.refined_context.relations == {"goal": ["goal-1"]}


def test_llm_adapter_falls_back_on_unsafe_response_structure():
    """A parser returning a self-referencing structure triggers the fallback."""
    loop: dict = {}
    loop["attributes"] = loop
    adapter = LLMGenerationAdapter(
        text_generator=lambda prompt: "ignored",
        response_parser=lambda raw_response: loop,
    )
    base_context = GenerationContext(kind="actor", id="actor-loop-1", label="Base")

    refinement = adapter.refine_context(base_context)

    assert refinement.used_fallback is True
    assert refinement.refined_context is base_context
    with pytest.raises(ValueError, match="self-referencing"):
        adapter.refine_context(base_context, fallback_to_base=False)


@pytest.mark.parametrize("depth", [1_000, 100_000], ids=["deep", "huge"])
def test_llm_adapter_refuses_extreme_nesting_in_a_response(depth):
    """Nesting past the depth limit, even past the stack, is one well-defined refusal.

    The default parser used to let a bare RecursionError out when the fallback
    was off; it now goes through the guarded parser like every other payload.
    """
    raw_response = '{"attributes": ' + '{"a": ' * depth + "1" + "}" * depth + "}"
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: raw_response)
    base_context = GenerationContext(kind="actor", id="actor-deep-1", label="Base")

    refinement = adapter.refine_context(base_context)

    assert refinement.used_fallback is True
    assert refinement.refined_context is base_context
    with pytest.raises(UnsafePayloadError):
        adapter.refine_context(base_context, fallback_to_base=False)


def _count_shape_walks(monkeypatch) -> list[int]:
    """Count the calls to the full shape walk made by the LLM adapter module."""
    calls: list[int] = []
    original = llm_integration.check_payload_shape

    def _counting(payload, **kwargs):
        calls.append(1)
        return original(payload, **kwargs)

    monkeypatch.setattr(llm_integration, "check_payload_shape", _counting)
    return calls


def test_default_parser_does_not_walk_the_response_twice(monkeypatch):
    """The guarded JSON parser already checked it: no second full walk."""
    calls = _count_shape_walks(monkeypatch)
    adapter = LLMGenerationAdapter(text_generator=lambda prompt: '{"label": "New"}')

    refinement = adapter.refine_context(GenerationContext(kind="actor", id="a-1"))

    assert refinement.used_fallback is False
    assert calls == []


def test_a_custom_parser_output_is_still_shape_checked(monkeypatch):
    """An injected parser has no guard of its own: its output is walked, and refused."""
    calls = _count_shape_walks(monkeypatch)
    loop: dict = {"label": "x"}
    loop["self"] = loop
    adapter = LLMGenerationAdapter(
        text_generator=lambda prompt: "ignored", response_parser=lambda text: loop
    )

    with pytest.raises(UnsafePayloadError):
        adapter.refine_context(
            GenerationContext(kind="actor", id="a-2"), fallback_to_base=False
        )
    assert calls == [1]


def test_a_subclass_parser_output_is_still_shape_checked():
    """Overriding the default parser in a subclass keeps the full walk."""

    class _NaNParser(LLMGenerationAdapter):
        def _parse_json_mapping(self, raw_response):
            return {"attributes": {"score": float("nan")}}

    adapter = _NaNParser(text_generator=lambda prompt: "ignored")
    with pytest.raises(ValueError):
        adapter.refine_context(
            GenerationContext(kind="actor", id="a-3"), fallback_to_base=False
        )
