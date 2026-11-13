"""Deterministic conversion from simplified JSON workflows to SysML v2."""
from __future__ import annotations

import json
import re

from .schema import DONE, ELSE_GUARD, START
from .validator import (
    RESERVED_NAMES, WorkflowError, WorkflowValidationError, assign_names, normalize_name,
    validate_workflow,
)

INDENT = "    "


class WorkflowConversionError(WorkflowError):
    """A validated workflow could not be rendered or verified as SysML."""


def _string(value):
    return json.dumps(value, ensure_ascii=False)


def _generated_name(stem, taken):
    base = normalize_name(stem)
    name, counter = base, 2
    while name in taken or name in RESERVED_NAMES:
        name, counter = f"{base}_{counter}", counter + 1
    taken.add(name)
    return name


def _endpoint(node, names):
    return names.nodes[node["id"]]


def _condition_name(condition, names):
    if condition == ELSE_GUARD:
        return ELSE_GUARD
    match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)", condition)
    if match is None:
        raise WorkflowConversionError(f"unsupported decision condition {condition!r}")
    action_id, output_name = match.groups()
    return f"{names.nodes[action_id]}.{names.outputs[(action_id, output_name)]}"


def workflow_to_sysml(data):
    """Validate ``data`` and return deterministic SysML v2 text ending in a newline."""
    workflow = validate_workflow(data)
    try:
        names = assign_names(workflow)
        return _render(workflow, names)
    except WorkflowConversionError:
        raise
    except (KeyError, TypeError, ValueError, WorkflowValidationError) as exc:
        raise WorkflowConversionError(f"conversion failed: {exc!r}") from exc


def _render(workflow, names):
    i1, i2, i3 = (INDENT * n for n in range(1, 4))
    nodes = {node["id"]: node for node in workflow["nodes"]}
    taken = set(names.global_names()) | set(names.outputs.values())

    forks = {}
    merges = {}
    generated_decisions = []
    generated_joins = []
    generated_forks = []
    for node in workflow["nodes"]:
        if node.get("split") == "parallel":
            fork = _generated_name(f"{node['id']}Fork", taken)
            forks[node["id"]] = fork
            generated_forks.append(fork)
        merge_mode = node.get("merge")
        if merge_mode:
            stem = f"{node['id']}Merge"
            merge_name = _generated_name(stem, taken)
            merges[node["id"]] = merge_name
            if merge_mode == "synchronize":
                generated_joins.append(merge_name)
            else:
                generated_decisions.append(merge_name)

    rendered_flows = []
    for edge in workflow["edges"]:
        source_node, target_node = nodes[edge["from"]], nodes[edge["to"]]
        source = forks.get(edge["from"], _endpoint(source_node, names))
        target = merges.get(edge["to"], _endpoint(target_node, names))
        condition = edge.get("condition")
        rendered_flows.append((
            source,
            target,
            _condition_name(condition, names) if condition is not None else None,
        ))
    for ident, fork in forks.items():
        rendered_flows.append((_endpoint(nodes[ident], names), fork, None))
    for ident, merge in merges.items():
        mode = nodes[ident]["merge"]
        condition = ELSE_GUARD if mode == "alternative" else None
        rendered_flows.append((merge, _endpoint(nodes[ident], names), condition))

    lines = [
        "private import MOSAICO::*;",
        "private import ScalarValues::*;",
        "",
        f"package {names.package} {{",
        "",
        f"{i1}action def {names.action_def} {{",
        "",
    ]

    specialized_types = []
    for agent in workflow["agents"]:
        raw_type = agent["type"]
        if raw_type != "SolutionAgent" and raw_type not in specialized_types:
            specialized_types.append(raw_type)
    for raw_type in specialized_types:
        type_name = names.agent_types[raw_type]
        lines += [f"{i2}part def {type_name} specializes SolutionAgent {{", f"{i2}}}", ""]
    for agent in workflow["agents"]:
        agent_name = names.agents[agent["id"]]
        type_name = names.agent_types[agent["type"]]
        lines.append(f"{i2}{agent_name} : {type_name};")
    if workflow["agents"]:
        lines.append("")

    for node in workflow["nodes"]:
        if node["type"] != "action":
            continue
        node_name = names.nodes[node["id"]]
        lines.append(f"{i2}action {node_name} : Step {{")
        lines.append(f"{i3}::> description = {_string(node['description'])};")
        lines.append(f"{i3}agent = {names.agents[node['agent']]};")
        for output in node.get("outputs", []):
            output_name = names.outputs[(node["id"], output["name"])]
            lines.append(f"{i3}out {output_name} : {output['type']};")
        lines += [f"{i2}}}", ""]

    decision_names = [
        names.nodes[node["id"]] for node in workflow["nodes"] if node["type"] == "decision"
    ] + generated_decisions
    controls = (
        [(name, "decide") for name in decision_names]
        + [(name, "fork") for name in generated_forks]
        + [(name, "join") for name in generated_joins]
    )
    for name, keyword in controls:
        lines.append(f"{i2}{keyword} {name};")
    if controls:
        lines.append("")

    decisions = set(decision_names)
    for source, target, condition in rendered_flows:
        if source not in decisions:
            lines.append(f"{i2}first {source} then {target};")
    for decision in decision_names:
        branches = [flow for flow in rendered_flows if flow[0] == decision]
        if not branches:
            continue
        lines.append(f"{i2}first {decision};")
        for _, target, condition in branches:
            if condition is not None and condition != ELSE_GUARD:
                lines.append(f"{i3}if {condition} then {target};")
        for _, target, condition in branches:
            if condition == ELSE_GUARD:
                lines.append(f"{i3}else {target};")

    lines += [f"{i1}}}", "}", ""]
    sysml = "\n".join(lines)
    _verify_rendered(workflow, names, sysml, rendered_flows, decision_names,
                     generated_forks, generated_joins)
    return sysml


