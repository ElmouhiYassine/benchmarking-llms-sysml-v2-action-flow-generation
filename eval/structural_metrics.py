"""Structural object and pure workflow-topology metrics.

The pure workflow metric compares normalized START/ACTION/DECISION/FORK/JOIN/
END topology without action names, descriptions, embeddings, or semantic
action mappings.
"""

import numpy as np

from eval.graph_utils import (
    DECISION,
    END,
    FORK,
    JOIN,
    START,
    build_adjacency,
    incoming_nodes,
    outgoing_nodes,
)
from eval.matching import compare_similarity_matrix


def cardinality_similarity(
    count1,
    count2
):

    if count1 == 0 and count2 == 0:
        return 1.0

    if count1 == 0 or count2 == 0:
        return 0.0

    return (
        min(count1, count2)
        / max(count1, count2)
    )


# ============================================================
# FORK OBJECT SIMILARITY
# ============================================================

def fork_similarity(
    gold_workflow,
    generated_workflow,
    threshold=0.5
):

    gold_forks = gold_workflow[
        "forks"
    ]

    generated_forks = generated_workflow[
        "forks"
    ]

    if not gold_forks and not generated_forks:
        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if not gold_forks or not generated_forks:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "matches": []
        }

    matrix = np.zeros(
        (
            len(gold_forks),
            len(generated_forks)
        )
    )

    for i, gold_fork in enumerate(
        gold_forks
    ):

        gold_branches = len(
            outgoing_nodes(
                gold_fork,
                gold_workflow
            )
        )

        for j, generated_fork in enumerate(
            generated_forks
        ):

            generated_branches = len(
                outgoing_nodes(
                    generated_fork,
                    generated_workflow
                )
            )

            matrix[i, j] = cardinality_similarity(
                gold_branches,
                generated_branches
            )

    return compare_similarity_matrix(
        gold_forks,
        generated_forks,
        matrix,
        threshold
    )


# ============================================================
# JOIN OBJECT SIMILARITY
# ============================================================

def join_similarity(
    gold_workflow,
    generated_workflow,
    threshold=0.5
):

    gold_joins = gold_workflow[
        "joins"
    ]

    generated_joins = generated_workflow[
        "joins"
    ]

    if not gold_joins and not generated_joins:
        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if not gold_joins or not generated_joins:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "matches": []
        }

    matrix = np.zeros(
        (
            len(gold_joins),
            len(generated_joins)
        )
    )

    for i, gold_join in enumerate(
        gold_joins
    ):

        gold_inputs = len(
            incoming_nodes(
                gold_join,
                gold_workflow
            )
        )

        for j, generated_join in enumerate(
            generated_joins
        ):

            generated_inputs = len(
                incoming_nodes(
                    generated_join,
                    generated_workflow
                )
            )

            matrix[i, j] = cardinality_similarity(
                gold_inputs,
                generated_inputs
            )

    return compare_similarity_matrix(
        gold_joins,
        generated_joins,
        matrix,
        threshold
    )


def _structural_node_types(workflow):
    """Return parser nodes normalized to structural node categories."""
    node_types = {
        "start": START,
        "done": END,
    }

    for name in workflow.get("actions", {}):
        action = workflow["actions"][name]
        if action.get("type", "").lower() != "decisionstep":
            node_types[name] = "ACTION"

    node_types.update({
        name: DECISION
        for name in workflow.get("decisions", {})
    })
    node_types.update({
        name: FORK
        for name in workflow.get("forks", [])
    })
    node_types.update({
        name: JOIN
        for name in workflow.get("joins", [])
    })
    return node_types


def _normalized_structural_graph(workflow):
    """Collapse decisionStep and unknown parser nodes while preserving flow."""
    node_types = _structural_node_types(workflow)
    adjacency = build_adjacency(workflow)
    structural_nodes = set(node_types)
    edges = set()

    for source in structural_nodes:
        queue = list(adjacency.get(source, []))
        visited = set()

        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            if current in structural_nodes:
                edges.add((source, current))
                continue

            queue.extend(adjacency.get(current, []))

    return node_types, edges


def _node_profiles(node, node_types, edges):
    predecessors = sorted(
        node_types[source]
        for source, target in edges
        if target == node
    )
    successors = sorted(
        node_types[target]
        for source, target in edges
        if source == node
    )
    return {
        "type": node_types[node],
        "predecessors": tuple(predecessors),
        "successors": tuple(successors),
        "in_degree": len(predecessors),
        "out_degree": len(successors),
    }


