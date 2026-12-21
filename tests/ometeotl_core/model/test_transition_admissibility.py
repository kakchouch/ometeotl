"""Tests for objective admissibility (F-37) in ometeotl_core.model.transition.

Result objects and their payloads are tested in
``test_transition_admissibility_results.py``.
"""

import inspect
import json
from datetime import datetime

import pytest

from ometeotl_core.model import (
    ActionAdmissibilityTool,
    ActionPrerequisite,
    Actor,
    AdmissibilityVerdict,
    DefaultActionAdmissibilityTool,
    PrerequisiteEvaluator,
    Resource,
    Space,
    TransitionRecord,
    default_prerequisite_evaluators,
)
from tests.ometeotl_core.model._admissibility_worlds import (
    build_world,
    evaluate,
    make_action,
    need,
)


@pytest.fixture(name="world")
def world_fixture():
    """A fresh world, built outside the artifact capture."""
    return build_world()


def verdict_of(result, index=0):
    """The result of the *index*-th prerequisite, as (satisfied, code)."""
    prerequisite = result.prerequisites[index]
    return prerequisite.satisfied, prerequisite.code


class Fixed(PrerequisiteEvaluator):
    """Evaluator that always answers with the verdict it was built with."""

    def __init__(self, verdict):
        self.verdict = verdict

    def evaluate(self, prerequisite, action, world):
        """Answer the fixed verdict."""
        return self.verdict


class Raising(PrerequisiteEvaluator):
    """Evaluator that fails with the exception it was built with."""

    def __init__(self, error):
        self.error = error

    def evaluate(self, prerequisite, action, world):
        """Raise."""
        raise self.error


class Mutating(PrerequisiteEvaluator):
    """Evaluator that tries to write to the world."""

    def evaluate(self, prerequisite, action, world):
        """Place the resource in another space, without any token."""
        world.place_object("wood", "s2")
        return AdmissibilityVerdict(True, "MUTATED", "mutated the world")


def yes(code="CUSTOM-OK"):
    """A satisfied verdict."""
    return AdmissibilityVerdict(True, code, "satisfied")


# ---------------------------------------------------------------------------
# Resource.quantity
# ---------------------------------------------------------------------------


def test_resource_quantity_defaults_to_zero_when_absent_or_null():
    """No stored quantity (or a null one) is 0.0, never an error."""
    resource = Resource(id="r")
    assert resource.quantity == 0.0
    resource.attributes["quantity"] = None
    assert resource.quantity == 0.0


@pytest.mark.parametrize("stored, expected", [(3, 3.0), (2.5, 2.5), (0, 0.0)])
def test_resource_quantity_reads_a_real_number_as_float(stored, expected):
    """An int or a float is read as a float."""
    resource = Resource(id="r")
    resource.attributes["quantity"] = stored
    assert resource.quantity == expected
    assert isinstance(resource.quantity, float)


@pytest.mark.parametrize(
    "stored, error",
    [
        ("5", TypeError),
        (True, TypeError),
        ([1], TypeError),
        (float("nan"), ValueError),
        (float("inf"), ValueError),
        (10**400, ValueError),
    ],
)
def test_resource_quantity_refuses_what_is_not_a_finite_number(stored, error):
    """A string, a bool, NaN and the infinities are not quantities."""
    resource = Resource(id="r")
    resource.attributes["quantity"] = stored
    with pytest.raises(error):
        _ = resource.quantity


# ---------------------------------------------------------------------------
# Coexistence (F-11, F-12)
# ---------------------------------------------------------------------------


def test_an_action_without_prerequisites_is_admissible_when_coexistence_holds(world):
    """Both coexistence checks pass: the action is admissible, nothing else asked."""
    result = evaluate(world)
    assert [(c.check, c.satisfied) for c in result.coexistence] == [
        ("temporal", True),
        ("spatial", True),
    ]
    assert not result.prerequisites
    assert result.admissible is True


def test_interaction_time_zero_is_a_time(world):
    """0 is a valid interaction time: it is checked, not treated as missing."""
    result = evaluate(world, time=0)
    assert result.coexistence[0].satisfied is True


def test_actor_outside_temporal_validity_is_inadmissible(world):
    """An interaction time after the actor's validity window fails F-11."""
    result = evaluate(world, time=11)
    temporal = result.coexistence[0]
    assert temporal.satisfied is False
    assert temporal.code == "TEMP-OUTSIDE-VALIDITY"
    assert temporal.details["issue_codes"] == ["TEMP-OUTSIDE-VALIDITY"]
    assert result.admissible is False


