from eval.semantic_flow_metrics import workflow_flow_similarity
from eval.semantic_metrics import workflow_object_similarity
from eval.structural_metrics import workflow_structural_similarity
from eval.workflow_parser import parse_sysml_workflow


def evaluate_sysml_similarity(
    gold_sysml,
    generated_sysml,
    semantic_threshold=0.8,
    flow_weights=None,
    debug=False,
    scoring="continuous",
    preserve_explicit_done=True,
    direct_boundaries=True,
    semantic_flow_weights=False,
):
    gold_workflow = parse_sysml_workflow(
        gold_sysml, preserve_explicit_done=preserve_explicit_done)
    generated_workflow = parse_sysml_workflow(
        generated_sysml, preserve_explicit_done=preserve_explicit_done)

    object_metrics = workflow_object_similarity(
        gold_workflow,
        generated_workflow,
        semantic_threshold=semantic_threshold,
        debug=debug,
        scoring=scoring,
    )

    flow_metrics = workflow_flow_similarity(
        gold_workflow,
        generated_workflow,
        action_mapping=object_metrics["action_mapping"],
        weights=flow_weights,
        direct_boundaries=direct_boundaries,
        semantic_weights=semantic_flow_weights,
    )

    structural_metrics = workflow_structural_similarity(
        gold_workflow,
        generated_workflow,
    )

    return {
        "object_metrics": object_metrics,
        "flow_metrics": flow_metrics,
        "structural_metrics": structural_metrics,
        "gold_workflow": gold_workflow,
        "generated_workflow": generated_workflow,
    }
