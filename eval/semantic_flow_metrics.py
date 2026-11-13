from collections import Counter, deque

import numpy as np

from eval.graph_utils import (
    DECISION,
    END,
    FORK,
    JOIN,
    START,
    build_adjacency,
    build_reverse_adjacency,
    exact_set_similarity,
    incoming_nodes,
    outgoing_nodes,
)
from eval.matching import (
    best_one_to_one_matches,
    compare_similarity_matrix,
    similarity_scores,
)
from eval.semantic_metrics import condition_to_text, model


def _weights(action_mapping):
    """Generated action -> similarity for continuous scoring; None for a plain binary mapping."""
    return getattr(action_mapping, "weights", None)


def map_gold_items(
    items,
    action_mapping
):

    mapped = set()

    for item in items:

        if item in {
            START,
            END,
            DECISION,
            FORK,
            JOIN
        }:
            mapped.add(item)

        elif item in action_mapping:
            mapped.add(
                action_mapping[item]
            )

    return mapped


# ============================================================
# Find nearest matched actions
# ============================================================

def nearest_matched_downstream(
    workflow,
    node,
    matched_actions
):
    """
    Walk forward until the first matched action
    is encountered on each path.

    Unmatched extra actions and control nodes are skipped.
    """

    adjacency = build_adjacency(
        workflow
    )

    queue = deque([node])

    visited = set()
    found = set()

    while queue:

        current = queue.popleft()

        if current in visited:
            continue

        visited.add(current)

        if current in matched_actions:

            found.add(current)

            # stop this path here
            continue

        if current == "done":
            found.add(END)
            continue

        for target in adjacency.get(
            current,
            []
        ):
            queue.append(target)

    return found


def nearest_matched_upstream(
    workflow,
    node,
    matched_actions
):
    """
    Same idea, but backwards.
    """

    reverse = build_reverse_adjacency(
        workflow
    )

    queue = deque([node])

    visited = set()
    found = set()

    while queue:

        current = queue.popleft()

        if current in visited:
            continue

        visited.add(current)

        if current in matched_actions:

            found.add(current)
            continue

        if current == "start":
            found.add(START)
            continue

        for source in reverse.get(
            current,
            []
        ):
            queue.append(source)

    return found


# ============================================================
# Structural destination
#
# Used for decision/fork/join flows.
#
# Unlike action flow, control nodes matter here.
# ============================================================

def structural_targets(
    workflow,
    node,
    matched_actions
):

    adjacency = build_adjacency(
        workflow
    )

    queue = deque([node])

    visited = set()
    found = set()

    while queue:

        current = queue.popleft()

        if current in visited:
            continue

        visited.add(current)

        # Semantic action
        if current in matched_actions:
            found.add(current)
            continue

        if current == "done":
            found.add(END)
            continue

        # Control structure
        if current in workflow.get(
            "decisions",
            {}
        ):
            found.add(DECISION)
            continue

        if current in workflow.get(
            "forks",
            []
        ):
            found.add(FORK)
            continue

        if current in workflow.get(
            "joins",
            []
        ):
            found.add(JOIN)
            continue

        # Unmatched regular / decisionStep action:
        # continue through it.
        for target in adjacency.get(
            current,
            []
        ):
            queue.append(target)

    return found


def structural_sources(
    workflow,
    node,
    matched_actions
):

    reverse = build_reverse_adjacency(
        workflow
    )

    queue = deque([node])

    visited = set()
    found = set()

    while queue:

        current = queue.popleft()

        if current in visited:
            continue

        visited.add(current)

        if current in matched_actions:
            found.add(current)
            continue

        if current == "start":
            found.add(START)
            continue

        if current in workflow.get(
            "decisions",
            {}
        ):
            found.add(DECISION)
            continue

        if current in workflow.get(
            "forks",
            []
        ):
            found.add(FORK)
            continue

        if current in workflow.get(
            "joins",
            []
        ):
            found.add(JOIN)
            continue

        for source in reverse.get(
            current,
            []
        ):
            queue.append(source)

    return found


# ============================================================
# START FLOW
# ============================================================

