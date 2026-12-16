---
title: "PrerequisiteEvaluator"
---

Source:
- [src/ometeotl_core/model/admissibility.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/admissibility.py) (names re-exported by `ometeotl_core.model.transition`)

Local role:
Evaluates the [ActionPrerequisite](/ometeotl/documentation/class-reference/model/actions/action-prerequisite/)s of one `prerequisite_type` against the real world, for a [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/).

Big-picture role:
The extension point of objective admissibility (F-37, AM-4). The mechanism is neutral; domain rules (a technology, a unit capacity, a licence) are evaluators that a caller registers on its own tool instance, without touching the core.

Inheritance:
- ABC

Method:
- `evaluate(prerequisite, action, world) -> AdmissibilityVerdict` (abstract)

Contract:
- Return `True` / `False` only when the world settles the question, `None` with a diagnostic when it cannot.
- Read the world, never write to it. The evaluator receives no authority token.
- An evaluator that raises, or returns anything other than an `AdmissibilityVerdict` with plain-JSON details, is reported as undetermined by the tool. It is never taken as a yes.

Core evaluators (`default_prerequisite_evaluators()` returns a fresh dict of both):

**`ResourcePrerequisiteEvaluator`** (type `resource`): `field_name` is the resource id, `required_value` the minimum quantity (`None` = presence only).

| Situation | Verdict | Code |
|---|---|---|
| the id is not a registered `Resource` | `False` | `RESOURCE-UNKNOWN` |
| no `occupies` membership in `action.space_id` | `False` | `RESOURCE-NOT-IN-SPACE` |
| present, no required value | `True` | `RESOURCE-PRESENT` |
| required value not a finite number (a `bool` is not one) | `None` | `RESOURCE-INVALID-REQUIRED-VALUE` |
| stored quantity not a finite number | `None` | `RESOURCE-INVALID-QUANTITY` |
| `Resource.quantity >= required` | `True` / `False` | `RESOURCE-QUANTITY-OK` / `-INSUFFICIENT` |

Presence is the role `occupies`, the role an effect moves when it names none: a `controls` membership is not presence. A domain that gives another role a meaning registers its own evaluator.

**`CapabilityPrerequisiteEvaluator`** (type `capability`), read on the actor registered under `action.actor_id` (`False`, `CAPABILITY-UNKNOWN-ACTOR`, if there is none):

| `required_value` | Satisfied when | Otherwise |
|---|---|---|
| `None` | `field_name` is one of the actor's tags (`CAPABILITY-TAG`) or an attribute that is exactly `True` (`CAPABILITY-FLAG`) | an attribute that is not a `bool`: `None` (`CAPABILITY-NOT-A-FLAG`); else `False` (`CAPABILITY-ABSENT`) |
| a value | the attribute exists and equals it, a `bool` only equalling a `bool` (`CAPABILITY-VALUE-MATCH`) | `False` (`CAPABILITY-ABSENT` / `-VALUE-MISMATCH`); a NaN or infinite required value: `None` (`CAPABILITY-INVALID-REQUIRED-VALUE`) |

Roles are not read: F-37 names attributes and tags. A domain that gives roles a meaning registers its own evaluator.

Example: see [DefaultActionAdmissibilityTool](/ometeotl/documentation/class-reference/model/transition/default-action-admissibility-tool/).

See also:
- [ActionAdmissibilityResult](/ometeotl/documentation/class-reference/model/transition/action-admissibility-result/)
- [Resource](/ometeotl/documentation/class-reference/model/resources/resource/) (`quantity`)