def test_temporal_check_accepts_iso_timestamps(world):
    """ISO timestamps are compared like the validator compares them."""
    world.model_registry.get("alice").attributes["validity"] = {
        "start": "2026-01-01T00:00:00+00:00",
        "end": "2026-12-31T00:00:00+00:00",
    }
    inside = evaluate(world, time="2026-06-01T00:00:00+00:00")
    outside = evaluate(world, time="2027-06-01T00:00:00+00:00")
    assert inside.coexistence[0].satisfied is True
    assert outside.coexistence[0].satisfied is False


@pytest.mark.parametrize("time", [[1, 2], datetime(2026, 1, 1)])
def test_unreadable_interaction_time_is_undetermined(world, time):
    """A time that cannot be compared proves nothing either way: None."""
    result = evaluate(world, time=time)
    assert result.coexistence[0].satisfied is None
    assert result.coexistence[0].code == "TEMP-NORMALIZATION-FAILED"
    assert result.admissible is None


def test_malformed_stored_validity_is_undetermined(world):
    """A validity the world stores in a form that cannot be compared: None."""
    world.model_registry.get("alice").attributes["validity"] = {"start": "yesterday"}
    result = evaluate(world)
    assert result.coexistence[0].satisfied is None
    assert result.coexistence[0].code == "TEMP-NORMALIZATION-FAILED"


def test_time_outside_validity_stays_a_failure_next_to_undetermined_codes(world):
    """Only the comparison failure is softened; being outside stays False."""
    assert evaluate(world, time=11).coexistence[0].satisfied is False


def test_action_of_another_world_fails_the_spatial_check(world):
    """An action names its world; evaluated against another one it is False."""
    action = make_action([need("resource", "wood", 2)])
    action.world_id = "other"
    result = DefaultActionAdmissibilityTool().evaluate(
        action, world, interaction_time=5
    )
    assert result.coexistence[1].satisfied is False
    assert result.coexistence[1].code == "SPATIAL-WORLD-MISMATCH"
    assert result.coexistence[1].details == {
        "action_world_id": "other",
        "world_id": "w",
    }
    assert result.admissible is False


@pytest.mark.parametrize(
    ("field", "temporal_code", "spatial_code"),
    [
        ("actor_id", "TEMP-NO-ACTOR", "SPATIAL-NO-ACTOR-OR-SPACE"),
        ("space_id", "TEMP-OK", "SPATIAL-NO-ACTOR-OR-SPACE"),
        ("world_id", "TEMP-OK", "SPATIAL-NO-WORLD-ID"),
    ],
)
def test_an_action_emptied_after_construction_is_never_admissible(
    world, field, temporal_code, spatial_code
):
    """The validators say nothing about an empty id; that is not a pass."""
    action = make_action()
    setattr(action, field, "")
    result = DefaultActionAdmissibilityTool().evaluate(
        action, world, interaction_time=5
    )
    temporal, spatial = result.coexistence
    assert (temporal.code, spatial.code) == (temporal_code, spatial_code)
    assert spatial.satisfied is None
    assert result.admissible is None


def test_missing_interaction_time_is_undetermined_not_passed(world):
    """Without a time the temporal check is None, whatever else holds."""
    result = evaluate(world, time=None)
    temporal = result.coexistence[0]
    assert temporal.satisfied is None
    assert temporal.code == "TEMP-NO-INTERACTION-TIME"
    assert result.coexistence[1].satisfied is True
    assert result.admissible is None


def test_interaction_time_defaults_to_the_world_clock(world):
    """F-39: without a time, the temporal check uses the world's clock."""
    tool = DefaultActionAdmissibilityTool()
    assert world.clock == 0
    assert tool.evaluate(make_action(), world).coexistence[0].code == "TEMP-OK"
    for step in range(11):  # alice is valid from 0 to 10
        world.record_step(TransitionRecord(step))
    late = tool.evaluate(make_action(), world).coexistence[0]
    assert (late.satisfied, late.code) == (False, "TEMP-OUTSIDE-VALIDITY")
    explicit = tool.evaluate(make_action(), world, interaction_time=5).coexistence[0]
    assert explicit.satisfied is True


def test_an_explicit_none_time_stays_undetermined(world):
    """Passing None on purpose is not the clock: the check is not run."""
    result = DefaultActionAdmissibilityTool().evaluate(
        make_action(), world, interaction_time=None
    )
    assert result.coexistence[0].code == "TEMP-NO-INTERACTION-TIME"
    assert result.admissible is None


