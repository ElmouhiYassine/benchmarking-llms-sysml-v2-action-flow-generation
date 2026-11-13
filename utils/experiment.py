from eval.evaluation_utils import average_metric
from pathlib import Path

import pandas as pd

from utils.io import save_json

def build_experiment_summary(
    results,
    model_name,
    experiment_type,
    input_type,
    temperature,
    extra_config=None,
):
    # ============================================================
    # Validity
    # ============================================================

    total = len(results)

    valid_results = [
        result
        for result in results
        if result.get("sysml_valid") is True
    ]

    valid_count = len(valid_results)
    invalid_count = total - valid_count

    validity_rate = (
        valid_count / total
        if total > 0
        else 0.0
    )

    # ============================================================
    # Object metrics
    # ============================================================

    avg_action_precision = average_metric(
        valid_results,
        "action_precision"
    )

    avg_action_recall = average_metric(
        valid_results,
        "action_recall"
    )

    avg_action_f1 = average_metric(
        valid_results,
        "action_similarity"
    )


    avg_decision_precision = average_metric(
        valid_results,
        "decision_precision"
    )

    avg_decision_recall = average_metric(
        valid_results,
        "decision_recall"
    )

    avg_decision_f1 = average_metric(
        valid_results,
        "decision_similarity"
    )


    avg_fork_precision = average_metric(
        valid_results,
        "fork_precision"
    )

    avg_fork_recall = average_metric(
        valid_results,
        "fork_recall"
    )

    avg_fork_f1 = average_metric(
        valid_results,
        "fork_similarity"
    )


    avg_join_precision = average_metric(
        valid_results,
        "join_precision"
    )

    avg_join_recall = average_metric(
        valid_results,
        "join_recall"
    )

    avg_join_f1 = average_metric(
        valid_results,
        "join_similarity"
    )

    # ============================================================
    # Flow metrics
    # ============================================================

    avg_start_precision = average_metric(
        valid_results,
        "start_flow_precision"
    )

    avg_start_recall = average_metric(
        valid_results,
        "start_flow_recall"
    )

    avg_start_f1 = average_metric(
        valid_results,
        "start_flow_similarity"
    )


    avg_end_precision = average_metric(
        valid_results,
        "end_flow_precision"
    )

    avg_end_recall = average_metric(
        valid_results,
        "end_flow_recall"
    )

    avg_end_f1 = average_metric(
        valid_results,
        "end_flow_similarity"
    )


    avg_action_flow_precision = average_metric(
        valid_results,
        "action_flow_precision"
    )

    avg_action_flow_recall = average_metric(
        valid_results,
        "action_flow_recall"
    )

    avg_action_flow_f1 = average_metric(
        valid_results,
        "action_to_action_flow_similarity"
    )


    avg_decision_flow_precision = average_metric(
        valid_results,
        "decision_flow_precision"
    )

    avg_decision_flow_recall = average_metric(
        valid_results,
        "decision_flow_recall"
    )

    avg_decision_flow_f1 = average_metric(
        valid_results,
        "decision_flow_similarity"
    )


    avg_fork_flow_precision = average_metric(
        valid_results,
        "fork_flow_precision"
    )

    avg_fork_flow_recall = average_metric(
        valid_results,
        "fork_flow_recall"
    )

    avg_fork_flow_f1 = average_metric(
        valid_results,
        "fork_flow_similarity"
    )


    avg_join_flow_precision = average_metric(
        valid_results,
        "join_flow_precision"
    )

    avg_join_flow_recall = average_metric(
        valid_results,
        "join_flow_recall"
    )

    avg_join_flow_f1 = average_metric(
        valid_results,
        "join_flow_similarity"
    )


    avg_workflow_similarity = average_metric(
        valid_results,
        "workflow_similarity"
    )

    avg_structural_similarity = average_metric(
        valid_results,
        "structural_similarity"
    )

    avg_structural_node_f1 = average_metric(
        valid_results,
        "structural_node_f1"
    )

    avg_structural_edge_f1 = average_metric(
        valid_results,
        "structural_edge_f1"
    )

    avg_structural_local_topology_f1 = average_metric(
        valid_results,
        "structural_local_topology_f1"
    )

    # ============================================================
    # Effective scores over ALL samples
    # Invalid SysML = 0
    # ============================================================

    if total > 0:

        effective_action_f1 = (
            sum(
                result.get(
                    "action_similarity"
                ) or 0.0
                for result in results
            )
            / total
        )

        effective_workflow_similarity = (
            sum(
                result.get(
                    "workflow_similarity"
                ) or 0.0
                for result in results
            )
            / total
        )

    else:

        effective_action_f1 = 0.0
        effective_workflow_similarity = 0.0

    # ============================================================
    # Summary
    # ============================================================

    summary = {
        # Experiment configuration
        "experiment_type":
            experiment_type,

        "input_type":
            input_type,

        "model":
            model_name,

        "temperature":
            temperature,

        # Validity
        "total_samples":
            total,

        "valid_sysml":
            valid_count,

        "invalid_sysml":
            invalid_count,

        "validity_rate":
            validity_rate,

        # Object metrics
        "action_precision":
            avg_action_precision,

        "action_recall":
            avg_action_recall,

        "action_f1":
            avg_action_f1,

        "decision_precision":
            avg_decision_precision,

        "decision_recall":
            avg_decision_recall,

        "decision_f1":
            avg_decision_f1,

        "fork_precision":
            avg_fork_precision,

        "fork_recall":
            avg_fork_recall,

        "fork_f1":
            avg_fork_f1,

        "join_precision":
            avg_join_precision,

        "join_recall":
            avg_join_recall,

        "join_f1":
            avg_join_f1,

        # Flow metrics
        "start_flow_precision":
            avg_start_precision,

        "start_flow_recall":
            avg_start_recall,

        "start_flow_f1":
            avg_start_f1,

        "end_flow_precision":
            avg_end_precision,

        "end_flow_recall":
            avg_end_recall,

        "end_flow_f1":
            avg_end_f1,

        "action_flow_precision":
            avg_action_flow_precision,

        "action_flow_recall":
            avg_action_flow_recall,

        "action_flow_f1":
            avg_action_flow_f1,

        "decision_flow_precision":
            avg_decision_flow_precision,

        "decision_flow_recall":
            avg_decision_flow_recall,

        "decision_flow_f1":
            avg_decision_flow_f1,

        "fork_flow_precision":
            avg_fork_flow_precision,

        "fork_flow_recall":
            avg_fork_flow_recall,

        "fork_flow_f1":
            avg_fork_flow_f1,

        "join_flow_precision":
            avg_join_flow_precision,

        "join_flow_recall":
            avg_join_flow_recall,

        "join_flow_f1":
            avg_join_flow_f1,

        # Overall
        "workflow_similarity":
            avg_workflow_similarity,

        # Pure structural topology
        "structural_similarity":
            avg_structural_similarity,

        "structural_node_f1":
            avg_structural_node_f1,

        "structural_edge_f1":
            avg_structural_edge_f1,

        "structural_local_topology_f1":
            avg_structural_local_topology_f1,

        "effective_action_f1":
            effective_action_f1,

        "effective_workflow_similarity":
            effective_workflow_similarity,
    }

    # RAG-specific, few-shot-specific, etc.
    if extra_config:
        summary.update(extra_config)

    return summary

def save_experiment_summary(
    summary,
    output_dir,
):
    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    # Save summary for this experiment
    summary_path = (
        output_dir
        / "experiment_summary.json"
    )

    save_json(
        summary,
        str(summary_path)
    )

    # Add this experiment to the global comparison CSV
    comparison_csv_path = (
        output_dir.parent
        / "model_comparison.csv"
    )

    summary_df = pd.DataFrame(
        [summary]
    )

    if comparison_csv_path.exists():

        previous_summaries = pd.read_csv(
            comparison_csv_path
        )

        comparison_df = pd.concat(
            [
                previous_summaries,
                summary_df
            ],
            ignore_index=True
        )

    else:

        comparison_df = summary_df

    comparison_df.to_csv(
        comparison_csv_path,
        index=False,
        encoding="utf-8"
    )

    return (
        summary_path,
        comparison_csv_path
    )