def direct_boundary_similarity(gold_workflow, generated_workflow, action_mapping, boundary):
    """Compare direct neighbors; retain unmatched actions and control multiplicity."""
    neighbors = outgoing_nodes if boundary == "start" else incoming_nodes

    def identities(workflow, side):
        counts = Counter()
        for node in set(neighbors(boundary, workflow)):
            if node in workflow.get("actions", {}):
                if side == "gold":
                    key = ("action", action_mapping[node]) if node in action_mapping else ("unmatched_gold", node)
                else:
                    key = ("action", node)
            elif node in workflow.get("decisions", {}):
                key = ("control", DECISION)
            elif node in workflow.get("forks", []):
                key = ("control", FORK)
            elif node in workflow.get("joins", []):
                key = ("control", JOIN)
            elif node in {"start", "done"}:
                key = ("boundary", node)
            else:
                key = (side, node)
            counts[key] += 1
        return counts

    gold = identities(gold_workflow, "gold")
    generated = identities(generated_workflow, "generated")
    # Occurrence indices preserve multiple same-type control neighbors.
    def items(counts):
        return {(key, index) for key, count in counts.items() for index in range(count)}

    result = exact_set_similarity(items(gold), items(generated))
    result["gold"] = sorted(set(neighbors(boundary, gold_workflow)))
    result["generated"] = sorted(set(neighbors(boundary, generated_workflow)))
    return result


def start_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    if not action_mapping:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "gold": [],
            "generated": []
        }

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    gold_start = nearest_matched_downstream(
        gold_workflow,
        "start",
        gold_actions
    )

    generated_start = nearest_matched_downstream(
        generated_workflow,
        "start",
        generated_actions
    )

    expected = map_gold_items(
        gold_start,
        action_mapping
    )

    result = exact_set_similarity(
        expected,
        generated_start,
        weights=_weights(action_mapping)
    )

    result["gold"] = sorted(expected)
    result["generated"] = sorted(
        generated_start
    )

    return result


# ============================================================
# END FLOW
# ============================================================

def end_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    if not action_mapping:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "gold": [],
            "generated": []
        }

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    gold_end = nearest_matched_upstream(
        gold_workflow,
        "done",
        gold_actions
    )

    generated_end = nearest_matched_upstream(
        generated_workflow,
        "done",
        generated_actions
    )

    expected = map_gold_items(
        gold_end,
        action_mapping
    )

    result = exact_set_similarity(
        expected,
        generated_end,
        weights=_weights(action_mapping)
    )

    result["gold"] = sorted(expected)
    result["generated"] = sorted(
        generated_end
    )

    return result


# ============================================================
# PROJECT ACTION GRAPH
# ============================================================

def projected_action_edges(
    workflow,
    matched_actions
):
    """
    Build directed relations between matched actions.

    Example:

        A -> extraAction -> decision -> B

    becomes:

        A -> B

    provided A and B are matched actions.

    Direction is preserved:
        A -> B != B -> A
    """

    adjacency = build_adjacency(
        workflow
    )

    matched_actions = set(
        matched_actions
    )

    edges = set()

    for source in matched_actions:

        queue = deque(
            adjacency.get(
                source,
                []
            )
        )

        visited = set()

        while queue:

            current = queue.popleft()

            if current in matched_actions:

                edges.add(
                    (
                        source,
                        current
                    )
                )

                # Stop this path at the first
                # matched semantic action.
                continue

            if current in visited:
                continue

            visited.add(current)

            if current == "done":
                continue

            for target in adjacency.get(
                current,
                []
            ):
                queue.append(target)

    return edges


# ============================================================
# ACTION -> ACTION FLOW
# ============================================================

def action_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    if not action_mapping:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "gold_edges": [],
            "generated_edges": []
        }

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    gold_edges = projected_action_edges(
        gold_workflow,
        gold_actions
    )

    generated_edges = projected_action_edges(
        generated_workflow,
        generated_actions
    )

    # Translate gold edge endpoints
    # into generated-action space.
    expected_edges = {
        (
            action_mapping[source],
            action_mapping[target]
        )

        for source, target
        in gold_edges

        if (
            source in action_mapping
            and target in action_mapping
        )
    }

    result = exact_set_similarity(
        expected_edges,
        generated_edges,
        weights=_weights(action_mapping)
    )

    result["gold_edges"] = sorted(
        expected_edges
    )

    result["generated_edges"] = sorted(
        generated_edges
    )

    return result


# ============================================================
# CONDITION SIMILARITY FOR DECISION FLOW
# ============================================================