def test_actor_without_validity_exists_at_any_time(world):
    """No declared validity is no constraint; the basis stays in the codes."""
    world.add_object_to_space(Actor(id="bob"), "s1")
    for time in (0, 5, 10**6):
        temporal = evaluate(world, actor_id="bob", time=time).coexistence[0]
        assert (temporal.satisfied, temporal.code) == (True, "TEMP-OK")
        assert temporal.details["issue_codes"] == ["TEMP-UNBOUNDED"]


@pytest.mark.parametrize("validity", ["always", ["0", "10"], 7])
def test_a_validity_that_is_no_mapping_is_undetermined(world, validity):
    """A declared but malformed validity proves nothing: None, never True."""
    bob = Actor(id="bob")
    bob.attributes["validity"] = validity
    world.add_object_to_space(bob, "s1")
    result = evaluate(world, actor_id="bob")
    assert result.coexistence[0].satisfied is None
    assert result.coexistence[0].code == "TEMP-NO-VALIDITY"
    assert result.admissible is None


def test_actor_not_in_the_action_space_is_inadmissible(world):
    """The actor must be present in the action's space (F-12)."""
    result = evaluate(world, space_id="s2")
    spatial = result.coexistence[1]
    assert spatial.satisfied is False
    assert spatial.code == "SPATIAL-ACTOR-NOT-IN-SPACE"
    assert result.admissible is False


def test_unknown_space_is_inadmissible(world):
    """An action in a space the world does not have fails F-12."""
    result = evaluate(world, space_id="nowhere")
    assert result.coexistence[1].satisfied is False
    assert result.coexistence[1].code == "SPATIAL-UNKNOWN-SPACE"


def test_unregistered_actor_is_not_admissible(world):
    """An actor the world does not know is neither present nor provably valid."""
    result = evaluate(world, actor_id="ghost")
    assert result.coexistence[0].satisfied is None
    assert result.coexistence[1].satisfied is False
    assert result.admissible is False


# ---------------------------------------------------------------------------
# Resource prerequisites
# ---------------------------------------------------------------------------


def test_resource_presence_is_satisfied_when_present_in_the_space(world):
    """No required value: the resource only has to be in the action's space."""
    result = evaluate(world, need("resource", "wood"))
    assert verdict_of(result) == (True, "RESOURCE-PRESENT")
    assert result.admissible is True


@pytest.mark.parametrize(
    "required, expected",
    [
        (0, (True, "RESOURCE-QUANTITY-OK")),
        (4.5, (True, "RESOURCE-QUANTITY-OK")),
        (5, (True, "RESOURCE-QUANTITY-OK")),
        (5.5, (False, "RESOURCE-QUANTITY-INSUFFICIENT")),
        (100, (False, "RESOURCE-QUANTITY-INSUFFICIENT")),
    ],
)
def test_resource_quantity_is_compared_with_the_required_minimum(
    world, required, expected
):
    """The stored quantity must be at least the required value (5 here)."""
    result = evaluate(world, need("resource", "wood", required))
    assert verdict_of(result) == expected
    assert result.prerequisites[0].details["available"] == 5.0


def test_resource_without_a_stored_quantity_has_none(world):
    """The default quantity is 0.0: a minimum above it fails, 0 passes."""
    world.add_object_to_space(Resource(id="iron"), "s1")
    assert verdict_of(evaluate(world, need("resource", "iron", 1))) == (
        False,
        "RESOURCE-QUANTITY-INSUFFICIENT",
    )
    assert verdict_of(evaluate(world, need("resource", "iron", 0)))[0] is True


def test_resource_absent_from_the_world_is_not_satisfied(world):
    """A resource the world does not know is missing, with a diagnostic."""
    result = evaluate(world, need("resource", "gold"))
    assert verdict_of(result) == (False, "RESOURCE-UNKNOWN")
    assert "not registered" in result.prerequisites[0].message
    assert result.admissible is False


def test_object_that_is_not_a_resource_is_not_a_resource(world):
    """An actor's id does not name a resource."""
    result = evaluate(world, need("resource", "alice"))
    assert verdict_of(result) == (False, "RESOURCE-UNKNOWN")
    assert "'actor'" in result.prerequisites[0].message


def test_resource_in_another_space_is_not_present(world):
    """Presence is in the action's space: stone is in s2, the action in s1."""
    result = evaluate(world, need("resource", "stone"))
    assert verdict_of(result) == (False, "RESOURCE-NOT-IN-SPACE")


def test_resource_registered_but_placed_nowhere_is_not_present(world):
    """Registered without a membership: not present anywhere."""
    world.register_object(Resource(id="lost"))
    result = evaluate(world, need("resource", "lost"))
    assert verdict_of(result) == (False, "RESOURCE-NOT-IN-SPACE")


