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
- `SyntacticValidator`: JSON/YAML payload parse validity (`SYN-PARSE-FAILED`); a native mapping or list that is not a plain tree is reported as `SYN-UNSAFE-STRUCTURE`.
- `StructuralValidator`: object shape, fields, relations, and hierarchy checks.
- `TemporalValidator`: time-window coexistence checks. A datetime without timezone is read as UTC; a non-finite numeric time (`NaN`) is rejected.
- `SpatialValidator`: relevant-space presence checks.
- `AdmissibilityValidator`: goal admissibility under actor-perception constraints.
- `EpistemicValidator`: epistemic status coherence checks.
- `CompletenessValidator`: minimum/recommended/full completeness thresholds.

## Safe parsing of third-party text

`syntactic.py` also hosts the parser that reads every imported file, and the shape check applied to command payloads and to parsed model responses. A second parser would not inherit these guards.

| Function | Contract |
|---|---|
| `parse_serialized_payload(text, format_hint="auto") -> (data, format)` | Parses JSON or YAML (`"json"`, `"yaml"`, or `"auto"`: JSON first, then YAML). Raises `ValueError` only, whatever the text. |
| `check_payload_shape(data)` | Checks that already-parsed data is a plain tree. Raises `ValueError` only. |

Both refuse nesting deeper than `MAX_PAYLOAD_DEPTH` (100), self-referencing structures, and YAML alias expansion beyond `MAX_ALIAS_EXPANSION_NODES` (1,000,000 added nodes). YAML is loaded with a safe loader that keeps date-like scalars as strings, so YAML and JSON inputs yield the same data.

```python
from ometeotl_core.validation import parse_serialized_payload, check_payload_shape

data, fmt = parse_serialized_payload('{"id": "w-1"}')   # ({"id": "w-1"}, "json")

loop = {}
loop["self"] = loop
check_payload_shape(loop)                                # ValueError
```