def normalized_boolean_value(
    condition
):

    if not isinstance(
        condition,
        dict
    ):
        return None

    operator = condition.get(
        "operator"
    )

    value = condition.get(
        "value"
    )

    value_type = condition.get(
        "value_type"
    )

    if operator == "truthy":
        return True

    if (
        value_type == "Boolean"
        and operator == "=="
    ):
        return bool(value)

    if (
        value_type == "Boolean"
        and operator == "!="
    ):
        return not bool(value)

    return None


def condition_flow_similarity(
    gold_condition,
    generated_condition,
    gold_workflow,
    generated_workflow
):

    # else <-> else
    if (
        gold_condition is None
        and generated_condition is None
    ):
        return 1.0

    # else cannot match if
    if (
        gold_condition is None
        or generated_condition is None
    ):
        return 0.0

    gold_boolean = normalized_boolean_value(
        gold_condition
    )

    generated_boolean = normalized_boolean_value(
        generated_condition
    )

    # Prevent TRUE and FALSE from being considered
    # semantically similar by the embedding model.
    if (
        gold_boolean is not None
        and generated_boolean is not None
        and gold_boolean != generated_boolean
    ):
        return 0.0

    gold_text = condition_to_text(
        gold_condition,
        gold_workflow
    )

    generated_text = condition_to_text(
        generated_condition,
        generated_workflow
    )

    if (
        gold_text.strip().casefold()
        == generated_text.strip().casefold()
    ):
        return 1.0

    embeddings = model.encode(
        [
            gold_text,
            generated_text
        ],
        normalize_embeddings=True
    )

    score = float(
        embeddings[0]
        @ embeddings[1]
    )

    return float(
        np.clip(
            score,
            0.0,
            1.0
        )
    )


# ============================================================
# Internal set F1
#
# Here, both empty means equivalent.
# ============================================================

def internal_set_f1(
    gold_items,
    generated_items,
    weights=None
):

    result = exact_set_similarity(
        gold_items,
        generated_items,
        both_empty=1.0,
        weights=weights
    )

    return result["f1"]


# ============================================================
# DECISION FLOW
# ============================================================

def decision_pair_flow_similarity(
    gold_decision,
    generated_decision,
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_branches = gold_workflow[
        "decisions"
    ][
        gold_decision
    ].get(
        "branches",
        []
    )

    generated_branches = generated_workflow[
        "decisions"
    ][
        generated_decision
    ].get(
        "branches",
        []
    )

    if (
        not gold_branches
        and not generated_branches
    ):
        return 1.0

    if (
        not gold_branches
        or not generated_branches
    ):
        return 0.0

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    matrix = np.zeros(
        (
            len(gold_branches),
            len(generated_branches)
        )
    )

    for i, gold_branch in enumerate(
        gold_branches
    ):

        gold_targets = structural_targets(
            gold_workflow,
            gold_branch["target"],
            gold_actions
        )

        expected_targets = map_gold_items(
            gold_targets,
            action_mapping
        )

        for j, generated_branch in enumerate(
            generated_branches
        ):

            generated_targets = structural_targets(
                generated_workflow,
                generated_branch["target"],
                generated_actions
            )

            condition_score = (
                condition_flow_similarity(
                    gold_branch.get(
                        "condition"
                    ),
                    generated_branch.get(
                        "condition"
                    ),
                    gold_workflow,
                    generated_workflow
                )
            )

            target_score = internal_set_f1(
                expected_targets,
                generated_targets,
                _weights(action_mapping)
            )

            # Both the condition and its destination
            # must correspond.
            matrix[i, j] = (
                condition_score
                * target_score
            )

    matches = best_one_to_one_matches(
        matrix,
        threshold=0.000001
    )

    _, _, f1 = similarity_scores(
        matches,
        len(gold_branches),
        len(generated_branches)
    )

    return f1


def decision_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_decisions = list(
        gold_workflow.get(
            "decisions",
            {}
        ).keys()
    )

    generated_decisions = list(
        generated_workflow.get(
            "decisions",
            {}
        ).keys()
    )

    if (
        not gold_decisions
        and not generated_decisions
    ):
        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if (
        not gold_decisions
        or not generated_decisions
        or not action_mapping
    ):
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "matches": []
        }

    matrix = np.zeros(
        (
            len(gold_decisions),
            len(generated_decisions)
        )
    )

    for i, gold_decision in enumerate(
        gold_decisions
    ):

        for j, generated_decision in enumerate(
            generated_decisions
        ):

            matrix[i, j] = (
                decision_pair_flow_similarity(
                    gold_decision,
                    generated_decision,
                    gold_workflow,
                    generated_workflow,
                    action_mapping
                )
            )

    return compare_similarity_matrix(
        gold_decisions,
        generated_decisions,
        matrix,
        threshold=0.000001
    )


