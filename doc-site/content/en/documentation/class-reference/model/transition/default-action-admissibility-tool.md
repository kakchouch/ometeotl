---
title: "DefaultActionAdmissibilityTool"
---

Source:
- [src/ometeotl_core/model/admissibility.py](https://github.com/kakchouch/ometeotl/blob/main/src/ometeotl_core/model/admissibility.py) (names re-exported by `ometeotl_core.model.transition`)

Local role:
Evaluates whether an [Action](/ometeotl/documentation/class-reference/model/actions/action/) is admissible in the real [World](/ometeotl/documentation/class-reference/model/world/world/), and returns an [ActionAdmissibilityResult](/ometeotl/documentation/class-reference/model/transition/action-admissibility-result/).

Big-picture role:
Objective admissibility (F-37), the first half of the objective transition (Roadmap 2). Projection asks what an actor *believes* an action would do; this tool asks whether the world *allows* it now. It states the rules of the world: an actor's decisions keep depending on its perception (P-5, A-10).

Inheritance:
- `ActionAdmissibilityTool` (ABC): `evaluate(action, world, *, interaction_time=WORLD_CLOCK) -> ActionAdmissibilityResult`

Constructor:
- `DefaultActionAdmissibilityTool(evaluators=None)`: `evaluators` maps a `prerequisite_type` to a [PrerequisiteEvaluator](/ometeotl/documentation/class-reference/model/transition/prerequisite-evaluator/). They are added to the two core evaluators (`resource`, `capability`) and replace a core type of the same name. The tool copies the mapping: later edits by the caller do not reach it, and no registry is shared between tools (there is no global registry). Keys must be non-empty strings and values evaluators (`TypeError` / `ValueError` otherwise).

Properties:
- `evaluators`: read-only view of the tool's registry.

What `evaluate` checks:
- **Temporal coexistence (F-11)**, through `TemporalValidator`: the actor's `validity` must cover `interaction_time`. By default it is the world's clock (F-39), so validity windows are expressed in steps; a caller may pass another time. An `Actor` that declares no `validity` exists at any time: the check passes, with `TEMP-UNBOUNDED` in its `issue_codes` so the basis stays visible.
- **Spatial coexistence (F-12)**, through `SpatialValidator`: the actor must be in `action.space_id`, and the action must belong to this world (`action.world_id == world.id`).
- **Each prerequisite**, by the evaluator registered for its type.

The two coexistence checks are not evaluators: no registry content or constructor argument can replace, skip or override them.

Nothing is reported as satisfied by default. Each of these is undetermined (`None`) with a diagnostic code:

| Case | Code |
|---|---|
| an explicit `interaction_time=None` | `TEMP-NO-INTERACTION-TIME` |
| a time or a stored validity that cannot be compared | `TEMP-NORMALIZATION-FAILED` |
| an actor the world does not hold, an object that is not an `Actor`, or a `validity` that is not a mapping | `TEMP-NO-VALIDITY` |
| an action whose actor, space or world id is empty | `TEMP-NO-ACTOR`, `SPATIAL-NO-ACTOR-OR-SPACE`, `SPATIAL-NO-WORLD-ID` |
| a prerequisite type with no evaluator | `PREREQ-UNKNOWN-TYPE` |
| a malformed prerequisite (not an `ActionPrerequisite`, non-string type or field name) | `PREREQ-MALFORMED` |
| an evaluator that raises | `PREREQ-EVALUATOR-ERROR` |
| an evaluator that returns something other than a verdict, or a verdict whose details are not plain JSON | `PREREQ-INVALID-EVALUATION` |

Evaluation is read-only and needs no authority token. In authority mode an evaluator cannot change the world's registry or graphs; the attributes of objects are not guarded, and leaving them alone is part of an evaluator's contract.

Not checked yet: the `validity` window of a membership. Presence in a space is a membership, whatever its window, for the actor (as in `SpatialValidator`) and for a resource alike (see `TICKETS.md`).

Raises:
- `TypeError` if `action` is not an `Action` or `world` not a `World`. A malformed prerequisite is reported, not raised.

Example:

```python
from ometeotl_core.model import (
    Action,
    ActionPrerequisite,
    Actor,
    AdmissibilityVerdict,
    DefaultActionAdmissibilityTool,
    PrerequisiteEvaluator,
    Resource,
    Space,
    World,
)

world = World(id="w")
world.add_space(Space(id="depot"))
alice = Actor(id="alice")
alice.attributes["validity"] = {"start": 0, "end": 10}
alice.add_tag("driver")
world.add_object_to_space(alice, "depot")
fuel = Resource(id="fuel")
fuel.attributes["quantity"] = 5
world.add_object_to_space(fuel, "depot")

action = Action(
    id="refuel-1",
    actor_id="alice",
    world_id="w",
    space_id="depot",
    prerequisites=[
        ActionPrerequisite("resource", "fuel", 3),  # at least 3 fuel in the depot
        ActionPrerequisite("capability", "driver"),  # alice has the tag
        ActionPrerequisite("licence", "heavy"),  # no evaluator for this type
    ],
)

tool = DefaultActionAdmissibilityTool()
result = tool.evaluate(action, world, interaction_time=5)
print(result.admissible)  # None: the licence cannot be checked
for check in result.coexistence:
    print(check.check, check.satisfied, check.code)
# temporal True TEMP-OK
# spatial True SPATIAL-OK
for prerequisite in result.prerequisites:
    print(prerequisite.prerequisite_type, prerequisite.satisfied, prerequisite.code)
# resource True RESOURCE-QUANTITY-OK
# capability True CAPABILITY-TAG
# licence None PREREQ-UNKNOWN-TYPE


class LicenceEvaluator(PrerequisiteEvaluator):
    """A domain rule, registered on one tool only."""

    def evaluate(self, prerequisite, action, world):
        actor = world.model_registry.get(action.actor_id)
        licences = actor.attributes.get("licences", [])
        if prerequisite.field_name in licences:
            return AdmissibilityVerdict(True, "LICENCE-OK", "licence held")
        return AdmissibilityVerdict(False, "LICENCE-MISSING", "licence not held")


alice.attributes["licences"] = ["heavy"]
domain_tool = DefaultActionAdmissibilityTool({"licence": LicenceEvaluator()})
print(domain_tool.evaluate(action, world, interaction_time=5).admissible)  # True
print(tool.evaluate(action, world, interaction_time=5).admissible)  # None
print(domain_tool.evaluate(action, world).coexistence[0].code)
# TEMP-OK: the default time is world.clock, 0 here
```

The objective transition ([DefaultTransitionTool](/ometeotl/documentation/class-reference/model/transition/default-transition-tool/)) applies an action only when its verdict is `True`: undetermined rejects it like `False`.

See also:
- [ActionAdmissibilityResult](/ometeotl/documentation/class-reference/model/transition/action-admissibility-result/)
- [PrerequisiteEvaluator](/ometeotl/documentation/class-reference/model/transition/prerequisite-evaluator/)
- [ActionPrerequisite](/ometeotl/documentation/class-reference/model/actions/action-prerequisite/)
