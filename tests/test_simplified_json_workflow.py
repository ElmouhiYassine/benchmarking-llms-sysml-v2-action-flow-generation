"""Tests for the simplified node/edge JSON workflow contract."""
import copy
import json
import os

import pytest

from json_workflow import (
    JSON_SCHEMA, VERSION, WorkflowConversionError, WorkflowError, WorkflowJSONParseError,
    WorkflowValidationError, assign_names, normalize_name, parse_workflow, validate_workflow,
    workflow_to_sysml,
)


def sequence():
    return {
        "package": "requestWorkflow",
        "agents": [{"id": "worker", "type": "SolutionAgent"}],
        "nodes": [
            {"id": "begin", "type": "start", "name": "Start"},
            {"id": "receive", "type": "action", "name": "Receive request",
             "description": "Receive a request.", "agent": "worker"},
            {"id": "finish", "type": "end", "name": "End"},
        ],
        "edges": [{"from": "begin", "to": "receive"}, {"from": "receive", "to": "finish"}],
    }


def conditional():
    data = sequence()
    data["nodes"].insert(2, {
        "id": "decision", "type": "decision", "name": "Approval decision",
    })
    data["nodes"][1]["outputs"] = [{"name": "approved", "type": "Boolean"}]
    data["nodes"].insert(3, {
        "id": "accept", "type": "action", "name": "Accept",
        "description": "Accept the request.", "agent": "worker",
    })
    data["nodes"].insert(4, {
        "id": "reject", "type": "action", "name": "Reject",
        "description": "Reject the request.", "agent": "worker",
    })
    data["edges"] = [
        {"from": "begin", "to": "receive"},
        {"from": "receive", "to": "decision"},
        {"from": "decision", "to": "accept", "condition": "receive.approved"},
        {"from": "decision", "to": "reject", "condition": "else"},
        {"from": "accept", "to": "finish"},
        {"from": "reject", "to": "finish"},
    ]
    data["nodes"][-1]["merge"] = "alternative"
    return data


def assert_invalid(data, message):
    with pytest.raises(WorkflowValidationError) as exc:
        validate_workflow(data)
    assert message in str(exc.value)


def test_public_contract_and_strict_json_parser():
    assert VERSION == "json_workflow_v2"
    assert JSON_SCHEMA["required"] == ["package", "agents", "nodes", "edges"]
    assert issubclass(WorkflowJSONParseError, WorkflowError)
    assert issubclass(WorkflowValidationError, WorkflowError)
    assert issubclass(WorkflowConversionError, WorkflowError)
    assert parse_workflow(json.dumps(sequence())) == sequence()
    with pytest.raises(WorkflowJSONParseError):
        parse_workflow('{"package":"a","package":"b"}')


def test_validation_defaults_outputs_without_mutating_input():
    data = sequence()
    original = copy.deepcopy(data)
    result = validate_workflow(data)
    assert data == original
    assert result is not data
    action = next(node for node in result["nodes"] if node["type"] == "action")
    assert action["outputs"] == []


def test_required_shape_and_unknown_fields_are_strict():
    data = sequence()
    del data["nodes"][1]["description"]
    assert_invalid(data, "missing required key 'description'")

    data = sequence()
    data["nodes"][1]["outputs"] = [{"name": "result", "type": "Boolean", "extra": True}]
    assert_invalid(data, "unknown key 'extra'")

    data = sequence()
    data["nodes"][1]["extra"] = True
    assert_invalid(data, "unknown key 'extra'")

    data = sequence()
    data["nodes"][0]["description"] = "not allowed"
    assert_invalid(data, "unknown key 'description'")


def test_action_agent_is_required_and_must_be_declared():
    data = sequence()
    del data["nodes"][1]["agent"]
    assert_invalid(data, "missing required key 'agent'")

    data = sequence()
    data["nodes"][1]["agent"] = "undeclared"
    assert_invalid(data, "undeclared agent 'undeclared'")


def test_references_and_agent_declarations_are_checked():
    data = sequence()
    data["nodes"][1]["agent"] = "missingAgent"
    assert_invalid(data, "undeclared agent 'missingAgent'")

    data = sequence()
    data["edges"][0]["to"] = "missingNode"
    assert_invalid(data, "undeclared node 'missingNode'")

    data = sequence()
    data["agents"].append({"id": "worker", "type": "OtherAgent"})
    assert_invalid(data, "duplicate id 'worker'")


def test_boolean_decision_guards_render_as_truthy_reference_and_else():
    sysml = workflow_to_sysml(conditional())
    assert "if receive.approved then accept_;" in sysml
    assert "else reject;" in sysml
    assert "merge " not in sysml
    assert "decide finishMerge;" in sysml
    assert "else done;" in sysml


