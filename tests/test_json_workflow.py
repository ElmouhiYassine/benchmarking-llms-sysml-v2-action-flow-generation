"""Tests for the simplified JSON workflow schema, validator, and SysML converter."""
import copy
import json
import os

import pytest

from json_workflow import (
    JSON_SCHEMA, RESERVED_NAMES, VERSION, WorkflowConversionError, WorkflowError,
    WorkflowJSONParseError, WorkflowValidationError, assign_names, normalize_name, parse_workflow,
    validate_workflow, workflow_to_sysml,
)
from json_workflow.fixtures import FIXTURES, binary, fixture_workflows, loop, sequential, with_merge


POSITIVE = list(FIXTURES.values())


def assert_error(data, fragment):
    with pytest.raises(WorkflowValidationError) as info:
        validate_workflow(data)
    assert any(fragment in error for error in info.value.errors), info.value.errors


def test_public_api_and_schema_declare_the_simplified_contract():
    assert VERSION == "json_workflow_v2"
    for error_type in (WorkflowJSONParseError, WorkflowValidationError, WorkflowConversionError):
        assert issubclass(error_type, WorkflowError)
    assert len({WorkflowJSONParseError, WorkflowValidationError, WorkflowConversionError}) == 3
    assert JSON_SCHEMA["additionalProperties"] is False
    assert JSON_SCHEMA["required"] == ["package", "agents", "nodes", "edges"]
    json.dumps(JSON_SCHEMA)


@pytest.mark.parametrize("factory", POSITIVE)
def test_fixtures_validate_convert_deterministically_without_mutating_input(factory):
    data = factory()
    original = copy.deepcopy(data)
    validated = validate_workflow(data)
    assert data == original
    assert validated is not data
    assert validated["package"] == data["package"]
    first = workflow_to_sysml(data)
    assert first == workflow_to_sysml(copy.deepcopy(data)) == workflow_to_sysml(validated)
    assert first.startswith("private import MOSAICO::*;\nprivate import ScalarValues::*;\n")
    assert first.endswith("}\n")


def test_parse_accepts_workflow_json_and_rejects_non_strict_json():
    data = sequential()
    text = json.dumps(data)
    assert parse_workflow(f"  \n{text}\n") == data
    assert validate_workflow(parse_workflow(text))["package"] == data["package"]
    for invalid in (
        "```json\n{}\n```",
        '{"package":"p","package":"q"}',
        '{"value":NaN}',
        '{"value":1e400}',
        '{"nodes":[{"nested":{"id":1,"id":2}}]}',
        "[1, 2]",
        "",
    ):
        with pytest.raises(WorkflowJSONParseError):
            parse_workflow(invalid)


def test_top_level_required_keys_and_unknown_properties():
    for key in ("package", "agents", "nodes", "edges"):
        data = sequential()
        del data[key]
        assert_error(data, f"missing required key {key!r}")

    data = sequential()
    data["legacy_actions"] = []
    assert_error(data, "unknown key 'legacy_actions'")

    data = sequential()
    data["nodes"][1]["agent"] = "worker"
    data["nodes"][1]["role"] = "legacy field"
    assert_error(data, "unknown key 'role'")


@pytest.mark.parametrize("field,value,fragment", [
    ("package", "  ", "package: must not be blank"),
    ("agents", {}, "agents: expected array"),
    ("nodes", None, "nodes: expected array"),
    ("edges", "no edges", "edges: expected array"),
])
def test_top_level_types_and_names_are_checked(field, value, fragment):
    data = sequential()
    data[field] = value
    assert_error(data, fragment)