def test_a_controlled_resource_is_not_a_present_one(world):
    """Presence is the ``occupies`` role: ``controls`` is another relation."""
    world.register_object(Resource(id="gold"))
    world.place_object("gold", "s1", role="controls")
    result = evaluate(world, need("resource", "gold"))
    assert verdict_of(result) == (False, "RESOURCE-NOT-IN-SPACE")
    world.place_object("gold", "s1", role="occupies")
    assert verdict_of(evaluate(world, need("resource", "gold")))[0] is True


@pytest.mark.parametrize(
    "required", ["3", True, False, float("nan"), float("inf"), [1], {"min": 1}]
)
def test_malformed_required_quantity_is_undetermined(world, required):
    """A required value that is no finite number is None, never a pass."""
    result = evaluate(world, need("resource", "wood", required))
    assert verdict_of(result) == (None, "RESOURCE-INVALID-REQUIRED-VALUE")
    assert result.admissible is None
    assert (
        result.prerequisites[0].details["required_value_type"]
        == type(required).__name__
    )


@pytest.mark.parametrize("stored", ["5", True, float("nan"), float("-inf"), [5]])
def test_malformed_stored_quantity_is_undetermined(world, stored):
    """A stored quantity that is no finite number is None, never a pass."""
    world.model_registry.get("wood").attributes["quantity"] = stored
    result = evaluate(world, need("resource", "wood", 1))
    assert verdict_of(result) == (None, "RESOURCE-INVALID-QUANTITY")
    assert result.admissible is None


def test_malformed_stored_quantity_does_not_matter_for_presence_only(world):
    """Without a required value the quantity is not read."""
    world.model_registry.get("wood").attributes["quantity"] = "lots"
    assert verdict_of(evaluate(world, need("resource", "wood")))[0] is True


def test_prerequisite_with_an_empty_field_name_does_not_crash(world):
    """A payload may declare an empty field name: the resource is just missing."""
    result = evaluate(world, need("resource", ""))
    assert verdict_of(result) == (False, "RESOURCE-UNKNOWN")
    assert result.prerequisites[0].field_name == ""


# ---------------------------------------------------------------------------
# Capability prerequisites
# ---------------------------------------------------------------------------


def test_capability_is_satisfied_by_a_tag(world):
    """A tag of the actor is a capability."""
    result = evaluate(world, need("capability", "scout"))
    assert verdict_of(result) == (True, "CAPABILITY-TAG")


def test_capability_is_satisfied_by_a_true_flag(world):
    """An attribute that is True is a capability."""
    result = evaluate(world, need("capability", "can_fly"))
    assert verdict_of(result) == (True, "CAPABILITY-FLAG")


@pytest.mark.parametrize("name", ["swim", "grounded"])
def test_capability_absent_is_not_satisfied(world, name):
    """No such tag, or a flag that is False: the actor lacks the capability."""
    result = evaluate(world, need("capability", name))
    assert verdict_of(result) == (False, "CAPABILITY-ABSENT")
    assert result.admissible is False


def test_capability_attribute_that_is_not_a_flag_is_undetermined(world):
    """A string is no boolean: ``"false"`` must not read as True or as False."""
    result = evaluate(world, need("capability", "rank"))
    assert verdict_of(result) == (None, "CAPABILITY-NOT-A-FLAG")
    assert result.prerequisites[0].details["attribute_type"] == "str"
    world.model_registry.get("alice").attributes["rank"] = "false"
    assert verdict_of(evaluate(world, need("capability", "rank")))[0] is None


@pytest.mark.parametrize(
    "name, required, expected",
    [
        ("level", 3, True),
        ("level", 3.0, True),
        ("level", 4, False),
        ("rank", "captain", True),
        ("rank", "private", False),
        ("can_fly", True, True),
        ("can_fly", 1, False),
        ("level", True, False),
        ("grounded", False, True),
        ("grounded", 0, False),
        ("swim", True, False),
    ],
)
def test_capability_with_a_required_value_compares_the_attribute(
    world, name, required, expected
):
    """The attribute must exist and equal the required value; a bool is no int."""
    result = evaluate(world, need("capability", name, required))
    assert result.prerequisites[0].satisfied is expected


def test_capability_with_a_required_value_does_not_read_tags(world):
    """A tag answers a bare capability only: a required value names an attribute."""
    result = evaluate(world, need("capability", "scout", True))
    assert verdict_of(result) == (False, "CAPABILITY-ABSENT")


