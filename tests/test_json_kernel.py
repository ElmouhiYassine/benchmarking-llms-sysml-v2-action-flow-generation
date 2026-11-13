"""Opt-in integration with the project's real SysML kernel (no LLM calls)."""
import os

import pytest

from experiment_runner.evaluators import SyntacticValidity
from json_workflow.converter import workflow_to_sysml
from json_workflow.examples import fixed_examples, complete_example


pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_SYSML_KERNEL_TESTS") != "1",
    reason="Set RUN_SYSML_KERNEL_TESTS=1 to start the existing SysML kernel",
)


def conditional_merge_workflow():
    return {
        "package": "conditionalMergeExample",
        "agents": [{"id": "worker", "type": "Worker"}],
        "nodes": [
            {"id": "start", "type": "start", "name": "Start"},
            {"id": "classify", "type": "action", "name": "Classify",
             "description": 'Classify "urgent" requests.\nPreserve \\ characters.',
             "agent": "worker", "outputs": [{"name": "urgent", "type": "Boolean"}]},
            {"id": "categoryDecision", "type": "decision", "name": "Decision"},
            {"id": "urgent", "type": "action", "name": "Urgent",
             "description": "Handle urgent request.", "agent": "worker"},
            {"id": "normal", "type": "action", "name": "Normal",
             "description": "Handle normal request.", "agent": "worker"},
            {"id": "finish", "type": "action", "name": "Finish",
             "description": "Finish handling.", "agent": "worker", "merge": "alternative"},
            {"id": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {"from": "start", "to": "classify"},
            {"from": "classify", "to": "categoryDecision"},
            {"from": "categoryDecision", "to": "urgent", "condition": "classify.urgent"},
            {"from": "categoryDecision", "to": "normal", "condition": "else"},
            {"from": "urgent", "to": "finish"},
            {"from": "normal", "to": "finish"},
            {"from": "finish", "to": "end"},
        ],
    }


def test_generated_models_with_existing_kernel():
    evaluator = SyntacticValidity()
    try:
        evaluator.open()
        workflows = [e["target"] for e in fixed_examples()] + [
            complete_example(), conditional_merge_workflow(),
        ]
        for workflow in workflows:
            generated = workflow_to_sysml(workflow)
            metrics, status = evaluator.evaluate({"generated_sysml": generated}, {})
            assert status == "ok"
            assert metrics["valid"], (workflow["package"], metrics["errors"], generated)
    finally:
        evaluator.close()