@pytest.mark.parametrize("node,fragment", [
    ({"id": "x", "type": "action", "name": "X", "agent": "worker"},
     "missing required key 'description'"),
    ({"id": "x", "type": "action", "name": "X", "description": "", "agent": "worker"},
     "description: must not be blank"),
    ({"id": "x", "type": "decision", "name": "X", "description": "old"},
     "unknown key 'description'"),
    ({"id": "x", "type": "start", "name": "X", "split": "serial"},
     "split: must be 'parallel'"),
    ({"id": "x", "type": "mystery", "name": "X"}, "type: must be one of"),
])
def test_node_shapes_and_allowed_fields(node, fragment):
    data = sequential()
    data["nodes"][1] = node
    assert_error(data, fragment)


def test_action_agent_is_required():
    data = sequential()
    del data["nodes"][1]["agent"]
    assert_error(data, "missing required key 'agent'")


def test_decision_else_branch_is_rendered_last_even_if_input_orders_it_first():
    data = binary()
    else_edge = data["edges"].pop(3)
    data["edges"].insert(2, else_edge)
    output = workflow_to_sysml(data)
    branch_block = output.split("first decision;", 1)[1].split("first yes", 1)[0]
    assert branch_block.index("if check.ok then yes;") < branch_block.index("else no;")


def test_action_outputs_are_optional_defaulted_and_type_checked():
    data = sequential()
    validated = validate_workflow(data)
    assert validated["nodes"][1]["outputs"] == []
    assert "outputs" not in data["nodes"][1]

    for output, message in (
        ({"name": "result"}, "missing required key 'type'"),
        ({"name": "result", "type": "boolean"}, "must be one of"),
        ({"name": "result", "type": "Boolean", "extra": 1}, "unknown key 'extra'"),
    ):
        candidate = sequential()
        candidate["nodes"][1]["outputs"] = [output]
        assert_error(candidate, message)


def test_identifiers_references_and_duplicate_output_names():
    data = sequential()
    data["nodes"][2]["id"] = data["nodes"][1]["id"]
    assert_error(data, "duplicate id")

    data = sequential()
    data["agents"].append({"id": "worker", "type": "SecondWorker"})
    assert_error(data, "duplicate id 'worker'")

    data = sequential()
    data["nodes"][1]["agent"] = "ghost"
    assert_error(data, "undeclared agent 'ghost'")

    data = sequential()
    data["edges"][0]["to"] = "ghost"
    assert_error(data, "undeclared node 'ghost'")

    data = sequential()
    data["nodes"][1]["outputs"] = [
        {"name": "value", "type": "Boolean"}, {"name": "value", "type": "String"},
    ]
    assert_error(data, "duplicate output 'value'")


def test_edge_shape_duplicate_edges_and_reserved_node_kinds():
    data = sequential()
    data["edges"][0]["condition"] = "otherwise"
    assert_error(data, "condition: conditions are only allowed on decision edges")

    data = sequential()
    data["edges"][0]["label"] = "legacy"
    assert_error(data, "unknown key 'label'")

    data = sequential()
    data["edges"].append(copy.deepcopy(data["edges"][0]))
    assert_error(data, "duplicate edge")

    data = sequential()
    data["nodes"][0]["merge"] = "synchronize"
    assert_error(data, "unknown key 'merge'")


@pytest.mark.parametrize("condition", [
    "check.ok == true",
    "not check.ok",
    "check.ok and other.ok",
    "else if check.ok",
    "check.missing",
])
def test_decision_conditions_accept_only_declared_boolean_output_reference(condition):
    data = binary()
    data["edges"][2]["condition"] = condition
    expected = "undeclared Boolean output" if condition == "check.missing" else \
        "exact actionId.output reference"
    assert_error(data, expected)

    data = binary()
    data["nodes"][1]["outputs"][0]["type"] = "String"
    assert_error(data, "must reference a Boolean output")


