---
title: "Validators Overview"
---

Sources:
- [src/ometeotl_core/validation/syntactic.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/syntactic.py)
- [src/ometeotl_core/validation/structural.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/structural.py)
- [src/ometeotl_core/validation/temporal.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/temporal.py)
- [src/ometeotl_core/validation/spatial.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/spatial.py)
- [src/ometeotl_core/validation/admissibility.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/admissibility.py)
- [src/ometeotl_core/validation/epistemic.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/epistemic.py)
- [src/ometeotl_core/validation/completeness.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/validation/completeness.py)

Implemented validator families:
- `SyntacticValidator`: JSON/YAML payload parse validity (`SYN-PARSE-FAILED`); a native mapping or list that is not a plain tree is reported as `SYN-UNSAFE-STRUCTURE`, one holding `NaN` or an infinity as `SYN-NON-FINITE-NUMBER`.
- `StructuralValidator`: object shape, fields, relations, and hierarchy checks. An `id` or `object_type` that is present but not a string is reported as `STR-FIELD-TYPE` (path: the field), not as missing; for a number or a boolean the message adds the YAML quoting advice.

Validators read the payloads they check leniently: an id or a type that is not a string is reported, never raised, so a malformed import ends in a `ValidationException` that lists it rather than an exception from inside a validator.
- `TemporalValidator`: time-window coexistence checks. A datetime without timezone is read as UTC; a non-finite numeric time (`NaN`) is rejected. An `Actor` registered without a `validity` attribute exists at any time (`TEMP-UNBOUNDED`, info); an unknown actor, an object that is not an `Actor` or a `validity` that is not a mapping cannot prove coexistence (`TEMP-NO-VALIDITY`, warning).
- `SpatialValidator`: relevant-space presence checks.
- `AdmissibilityValidator`: goal admissibility under actor-perception constraints.
- `EpistemicValidator`: epistemic status coherence checks.
- `CompletenessValidator`: minimum/recommended/full completeness thresholds.

## Safe parsing of third-party text

`syntactic.py` also hosts the parser that reads every imported file, and the shape check applied to command payloads and to parsed model responses. A second parser would not inherit these guards.

| Function | Contract |
|---|---|
| `parse_serialized_payload(text, format_hint="auto") -> (data, format)` | Parses JSON or YAML (`"json"`, `"yaml"`, or `"auto"`: JSON first, then YAML on a JSON syntax error only). Raises `ValueError` only, whatever the text. |
| `check_payload_shape(data)` | Checks that already-parsed data is a plain tree of finite numbers. Raises `ValueError` only. |

Both refuse nesting deeper than `MAX_PAYLOAD_DEPTH` (100), self-referencing structures, YAML alias expansion beyond `MAX_ALIAS_EXPANSION_NODES` (1,000,000 added nodes), and non-finite numbers as values or mapping keys (float subclasses such as `numpy.float64` included). These content refusals raise `UnsafePayloadError`, or its subclass `NonFiniteNumberError`; both are `ValueError` subclasses exported by `ometeotl_core.validation`, and in `auto` mode they are raised at once instead of falling back to YAML. YAML is loaded with a safe loader that keeps date-like scalars as strings, so YAML and JSON inputs yield the same data.

```python
from ometeotl_core.validation import parse_serialized_payload, check_payload_shape

data, fmt = parse_serialized_payload('{"id": "w-1"}')   # ({"id": "w-1"}, "json")

loop = {}
loop["self"] = loop
check_payload_shape(loop)                                # ValueError
```
