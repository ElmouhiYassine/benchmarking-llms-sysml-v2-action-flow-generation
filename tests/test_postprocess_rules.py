import os

import pytest

from experiment_runner.postprocess import repair_identifiers
from eval.workflow_parser import parse_sysml_workflow


IMPORTS = "private import MOSAICO::*;\nprivate import ScalarValues::*;\n"


def model(body):
    return IMPORTS + "package repairExample { action def Example {\n" + body + "\n} }"


def action(name="inspect", outputs=""):
    return (f'action {name} : Step {{ ::> description = "Inspect order status."; '
            f"agent = worker; {outputs} }}")


def sequential(declarations=None):
    return model(
        "part def WorkerAgent specializes SolutionAgent {}\nworker : WorkerAgent;\n"
        + (declarations or action())
        + "\nfirst start then inspect;\nfirst inspect then done;"
    )


def conditional(outputs="", guard="inspect.result"):
    return model(
        "part def WorkerAgent specializes SolutionAgent {}\nworker : WorkerAgent;\n"
        + action(outputs=outputs)
        + "\ndecide choice;\nfirst start then inspect;\nfirst inspect then choice;\n"
        + f"first choice;\nif {guard} then done;\nelse done;"
    )


def test_type_instance_collision_preserves_assignment_and_avoids_other_types():
    src = sequential().replace("WorkerAgent", "worker").replace(
        "worker : worker;", "part def workerType specializes SolutionAgent {}\nworker : worker;"
    )
    result = repair_identifiers(src)
    assert "part def workerType2 specializes SolutionAgent" in result.text
    assert "worker : workerType2;" in result.text
    assert "agent = worker;" in result.text
    assert any(r["type"] == "agent_type_collision" for r in result.as_dict()["repairs"])


@pytest.mark.parametrize("control", ["action worker : Step {}", "decide worker;", "fork worker;", "join worker;"])
def test_agent_node_collision_updates_assignments_only(control):
    src = sequential(action() + "\n" + control + "\naction workerAgent : Step {}")
    result = repair_identifiers(src)
    assert "workerAgent2 : WorkerAgent;" in result.text
    assert "agent = workerAgent2;" in result.text
    assert control in result.text
    assert "first start then inspect;" in result.text


def test_specializes_and_action_typing_repairs():
    src = sequential().replace("specializes SolutionAgent", "SolutionAgent").replace("inspect : Step", "inspect Step")
    result = repair_identifiers(src)
    assert "part def WorkerAgent specializes SolutionAgent" in result.text
    assert "action inspect : Step" in result.text
    assert {r["type"] for r in result.as_dict()["repairs"]} == {
        "missing_specializes_keyword", "missing_action_typing_colon",
    }


def test_spaced_action_uses_unique_reference_without_touching_description_or_comments():
    src = sequential().replace("action inspect :", "action in spect :")
    src = src.replace("Inspect order status.", "Keep in spect in this description.")
    src += "\n// action in spect : Step; first bad then wrong;"
    result = repair_identifiers(src)
    assert "action inspect : Step" in result.text
    assert '"Keep in spect in this description."' in result.text
    assert result.text.endswith("// action in spect : Step; first bad then wrong;")


def test_spaced_action_with_multiple_intended_references_is_not_guessed():
    src = sequential().replace("action inspect :", "action in spect :")
    src = src.replace("first inspect then done;", "first in_spect then done;")
    result = repair_identifiers(src)
    assert "action in spect :" in result.text
    assert any(i["type"] == "ambiguous_identifier" for i in result.issues)


def test_unique_underscore_reference_is_corrected():
    src = sequential().replace("first inspect then", "first in_spect then")
    result = repair_identifiers(src)
    assert "first inspect then done;" in result.text
    assert result.as_dict()["reference_changes"] is True


def test_guard_producer_and_flow_references_are_normalized_consistently():
    src = conditional().replace("inspect.result", "in_spect.result").replace("first inspect", "first in_spect")
    result = repair_identifiers(src)
    assert "if inspect.result then done;" in result.text
    assert "first inspect then choice;" in result.text
    assert "out result : Boolean;" in result.text