def test_decision_edges_need_guards_and_reject_duplicate_guards():
    data = binary()
    del data["edges"][2]["condition"]
    assert_error(data, "decision edges require a Boolean output or 'else'")

    data = binary()
    data["edges"][3]["condition"] = "check.ok"
    assert_error(data, "duplicate or contradictory guard")

    data = binary()
    data["edges"][3]["condition"] = "else"
    data["edges"][2]["condition"] = "else"
    assert_error(data, "duplicate or contradictory guard")

    data = binary()
    data["edges"][3]["condition"] = "check.ok"
    data["edges"][2]["to"] = data["edges"][3]["to"]
    assert_error(data, "duplicate edge")


def test_decision_merge_and_action_merge_are_explicit_and_typed():
    data = with_merge()
    data["nodes"][5].pop("merge")
    assert_error(data, "multiple incoming edges require an explicit merge")

    data = sequential()
    data["nodes"][1]["merge"] = "synchronize"
    assert_error(data, "merge='synchronize' requires at least two incoming edges")

    data = sequential()
    data["nodes"][0]["split"] = "parallel"
    assert_error(data, "split='parallel' requires at least two outgoing edges")

    data = sequential()
    data["nodes"][1].pop("split", None)
    data["edges"].append({"from": "a", "to": "end"})
    assert_error(data, "multiple outgoing edges require split='parallel'")


def test_fork_and_alternative_merge_conversion():
    data = with_merge()
    data["nodes"][0]["split"] = "parallel"
    # A second branch is added and rejoined at the explicit action merge.
    data["nodes"].insert(2, {
        "id": "parallel", "type": "action", "name": "Parallel branch",
        "description": "Run in parallel.", "agent": "worker",
    })
    data["edges"].insert(1, {"from": "start", "to": "parallel"})
    data["edges"].append({"from": "parallel", "to": "follow"})
    output = workflow_to_sysml(data)
    assert "fork startFork;" in output
    assert "first start then startFork;" in output
    assert "first startFork then check;" in output
    assert "decide followMerge;" in output
    assert "else follow;" in output
    assert "merge " not in output


def test_degree_reachability_cycles_and_multiple_endpoints():
    data = sequential()
    data["edges"] = data["edges"][:-1]
    assert_error(data, "end node 'end': needs at least one incoming edge")

    data = sequential()
    data["edges"][0] = {"from": "start", "to": "end"}
    assert_error(data, "not reachable from any start node")

    validate_workflow(loop())
    workflow_to_sysml(loop())

    data = {
        "package": "multiStart",
        "agents": [],
        "nodes": [
            {"id": "s1", "type": "start", "name": "Start 1"},
            {"id": "s2", "type": "start", "name": "Start 2"},
            {"id": "a", "type": "action", "name": "A", "description": "A", "agent": "coordinator"},
            {"id": "b", "type": "action", "name": "B", "description": "B", "agent": "coordinator"},
            {"id": "e1", "type": "end", "name": "End 1"},
            {"id": "e2", "type": "end", "name": "End 2"},
        ],
        "agents": [{"id": "coordinator", "type": "SolutionAgent"}],
        "edges": [
            {"from": "s1", "to": "a"}, {"from": "s2", "to": "b"},
            {"from": "a", "to": "e1"}, {"from": "b", "to": "e2"},
        ],
    }
    output = workflow_to_sysml(data)
    assert "first start then a;" in output and "first start then b;" in output
    assert "first a then done;" in output and "first b then done;" in output


def test_name_normalization_collision_handling_and_reserved_names():
    assert normalize_name("Prüfung erstellen") == "Prufung_erstellen"
    assert normalize_name("1st step") == "n_1st_step"
    assert normalize_name("action") == "action_"
    assert {"start", "done", "decide", "SolutionAgent"} <= RESERVED_NAMES

    data = sequential()
    data["nodes"][1]["id"] = "check order"
    data["nodes"][2]["id"] = "check-order"
    data["edges"][0]["to"] = "check order"
    data["edges"][1]["from"] = "check order"
    data["edges"][1]["to"] = "check-order"
    data["edges"][2]["from"] = "check-order"
    names = assign_names(validate_workflow(data))
    assert names.nodes["check order"] == "check_order"
    assert names.nodes["check-order"] == "check_order_2"

    reserved = sequential()
    reserved["nodes"][1]["id"] = "library"
    reserved["edges"][0]["to"] = "library"
    reserved["edges"][1]["from"] = "library"
    assert "action library_ : Step" in workflow_to_sysml(reserved)