def _profile_similarity(gold_profile, generated_profile):
    if gold_profile["type"] != generated_profile["type"]:
        return 0.0

    score = 1.0
    score += gold_profile["in_degree"] == generated_profile["in_degree"]
    score += gold_profile["out_degree"] == generated_profile["out_degree"]
    score += (
        gold_profile["predecessors"]
        == generated_profile["predecessors"]
    )
    score += (
        gold_profile["successors"]
        == generated_profile["successors"]
    )
    return score / 5.0


def _f1(precision, recall):
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _structural_node_matching(
    gold_types,
    gold_edges,
    generated_types,
    generated_edges,
):
    gold_profiles = {
        node: _node_profiles(node, gold_types, gold_edges)
        for node in gold_types
    }
    generated_profiles = {
        node: _node_profiles(node, generated_types, generated_edges)
        for node in generated_types
    }

    mapping = {}
    matches = []

    for node_type in set(gold_types.values()) | set(generated_types.values()):
        gold_nodes = [
            node for node in gold_types
            if gold_types[node] == node_type
        ]
        generated_nodes = [
            node for node in generated_types
            if generated_types[node] == node_type
        ]
        if not gold_nodes or not generated_nodes:
            continue

        matrix = np.array([
            [
                _profile_similarity(
                    gold_profiles[gold_node],
                    generated_profiles[generated_node],
                )
                for generated_node in generated_nodes
            ]
            for gold_node in gold_nodes
        ])

        from scipy.optimize import linear_sum_assignment

        rows, columns = linear_sum_assignment(-matrix)
        for row, column in zip(rows, columns):
            gold_node = gold_nodes[row]
            generated_node = generated_nodes[column]
            mapping[gold_node] = generated_node
            matches.append({
                "gold": gold_node,
                "generated": generated_node,
                "type": node_type,
                "similarity": float(matrix[row, column]),
                "local_match": (
                    gold_profiles[gold_node]
                    == generated_profiles[generated_node]
                ),
            })

    return mapping, matches


def workflow_structural_similarity(
    gold_workflow,
    generated_workflow,
):
    """Compare workflow topology without semantic action correspondence."""
    gold_types, gold_edges = _normalized_structural_graph(gold_workflow)
    generated_types, generated_edges = _normalized_structural_graph(
        generated_workflow
    )

    mapping, node_matches = _structural_node_matching(
        gold_types,
        gold_edges,
        generated_types,
        generated_edges,
    )

    matched_nodes = len(mapping)
    node_precision = (
        matched_nodes / len(generated_types)
        if generated_types else None
    )
    node_recall = (
        matched_nodes / len(gold_types)
        if gold_types else None
    )
    node_f1 = (
        _f1(node_precision, node_recall)
        if node_precision is not None and node_recall is not None
        else None
    )

    mapped_gold_edges = {
        (mapping[source], mapping[target])
        for source, target in gold_edges
        if source in mapping and target in mapping
    }
    matched_edges = mapped_gold_edges & generated_edges
    edge_precision = (
        len(matched_edges) / len(generated_edges)
        if generated_edges else None
    )
    edge_recall = (
        len(matched_edges) / len(gold_edges)
        if gold_edges else None
    )
    edge_f1 = (
        _f1(edge_precision, edge_recall)
        if edge_precision is not None and edge_recall is not None
        else None
    )

    local_matches = sum(
        match["local_match"]
        for match in node_matches
    )
    local_precision = (
        local_matches / len(generated_types)
        if generated_types else None
    )
    local_recall = (
        local_matches / len(gold_types)
        if gold_types else None
    )
    local_topology_f1 = (
        _f1(local_precision, local_recall)
        if local_precision is not None and local_recall is not None
        else None
    )

    components = [
        score for score in (node_f1, edge_f1, local_topology_f1)
        if score is not None
    ]
    structural_similarity = (
        sum(components) / len(components)
        if components else None
    )

    return {
        "structural_similarity": structural_similarity,
        "node_similarity": node_f1,
        "node_precision": node_precision,
        "node_recall": node_recall,
        "node_f1": node_f1,
        "edge_similarity": edge_f1,
        "edge_precision": edge_precision,
        "edge_recall": edge_recall,
        "edge_f1": edge_f1,
        "local_topology_similarity": local_topology_f1,
        "local_topology_precision": local_precision,
        "local_topology_recall": local_recall,
        "local_topology_f1": local_topology_f1,
        "node_matches": node_matches,
        "edge_matches": sorted(matched_edges),
        "gold_node_count": len(gold_types),
        "generated_node_count": len(generated_types),
        "gold_edge_count": len(gold_edges),
        "generated_edge_count": len(generated_edges),
    }


# ============================================================
# OBJECT METRICS
# ============================================================
