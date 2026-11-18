"""Action Similarity plus a six-component, match-based Workflow Similarity.

Independent of the existing metrics: nothing in the other `eval` modules is
modified. Action Similarity and the five original flow components (start, end,
decision, fork, join) are reused unchanged. The action-to-action component is
replaced by one that uses direct edges only.

SysML v2 has no object nodes, so the paper's object categories (action-to-object,
object-to-action, object-to-object) do not exist here and are not scored.
Decisions, forks and joins are control nodes, each with its own component.

Workflow Similarity is the mean of the defined components of

    start, end, decision, fork, join, action->action

The action->action component uses direct edges only: an unmatched action is never
skipped, so an extra action leaves its edges unmatched and lowers precision.

Every component follows one rule. With matched weight S over the reference
items G and generated items R:

    P = S / |R|,   Rec = S / |G|,   F1 = 2 P Rec / (P + Rec)

Both sides empty -> the component is undefined and excluded from the mean.
One side empty   -> the component scores 0.

An action->action edge (u, v) matches an edge (u', v') when u -> u' and v -> v'
through the one-to-one action matching; its weight is

    (sigma_u + sigma_v) / 2 * cond

where sigma is the action cosine and cond is the existing condition similarity
(1 for edges that do not leave a decision).
"""

from collections import defaultdict

import numpy as np

from eval.matching import best_one_to_one_matches
from eval.semantic_flow_metrics import (
    condition_flow_similarity,
    weighted_available_average,
    workflow_flow_similarity,
)
from eval.semantic_metrics import action_similarity, is_regular_action
from eval.workflow_parser import parse_sysml_workflow

COMPONENTS = (
    "start",
    "end",
    "decision",
    "fork",
    "join",
    "action_to_action",
)
NU_THRESHOLD = 1e-6


# ============================================================
# Direct graph
# ============================================================

def node_kind(workflow, name):
    if name == "start":
        return "start"
    if name == "done":
        return "done"
    action = workflow.get("actions", {}).get(name)
    if action is not None:
        return "action" if is_regular_action(action) else None
    if name in workflow.get("decisions", {}):
        return "decision"
    if name in workflow.get("forks", []):
        return "fork"
    if name in workflow.get("joins", []):
        return "join"
    return None


def _raw_out_edges(workflow, node):
    """(target, condition) pairs; decision branches carry their condition."""
    decisions = workflow.get("decisions", {})
    if node in decisions:
        return [
            (branch["target"], branch.get("condition"))
            for branch in decisions[node].get("branches", [])
        ]
    return [
        (edge["target"], None)
        for edge in workflow.get("edges", [])
        if edge["source"] == node and edge.get("type") != "decision"
    ]


def _resolve(workflow, node, visited=None):
    """Nearest structural nodes; only decisionStep/unknown nodes are passed through."""
    if node_kind(workflow, node) is not None:
        return [node]
    visited = visited if visited is not None else set()
    if node in visited:
        return []
    visited.add(node)
    resolved = []
    for target, _ in _raw_out_edges(workflow, node):
        resolved.extend(_resolve(workflow, target, visited))
    return resolved


def build_graph(workflow):
    """Direct edges (source, target, condition) between structural nodes."""
    names = (
        ["start"]
        + list(workflow.get("actions", {}))
        + list(workflow.get("decisions", {}))
        + list(workflow.get("forks", []))
        + list(workflow.get("joins", []))
    )
    kinds = {}
    for name in names:
        kind = node_kind(workflow, name)
        if kind is not None:
            kinds[name] = kind
    kinds["done"] = "done"

    edges = []
    seen = set()
    for source, kind in kinds.items():
        if kind == "done":
            continue
        for target, condition in _raw_out_edges(workflow, source):
            for final in _resolve(workflow, target):
                if kind != "decision":
                    if (source, final) in seen:
                        continue
                    seen.add((source, final))
                edges.append((source, final, condition))
                kinds.setdefault(final, node_kind(workflow, final))
    return {"kinds": kinds, "edges": edges}


# ============================================================
# Edge component
# ============================================================

def _action_edges(graph):
    kinds = graph["kinds"]
    return [
        edge for edge in graph["edges"]
        if kinds.get(edge[0]) == "action" and kinds.get(edge[1]) == "action"
    ]