def test_reserved_action_name_does_not_rename_boolean_guard_keywords():
    src = conditional().replace("decide choice;", action("not") + "\ndecide choice;")
    src = src.replace("if inspect.result", "if not inspect.result")
    result = repair_identifiers(src)
    assert "action not_ : Step" in result.text
    assert "if not inspect.result then done;" in result.text
    assert "out result : Boolean;" in result.text


def test_reserved_output_rename_does_not_rewrite_decision_features():
    src = conditional(outputs="out end : Boolean;", guard="inspect.end and choice.end")
    result = repair_identifiers(src)
    assert "out end_ : Boolean;" in result.text
    assert "if inspect.end_ and choice.end then done;" in result.text
    assert any(i["type"] == "invalid_guard_producer" for i in result.issues)
    assert result.as_dict()["repairs"][0]["type"] == "identifier_rename"


def test_ambiguous_reference_and_control_node_are_never_selected():
    src = sequential(action() + "\n" + action("in_spect") + "\ndecide otherNode;")
    src = src.replace("first start then inspect;", "first start then in__spect;")
    src += "\nfirst other_Node then done;"
    result = repair_identifiers(src)
    assert "first start then in__spect;" in result.text
    assert "first other_Node then done;" in result.text
    assert not any(c[0] == "reference" for c in result.changes)


def test_numbered_occurrences_are_distinct_and_missing_occurrences_are_not_created():
    src = sequential(action("inspect1") + "\n" + action("inspect2"))
    src = src.replace("first start then inspect;", "first start then inspect_2;")
    src = src.replace("first inspect then done;", "first inspect3 then done;")
    result = repair_identifiers(src)
    assert "first start then inspect2;" in result.text
    assert "first inspect3 then done;" in result.text
    assert "action inspect1 :" in result.text and "action inspect2 :" in result.text
    assert "action inspect3 :" not in result.text


def test_multiple_guard_outputs_are_added_and_recorded_as_inferred_boolean():
    result = repair_identifiers(conditional(guard="inspect.ready and inspect.approved"))
    assert result.text.count("out ready : Boolean;") == 1
    assert result.text.count("out approved : Boolean;") == 1
    repairs = result.as_dict()["repairs"]
    assert len(repairs) == 2
    assert all(r["type"] == "missing_boolean_output" and r["inferred_type"] == "Boolean" for r in repairs)
    assert not result.issues


def test_existing_output_type_conflict_is_reported_not_rewritten():
    result = repair_identifiers(conditional(outputs="out result : String;"))
    assert result.text.count("out result : String;") == 1
    assert "out result : Boolean;" not in result.text
    assert any(i["type"] == "guard_output_type_conflict" for i in result.issues)


@pytest.mark.parametrize("outputs,guard", [
    ("out result : ScalarValues::Boolean;", "inspect.result"),
    ("out result : Real;", "inspect.result > 1"),
    ("out result : Integer;", "inspect.result < 1.5"),
])
def test_compatible_declared_types_are_not_flagged_or_rewritten(outputs, guard):
    src = conditional(outputs=outputs, guard=guard)
    result = repair_identifiers(src)
    assert result.text == src
    assert not result.issues


def test_mixed_scalar_guard_inference_is_per_reference():
    result = repair_identifiers(conditional(guard='inspect.category == "urgent" and inspect.ready'))
    assert "out category : String;" in result.text
    assert "out ready : Boolean;" in result.text


def test_contradictory_inferred_types_are_not_added():
    result = repair_identifiers(conditional(guard='inspect.result and inspect.result == "urgent"'))
    assert "out result :" not in result.text
    assert any(i["type"] == "guard_output_type_conflict" for i in result.issues)


def test_comparison_without_literal_does_not_invent_output_types():
    result = repair_identifiers(conditional(guard="inspect.result == inspect.other"))
    assert "out result :" not in result.text and "out other :" not in result.text
    assert any(i["type"] == "ambiguous_guard_output_type" for i in result.issues)


@pytest.mark.parametrize("guard", ["inspect.result + 1 > 2", "inspect.result()"])
def test_arithmetic_or_operation_call_is_not_guessed_as_boolean_output(guard):
    result = repair_identifiers(conditional(guard=guard))
    assert "out result :" not in result.text
    assert any(i["type"] == "ambiguous_guard_output_type" for i in result.issues)


