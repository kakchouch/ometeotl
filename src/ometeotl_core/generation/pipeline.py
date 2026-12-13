"""Contextual generation pipeline.

This pipeline starts with deterministic context-to-object generation using explicit
rules and optional validation. LLM-assisted steps can be layered on top of
this pipeline later without changing the core API.

Validation gates what reaches a world: a generated object is registered, and
an update is written to its target, only once the requested validation has
passed. A failed validation leaves the world exactly as it was.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Optional

from ometeotl_core.model.base import ModelObject
from ometeotl_core.model.world import World
from ometeotl_core.validation.base import ValidationContext, ValidationResult
from ometeotl_core.validation.pipeline import ValidationPipeline

from .builders import build_from_context
from .context import GenerationContext
from .llm_integration import LLMGenerationAdapter, LLMRefinementResult
from .rule_engine import GenerationRuleSet, combined_generation_rules

VALID_GENERATION_OPERATIONS: frozenset[str] = frozenset(
    {"create", "partial_update", "corrective_update"}
)
VALID_REGISTRATION_POLICIES: frozenset[str] = frozenset(
    {"none", "if_available", "require"}
)
# Kinds a created object can be registered as in a world's model registry.
REGISTRABLE_KINDS: frozenset[str] = frozenset(
    {"goal", "strategy", "action", "actor", "resource"}
)


@dataclass
class GenerationResult:
    """Structured output of one generation request."""

    generated: Any
    applied_rule_names: list[str] = field(default_factory=list)
    validation: Optional[ValidationResult] = None
    diagnostics: list[str] = field(default_factory=list)
    uncertainty_zones: list[str] = field(default_factory=list)
    repair_suggestions: list[str] = field(default_factory=list)


class ContextualGenerationPipeline:
    """Deterministic contextual generation with optional validation."""

    def __init__(
        self,
        *,
        rules: GenerationRuleSet | None = None,
        validation_pipeline: ValidationPipeline | None = None,
    ) -> None:
        self._rules = rules or combined_generation_rules()
        self._validation_pipeline = validation_pipeline

    @property
    def rules(self) -> GenerationRuleSet:
        return self._rules

    @property
    def validation_pipeline(self) -> ValidationPipeline | None:
        return self._validation_pipeline

    def generate(
        self,
        context: GenerationContext,
        *,
        world: World | None = None,
    ) -> GenerationResult:
        """Generate one object from context using rules then builders.

        When validation is requested and fails, nothing is committed: a
        created object is not registered and an update is not written to its
        target. The result still carries the validation outcome.
        """
        refined_context = self._rules.apply(context)
        operation = str(refined_context.operation or "create")
        if operation not in VALID_GENERATION_OPERATIONS:
            raise ValueError(
                "Unsupported generation operation: "
                f"{operation}. Expected one of {sorted(VALID_GENERATION_OPERATIONS)}"
            )

        registration_policy = str(refined_context.registration_policy or "none")
        if registration_policy not in VALID_REGISTRATION_POLICIES:
            raise ValueError(
                "Unsupported registration policy: "
                f"{registration_policy}. Expected one of {sorted(VALID_REGISTRATION_POLICIES)}"
            )
        kind = str(refined_context.kind).lower().strip()
        if (
            registration_policy == "require"
            and operation == "create"
            and kind not in REGISTRABLE_KINDS
        ):
            # Refused before anything is built: a 'require' that cannot be
            # honoured fails, as it does without a world or a ModelObject.
            raise ValueError(
                "Registration policy 'require' cannot be honoured: a generated "
                f"{kind} '{refined_context.id}' is not registered in a world "
                f"registry (registrable kinds: {sorted(REGISTRABLE_KINDS)})"
            )

        diagnostics: list[str] = [f"stage: instantiation ({operation})"]
        uncertainty_zones = self._extract_uncertainty_zones(refined_context)
        if uncertainty_zones:
            diagnostics.append(
                "Explicit uncertainty zones declared: " + ", ".join(uncertainty_zones)
            )

        generated: Any
        validation_result: ValidationResult | None
        if operation == "create":
            generated = build_from_context(refined_context)
            validation_result = self._validate(
                generated, refined_context, diagnostics, world=world
            )
        else:
            generated, validation_result = self._validated_update(
                refined_context,
                world=world,
                diagnostics=diagnostics,
            )

        repair_suggestions: list[str] = []
        if validation_result is None or validation_result.valid:
            self._apply_registration_policy(
                refined_context,
                generated,
                world=world,
                diagnostics=diagnostics,
            )
        else:
            diagnostics.append(
                "Generated object failed validation; inspect validation summary and issues"
            )
            diagnostics.append(
                f"Nothing was committed for '{refined_context.id}': "
                "validation must pass before a world is changed"
            )
            repair_suggestions = self._build_repair_suggestions(validation_result)
            diagnostics.extend(
                [f"Suggested repair: {item}" for item in repair_suggestions]
            )

        return GenerationResult(
            generated=generated,
            applied_rule_names=[rule.name for rule in self._rules.rules],
            validation=validation_result,
            diagnostics=diagnostics,
            uncertainty_zones=uncertainty_zones,
            repair_suggestions=repair_suggestions,
        )

    def generate_from_text_response(
        self,
        context: GenerationContext,
        *,
        raw_response: str,
        llm_adapter: LLMGenerationAdapter,
        fallback_to_base: bool = True,
        world: World | None = None,
    ) -> GenerationResult:
        """Run parsing + deterministic generation from an LLM text response."""
        refinement = llm_adapter.refine_context_from_response(
            context,
            raw_response,
            fallback_to_base=fallback_to_base,
        )
        return self._generate_refined(refinement, ["stage: parsing"], world=world)

    def generate_hybrid(
        self,
        context: GenerationContext,
        *,
        llm_adapter: LLMGenerationAdapter,
        prompt_template: str | None = None,
        fallback_to_base: bool = True,
        world: World | None = None,
    ) -> GenerationResult:
        """Run LLM-assisted context refinement before deterministic generation."""
        refinement = llm_adapter.refine_context(
            context,
            prompt_template=prompt_template,
            fallback_to_base=fallback_to_base,
        )
        return self._generate_refined(
            refinement,
            ["stage: text_generation", "stage: parsing"],
            world=world,
        )

    def _generate_refined(
        self,
        refinement: LLMRefinementResult,
        stage_diagnostics: list[str],
        *,
        world: World | None,
    ) -> GenerationResult:
        """Generate from an LLM-refined context, prefixing the LLM diagnostics."""
        result = self.generate(refinement.refined_context, world=world)
        result.diagnostics = [
            *stage_diagnostics,
            *refinement.diagnostics,
            *result.diagnostics,
        ]
        return result

    def _validate(
        self,
        candidate: Any,
        context: GenerationContext,
        diagnostics: list[str],
        *,
        world: World | None = None,
    ) -> ValidationResult | None:
        """Validate *candidate* when the context asks for it.

        Returns None when validation is not requested or not configured. When
        a *world* is given, every stage receives it through
        ``ValidationContext.for_world``. ``SpatialValidator`` then checks the
        candidate against that world. The pipeline supplies no
        ``interaction_time``, so ``TemporalValidator`` checks nothing here, and
        ``AdmissibilityValidator`` does not read the world.
        """
        if not context.validate:
            return None
        diagnostics.append("stage: validation")
        if self._validation_pipeline is None:
            diagnostics.append(
                "Validation requested but no validation pipeline is configured"
            )
            return None
        validation_context = (
            None if world is None else ValidationContext.for_world(world)
        )
        return self._validation_pipeline.validate(
            candidate,
            mode=context.validation_mode,
            context=validation_context,
            stage_modes=context.stage_modes,
            raise_on_error=False,
        )

    def _extract_uncertainty_zones(
        self,
        context: GenerationContext,
    ) -> list[str]:
        """Extract explicit uncertainty zones from generation context metadata."""
        raw_zones = context.metadata.get("uncertainty_zones") or context.context.get(
            "uncertainty_zones"
        )
        if not raw_zones:
            return []
        if isinstance(raw_zones, str):
            return [raw_zones]
        if isinstance(raw_zones, (list, tuple, set)):
            return [str(item) for item in raw_zones if str(item).strip()]
        return [str(raw_zones)]

    def _build_repair_suggestions(
        self,
        validation_result: ValidationResult,
    ) -> list[str]:
        suggestions: list[str] = []
        for issue in validation_result.errors:
            candidate = issue.suggestion.strip() if issue.suggestion else ""
            if candidate:
                suggestions.append(candidate)
                continue

            location = issue.path or issue.object_id or "target"
            suggestions.append(f"Resolve {issue.code} on {location}: {issue.message}")
        return suggestions

    def _apply_registration_policy(
        self,
        context: GenerationContext,
        generated: Any,
        *,
        world: World | None,
        diagnostics: list[str],
    ) -> None:
        policy = str(context.registration_policy or "none")
        kind = str(context.kind).lower().strip()

        if policy == "none":
            return
        if kind not in REGISTRABLE_KINDS:
            # An update target already lives in the world; a created object of
            # this kind has nowhere to go ('require' was refused upfront).
            if str(context.operation or "create") == "create":
                diagnostics.append(
                    f"Skipped registration for {kind} '{context.id}': "
                    "no world registry holds this kind"
                )
            return
        if world is None:
            if policy == "require":
                raise ValueError(
                    "Registration policy 'require' needs a world context for "
                    f"generated {kind} '{context.id}'"
                )
            diagnostics.append(
                f"Skipped registration for {kind} '{context.id}': no world context provided"
            )
            return
        if not isinstance(generated, ModelObject):
            if policy == "require":
                raise TypeError(
                    "Registration policy 'require' failed: generated object "
                    f"for kind '{kind}' is not a ModelObject "
                    f"(got {type(generated).__name__})"
                )
            diagnostics.append(
                f"Skipping registration for non-model object generated from kind '{kind}'"
            )
            return

        existing = world.model_registry.get(generated.id)
        if existing is not None:
            diagnostics.append(
                f"Registration skipped for '{generated.id}': object already present in world registry"
            )
            return

        world.register_object(generated)
        diagnostics.append(
            f"Registered generated {kind} '{generated.id}' in world '{world.id}'"
        )

    def _validated_update(
        self,
        context: GenerationContext,
        *,
        world: World | None,
        diagnostics: list[str],
    ) -> tuple[ModelObject, ValidationResult | None]:
        """Apply an update operation to its target, behind validation.

        With validation requested and configured, the update is first applied
        to a detached copy of the target; the real target is only written when
        that copy validates. Otherwise the update is applied directly.

        World-aware validators check the copy against the world as it stands
        before the update: looking the target up by id in that world finds the
        old version. When the target is the world itself, the updated copy is
        the world they are given.
        """
        if world is None:
            raise ValueError(
                f"Operation '{context.operation}' requires a world context"
            )

        target = self._resolve_update_target(context, world)
        if not context.validate or self._validation_pipeline is None:
            validation_result = self._validate(target, context, diagnostics)
            self._apply_update(target, context)
            return target, validation_result

        candidate = copy.deepcopy(target)
        self._apply_update(candidate, context)
        validation_result = self._validate(
            candidate,
            context,
            diagnostics,
            world=candidate if target is world else world,
        )
        if validation_result is None or validation_result.valid:
            self._apply_update(target, context)
        return target, validation_result

    def _resolve_update_target(
        self,
        context: GenerationContext,
        world: World,
    ) -> ModelObject:
        target_id = str(context.target_id or context.id)
        kind = str(context.kind).lower().strip()

        if kind == "world" and target_id == world.id:
            return world

        if kind == "space":
            space = world.get_space(target_id)
            if space is not None:
                return space

        target = world.model_registry.get(target_id)
        if target is None:
            raise ValueError(
                f"Unable to apply {context.operation}: target '{target_id}' does not exist"
            )

        if str(target.object_type).lower() != kind:
            raise ValueError(
                "Target object type mismatch for update operation: "
                f"expected '{kind}', found '{target.object_type}'"
            )

        return target

    def _apply_update(
        self,
        target: ModelObject,
        context: GenerationContext,
    ) -> None:
        """Write a partial or corrective update onto *target*.

        Both operations merge attributes, state, context and provenance the
        same way. They differ on relations only: a partial update adds the
        given targets, a corrective update replaces each named relation.
        """
        for key, value in context.merged_attributes().items():
            target.set_attribute(key, value)

        for key, value in dict(context.state).items():
            target.set_state(key, value)

        self._merge_target_context(target, dict(context.context))

        for key, value in dict(context.provenance).items():
            target.set_provenance(key, value)

        replace_relations = str(context.operation) == "corrective_update"
        for rel_name, rel_values in context.normalized_relations().items():
            if replace_relations:
                for existing_target in list(target.relations.get(rel_name, [])):
                    target.remove_relation(rel_name, existing_target)
            for rel_value in rel_values:
                target.add_relation(rel_name, rel_value)

    def _merge_target_context(
        self,
        target: ModelObject,
        updates: dict[str, Any],
    ) -> None:
        if not updates:
            return

        merged_context = dict(target.context)
        has_valid_update = False
        for key, value in updates.items():
            if key is not None and (not isinstance(key, str) or key.strip()):
                merged_context[key] = value
                has_valid_update = True

        if not has_valid_update:
            return

        target.context.clear()
        target.context.update(merged_context)
