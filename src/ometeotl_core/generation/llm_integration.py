"""LLM-assisted context refinement for hybrid generation workflows.

This module is intentionally provider-agnostic. It accepts a callable text
producer and converts LLM text responses into deterministic GenerationContext
updates that can be validated by the regular generation pipeline.

A model response is third-party data. By default it may only refine the
*content* of the object being generated; the fields that steer the pipeline
itself (which operation runs, on which target, whether validation happens)
stay under the caller's control. See ``CONTROL_OVERRIDE_KEYS``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping

from ometeotl_core.validation.syntactic import (
    check_payload_shape,
    parse_serialized_payload,
)

from .context import GenerationContext, relation_targets

TextGenerator = Callable[[str], str]
ResponseParser = Callable[[str], Mapping[str, Any]]

# Fields describing the generated object: a model response may set them.
CONTENT_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {
        "label",
        "attributes",
        "relations",
        "state",
        "context",
        "provenance",
        "metadata",
    }
)

# Fields steering the pipeline. A response that could set them could turn a
# "create" into an update of any existing object, or switch off the validation
# of its own output. They are ignored unless the adapter is built with
# ``allowed_override_keys`` naming them explicitly.
CONTROL_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {
        "operation",
        "target_id",
        "registration_policy",
        "validate",
        "validation_mode",
        "stage_modes",
    }
)

_MAPPING_OVERRIDE_KEYS: frozenset[str] = frozenset(
    {"attributes", "state", "context", "provenance", "metadata", "stage_modes"}
)


@dataclass(frozen=True)
class LLMRefinementResult:
    """Result of one LLM refinement attempt."""

    refined_context: GenerationContext
    raw_response: str
    used_fallback: bool = False
    diagnostics: list[str] = field(default_factory=list)


class LLMGenerationAdapter:
    """Provider-neutral adapter for context -> prompt -> context refinement.

    Args:
        text_generator: Callable producing the model's text for a prompt.
        response_parser: Callable turning that text into a mapping of
            overrides. Defaults to a tolerant JSON-object parser.
        allowed_override_keys: Override keys a response may set. Defaults to
            ``CONTENT_OVERRIDE_KEYS``. Pass
            ``CONTENT_OVERRIDE_KEYS | CONTROL_OVERRIDE_KEYS`` only when the
            text producer is as trusted as the calling code.
    """

    def __init__(
        self,
        *,
        text_generator: TextGenerator,
        response_parser: ResponseParser | None = None,
        allowed_override_keys: Iterable[str] | None = None,
    ) -> None:
        self._text_generator = text_generator
        self._response_parser = response_parser or self._parse_json_mapping
        # The default parser goes through parse_serialized_payload, which has
        # already refused every unsafe shape JSON text can produce; only a
        # custom parser's output (injected, or a subclass override) needs the
        # full shape walk.
        self._check_parsed_shape = (
            response_parser is not None
            or type(self)._parse_json_mapping
            is not LLMGenerationAdapter._parse_json_mapping
        )
        allowed = (
            CONTENT_OVERRIDE_KEYS
            if allowed_override_keys is None
            else frozenset(str(key) for key in allowed_override_keys)
        )
        unknown = allowed - (CONTENT_OVERRIDE_KEYS | CONTROL_OVERRIDE_KEYS)
        if unknown:
            raise ValueError(
                "Unsupported LLM override key(s): " + ", ".join(sorted(unknown))
            )
        self._allowed_override_keys = allowed

    @property
    def allowed_override_keys(self) -> frozenset[str]:
        """Override keys a model response is allowed to set."""
        return self._allowed_override_keys

    def render_prompt(
        self,
        context: GenerationContext,
        *,
        prompt_template: str | None = None,
    ) -> str:
        """Render a deterministic prompt from a generation context."""
        context_payload = {
            "kind": context.kind,
            "id": context.id,
            "attributes": dict(context.attributes),
            "relations": context.normalized_relations(),
            "state": dict(context.state),
            "context": dict(context.context),
            "metadata": dict(context.metadata),
        }
        serialized_context = json.dumps(context_payload, sort_keys=True)

        if prompt_template:
            return prompt_template.format(context_json=serialized_context)

        return (
            "Refine this ometeotl generation context and return a JSON object "
            "containing only context overrides. "
            f"Context: {serialized_context}"
        )

    def refine_context(
        self,
        context: GenerationContext,
        *,
        prompt_template: str | None = None,
        fallback_to_base: bool = True,
    ) -> LLMRefinementResult:
        """Produce a refined GenerationContext from an LLM response.

        When parsing fails and fallback_to_base=True, the original context is
        returned with diagnostics and used_fallback=True.
        """
        prompt = self.render_prompt(context, prompt_template=prompt_template)
        try:
            raw_response = self._text_generator(prompt)
        except Exception as exc:  # noqa: BLE001 - provider/runtime exceptions
            if not fallback_to_base:
                raise
            return LLMRefinementResult(
                refined_context=context,
                raw_response="",
                used_fallback=True,
                diagnostics=[
                    "LLM generation failed; falling back to base " f"context: {exc}"
                ],
            )

        return self.refine_context_from_response(
            context,
            raw_response,
            fallback_to_base=fallback_to_base,
        )

    def refine_context_from_response(
        self,
        context: GenerationContext,
        raw_response: str,
        *,
        fallback_to_base: bool = True,
    ) -> LLMRefinementResult:
        """Refine a context from an already-produced LLM text response.

        Control fields the adapter does not allow are dropped and reported in
        ``diagnostics``; they never reach the refined context.
        """

        try:
            parsed = self._response_parser(raw_response)
            if self._check_parsed_shape:
                check_payload_shape(parsed)
            overrides, ignored_keys = self._extract_overrides(parsed)
            refined = context.copy_with(**overrides)
        except Exception as exc:  # noqa: BLE001 - surface robust fallback path
            if not fallback_to_base:
                raise
            return LLMRefinementResult(
                refined_context=context,
                raw_response=raw_response,
                used_fallback=True,
                diagnostics=[
                    (
                        "LLM refinement parsing failed; falling back to base "
                        f"context: {exc}"
                    )
                ],
            )

        diagnostics: list[str] = []
        if ignored_keys:
            diagnostics.append(
                "Ignored LLM override(s) for pipeline control field(s): "
                + ", ".join(ignored_keys)
            )
        return LLMRefinementResult(
            refined_context=refined,
            raw_response=raw_response,
            used_fallback=False,
            diagnostics=diagnostics,
        )

    def _extract_overrides(
        self,
        payload: Mapping[str, Any],
    ) -> tuple[dict[str, Any], list[str]]:
        """Return the allowed overrides and the control keys that were dropped."""
        overrides: dict[str, Any] = {}
        for key in sorted(self._allowed_override_keys):
            if key not in payload:
                continue
            value = payload[key]
            if key in _MAPPING_OVERRIDE_KEYS:
                overrides[key] = dict(value or {})
            elif key == "relations":
                overrides[key] = {
                    str(rel_name): relation_targets(rel_values)
                    for rel_name, rel_values in dict(value or {}).items()
                }
            elif key == "validate":
                overrides[key] = bool(value)
            else:
                overrides[key] = value

        ignored_keys = sorted(
            key
            for key in CONTROL_OVERRIDE_KEYS - self._allowed_override_keys
            if key in payload
        )
        return overrides, ignored_keys

    def _parse_json_mapping(self, raw_response: str) -> Mapping[str, Any]:
        cleaned = raw_response.strip()
        start_idx = cleaned.find("{")
        end_idx = cleaned.rfind("}")
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            cleaned = cleaned[start_idx : end_idx + 1]
        # The one guarded parser: it also turns nesting deep enough to exhaust
        # the interpreter's stack into UnsafePayloadError instead of letting a
        # bare RecursionError out when the caller disabled the fallback.
        parsed, _ = parse_serialized_payload(cleaned, "json")
        if not isinstance(parsed, Mapping):
            raise ValueError("LLM response must decode to a JSON object")
        return parsed