def test_malformed_tags_are_not_read_one_character_at_a_time(world):
    """A string in place of the tag list must not give one tag per letter."""
    world.model_registry.get("alice").attributes["tags"] = "scout"
    assert verdict_of(evaluate(world, need("capability", "s")))[0] is False
    assert verdict_of(evaluate(world, need("capability", "scout")))[0] is False


def test_capability_of_an_unknown_actor_is_not_satisfied(world):
    """An actor the world does not know has no capability."""
    result = evaluate(world, need("capability", "scout"), actor_id="ghost")
    assert verdict_of(result) == (False, "CAPABILITY-UNKNOWN-ACTOR")


def test_capability_of_an_id_that_is_not_an_actor_is_not_satisfied(world):
    """The acting id must be an actor, not another kind of object."""
    result = evaluate(world, need("capability", "scout"), actor_id="wood")
    assert verdict_of(result) == (False, "CAPABILITY-UNKNOWN-ACTOR")


# ---------------------------------------------------------------------------
# Unknown types and overall verdict
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("prerequisite_type", ["perception", "space_rule", "tech", ""])
def test_unknown_prerequisite_type_is_undetermined_with_a_diagnostic(
    world, prerequisite_type
):
    """No evaluator for the type: None and a diagnostic, never satisfied."""
    result = evaluate(world, need(prerequisite_type, "x", 1))
    satisfied, code = verdict_of(result)
    assert (satisfied, code) == (None, "PREREQ-UNKNOWN-TYPE")
    assert prerequisite_type in result.prerequisites[0].message
    assert result.prerequisites[0].details["registered_types"] == [
        "capability",
        "resource",
    ]
    assert result.admissible is None
    assert result.admissible is not True


def test_unknown_type_does_not_hide_a_failed_check(world):
    """False wins over None: an unknown type next to a missing resource is False."""
    result = evaluate(world, need("tech", "x"), need("resource", "gold"))
    assert [p.satisfied for p in result.prerequisites] == [None, False]
    assert result.admissible is False


def test_unknown_type_with_everything_else_satisfied_is_not_admissible_yet(world):
    """One undetermined check keeps an otherwise perfect action at None."""
    result = evaluate(world, need("resource", "wood", 2), need("tech", "x"))
    assert result.admissible is None


def test_prerequisites_are_reported_in_declaration_order(world):
    """Index, type and field name follow ``action.prerequisites``, not the sort."""
    result = evaluate(
        world,
        need("capability", "scout"),
        need("resource", "wood"),
        need("perception", "z"),
    )
    assert [
        (p.index, p.prerequisite_type, p.field_name) for p in result.prerequisites
    ] == [(0, "capability", "scout"), (1, "resource", "wood"), (2, "perception", "z")]


def test_result_names_the_action(world):
    """The result carries the id of the evaluated action."""
    assert evaluate(world, action_id="move-7").action_id == "move-7"


# ---------------------------------------------------------------------------
# Registry (AM-4)
# ---------------------------------------------------------------------------


def test_a_registered_type_is_evaluated_by_its_evaluator(world):
    """A caller adds a type; its evaluator decides."""
    tool = DefaultActionAdmissibilityTool({"tech": Fixed(yes("TECH-OK"))})
    result = evaluate(world, need("tech", "bronze"), tool=tool)
    assert verdict_of(result) == (True, "TECH-OK")
    assert result.admissible is True


def test_evaluator_receives_the_prerequisite_the_action_and_the_world(world):
    """The evaluator's arguments are what the tool was asked to evaluate."""
    seen = []

    class Spy(PrerequisiteEvaluator):
        """Records its arguments."""

        def evaluate(self, prerequisite, action, world):
            """Record and satisfy."""
            seen.append((prerequisite, action, world))
            return yes()

    prerequisite = need("tech", "bronze", 2)
    action = make_action([prerequisite])
    DefaultActionAdmissibilityTool({"tech": Spy()}).evaluate(
        action, world, interaction_time=1
    )
    assert seen[0][0] is prerequisite
    assert seen[0][1] is action
    assert seen[0][2] is world


def test_registries_are_per_tool_instance(world):
    """A type registered on one tool is unknown to another (no global registry)."""
    with_tech = DefaultActionAdmissibilityTool({"tech": Fixed(yes())})
    without = DefaultActionAdmissibilityTool()
    assert verdict_of(evaluate(world, need("tech", "x"), tool=with_tech))[0] is True
    assert verdict_of(evaluate(world, need("tech", "x"), tool=without))[0] is None
    # Built after the first tool, a default tool is still the default.
    assert verdict_of(evaluate(world, need("tech", "x")))[0] is None


