"""Action Similarity plus a nine-component Workflow Similarity.

Independent of the existing metrics: nothing in the other `eval` modules is
modified. Action Similarity and the five original flow components (start, end,
decision, fork, join) are reused unchanged. The action-to-action component is
replaced, and three object-edge components are added. An *object* is a
decision, fork or join.

Workflow Similarity is the mean of the defined components of

    start, end, decision, fork, join,
    action->action, action->object, object->action, object->object

The four edge components use direct edges only: an unmatched action is never
skipped, so an extra action leaves its edges unmatched and lowers precision.

Every component follows one rule. With matched weight S over the reference
items G and generated items R:

    P = S / |R|,   Rec = S / |G|,   F1 = 2 P Rec / (P + Rec)

Both sides empty -> the component is undefined and excluded from the mean.
One side empty   -> the component scores 0.

Objects have no names, so they are matched first, one-to-one within their type
(Hungarian), from their direct neighbours:

    nu(o, o') = (F1(preds) + F1(succs)) / 2

Neighbour actions are compared through the action matching and weighted by their
cosine similarity; neighbour objects are compared by type. An edge (u, v) matches
an edge (u', v') when u -> u' and v -> v'; its weight is

    (sigma_u + sigma_v) / 2 * cond

where sigma is the action cosine or the object nu, and cond is the existing
condition similarity for edges leaving a decision (1 otherwise).
"""

from collections import Counter, defaultdict

import numpy as np

from eval.matching import best_one_to_one_matches, similarity_scores
from eval.semantic_flow_metrics import (
    condition_flow_similarity,
    weighted_available_average,
    workflow_flow_similarity,
)
from eval.semantic_metrics import action_similarity, is_regular_action
from eval.workflow_parser import parse_sysml_workflow

OBJECT_TYPES = ("decision", "fork", "join")
EDGE_COMPONENTS = (
    "action_to_action",
    "action_to_object",
    "object_to_action",
    "object_to_object",
)
COMPONENTS = (
    "start",
    "end",
    "decision",
    "fork",
    "join",
) + EDGE_COMPONENTS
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
# Object matching
# ============================================================

def _weighted_f1(gold_items, generated_items):
    """Set F1 over {item: weight}; the generated weight of a shared item counts."""
    if not gold_items and not generated_items:
        return 1.0
    if not gold_items or not generated_items:
        return 0.0
    correct = sum(
        generated_items[item]
        for item in gold_items.keys() & generated_items.keys()
    )
    precision = correct / len(generated_items)
    recall = correct / len(gold_items)
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def _neighbour_items(graph, node, direction, side, mapping, weights):
    kinds = graph["kinds"]
    matched_generated = set(mapping.values())
    if direction == "out":
        neighbours = [v for u, v, _ in graph["edges"] if u == node]
    else:
        neighbours = [u for u, v, _ in graph["edges"] if v == node]

    counts = Counter()
    items = {}
    for neighbour in neighbours:
        kind = kinds.get(neighbour)
        if kind in ("start", "done"):
            key, weight = ("boundary", neighbour), 1.0
        elif kind == "action":
            if side == "gold":
                matched = neighbour in mapping
                name = mapping.get(neighbour)
            else:
                matched = neighbour in matched_generated
                name = neighbour
            if matched:
                key, weight = ("action", name), weights.get(name, 1.0)
            else:
                key, weight = ("unmatched", side, neighbour), 0.0
        else:
            key, weight = ("object", kind), 1.0
        items[(key, counts[key])] = weight
        counts[key] += 1
    return items


def object_pair_similarity(
    gold_graph, generated_graph, gold_object, generated_object, mapping, weights
):
    def f1(direction):
        return _weighted_f1(
            _neighbour_items(
                gold_graph, gold_object, direction, "gold", mapping, weights
            ),
            _neighbour_items(
                generated_graph, generated_object, direction, "generated",
                mapping, weights,
            ),
        )

    return (f1("in") + f1("out")) / 2


def match_objects(gold_graph, generated_graph, mapping):
    """Match decisions, forks and joins one-to-one within their type."""
    weights = getattr(mapping, "weights", {})
    result = {}
    for object_type in OBJECT_TYPES:
        gold_objects = [
            n for n, k in gold_graph["kinds"].items() if k == object_type
        ]
        generated_objects = [
            n for n, k in generated_graph["kinds"].items() if k == object_type
        ]

        if not gold_objects and not generated_objects:
            result[object_type] = {
                "precision": None, "recall": None, "f1": None, "matches": [],
            }
            continue
        if not gold_objects or not generated_objects:
            result[object_type] = {
                "precision": 0.0, "recall": 0.0, "f1": 0.0, "matches": [],
            }
            continue

        matrix = np.array([
            [
                object_pair_similarity(
                    gold_graph, generated_graph, g, r, mapping, weights
                )
                for r in generated_objects
            ]
            for g in gold_objects
        ])
        matches = best_one_to_one_matches(matrix, threshold=NU_THRESHOLD)
        precision, recall, f1 = similarity_scores(
            matches, len(gold_objects), len(generated_objects)
        )
        result[object_type] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "matches": [
                {
                    "gold": gold_objects[i],
                    "generated": generated_objects[j],
                    "similarity": float(score),
                }
                for i, j, score in matches
            ],
        }
    return result


# ============================================================
# Edge components
# ============================================================

def edge_category(source_kind, target_kind):
    source_action = source_kind == "action"
    target_action = target_kind == "action"
    source_object = source_kind in OBJECT_TYPES
    target_object = target_kind in OBJECT_TYPES
    if source_action and target_action:
        return "action_to_action"
    if source_action and target_object:
        return "action_to_object"
    if source_object and target_action:
        return "object_to_action"
    if source_object and target_object:
        return "object_to_object"
    return None


def _category_edges(graph, category):
    kinds = graph["kinds"]
    return [
        edge for edge in graph["edges"]
        if edge_category(kinds.get(edge[0]), kinds.get(edge[1])) == category
    ]


def edge_component_similarity(
    category,
    gold_workflow,
    generated_workflow,
    gold_graph,
    generated_graph,
    node_map,
    node_weights,
):
    gold_edges = _category_edges(gold_graph, category)
    generated_edges = _category_edges(generated_graph, category)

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
    """Nine-component Workflow Similarity for parsed workflows."""
    if weights is None:
        weights = {name: 1.0 for name in COMPONENTS}

    gold_graph = build_graph(gold_workflow)
    generated_graph = build_graph(generated_workflow)

    objects = match_objects(gold_graph, generated_graph, action_mapping)

    node_map = dict(action_mapping)
    node_weights = dict(getattr(action_mapping, "weights", {}))
    for object_result in objects.values():
        for match in object_result["matches"]:
            node_map[match["gold"]] = match["generated"]
            node_weights[match["generated"]] = match["similarity"]

    components = _original_flow_components(
        gold_workflow, generated_workflow, action_mapping
    )
    for category in EDGE_COMPONENTS:
        components[category] = edge_component_similarity(
            category,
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
        "object_matches": objects,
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
        "object_matches": workflow["object_matches"],
        "workflow_similarity": workflow["workflow_similarity"],
        "workflow_components": workflow["components"],
        "gold_workflow": gold_workflow,
        "generated_workflow": generated_workflow,
    }