# ============================================================
# Compare branch groups
# ============================================================

def group_similarity(
    gold_groups,
    generated_groups,
    action_mapping
):
    """
    Each item in gold_groups/generated_groups is a set
    describing one structural branch.
    """

    if (
        not gold_groups
        and not generated_groups
    ):
        return 1.0

    if (
        not gold_groups
        or not generated_groups
    ):
        return 0.0

    mapped_gold_groups = [
        map_gold_items(
            group,
            action_mapping
        )
        for group in gold_groups
    ]

    matrix = np.zeros(
        (
            len(mapped_gold_groups),
            len(generated_groups)
        )
    )

    for i, gold_group in enumerate(
        mapped_gold_groups
    ):

        for j, generated_group in enumerate(
            generated_groups
        ):

            matrix[i, j] = internal_set_f1(
                gold_group,
                generated_group,
                _weights(action_mapping)
            )

    matches = best_one_to_one_matches(
        matrix,
        threshold=0.000001
    )

    _, _, f1 = similarity_scores(
        matches,
        len(mapped_gold_groups),
        len(generated_groups)
    )

    return f1


# ============================================================
# FORK FLOW
# ============================================================

def fork_pair_flow_similarity(
    gold_fork,
    generated_fork,
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    # --------------------------------------------------------
    # Where does the fork come from?
    # --------------------------------------------------------

    gold_sources = set()

    for source in incoming_nodes(
        gold_fork,
        gold_workflow
    ):
        gold_sources.update(
            structural_sources(
                gold_workflow,
                source,
                gold_actions
            )
        )

    expected_sources = map_gold_items(
        gold_sources,
        action_mapping
    )

    generated_sources = set()

    for source in incoming_nodes(
        generated_fork,
        generated_workflow
    ):
        generated_sources.update(
            structural_sources(
                generated_workflow,
                source,
                generated_actions
            )
        )

    source_score = internal_set_f1(
        expected_sources,
        generated_sources,
        _weights(action_mapping)
    )

    # --------------------------------------------------------
    # Compare each parallel branch
    # --------------------------------------------------------

    gold_groups = [
        structural_targets(
            gold_workflow,
            target,
            gold_actions
        )

        for target in outgoing_nodes(
            gold_fork,
            gold_workflow
        )
    ]

    generated_groups = [
        structural_targets(
            generated_workflow,
            target,
            generated_actions
        )

        for target in outgoing_nodes(
            generated_fork,
            generated_workflow
        )
    ]

    branch_score = group_similarity(
        gold_groups,
        generated_groups,
        action_mapping
    )

    return (
        source_score
        + branch_score
    ) / 2


def fork_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_forks = gold_workflow.get(
        "forks",
        []
    )

    generated_forks = generated_workflow.get(
        "forks",
        []
    )

    if not gold_forks and not generated_forks:

        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if (
        not gold_forks
        or not generated_forks
        or not action_mapping
    ):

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

        for j, generated_fork in enumerate(
            generated_forks
        ):

            matrix[i, j] = (
                fork_pair_flow_similarity(
                    gold_fork,
                    generated_fork,
                    gold_workflow,
                    generated_workflow,
                    action_mapping
                )
            )

    return compare_similarity_matrix(
        gold_forks,
        generated_forks,
        matrix,
        threshold=0.000001
    )


# ============================================================
# JOIN FLOW
# ============================================================

def join_pair_flow_similarity(
    gold_join,
    generated_join,
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_actions = set(
        action_mapping.keys()
    )

    generated_actions = set(
        action_mapping.values()
    )

    # --------------------------------------------------------
    # Incoming synchronized branches
    # --------------------------------------------------------

    gold_groups = [
        structural_sources(
            gold_workflow,
            source,
            gold_actions
        )

        for source in incoming_nodes(
            gold_join,
            gold_workflow
        )
    ]

    generated_groups = [
        structural_sources(
            generated_workflow,
            source,
            generated_actions
        )

        for source in incoming_nodes(
            generated_join,
            generated_workflow
        )
    ]

    incoming_score = group_similarity(
        gold_groups,
        generated_groups,
        action_mapping
    )

    # --------------------------------------------------------
    # Where does the join continue?
    # --------------------------------------------------------

    gold_targets = set()

    for target in outgoing_nodes(
        gold_join,
        gold_workflow
    ):
        gold_targets.update(
            structural_targets(
                gold_workflow,
                target,
                gold_actions
            )
        )

    expected_targets = map_gold_items(
        gold_targets,
        action_mapping
    )

    generated_targets = set()

    for target in outgoing_nodes(
        generated_join,
        generated_workflow
    ):
        generated_targets.update(
            structural_targets(
                generated_workflow,
                target,
                generated_actions
            )
        )

    target_score = internal_set_f1(
        expected_targets,
        generated_targets,
        _weights(action_mapping)
    )

    return (
        incoming_score
        + target_score
    ) / 2


def join_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping
):

    gold_joins = gold_workflow.get(
        "joins",
        []
    )

    generated_joins = generated_workflow.get(
        "joins",
        []
    )

    if not gold_joins and not generated_joins:

        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if (
        not gold_joins
        or not generated_joins
        or not action_mapping
    ):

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

        for j, generated_join in enumerate(
            generated_joins
        ):

            matrix[i, j] = (
                join_pair_flow_similarity(
                    gold_join,
                    generated_join,
                    gold_workflow,
                    generated_workflow,
                    action_mapping
                )
            )

    return compare_similarity_matrix(
        gold_joins,
        generated_joins,
        matrix,
        threshold=0.000001
    )


# ============================================================
# Weighted average
# ============================================================

def weighted_available_average(
    scores,
    weights
):

    numerator = 0.0
    denominator = 0.0

    for key, score in scores.items():

        if score is None:
            continue

        numerator += (
            weights[key]
            * score
        )

        denominator += (
            weights[key]
        )

    if denominator == 0:
        return 1.0

    return (
        numerator
        / denominator
    )


# ============================================================
# COMPLETE FLOW SIMILARITY
# ============================================================

def workflow_flow_similarity(
    gold_workflow,
    generated_workflow,
    action_mapping,
    weights=None,
    direct_boundaries=True,
    semantic_weights=False,
):

    if not semantic_weights:
        action_mapping = dict(action_mapping)

    if weights is None:

        weights = {
            "start": 1.0,
            "end": 1.0,
            "action": 1.0,
            "decision": 1.0,
            "fork": 1.0,
            "join": 1.0,
        }

    start = start_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    end = end_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    if direct_boundaries:
        start = direct_boundary_similarity(
            gold_workflow, generated_workflow, action_mapping, "start"
        )
        end = direct_boundary_similarity(
            gold_workflow, generated_workflow, action_mapping, "done"
        )

    action = action_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    decision = decision_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    fork = fork_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    join = join_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping
    )

    component_scores = {
        "start":
            start["f1"],

        "end":
            end["f1"],

        "action":
            action["f1"],

        "decision":
            decision["f1"],

        "fork":
            fork["f1"],

        "join":
            join["f1"],
    }

    flow_score = weighted_available_average(
        component_scores,
        weights
    )

    return {
        "flow_similarity":
            flow_score,

        "start_flow_similarity":
            start["f1"],

        "end_flow_similarity":
            end["f1"],

        "action_to_action_flow_similarity":
            action["f1"],

        "decision_flow_similarity":
            decision["f1"],

        "fork_flow_similarity":
            fork["f1"],

        "join_flow_similarity":
            join["f1"],


        "start_flow_precision":
            start["precision"],

        "start_flow_recall":
            start["recall"],

        "end_flow_precision":
            end["precision"],

        "end_flow_recall":
            end["recall"],

        "action_flow_precision":
            action["precision"],

        "action_flow_recall":
            action["recall"],

        "decision_flow_precision":
            decision["precision"],

        "decision_flow_recall":
            decision["recall"],

        "fork_flow_precision":
            fork["precision"],

        "fork_flow_recall":
            fork["recall"],

        "join_flow_precision":
            join["precision"],

        "join_flow_recall":
            join["recall"],


        "start_flow_details":
            start,

        "end_flow_details":
            end,

        "action_flow_details":
            action,

        "decision_flow_matches":
            decision["matches"],

        "fork_flow_matches":
            fork["matches"],

        "join_flow_matches":
            join["matches"]
    }
# ============================================================
# Complete SysML evaluation
# ============================================================
