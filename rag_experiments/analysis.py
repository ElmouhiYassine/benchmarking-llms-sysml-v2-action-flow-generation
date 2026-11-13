"""Paired statistics and reference-only structure classification, never retrieval."""
from __future__ import annotations

import numpy as np


def paired_comparison(left, right, *, seed=42, samples=10000):
    from scipy.stats import binomtest
    ids = sorted(set(left) & set(right))
    if not ids or set(left) != set(right):
        raise ValueError("Paired comparisons require identical nonempty workflow IDs")
    if any(left[i]["valid"] is None or right[i]["valid"] is None for i in ids):
        raise ValueError("Resolve or explicitly exclude parser timeouts before paired validity testing")
    rng = np.random.default_rng(seed)
    result = {"count": len(ids), "direction": "right minus left", "exploratory": True}
    for metric in ("object", "flow"):
        delta = np.array([right[i][metric] - left[i][metric] for i in ids], dtype=float)
        means = []
        for start in range(0, samples, 250):
            indices = rng.integers(0, len(ids), size=(min(250, samples - start), len(ids)))
            means.extend(delta[indices].mean(axis=1).tolist())
        low, high = np.quantile(means, [0.025, 0.975])
        result[metric] = {"mean_difference": float(delta.mean()), "ci95": [float(low), float(high)],
                          "includes_zero": bool(low <= 0 <= high)}
    left_only = sum(bool(left[i]["valid"]) and not right[i]["valid"] for i in ids)
    right_only = sum(bool(right[i]["valid"]) and not left[i]["valid"] for i in ids)
    result["mcnemar_exact"] = {
        "left_valid_right_invalid": left_only, "left_invalid_right_valid": right_only,
        "p_value": float(binomtest(left_only, left_only + right_only, 0.5).pvalue)
        if left_only + right_only else 1.0,
    }
    return result


def structure_categories(reference):
    import networkx as nx
    from eval.workflow_parser import parse_sysml_workflow
    from eval.graph_utils import build_adjacency
    workflow = parse_sysml_workflow(reference)
    decisions, forks, joins = set(workflow["decisions"]), set(workflow["forks"]), set(workflow["joins"])
    adjacency = build_adjacency(workflow)
    graph = nx.DiGraph()
    graph.add_edges_from((edge["source"], edge["target"]) for edge in workflow["edges"])
    entry, exit_node = object(), object()
    starts = [node for node in graph if graph.in_degree(node) == 0]
    ends = [node for node in graph if graph.out_degree(node) == 0]
    graph.add_edges_from((entry, node) for node in starts)
    graph.add_edges_from((node, exit_node) for node in ends)
    graph.add_nodes_from((entry, exit_node))
    dominators = nx.immediate_dominators(graph, entry)
    postdominators = nx.immediate_dominators(graph.reverse(copy=False), exit_node)
    controls = {node for node in forks | decisions if graph.has_node(node) and graph.out_degree(node) >= 2}

    def dominates(outer, inner):
        while inner in dominators and dominators[inner] != inner:
            inner = dominators[inner]
            if inner == outer:
                return True
        return False

    nested = False
    for outer in controls:
        # A branch region ends at its immediate postdominator, including
        # implicit merges. An inner branching node must be dominated by outer.
        stop = postdominators.get(outer)
        if stop is None:
            continue
        todo, visited = list(adjacency.get(outer, [])), {outer}
        while todo:
            node = todo.pop()
            if node in visited or node == stop:
                continue
            visited.add(node)
            if node in controls and dominates(outer, node):
                nested = True
            todo.extend(adjacency.get(node, []))
    categories = []
    if not decisions and not forks and not joins:
        categories.append("sequential")
    if decisions:
        categories.append("decisions")
    if forks:
        categories.append("parallel")
    if joins:
        categories.append("synchronization")
    if decisions and forks:
        categories.append("decisions_and_parallelism")
    if nested:
        categories.append("nested_control_flow")
    return categories, {"actions": len(workflow["actions"]), "decisions": len(decisions),
                        "forks": len(forks), "joins": len(joins),
                        "branch_regions_without_exit": len(controls - set(postdominators))}


def aggregate(rows):
    if not rows:
        return {}
    valid = [r for r in rows if r["valid"] is True]
    return {"count": len(rows), "valid_count": len(valid),
            "valid_percent": 100 * len(valid) / len(rows),
            "object_overall": sum(r["object"] for r in rows) / len(rows),
            "flow_overall": sum(r["flow"] for r in rows) / len(rows),
            "object_valid_only": sum(r["object"] for r in valid) / len(valid) if valid else None,
            "flow_valid_only": sum(r["flow"] for r in valid) / len(valid) if valid else None}