def edge_component_similarity(
    gold_workflow,
    generated_workflow,
    gold_graph,
    generated_graph,
    node_map,
    node_weights,
):
    gold_edges = _action_edges(gold_graph)
    generated_edges = _action_edges(generated_graph)

    if not gold_edges and not generated_edges:
        return {
            "precision": None, "recall": None, "f1": None, "matches": [],
            "gold_edges": 0, "generated_edges": 0,
        }
    if not gold_edges or not generated_edges:
        return {
            "precision": 0.0, "recall": 0.0, "f1": 0.0, "matches": [],
            "gold_edges": len(gold_edges),
            "generated_edges": len(generated_edges),
        }

    generated_by_key = defaultdict(list)
    for edge in generated_edges:
        generated_by_key[(edge[0], edge[1])].append(edge)

    gold_by_key = defaultdict(list)
    for edge in gold_edges:
        source, target, _ = edge
        if source in node_map and target in node_map:
            gold_by_key[(node_map[source], node_map[target])].append(edge)

    matched_weight = 0.0
    matches = []
    for key, group in gold_by_key.items():
        candidates = generated_by_key.get(key)
        if not candidates:
            continue
        base = (node_weights.get(key[0], 1.0) + node_weights.get(key[1], 1.0)) / 2
        matrix = np.array([
            [
                condition_flow_similarity(
                    gold_edge[2], generated_edge[2],
                    gold_workflow, generated_workflow,
                )
                for generated_edge in candidates
            ]
            for gold_edge in group
        ])
        for i, j, condition in best_one_to_one_matches(
            matrix, threshold=NU_THRESHOLD
        ):
            weight = base * float(condition)
            matched_weight += weight
            matches.append({
                "gold": [group[i][0], group[i][1]],
                "generated": [candidates[j][0], candidates[j][1]],
                "similarity": weight,
            })

    precision = matched_weight / len(generated_edges)
    recall = matched_weight / len(gold_edges)
    f1 = (
        0.0 if precision + recall == 0
        else 2 * precision * recall / (precision + recall)
    )
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "matches": matches,
        "gold_edges": len(gold_edges),
        "generated_edges": len(generated_edges),
    }


# ============================================================
# Complete metric
# ============================================================

def _original_flow_components(
    gold_workflow, generated_workflow, action_mapping, flow_weights=None
):
    flow = workflow_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping=action_mapping,
        weights=flow_weights,
        direct_boundaries=True,
        semantic_weights=False,
    )
    return {
        name: {
            "precision": flow.get(f"{name}_flow_precision"),
            "recall": flow.get(f"{name}_flow_recall"),
            "f1": flow[f"{name}_flow_similarity"],
        }
        for name in ("start", "end", "decision", "fork", "join")
    }


def new_workflow_similarity(
    gold_workflow, generated_workflow, action_mapping, weights=None
):
    """Six-component Workflow Similarity for parsed workflows."""
    if weights is None:
        weights = {name: 1.0 for name in COMPONENTS}

    gold_graph = build_graph(gold_workflow)
    generated_graph = build_graph(generated_workflow)

    node_map = dict(action_mapping)
    node_weights = dict(getattr(action_mapping, "weights", {}))

    components = _original_flow_components(
        gold_workflow, generated_workflow, action_mapping
    )
    components["action_to_action"] = edge_component_similarity(
        gold_workflow,
        generated_workflow,
        gold_graph,
        generated_graph,
        node_map,
        node_weights,
    )

    score = weighted_available_average(
        {name: components[name]["f1"] for name in COMPONENTS},
        weights,
    )
    return {
        "workflow_similarity": score,
        "components": components,
    }


def evaluate_new_similarity(
    gold_sysml,
    generated_sysml,
    semantic_threshold=0.8,
    preserve_explicit_done=True,
    component_weights=None,
):
    gold_workflow = parse_sysml_workflow(
        gold_sysml, preserve_explicit_done=preserve_explicit_done
    )
    generated_workflow = parse_sysml_workflow(
        generated_sysml, preserve_explicit_done=preserve_explicit_done
    )

    actions = action_similarity(
        gold_workflow,
        generated_workflow,
        semantic_threshold=semantic_threshold,
        scoring="continuous",
    )
    workflow = new_workflow_similarity(
        gold_workflow,
        generated_workflow,
        actions["mapping"],
        weights=component_weights,
    )

    return {
        "action_similarity": actions["f1"],
        "action_precision": actions["precision"],
        "action_recall": actions["recall"],
        "action_matches": actions["matches"],
        "action_mapping": actions["mapping"],
        "workflow_similarity": workflow["workflow_similarity"],
        "workflow_components": workflow["components"],
        "gold_workflow": gold_workflow,
        "generated_workflow": generated_workflow,
    }