@pytest.mark.parametrize("condition,message", [
    ("receive.approved == true", "exact actionId.output reference"),
    ("not receive.approved", "exact actionId.output reference"),
    ("receive.missing", "undeclared Boolean output"),
])
def test_guard_syntax_and_output_references_are_not_repaired(condition, message):
    data = conditional()
    data["edges"][2]["condition"] = condition
    assert_invalid(data, message)

    data = conditional()
    data["nodes"][1]["outputs"][0]["type"] = "String"
    assert_invalid(data, "must reference a Boolean output")


def test_duplicate_edges_and_duplicate_or_contradictory_guards_are_rejected():
    data = sequence()
    data["edges"].append({"from": "begin", "to": "receive"})
    assert_invalid(data, "duplicate edge")

    data = conditional()
    data["edges"][3]["condition"] = "receive.approved"
    assert_invalid(data, "duplicate or contradictory guard")

    data = conditional()
    data["edges"][3]["to"] = "accept"
    data["edges"][3]["condition"] = "else"
    assert_invalid(data, "duplicate edge")

    data = sequence()
    data["nodes"].insert(1, {"id": "beginAgain", "type": "start", "name": "Another start"})
    data["edges"].append({"from": "beginAgain", "to": "receive"})
    assert_invalid(data, "duplicate after endpoint/control mapping")

    data = sequence()
    data["nodes"][1]["split"] = "parallel"
    data["nodes"].insert(2, {"id": "secondEnd", "type": "end", "name": "Second end"})
    data["edges"] = [
        {"from": "begin", "to": "receive"},
        {"from": "receive", "to": "finish"},
        {"from": "receive", "to": "secondEnd"},
    ]
    assert_invalid(data, "duplicate after endpoint/control mapping")


def test_parallel_split_inserts_a_fork_and_collision_free_name():
    data = sequence()
    data["nodes"][0]["split"] = "parallel"
    data["nodes"].insert(2, {
        "id": "left", "type": "action", "name": "Work",
        "description": "Do left work.", "agent": "worker",
    })
    data["nodes"].insert(3, {
        "id": "right", "type": "action", "name": "Work",
        "description": "Do right work.", "agent": "worker",
    })
    data["edges"] = [
        {"from": "begin", "to": "receive"},
        {"from": "begin", "to": "left"},
        {"from": "begin", "to": "right"},
        {"from": "receive", "to": "finish"},
        {"from": "left", "to": "finish"},
        {"from": "right", "to": "finish"},
    ]
    data["nodes"][-1]["merge"] = "synchronize"
    names = assign_names(validate_workflow(data))
    assert names.nodes["left"] == "left"
    assert names.nodes["right"] == "right"
    sysml = workflow_to_sysml(data)
    assert "fork beginFork;" in sysml
    assert "first start then beginFork;" in sysml
    assert "first beginFork then left;" in sysml
    assert "join finishMerge;" in sysml


def test_ids_are_authoritative_and_normalized_collisions_are_deterministic():
    data = {
        "package": "idNaming",
        "agents": [{"id": "coordinator", "type": "SolutionAgent"}],
        "nodes": [
            {"id": "s", "type": "start", "name": "Entry", "split": "parallel"},
            {"id": "stage one", "type": "action", "name": "Descriptive first label",
             "description": "First.", "agent": "coordinator"},
            {"id": "stage-one", "type": "action", "name": "Descriptive second label",
             "description": "Second.", "agent": "coordinator"},
            {"id": "e", "type": "end", "name": "Exit"},
        ],
        "edges": [
            {"from": "s", "to": "stage one"}, {"from": "s", "to": "stage-one"},
            {"from": "stage one", "to": "e"}, {"from": "stage-one", "to": "e"},
        ],
    }
    names = assign_names(validate_workflow(data))
    assert names.nodes["stage one"] == "stage_one"
    assert names.nodes["stage-one"] == "stage_one_2"
    sysml = workflow_to_sysml(data)
    assert "action stage_one : Step" in sysml
    assert "action stage_one_2 : Step" in sysml
    assert "Descriptive_first_label" not in sysml


def test_merge_requirements_and_node_kind_restrictions():
    data = conditional()
    data["nodes"][-1] = {
        "id": "finish", "type": "action", "name": "Finish",
        "description": "Finish the request.", "agent": "worker",
    }
    data["nodes"].append({"id": "end", "type": "end", "name": "End"})
    data["edges"][-2:] = [{"from": "accept", "to": "finish"},
                          {"from": "reject", "to": "finish"}]
    data["edges"].append({"from": "finish", "to": "end"})
    assert_invalid(data, "multiple incoming edges require an explicit merge")

    data = sequence()
    data["nodes"][0]["merge"] = "synchronize"
    assert_invalid(data, "unknown key 'merge'")

    data = sequence()
    data["nodes"][1]["split"] = "parallel"
    assert_invalid(data, "requires at least two outgoing edges")