def _verify_rendered(workflow, names, sysml, rendered_flows, decision_names, forks, joins):
    try:
        from eval.workflow_parser import parse_sysml_workflow

        parsed = parse_sysml_workflow(sysml)
    except Exception as exc:
        raise WorkflowConversionError(f"generated SysML failed parser sanity check: {exc}") from exc

    expected_actions = {
        names.nodes[node["id"]]: node for node in workflow["nodes"] if node["type"] == "action"
    }
    expected_decisions = set(decision_names)
    expected_edge_set = {
        (source, target, condition) for source, target, condition in rendered_flows
    }
    parsed_edge_set = {
        (edge["source"], edge["target"],
         edge.get("condition") if edge.get("type") == "decision" else None)
        for edge in parsed["edges"]
    }
    parser_supported_edges = {
        edge for edge in expected_edge_set
        if edge[1] != DONE or edge[0] in expected_decisions
    }
    parser_supported_edges_actual = {
        edge for edge in parsed_edge_set
        if edge[1] != DONE or edge[0] in expected_decisions
    }
    checks = (
        (parsed["package"] == names.package, "package name"),
        (parsed["action_def"] == names.action_def, "workflow action definition"),
        (set(parsed["actions"]) == set(expected_actions), "action declarations"),
        (set(parsed["decisions"]) == expected_decisions, "decision declarations"),
        (set(parsed["forks"]) == set(forks), "fork declarations"),
        (set(parsed["joins"]) == set(joins), "join declarations"),
        (parser_supported_edges_actual == parser_supported_edges,
         "control-flow edges and decision guards"),
    )
    for valid, description in checks:
        if not valid:
            raise WorkflowConversionError(
                f"generated SysML parser sanity check found mismatched {description}"
            )

    terminal_control_flows = [
        (source, target) for source, target, condition in rendered_flows
        if target == DONE and source not in expected_decisions
    ]
    for source, target in terminal_control_flows:
        statement = f"first {source} then {target};"
        if sysml.count(statement) != 1:
            raise WorkflowConversionError(
                f"generated SysML parser sanity check found mismatched terminal flow {statement!r}"
            )

    for action_name, node in expected_actions.items():
        parsed_action = parsed["actions"][action_name]
        expected_outputs = {
            (names.outputs[(node["id"], output["name"])], output["type"])
            for output in node.get("outputs", [])
        }
        actual_outputs = {
            (output["name"], output["type"]) for output in parsed_action["outputs"]
        }
        if actual_outputs != expected_outputs:
            raise WorkflowConversionError(
                f"generated SysML parser sanity check found mismatched outputs for {action_name!r}"
            )
        expected_agent = names.agents[node["agent"]]
        if parsed_action["agent"] != expected_agent:
            raise WorkflowConversionError(
                f"generated SysML parser sanity check found mismatched agent for {action_name!r}"
            )

    for agent in workflow["agents"]:
        instance_name = names.agents[agent["id"]]
        type_name = names.agent_types[agent["type"]]
        if agent["type"] == "SolutionAgent":
            declaration = f"{instance_name} : SolutionAgent;"
        else:
            declaration = f"{instance_name} : {type_name};"
            type_declaration = f"part def {type_name} specializes SolutionAgent {{"
            if sysml.count(type_declaration) != 1:
                raise WorkflowConversionError(
                    f"generated SysML parser sanity check found mismatched agent type {type_name!r}"
                )
        if sysml.count(declaration) != 1:
            raise WorkflowConversionError(
                f"generated SysML parser sanity check found mismatched agent instance {instance_name!r}"
            )