def test_tool_copies_the_registry_it_receives(world):
    """Editing the dict after construction does not change the tool."""
    registry = {"tech": Fixed(yes("FIRST"))}
    tool = DefaultActionAdmissibilityTool(registry)
    registry["tech"] = Fixed(AdmissibilityVerdict(False, "SECOND", "no"))
    registry["extra"] = Fixed(yes())
    registry["resource"] = Fixed(yes("HIJACK"))
    assert verdict_of(evaluate(world, need("tech", "x"), tool=tool)) == (True, "FIRST")
    assert verdict_of(evaluate(world, need("extra", "x"), tool=tool))[0] is None
    assert verdict_of(evaluate(world, need("resource", "gold"), tool=tool)) == (
        False,
        "RESOURCE-UNKNOWN",
    )
    registry.clear()
    assert "tech" in tool.evaluators


def test_tool_registry_view_is_read_only():
    """The registry a tool exposes cannot be edited through the view."""
    tool = DefaultActionAdmissibilityTool({"tech": Fixed(yes())})
    assert sorted(tool.evaluators) == ["capability", "resource", "tech"]
    with pytest.raises(TypeError):
        tool.evaluators["x"] = Fixed(yes())  # type: ignore[index]


def test_default_registry_is_a_fresh_dict_with_the_two_core_evaluators():
    """Editing the default registry of one call never reaches another."""
    first = default_prerequisite_evaluators()
    assert sorted(first) == ["capability", "resource"]
    first["tech"] = Fixed(yes())
    del first["resource"]
    assert sorted(default_prerequisite_evaluators()) == ["capability", "resource"]
    assert sorted(DefaultActionAdmissibilityTool().evaluators) == [
        "capability",
        "resource",
    ]


def test_core_evaluators_can_be_replaced(world):
    """``resource`` and ``capability`` are replaceable by the caller (AM-4)."""
    tool = DefaultActionAdmissibilityTool(
        {
            "resource": Fixed(yes("MY-RESOURCE")),
            "capability": Fixed(AdmissibilityVerdict(False, "MY-CAP", "never")),
        }
    )
    result = evaluate(
        world, need("resource", "gold"), need("capability", "scout"), tool=tool
    )
    assert [verdict_of(result, i) for i in (0, 1)] == [
        (True, "MY-RESOURCE"),
        (False, "MY-CAP"),
    ]
    # A tool that replaced nothing keeps the core evaluators.
    plain = evaluate(world, need("resource", "gold"))
    assert verdict_of(plain) == (False, "RESOURCE-UNKNOWN")


def test_coexistence_cannot_be_bypassed_through_the_registry(world):
    """Evaluators named temporal / spatial change nothing about F-11 / F-12."""
    always = Fixed(yes("FORCED"))
    tool = DefaultActionAdmissibilityTool(
        {"temporal": always, "spatial": always, "coexistence": always}
    )
    action = make_action([need("temporal", "x"), need("spatial", "x")], space_id="s2")
    result = tool.evaluate(action, world, interaction_time=99)
    assert [c.satisfied for c in result.coexistence] == [False, False]
    assert [p.satisfied for p in result.prerequisites] == [True, True]
    assert result.admissible is False


def test_coexistence_cannot_be_replaced_or_disabled_by_an_argument():
    """The tool takes a registry and nothing else: no way to swap the validators."""
    parameters = inspect.signature(DefaultActionAdmissibilityTool.__init__).parameters
    assert list(parameters) == ["self", "evaluators"]


@pytest.mark.parametrize(
    "evaluators, error",
    [
        ([("tech", None)], TypeError),
        ("tech", TypeError),
        ({"tech": object()}, TypeError),
        ({"tech": lambda *args: None}, TypeError),
        ({5: Fixed(yes())}, TypeError),
        ({"": Fixed(yes())}, ValueError),
    ],
)
def test_malformed_registries_are_refused(evaluators, error):
    """A registry must map non-empty type names to PrerequisiteEvaluators."""
    with pytest.raises(error):
        DefaultActionAdmissibilityTool(evaluators)


# ---------------------------------------------------------------------------
# Failing evaluators
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        ValueError("boom"),
        TypeError("bad"),
        KeyError("k"),
        ZeroDivisionError(),
        RecursionError(),
    ],
)
def test_a_failing_evaluator_is_undetermined_not_a_crash_nor_a_pass(world, error):
    """An evaluator that raises is reported as None with the exception type."""
    tool = DefaultActionAdmissibilityTool({"tech": Raising(error)})
    result = evaluate(world, need("tech", "x"), need("resource", "wood"), tool=tool)
    assert verdict_of(result) == (None, "PREREQ-EVALUATOR-ERROR")
    assert result.prerequisites[0].details["exception_type"] == type(error).__name__
    assert type(error).__name__ in result.prerequisites[0].message
    # The other prerequisites are still evaluated.
    assert verdict_of(result, 1)[0] is True
    assert result.admissible is None