@pytest.mark.parametrize("producer", ["choice", "absent", "forkNode", "joinNode"])
def test_nonaction_guard_producers_do_not_get_outputs(producer):
    src = conditional(guard=f"{producer}.result").replace("decide choice;", "decide choice;\nfork forkNode;\njoin joinNode;")
    result = repair_identifiers(src)
    assert "out result :" not in result.text
    assert any(i["type"] == "invalid_guard_producer" for i in result.issues)


def test_nested_feature_reference_is_not_guessed():
    result = repair_identifiers(conditional(guard="inspect.data.flag"))
    assert "out data :" not in result.text
    assert any(i["type"] == "unsupported_guard_reference" for i in result.issues)


def test_malformed_action_header_cannot_steal_another_actions_body():
    src = conditional(guard="broken.result").replace(
        "action inspect", "action broken : {}\naction inspect",
    )
    result = repair_identifiers(src)
    assert "out result :" not in result.text
    assert result.text == src
    assert any(i["type"] == "invalid_guard_producer" for i in result.issues)


def test_unbalanced_action_boundaries_do_not_receive_inferred_outputs():
    src = conditional().replace("agent = worker;  }", "agent = worker;")
    result = repair_identifiers(src)
    assert "out result :" not in result.text
    assert any(i["type"] == "unbalanced_braces" for i in result.issues)


def test_duplicate_actions_are_preserved_and_reported():
    src = sequential(action() + "\n" + action())
    result = repair_identifiers(src)
    assert result.text.count("action inspect : Step") == 2
    assert any(i["type"] == "duplicate_identifier" for i in result.issues)


def test_complete_statement_semicolons_are_restored():
    src = sequential().replace("worker : WorkerAgent;", "worker : WorkerAgent")
    src = src.replace("first start then inspect;", "first start then inspect")
    src = src.replace("first inspect then done;", "first inspect then done")
    result = repair_identifiers(src)
    assert result.text == sequential()


def test_consecutive_missing_semicolons_converge_in_one_repair_call():
    src = sequential().replace("worker : WorkerAgent;", "worker : WorkerAgent\nextra : WorkerAgent")
    src = src.replace("first start then inspect;", "decide d\nfork f\njoin j\nfirst start then inspect")
    result = repair_identifiers(src)
    assert "extra : WorkerAgent;" in result.text
    assert "decide d;\nfork f;\njoin j;" in result.text
    assert not repair_identifiers(result.text).changes


def test_missing_description_assignment_and_literal_newline():
    src = sequential().replace('::> description = "Inspect order status."',
                               '::> description "Inspect order status."')
    assert repair_identifiers(src).text == sequential()
    src = sequential().replace("Inspect order status.", "Inspect\norder status.")
    result = repair_identifiers(src)
    assert result.text == src and not result.changes


def test_valid_description_quotes_and_backslashes_are_untouched():
    src = sequential().replace("Inspect order status.", r'Inspect \"urgent\" orders in C:\\orders.')
    result = repair_identifiers(src)
    assert result.text == src and not result.changes


def test_agent_reference_error_is_reported_not_invented():
    src = sequential().replace("agent = worker;", "agent = absent;")
    result = repair_identifiers(src)
    assert result.text == src
    assert any(i["type"] == "unresolved_agent_reference" for i in result.issues)


def test_agent_does_not_shadow_builtin_start_and_agent_type_does_not_shadow_step():
    src = sequential().replace("worker", "start").replace("WorkerAgent", "Step")
    result = repair_identifiers(src)
    assert "part def StepType specializes SolutionAgent" in result.text
    assert "startAgent : StepType;" in result.text
    assert "action inspect : Step" in result.text
    assert "first start then inspect;" in result.text


def test_explicit_start_action_collision_is_reported_without_guessing_edges():
    src = sequential(action("start") + "\n" + action())
    result = repair_identifiers(src)
    assert result.text == src
    assert any(i["type"] == "builtin_node_collision" for i in result.issues)