def test_solution_agent_and_specialized_agent_emission():
    generic = sequential()
    generic["agents"] = [{"id": "worker", "type": "SolutionAgent"}]
    assert "worker : SolutionAgent;" in workflow_to_sysml(generic)
    assert "part def SolutionAgent specializes SolutionAgent" not in workflow_to_sysml(generic)

    specialized = sequential()
    specialized["agents"] = [
        {"id": "worker", "type": "Reviewer"}, {"id": "reviewer", "type": "Reviewer"},
    ]
    output = workflow_to_sysml(specialized)
    assert output.count("part def Reviewer specializes SolutionAgent") == 1
    assert "worker : Reviewer;" in output and "reviewer : Reviewer;" in output


def test_description_escaping_converter_errors_and_stable_output():
    data = sequential()
    data["nodes"][1]["description"] = 'Say "hi" \\ then\nnewline, café'
    output = workflow_to_sysml(data)
    assert '::> description = "Say \\"hi\\" \\\\ then\\nnewline, café";' in output
    assert output == workflow_to_sysml(data)

    invalid = sequential()
    invalid["nodes"][1]["agent"] = "notDeclared"
    with pytest.raises(WorkflowValidationError):
        workflow_to_sysml(invalid)


def test_fixture_mapping_returns_fresh_workflows():
    first = fixture_workflows()
    second = fixture_workflows()
    assert list(first) == list(FIXTURES)
    assert first["sequential"] is not second["sequential"]


@pytest.mark.parametrize("name", list(FIXTURES))
def test_generated_output_round_trips_through_evaluation_parser(name):
    from eval.workflow_parser import parse_sysml_workflow

    data = FIXTURES[name]()
    output = workflow_to_sysml(data)
    parsed = parse_sysml_workflow(output)
    node_names = assign_names(validate_workflow(data)).nodes
    expected_actions = {
        node_names[node["id"]] for node in data["nodes"] if node["type"] == "action"
    }
    expected_decisions = {
        node_names[node["id"]] for node in data["nodes"] if node["type"] == "decision"
    } | {
        normalize_name(f"{node['id']}Merge") for node in data["nodes"]
        if node.get("merge") == "alternative"
    }
    expected_forks = {
        normalize_name(f"{node['id']}Fork") for node in data["nodes"]
        if node.get("split") == "parallel"
    }
    expected_joins = {
        normalize_name(f"{node['id']}Merge") for node in data["nodes"]
        if node.get("merge") == "synchronize"
    }
    assert set(parsed["actions"]) == expected_actions
    assert set(parsed["decisions"]) == expected_decisions
    assert set(parsed["forks"]) == expected_forks
    assert set(parsed["joins"]) == expected_joins


@pytest.mark.skipif(
    os.environ.get("JSON_WORKFLOW_KERNEL") != "1",
    reason="Set JSON_WORKFLOW_KERNEL=1 to run the existing SysML kernel",
)
def test_generated_sysml_is_accepted_by_project_kernel():
    from pathlib import Path

    from utils.sysml import check_sysml, load_mosaico_library, start_sysml_kernel

    kernel_manager, client = start_sysml_kernel()
    try:
        load_mosaico_library(client, Path(__file__).resolve().parents[1] / "library" / "MOSAICO.sysml")
        for factory in POSITIVE:
            sysml = workflow_to_sysml(factory())
            result = check_sysml(client, sysml)
            assert result["valid"], (result["errors"], sysml)
    finally:
        kernel_manager.shutdown_kernel(now=True)
