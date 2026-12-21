---
title: "World import"
---

Source:
- [src/ometeotl_core/io/importers.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/io/importers.py)

Local role:
Validated reconstruction of a `World` from JSON text, YAML text, or an already-parsed mapping.

Big-picture role:
The import pipeline composes the safe parser and validators of `ometeotl_core.validation` (`parse_serialized_payload`, `check_payload_shape`, `SyntacticValidator`, `StructuralValidator`, `ValidationPipeline`) with `World.from_dict` from `ometeotl_core.model`. It keeps parse, validate, and reconstruct as separate steps so each failure mode is individually diagnosable. Business logic and serialization rules remain in `model`; validation rules and parsing remain in `validation`; IO only orchestrates and never parses text itself.

An imported file is third-party data and is treated as hostile: a 421-byte YAML file was once enough to occupy an import for 40 seconds.

## `WorldImportResult`

Frozen dataclass returned by every import helper.

| Field | Type | Description |
|---|---|---|
| `world` | `World` | Reconstructed world instance |
| `validation` | `ValidationResult` | Aggregated result from the staged pipeline |
| `payload` | `dict` | The parsed canonical mapping (plain dict) |
| `parsed_format` | `str` | `"json"`, `"yaml"`, or `"native"` |

## Public functions

### `world_from_mapping(payload, *, validation_pipeline, mode, stage_modes, raise_on_error)`

Accepts an already-parsed mapping. The mapping must be a plain tree (`check_payload_shape`), otherwise `ValueError` is raised. Skips syntactic parsing; runs structural validation on the native payload. Default `mode` is `strict`.

### `world_from_json(payload, *, ...)`

Accepts a JSON `str` or UTF-8 `bytes`. Parses the text once with `parse_serialized_payload`, runs structural validation on the parsed mapping, then reconstructs.

### `world_from_yaml(payload, *, ...)`

Accepts a YAML `str` or `bytes`. Same pipeline as JSON, with `format_hint="yaml"`.

### `read_world_json(path, *, ...)`

Reads UTF-8 JSON from a file path, then delegates to `world_from_json`.

### `read_world_yaml(path, *, ...)`

Reads UTF-8 YAML from a file path, then delegates to `world_from_yaml`.

## Safe parsing

All text goes through `parse_serialized_payload(text, format_hint)` in `ometeotl_core/validation/syntactic.py`, the only parser of third-party text in the library. It raises `ValueError` and nothing else, and refuses:

- nesting deeper than `MAX_PAYLOAD_DEPTH` (100);
- self-referencing structures (a YAML anchor that contains itself);
- YAML alias expansion beyond `MAX_ALIAS_EXPANSION_NODES` (1,000,000 added nodes), which stops "billion laughs" payloads;
- non-finite numbers, as values or mapping keys: JSON `NaN`, `Infinity`, an overflowing `1e400`, YAML `.nan`, `.inf` (the exports refuse them too).

These content refusals raise `UnsafePayloadError` (`NonFiniteNumberError` for numbers), both `ValueError` subclasses. In `auto` mode they end the parse at once: a JSON document whose content is refused is not retried as YAML, which would re-read `NaN` or `1e400` as strings. Only a JSON syntax error falls back to YAML.

YAML is read with a safe loader that keeps date-like scalars (`2024-01-01`) as strings, so a YAML import yields the same data as the equivalent JSON and can be exported back to JSON.

An id must be a string. A hand-written YAML id such as `id: 3` is read as the integer `3` and refused with a `ValidationException`, not converted: the YAML parser has already lost information (`007` is read as `7`). The issue message says how to fix it (`must be a string, got int. In YAML, quote an id or a name that reads as a number or a boolean ("3", not 3)`); the same advice follows a number or a boolean id refused at construction. Quote it: `id: "3"`. The library's own exports quote such strings, so their round trips are unaffected.

## Validation pipeline details

The default pipeline runs two staged validators in order:

1. **syntactic** — for text input, its verdict is already known once the text has been parsed by the same safe parser, so the stock `SyntacticValidator` is not run a second time (it is still listed in `executed_validators`). A custom subclass is run on the raw text. For `world_from_mapping` the stage is skipped.
2. **structural** — receives the parsed mapping. Checks required fields, field types, and schema version.

You can supply a custom `ValidationPipeline` to override this default. Additional domain validators (temporal, spatial, epistemic, etc.) can be added to that pipeline. Stage-level mode overrides are forwarded from the `stage_modes` parameter.

## Failure contract

- Parse errors and unsafe structures raise `ValueError` before any validation runs.
- Validation failures with `raise_on_error=True` (the default) raise `ValidationException` carrying the full `ValidationResult`.
- Validation stages only check the top level. A nested entry of the wrong type is found while the world is rebuilt; it is reported as a `ValidationException` with an `IO-RECONSTRUCTION-FAILED` issue (stage `reconstruction`, original error type in `context["error_type"]`). This happens even with `raise_on_error=False`, since there is then no world to return.
- No raw internal error (`KeyError`, `AttributeError`, `RecursionError`…) escapes an import.
- Automatic repair is not performed; diagnostics must be acted on by the caller.

Example:

```python
from ometeotl_core.io.importers import world_from_json, world_from_yaml, read_world_json
from ometeotl_core.io.exporters import world_to_json

# Round-trip: export then reimport
json_str = world_to_json(world)
result = world_from_json(json_str)

restored_world = result.world
print(result.validation.valid)       # True if no issues
print(result.parsed_format)          # "json"

# From file
file_result = read_world_json("output/world.json")
world2 = file_result.world

# Lenient import: collect issues without raising
result2 = world_from_json(json_str, raise_on_error=False)
for issue in result2.validation.errors:
    print(issue.code, issue.message)
```