def test_output_and_identifier_repairs_preserve_ir_edges_and_node_counts():
    src = conditional()
    result = repair_identifiers(src)
    before, after = parse_sysml_workflow(src), parse_sysml_workflow(result.text)
    for field in ("edges", "terminations", "decisions", "forks", "joins"):
        assert before[field] == after[field]
    assert set(before["actions"]) == set(after["actions"])


@pytest.mark.parametrize("src", [
    sequential(), conditional(), conditional(outputs="out result : Boolean;"),
    sequential().replace("specializes SolutionAgent", "SolutionAgent"),
    sequential().replace("first inspect then", "first in_spect then"),
    sequential().replace("WorkerAgent", "worker"),
    conditional(guard="inspect.ready and inspect.approved"),
    conditional(guard="inspect.end"),
])
def test_repairs_are_idempotent(src):
    first = repair_identifiers(src)
    second = repair_identifiers(first.text)
    assert second.text == first.text
    assert not second.changes


def test_valid_model_is_byte_for_byte_unchanged():
    src = conditional(outputs="out result : Boolean;")
    result = repair_identifiers(src)
    assert result.text == src
    assert result.changes == [] and result.issues == []


def test_multiple_workflow_scopes_are_left_unchanged_instead_of_global_renaming():
    src = sequential() + sequential().replace("repairExample", "secondPackage")
    result = repair_identifiers(src)
    assert result.text == src
    assert result.issues[0]["type"] == "unsupported_repair_scope"


def test_unexpected_structure_edit_rolls_back(monkeypatch):
    from experiment_runner import postprocess

    src = sequential()
    monkeypatch.setattr(postprocess, "_rename", lambda text, reserved: postprocess.RepairResult(
        text.replace("first start then inspect;", "first start then done;"),
        [("agent instance", "worker", "workerAgent", "test")],
    ))
    result = repair_identifiers(src)
    assert result.text == src and not result.changes
    assert result.issues[0]["type"] == "repair_rollback"


@pytest.mark.skipif(os.environ.get("RUN_SYSML_KERNEL_TESTS") != "1", reason="Opt-in real SysML kernel")
def test_repairs_with_actual_sysml_parser(record_property):
    from experiment_runner.evaluators import SyntacticValidity

    cases = [
        sequential(),
        sequential().replace("WorkerAgent", "worker"),
        sequential().replace("specializes SolutionAgent", "SolutionAgent"),
        sequential().replace("inspect : Step", "inspect Step"),
        sequential().replace("action inspect :", "action in spect :"),
        sequential().replace("first inspect then", "first in_spect then"),
        conditional(),
        conditional(guard="inspect.ready and inspect.approved"),
        sequential().replace("Inspect order status.", "Inspect\norder status."),
        sequential().replace("worker : WorkerAgent;", "worker : WorkerAgent"),
        sequential().replace("worker : WorkerAgent;", "inspect : WorkerAgent;").replace(
            "agent = worker;", "agent = inspect;"),
        sequential().replace("worker : WorkerAgent;", "choice : WorkerAgent;").replace(
            "agent = worker;", "agent = choice;").replace("first start", "decide choice;\nfirst start"),
        sequential().replace("worker", "start").replace("WorkerAgent", "Step"),
        sequential().replace('::> description =', '::> description'),
        conditional(outputs="out result : Boolean").replace("if inspect.result", "if not inspect.result"),
        conditional().replace("decide choice;", action("not") + "\ndecide choice;").replace(
            "if inspect.result", "if not inspect.result"),
    ]
    evaluator = SyntacticValidity()
    try:
        evaluator.open()
        outcomes = []
        for src in cases:
            repair = repair_identifiers(src)
            metrics, status = evaluator.evaluate({
                "generated_sysml": repair.text,
                "_direct_artifact": {"raw_sysml": src},
            }, {})
            assert status == "ok" and metrics["valid"], (metrics, repair.text)
            outcomes.append((metrics["raw_valid"], metrics["valid"]))
        record_property("kernel_fixture_count", len(cases))
        record_property("kernel_fixture_raw_valid", sum(r for r, _ in outcomes))
        record_property("kernel_fixture_post_repair_valid", sum(p for _, p in outcomes))
        print(f"Kernel fixtures: raw valid={sum(r for r, _ in outcomes)}/{len(cases)}, "
              f"post-repair valid={sum(p for _, p in outcomes)}/{len(cases)}")
    finally:
        evaluator.close()