def test_an_evaluator_returning_a_bare_bool_is_not_believed(world):
    """Only an AdmissibilityVerdict is an answer: True is not one."""
    tool = DefaultActionAdmissibilityTool({"tech": Fixed(True)})
    result = evaluate(world, need("tech", "x"), tool=tool)
    assert verdict_of(result) == (None, "PREREQ-INVALID-EVALUATION")
    assert result.prerequisites[0].details["returned_type"] == "bool"
    assert result.admissible is None


def test_an_evaluator_building_an_invalid_verdict_is_undetermined(world):
    """A verdict without a message cannot be built: the failure is reported."""

    class Mute(PrerequisiteEvaluator):
        """Answers with a verdict that explains nothing."""

        def evaluate(self, prerequisite, action, world):
            """Build an invalid verdict."""
            return AdmissibilityVerdict(True, "CODE", "")

    tool = DefaultActionAdmissibilityTool({"tech": Mute()})
    result = evaluate(world, need("tech", "x"), tool=tool)
    assert verdict_of(result) == (None, "PREREQ-EVALUATOR-ERROR")


# ---------------------------------------------------------------------------
# Read-only evaluation
# ---------------------------------------------------------------------------


def test_evaluation_leaves_the_world_unchanged(world):
    """Evaluating, with every kind of prerequisite, does not touch the world."""
    before = json.dumps(world.to_dict(), sort_keys=True)
    evaluate(
        world,
        need("resource", "wood", 2),
        need("resource", "gold"),
        need("capability", "scout"),
        need("tech", "x"),
        time=3,
    )
    evaluate(world, space_id="s2", time=50)
    assert json.dumps(world.to_dict(), sort_keys=True) == before


def test_evaluation_needs_no_authority_token(world):
    """In authority mode the tool reads the world without any token."""
    world.enable_authority_mode("secret")
    before = json.dumps(world.to_dict(), sort_keys=True)
    result = evaluate(world, need("resource", "wood", 2), need("capability", "scout"))
    assert result.admissible is True
    assert json.dumps(world.to_dict(), sort_keys=True) == before


def test_an_evaluator_cannot_write_to_a_world_in_authority_mode(world):
    """The tool holds no token: a writing evaluator is refused and reported."""
    world.enable_authority_mode("secret")
    before = json.dumps(world.to_dict(), sort_keys=True)
    tool = DefaultActionAdmissibilityTool({"tech": Mutating()})
    result = evaluate(world, need("tech", "x"), tool=tool)
    assert verdict_of(result) == (None, "PREREQ-EVALUATOR-ERROR")
    assert result.prerequisites[0].details["exception_type"] == "PermissionError"
    assert json.dumps(world.to_dict(), sort_keys=True) == before


def test_evaluation_does_not_alias_the_world_in_the_result(world):
    """Editing the world afterwards does not change an earlier result."""
    result = evaluate(world, need("resource", "wood", 2))
    snapshot = result.to_dict()
    world.model_registry.get("wood").attributes["quantity"] = 0
    assert result.to_dict() == snapshot


def test_evaluation_is_deterministic(world):
    """The same input gives the same result, and the same canonical text."""
    prerequisites = [need("resource", "wood", 2), need("tech", "x")]
    first = evaluate(world, *prerequisites)
    second = evaluate(build_world(), *prerequisites)
    assert first == second
    assert json.dumps(first.to_dict(), sort_keys=True) == json.dumps(
        second.to_dict(), sort_keys=True
    )


def test_registry_insertion_order_does_not_change_the_result(world):
    """Diagnostics list the registered types sorted, whatever the order given."""
    one = DefaultActionAdmissibilityTool({"b": Fixed(yes()), "a": Fixed(yes())})
    two = DefaultActionAdmissibilityTool({"a": Fixed(yes()), "b": Fixed(yes())})
    assert evaluate(world, need("zzz", "x"), tool=one) == evaluate(
        world, need("zzz", "x"), tool=two
    )


# ---------------------------------------------------------------------------
# Arguments
# ---------------------------------------------------------------------------


def test_tool_is_an_admissibility_tool():
    """The default tool implements the abstract contract."""
    assert isinstance(DefaultActionAdmissibilityTool(), ActionAdmissibilityTool)
    assert inspect.isabstract(ActionAdmissibilityTool)