def test_multiple_explicit_starts_and_ends_map_to_builtins():
    data = {
        "package": "multiplePaths",
        "agents": [{"id": "coordinator", "type": "SolutionAgent"}],
        "nodes": [
            {"id": "s1", "type": "start", "name": "First start"},
            {"id": "s2", "type": "start", "name": "Second start"},
            {"id": "a", "type": "action", "name": "First action", "description": "A.",
             "agent": "coordinator"},
            {"id": "b", "type": "action", "name": "Second action", "description": "B.",
             "agent": "coordinator"},
            {"id": "e1", "type": "end", "name": "First end"},
            {"id": "e2", "type": "end", "name": "Second end"},
        ],
        "edges": [
            {"from": "s1", "to": "a"}, {"from": "s2", "to": "b"},
            {"from": "a", "to": "e1"}, {"from": "b", "to": "e2"},
        ],
    }
    sysml = workflow_to_sysml(data)
    assert "first start then a;" in sysml
    assert "first start then b;" in sysml
    assert "first a then done;" in sysml
    assert "first b then done;" in sysml


def test_generic_solution_agent_is_direct_instance_and_names_are_normalized():
    data = sequence()
    data["package"] = "library"
    data["agents"] = [{"id": "coordinator", "type": "SolutionAgent"}]
    data["nodes"][1]["agent"] = "coordinator"
    data["nodes"][1]["id"] = "library"
    data["nodes"][1]["name"] = "library"
    data["edges"][0]["to"] = "library"
    data["edges"][1]["from"] = "library"
    assert normalize_name("library") == "library_"
    sysml = workflow_to_sysml(data)
    assert "package library_ {" in sysml
    assert "part def SolutionAgent" not in sysml
    assert "coordinator : SolutionAgent;" in sysml
    assert "worker : SolutionAgent;" not in sysml
    assert "agent = coordinator;" in sysml
    assert "action library__2 : Step" in sysml


def test_specialized_agent_type_is_declared_once_and_referenced_by_instance():
    data = sequence()
    data["agents"] = [
        {"id": "worker", "type": "Worker"},
        {"id": "reviewer", "type": "Worker"},
    ]
    data["nodes"][1]["agent"] = "worker"
    sysml = workflow_to_sysml(data)
    assert sysml.count("part def Worker specializes SolutionAgent {") == 1
    assert "worker : Worker;" in sysml
    assert "reviewer : Worker;" in sysml


def test_cycle_with_an_exit_is_valid_but_unreachable_nodes_are_not():
    data = {
        "package": "loopWorkflow",
        "agents": [{"id": "worker", "type": "SolutionAgent"}],
        "nodes": [
            {"id": "s", "type": "start", "name": "Start"},
            {"id": "check", "type": "action", "name": "Check", "description": "Check.",
             "agent": "worker",
             "outputs": [{"name": "ready", "type": "Boolean"}]},
            {"id": "decision", "type": "decision", "name": "Decision", "merge": "synchronize"},
            {"id": "retry", "type": "action", "name": "Retry", "description": "Retry.",
             "agent": "worker"},
            {"id": "finish", "type": "action", "name": "Finish", "description": "Finish.",
             "agent": "worker"},
            {"id": "e", "type": "end", "name": "End"},
        ],
        "edges": [
            {"from": "s", "to": "check"}, {"from": "check", "to": "decision"},
            {"from": "decision", "to": "retry", "condition": "check.ready"},
            {"from": "decision", "to": "finish", "condition": "else"},
            {"from": "retry", "to": "decision"}, {"from": "finish", "to": "e"},
        ],
    }
    validate_workflow(data)
    sysml = workflow_to_sysml(data)
    assert "join decisionMerge;" in sysml
    data["nodes"].append({"id": "lost", "type": "action", "name": "Lost",
                          "description": "Lost.", "agent": "worker"})
    assert_invalid(data, "not reachable from any start node")


@pytest.mark.skipif(
    os.environ.get("RUN_SYSML_KERNEL_TESTS") != "1",
    reason="Set RUN_SYSML_KERNEL_TESTS=1 to run the existing SysML kernel",
)
def test_generated_workflows_pass_the_existing_sysml_kernel():
    from experiment_runner.evaluators import SyntacticValidity

    evaluator = SyntacticValidity()
    try:
        evaluator.open()
        from json_workflow.examples import complete_example

        for workflow in (sequence(), conditional(), complete_example()):
            metrics, status = evaluator.evaluate(
                {"generated_sysml": workflow_to_sysml(workflow)}, {}
            )
            assert status == "ok"
            assert metrics["valid"], (metrics["errors"], workflow)
    finally:
        evaluator.close()