@pytest.mark.skipif(os.environ.get("RUN_SYSML_KERNEL_TESTS") != "1", reason="Opt-in real SysML kernel")
def test_unrepaired_cases_with_actual_parser():
    from experiment_runner.evaluators import SyntacticValidity

    cases = [
        # The pilot kernel accepts this type conflict; the repair diagnostic must still report it.
        (conditional(outputs="out result : String;"), True),
        (conditional(guard="choice.result"), False),
        (sequential().replace("first inspect then", "first nonexistent then"), False),
    ]
    evaluator = SyntacticValidity()
    try:
        evaluator.open()
        for src, expected_valid in cases:
            repair = repair_identifiers(src)
            assert repair.text == src and repair.issues
            metrics, _ = evaluator.evaluate({
                "generated_sysml": repair.text, "_direct_artifact": {"raw_sysml": src},
            }, {})
            assert metrics["valid"] is expected_valid, metrics
            if not expected_valid:
                assert metrics["errors"]
    finally:
        evaluator.close()


def _flat(text):
    return " ".join(text.split())


def test_else_if_becomes_if_and_flow_preserved():
    src = _user_else_if_workflow()
    result = repair_identifiers(src)
    assert "else if" not in result.text
    assert "if initialStep.condition2 then branchB;" in _flat(result.text)
    assert "else branchC;" in _flat(result.text)
    assert not any(i["type"] == "repair_rollback" for i in result.issues)
    assert repair_identifiers(result.text).text == result.text


def test_float_becomes_real_only_in_type_position():
    src = sequential().replace("inspect : Step {", 'inspect : Step {\n out score : Float;').replace(
        "Inspect order status.", "Float check.")
    result = repair_identifiers(src)
    assert "out score : Real;" in result.text
    assert "Float check." in result.text
    assert "float" not in result.text.replace("Float check.", "")
    assert "scalar_type_alias" in [r["type"] for r in result.as_dict()["repairs"]]


def test_agent_keyword_forms():
    src = sequential().replace("worker : WorkerAgent;", "agent worker : WorkerAgent;")
    assert "agent worker :" not in repair_identifiers(src).text and "worker : WorkerAgent;" in repair_identifiers(src).text
    src = sequential().replace("agent = worker;", "agent worker;")
    assert "agent = worker;" in repair_identifiers(src).text


def test_bang_negation_in_guard_only():
    src = conditional(outputs="out result : Boolean").replace("if inspect.result", "if !inspect.result")
    result = repair_identifiers(src)
    assert "if not inspect.result" in result.text and "!" not in result.text
    assert repair_identifiers(result.text).text == result.text


def _user_else_if_workflow():
    return '''private import MOSAICO::*;
private import ScalarValues::*;

package WorkflowPackage {

    action def Workflow {

        part def workflowCoordinatorType specializes SolutionAgent {
        }

        workflowCoordinator : workflowCoordinatorType;

        action initialStep : Step {
            ::> description = "Perform the initial step.";
            agent = workflowCoordinator;
            out condition1 : Boolean;
            out condition2 : Boolean;
        }

        action branchA : Step {
            ::> description = "Execute branch A.";
            agent = workflowCoordinator;
        }

        action branchB : Step {
            ::> description = "Execute branch B.";
            agent = workflowCoordinator;
        }

        action branchC : Step {
            ::> description = "Execute branch C.";
            agent = workflowCoordinator;
        }

        decide routingDecision;

        first start then initialStep;
        first initialStep then routingDecision;

        first routingDecision;
            if initialStep.condition1 then branchA;
            else if initialStep.condition2 then branchB;
            else branchC;

        first branchA then done;
        first branchB then done;
        first branchC then done;
    }
}
'''


def test_else_with_guard_gets_if():
    src = _user_else_if_workflow().replace("else if initialStep", "else initialStep")
    result = repair_identifiers(src)
    assert "if initialStep.condition2 then branchB;" in _flat(result.text)
    assert "else branchC;" in _flat(result.text)
