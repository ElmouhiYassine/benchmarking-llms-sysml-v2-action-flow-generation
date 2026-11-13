

def empty_similarity_metrics():
    return {
        # Object metrics
        "action_similarity": None,
        "action_precision": None,
        "action_recall": None,

        "decision_similarity": None,
        "decision_precision": None,
        "decision_recall": None,

        "fork_similarity": None,
        "fork_precision": None,
        "fork_recall": None,

        "join_similarity": None,
        "join_precision": None,
        "join_recall": None,

        # Pure structural topology
        "structural_similarity": None,
        "structural_node_f1": None,
        "structural_edge_f1": None,
        "structural_local_topology_f1": None,

        # Overall flow
        "workflow_similarity": None,

        # Flow metrics
        "start_flow_similarity": None,
        "start_flow_precision": None,
        "start_flow_recall": None,

        "end_flow_similarity": None,
        "end_flow_precision": None,
        "end_flow_recall": None,

        "action_to_action_flow_similarity": None,
        "action_flow_precision": None,
        "action_flow_recall": None,

        "decision_flow_similarity": None,
        "decision_flow_precision": None,
        "decision_flow_recall": None,

        "fork_flow_similarity": None,
        "fork_flow_precision": None,
        "fork_flow_recall": None,

        "join_flow_similarity": None,
        "join_flow_precision": None,
        "join_flow_recall": None,
    }


def extract_similarity_metrics(
        similarity_result
):
    object_metrics = similarity_result[
        "object_metrics"
    ]

    flow_metrics = similarity_result[
        "flow_metrics"
    ]

    return {
        # =================================================
        # Object metrics
        # =================================================

        "action_similarity":
            object_metrics.get(
                "action_similarity"
            ),

        "action_precision":
            object_metrics.get(
                "action_precision"
            ),

        "action_recall":
            object_metrics.get(
                "action_recall"
            ),

        "decision_similarity":
            object_metrics.get(
                "decision_similarity"
            ),

        "decision_precision":
            object_metrics.get(
                "decision_precision"
            ),

        "decision_recall":
            object_metrics.get(
                "decision_recall"
            ),

        "fork_similarity":
            object_metrics.get(
                "fork_similarity"
            ),

        "fork_precision":
            object_metrics.get(
                "fork_precision"
            ),

        "fork_recall":
            object_metrics.get(
                "fork_recall"
            ),

        "join_similarity":
            object_metrics.get(
                "join_similarity"
            ),

        "join_precision":
            object_metrics.get(
                "join_precision"
            ),

        "join_recall":
            object_metrics.get(
                "join_recall"
            ),

        # Pure structural topology
        "structural_similarity":
            similarity_result["structural_metrics"].get(
                "structural_similarity"
            ),

        "structural_node_f1":
            similarity_result["structural_metrics"].get(
                "node_f1"
            ),

        "structural_edge_f1":
            similarity_result["structural_metrics"].get(
                "edge_f1"
            ),

        "structural_local_topology_f1":
            similarity_result["structural_metrics"].get(
                "local_topology_f1"
            ),

        # =================================================
        # Overall workflow similarity
        # =================================================

        "workflow_similarity":
            flow_metrics.get(
                "flow_similarity"
            ),

        # =================================================
        # Flow metrics
        # =================================================

        "start_flow_similarity":
            flow_metrics.get(
                "start_flow_similarity"
            ),

        "start_flow_precision":
            flow_metrics.get(
                "start_flow_precision"
            ),

        "start_flow_recall":
            flow_metrics.get(
                "start_flow_recall"
            ),

        "end_flow_similarity":
            flow_metrics.get(
                "end_flow_similarity"
            ),

        "end_flow_precision":
            flow_metrics.get(
                "end_flow_precision"
            ),

        "end_flow_recall":
            flow_metrics.get(
                "end_flow_recall"
            ),

        "action_to_action_flow_similarity":
            flow_metrics.get(
                "action_to_action_flow_similarity"
            ),

        "action_flow_precision":
            flow_metrics.get(
                "action_flow_precision"
            ),

        "action_flow_recall":
            flow_metrics.get(
                "action_flow_recall"
            ),

        "decision_flow_similarity":
            flow_metrics.get(
                "decision_flow_similarity"
            ),

        "decision_flow_precision":
            flow_metrics.get(
                "decision_flow_precision"
            ),

        "decision_flow_recall":
            flow_metrics.get(
                "decision_flow_recall"
            ),

        "fork_flow_similarity":
            flow_metrics.get(
                "fork_flow_similarity"
            ),

        "fork_flow_precision":
            flow_metrics.get(
                "fork_flow_precision"
            ),

        "fork_flow_recall":
            flow_metrics.get(
                "fork_flow_recall"
            ),

        "join_flow_similarity":
            flow_metrics.get(
                "join_flow_similarity"
            ),

        "join_flow_precision":
            flow_metrics.get(
                "join_flow_precision"
            ),

        "join_flow_recall":
            flow_metrics.get(
                "join_flow_recall"
            ),
    }


def average_metric(
        result_list,
        key
):
    values = [
        result[key]
        for result in result_list
        if result.get(key) is not None
    ]

    if not values:
        return None

    return (
            sum(values)
            / len(values)
    )


def print_prf(
        name,
        precision,
        recall,
        f1
):
    if f1 is None:
        print(
            f"{name:<15} N/A"
        )

        return

    print(
        f"{name:<15} "
        f"P={precision * 100:6.2f}%   "
        f"R={recall * 100:6.2f}%   "
        f"F1={f1 * 100:6.2f}%"
    )
