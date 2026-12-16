---
title: "ActionAdmissibilityResult"
---

Source:
- [src/ometeotl_core/model/admissibility.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/admissibility.py) (names re-exported by `ometeotl_core.model.transition`)

Local role:
Whether an action is admissible in the real world, and why: two coexistence checks and one verdict per declared prerequisite.

Big-picture role:
The serializable answer of objective admissibility (F-37). The objective transition (PLAN 2.4) will record it for every action it rejects.

Inheritance:
- frozen dataclass

Fields:
- `action_id: str`
- `coexistence: tuple[CoexistenceCheck, ...]`: exactly the `temporal` then the `spatial` check; any other content is refused, so an empty result can never read as admissible
- `prerequisites: tuple[PrerequisiteResult, ...]`: one per declared prerequisite, in declaration order (indexes `0..n-1`)

Property:
- `admissible -> Optional[bool]`: derived, never stored. `False` if any check is `False`, else `None` if any is `None`, else `True`.

Methods:
- `to_dict() -> dict`: canonical, with `admissible` written out
- `from_dict(data)`: a stated `admissible` must agree with the checks (`ValueError` otherwise); raises `TypeError` / `ValueError` only, and never aliases its payload

Verdict types (frozen dataclasses, `to_dict` / `from_dict`):
- `AdmissibilityVerdict(satisfied, code, message, details={})`: what an evaluator returns. `satisfied` is `True`, `False` or `None` (anything else: `TypeError`); `code` and `message` are non-empty strings; `details` is copied and must be plain JSON (no set, object, NaN or infinity), at construction and on import.
- `CoexistenceCheck(..., check)`: `check` is `temporal` or `spatial` (`COEXISTENCE_CHECKS`).
- `PrerequisiteResult(..., index, prerequisite_type, field_name)`: repeats what the action declared.

Export of the example action of [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/), reduced to its `licence` prerequisite (messages shortened):

```json
{
  "action_id": "refuel-1",
  "admissible": null,
  "coexistence": [
    {"check": "temporal", "satisfied": true, "code": "TEMP-OK", "message": "...", "details": {"issue_codes": []}},
    {"check": "spatial", "satisfied": true, "code": "SPATIAL-OK", "message": "...", "details": {"issue_codes": []}}
  ],
  "prerequisites": [
    {"index": 0, "prerequisite_type": "licence", "field_name": "heavy", "satisfied": null, "code": "PREREQ-UNKNOWN-TYPE", "message": "...", "details": {"registered_types": ["capability", "resource"]}}
  ]
}
```

See also:
- [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/)
- [PrerequisiteEvaluator](/ometeotl/documentation/class-reference/model/transition/prerequisite-evaluator/)
