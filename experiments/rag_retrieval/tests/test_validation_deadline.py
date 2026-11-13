import unittest
from queue import Empty
from unittest.mock import Mock, patch

from experiment_runner.evaluators import SyntacticValidity
from utils.sysml import execute_and_collect


class DeadlineTests(unittest.TestCase):
    def test_deadline_expires_despite_unrelated_messages(self):
        client = Mock()
        client.execute.return_value = "ours"
        client.get_iopub_msg.return_value = {"parent_header": {"msg_id": "unrelated"}}
        with patch("utils.sysml.time.monotonic", side_effect=[0, 1, 3, 6]):
            with self.assertRaises(TimeoutError):
                execute_and_collect(client, "code", timeout=5)
        self.assertEqual(client.get_iopub_msg.call_count, 2)

    def test_empty_queue_becomes_explicit_timeout(self):
        client = Mock()
        client.get_iopub_msg.side_effect = Empty
        with self.assertRaises(TimeoutError):
            execute_and_collect(client, "code", timeout=1)

    def test_timeout_unknown_and_kernel_restarted_for_next_workflow(self):
        evaluator = SyntacticValidity(validation_timeout=1)
        evaluator._kernels["repaired"] = (Mock(), Mock())
        with patch("utils.sysml.check_sysml", side_effect=[
                TimeoutError("deadline"), {"valid": True, "errors": [], "warnings": []}]), \
             patch.object(evaluator, "_start", return_value=Mock()) as start:
            metrics, status = evaluator.evaluate(
                {"generated_sysml": "code", "raw_response": "code"}, {})
            self.assertEqual(status, "ok")
            self.assertIsNone(metrics["valid"])
            self.assertIsNone(metrics["raw_valid"])
            self.assertEqual(metrics["raw_status"], "timeout")
            self.assertEqual(evaluator._kernels, {})
            status, result = evaluator._check("next")
            self.assertEqual(status, "ok")
            self.assertTrue(result["valid"])
            start.assert_called_once()

    def test_normal_completion_preserved(self):
        client = Mock()
        client.execute.return_value = "ours"
        client.get_iopub_msg.return_value = {
            "parent_header": {"msg_id": "ours"}, "msg_type": "status",
            "content": {"execution_state": "idle"}}
        self.assertEqual(execute_and_collect(client, "code"), ([], []))
