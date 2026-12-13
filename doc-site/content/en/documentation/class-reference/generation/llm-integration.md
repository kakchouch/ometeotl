---
title: "LLMGenerationAdapter / LLMRefinementResult"
---

Source:
- [src/ometeotl_core/generation/llm_integration.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/generation/llm_integration.py)

__

Local role:
Provider-agnostic bridge that converts a `GenerationContext` into a prompt, calls an external text generator, parses the response, and returns a refined `GenerationContext`.

Big-picture role:
Optional pre-refinement step in the hybrid generation workflow (F-20). Keeps LLM usage opt-in and auditable — the pipeline does not call the adapter automatically.

Parameters and fields (`LLMGenerationAdapter`, keyword-only):
- `text_generator: Callable[[str], str]` — any callable that takes a prompt and returns a text response
- `response_parser: Callable[[str], Mapping[str, Any]] | None` — optional custom parser; defaults to a tolerant JSON-object parser that extracts the outermost `{...}` and reads it with `parse_serialized_payload` (the guarded parser: excessive nesting, `NaN` and infinities are refused)
- `allowed_override_keys: Iterable[str] | None` — override keys a response may set; defaults to `CONTENT_OVERRIDE_KEYS`. A key outside `CONTENT_OVERRIDE_KEYS | CONTROL_OVERRIDE_KEYS` raises `ValueError`.

Methods (`LLMGenerationAdapter`):
- `render_prompt(context, *, prompt_template=None) -> str` — serializes context to a deterministic JSON payload embedded in the prompt template
- `refine_context(context, *, prompt_template=None, fallback_to_base=True) -> LLMRefinementResult` — renders the prompt, calls the generator, then delegates to `refine_context_from_response`
- `refine_context_from_response(context, raw_response, *, fallback_to_base=True) -> LLMRefinementResult` — parses an already-produced response, keeps the allowed overrides and merges them via `copy_with`
- `allowed_override_keys -> frozenset[str]` (property)

Override keys:

| Constant | Keys | Default |
|---|---|---|
| `CONTENT_OVERRIDE_KEYS` | `label`, `attributes`, `relations`, `state`, `context`, `provenance`, `metadata` | allowed |
| `CONTROL_OVERRIDE_KEYS` | `operation`, `target_id`, `registration_policy`, `validate`, `validation_mode`, `stage_modes` | ignored |

A model response is third-party data: it refines the *content* of the generated object, it does not steer the pipeline. Without the restriction, a response could turn a `create` into an update of any existing object (`operation`, `target_id`) or switch off the validation of its own output (`validate`). Control keys found in a response are dropped and listed in `diagnostics`. Allow them only when the text producer is as trusted as the calling code:

```python
from ometeotl_core.generation.llm_integration import (
    CONTENT_OVERRIDE_KEYS,
    CONTROL_OVERRIDE_KEYS,
)

trusted = LLMGenerationAdapter(
    text_generator=my_llm,
    allowed_override_keys=CONTENT_OVERRIDE_KEYS | CONTROL_OVERRIDE_KEYS,
)
```

The output of a custom parser (injected as `response_parser`, or a subclass override of the default one) must also be a plain tree (`check_payload_shape`): a self-referencing or overly deep mapping triggers the fallback. The default parser's output has already passed the guarded parser and is not walked a second time.

Parameters and fields (`LLMRefinementResult`, frozen dataclass):
- `refined_context: GenerationContext` — context after LLM-suggested refinements, or original on fallback
- `raw_response: str` — raw text returned by the generator
- `used_fallback: bool` — `True` if generation, parsing or merging failed
- `diagnostics: list[str]` — human-readable messages describing what happened, including ignored control keys

Notes:
- The adapter is stateless and side-effect-free beyond the external generator call.
- With `fallback_to_base=True` (the default) an LLM or parsing error never blocks the pipeline; with `False` the error is raised.
- Callers chain the adapter explicitly, or pass it to `ContextualGenerationPipeline.generate_hybrid` / `generate_from_text_response`; `generate` never invokes it.

See also:
- [GenerationContext](/ometeotl/documentation/class-reference/generation/generation-context/)
- [Pipeline](/ometeotl/documentation/class-reference/generation/pipeline/)

## Provider integration pattern

```python
def my_llm(prompt: str) -> str:
    return call_your_provider(prompt)

adapter = LLMGenerationAdapter(text_generator=my_llm)
refinement = adapter.refine_context(context)

if not refinement.used_fallback:
    context = refinement.refined_context

result = pipeline.generate(context)
```