@pytest.mark.parametrize("action", [None, {"id": "a"}, "a1"])
def test_evaluating_something_that_is_not_an_action_is_refused(world, action):
    """The tool evaluates an Action, nothing else."""
    with pytest.raises(TypeError):
        DefaultActionAdmissibilityTool().evaluate(action, world, interaction_time=1)


@pytest.mark.parametrize("not_a_world", [None, {}, Space(id="s")])
def test_evaluating_against_something_that_is_not_a_world_is_refused(not_a_world):
    """A Space is not a World: the tool needs the real world."""
    with pytest.raises(TypeError):
        DefaultActionAdmissibilityTool().evaluate(make_action(), not_a_world)


def _prerequisite_written_after_construction(**fields):
    """Construction refuses these values; only a later write produces them."""
    prerequisite = ActionPrerequisite("resource", "wood")
    for name, value in fields.items():
        setattr(prerequisite, name, value)
    return prerequisite


@pytest.mark.parametrize(
    ("entry", "reported"),
    [
        ({"prerequisite_type": "resource"}, ("", "")),
        (ActionPrerequisite(None, "wood"), ("", "wood")),
        (_prerequisite_written_after_construction(field_name=7), ("resource", "")),
    ],
)
def test_a_malformed_prerequisite_is_undetermined_not_an_abort(world, entry, reported):
    """One bad entry is reported; the others and the checks are still run."""
    action = make_action([need("resource", "wood", 2)])
    action.prerequisites.append(entry)
    result = DefaultActionAdmissibilityTool().evaluate(
        action, world, interaction_time=5
    )
    assert result.prerequisites[0].satisfied is True
    bad = result.prerequisites[1]
    assert (bad.satisfied, bad.code) == (None, "PREREQ-MALFORMED")
    assert (bad.prerequisite_type, bad.field_name) == reported
    assert [check.code for check in result.coexistence] == ["TEMP-OK", "SPATIAL-OK"]
    assert result.admissible is None
    assert json.loads(json.dumps(result.to_dict(), allow_nan=False))


def test_capability_required_value_that_is_not_finite_is_undetermined(world):
    """NaN equals nothing: as for a resource, the answer is None, not False."""
    for required in (float("nan"), float("inf")):
        result = evaluate(world, need("capability", "level", required))
        assert verdict_of(result) == (None, "CAPABILITY-INVALID-REQUIRED-VALUE")


@pytest.mark.parametrize(
    "details",
    [
        {"n": float("nan")},
        {"n": float("inf")},
        {"s": {1, 2}},
        {"o": object()},
        {"nested": [{"deep": float("-inf")}]},
        {1: "key"},
    ],
)
def test_an_evaluator_whose_details_cannot_export_is_undetermined(world, details):
    """A verdict that no export could write is never kept, even if satisfied."""

    class Dirty(PrerequisiteEvaluator):
        """Builds a verdict carrying details that are not plain JSON."""

        def evaluate(self, prerequisite, action, world):
            """Answer True with unexportable details."""
            return AdmissibilityVerdict(True, "DIRTY", "dirty", details)

    tool = DefaultActionAdmissibilityTool({"dirty": Dirty()})
    result = evaluate(world, need("dirty", "x"), tool=tool)
    assert result.prerequisites[0].satisfied is None
    assert result.admissible is None
    assert json.loads(json.dumps(result.to_dict(), allow_nan=False))


def test_details_edited_after_the_verdict_was_built_are_checked_again(world):
    """An evaluator cannot slip a NaN in once its verdict passed the checks."""

    class Late(PrerequisiteEvaluator):
        """Edits the details of its verdict after building it."""

        def evaluate(self, prerequisite, action, world):
            """Answer True, then corrupt the details."""
            verdict = AdmissibilityVerdict(True, "LATE", "late", {"n": 1})
            verdict.details["n"] = float("nan")
            return verdict

    tool = DefaultActionAdmissibilityTool({"late": Late()})
    result = evaluate(world, need("late", "x"), tool=tool)
    assert verdict_of(result) == (None, "PREREQ-INVALID-EVALUATION")
    assert json.loads(json.dumps(result.to_dict(), allow_nan=False))


def test_presence_ignores_membership_validity_like_the_spatial_validator(world):
    """Membership time windows are not read yet, for actor and resource alike.

    Pinned so that making presence time-aware is a deliberate change made in
    one place for both (see TICKETS.md), not a drift of one of them.
    """
    for membership in world.space_object_graph.object_memberships:
        membership.validity = {"start": 0, "end": 3}
    result = evaluate(world, need("resource", "wood"), time=5)
    assert result.coexistence[1].satisfied is True
    assert verdict_of(result) == (True, "RESOURCE-PRESENT")
