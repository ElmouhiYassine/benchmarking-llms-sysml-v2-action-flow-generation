import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from experiment_runner.clients import GenerationResponse, FatalError
from experiments.rag_retrieval.runner import (
    _generate, evaluate_saved, generate_tasks, latest_rows, summarize_rows, write_json,
)


class PhaseTests(unittest.TestCase):
    def test_generation_is_concurrent_and_resume_skips_saved_outputs(self):
        barrier = threading.Barrier(2)
        calls = []

        def fake_generate(task, model, mock):
            calls.append(task["workflow_id"])
            barrier.wait(timeout=5)
            return {**task, "fatal": False, "output_tokens": 1,
                    "generation_seconds": 0.1, "evaluation_status": "not_run"}

        def tasks():
            return iter([{"workflow_id": str(i), "_filename": "results.jsonl"} for i in range(2)])

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            with patch("experiments.rag_retrieval.runner._generate", side_effect=fake_generate):
                generate_tasks(tasks(), {}, path, concurrency=2)
                generate_tasks(tasks(), {}, path, concurrency=2)
            rows = latest_rows(path / "results.jsonl")
            self.assertEqual(len(rows), 2)
            self.assertEqual(len(calls), 2)
            self.assertTrue(all("valid" not in row for row in rows))
            self.assertIsNone(summarize_rows(rows)["valid_percent"])

    def test_worker_preserves_empty_response_usage_and_never_evaluates(self):
        class Client:
            session = type("Session", (), {"close": lambda self: None})()

            def generate(self, request):
                return GenerationResponse(text="", input_tokens=12, output_tokens=3, cost=0.1)

        model = {"model_key": "test", "model_id": "test", "provider": "openrouter",
                 "temperature": 0, "max_api_retries": 1}
        task = {"workflow_id": "one", "system_prompt": "system", "user_prompt": "target"}
        with patch("experiment_runner.clients.create_client", return_value=Client()), \
             patch("experiment_runner.evaluators.SyntacticValidity") as validator:
            row = _generate(task, model)
        validator.assert_not_called()
        self.assertEqual(row["input_tokens"], 12)
        self.assertEqual(row["api_cost"], 0.1)
        self.assertEqual(row["evaluation_status"], "not_run")

    def test_fatal_error_is_logged_before_run_aborts(self):
        class Client:
            session = type("Session", (), {"close": lambda self: None})()

            def generate(self, request):
                raise FatalError("bad configuration")

        model = {"model_key": "test", "model_id": "test", "provider": "openrouter",
                 "temperature": 0, "max_api_retries": 1}
        task = {"workflow_id": "one", "system_prompt": "system",
                "user_prompt": "target", "_filename": "results.jsonl"}
        with tempfile.TemporaryDirectory() as temp, \
             patch("experiment_runner.clients.create_client", return_value=Client()):
            path = Path(temp)
            with self.assertRaisesRegex(RuntimeError, "Fatal generation error"):
                generate_tasks(iter([task]), model, path, concurrency=1)
            rows = latest_rows(path / "results.jsonl")
            self.assertEqual(rows[0]["generation_error"]["type"], "FatalError")

    def test_evaluation_is_separate_resumable_and_preserves_generation(self):
        class Syntax:
            calls = 0

            def evaluate(self, record, context):
                self.__class__.calls += 1
                assert record["generated_sysml"] == "RAW CODE"
                return {"valid": True, "raw_status": "ok"}, "ok"

            def close(self):
                pass

        class Semantic:
            def __init__(self, **kwargs):
                assert kwargs["scoring"] == "continuous"

            def evaluate(self, record, context):
                return {"action_similarity": 0.7, "workflow_similarity": 0.6}, "ok"

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            write_json(path / "configuration.json", {"fingerprint": "test"})
            source = path / "results.jsonl"
            source.write_text(json.dumps({"workflow_id": "one", "generated_sysml_raw": "RAW CODE",
                                         "reference_sysml": "GOLD", "evaluation_status": "not_run"}) + "\n")
            original = source.read_bytes()
            with patch("experiment_runner.evaluators.SyntacticValidity", Syntax), \
                 patch("experiment_runner.evaluators.SemanticSimilarity", Semantic), \
                 patch("experiment_runner.clients.create_client") as client:
                output = evaluate_saved(path)
                evaluate_saved(path)
            client.assert_not_called()
            self.assertEqual(Syntax.calls, 1)
            self.assertEqual(source.read_bytes(), original)
            summary = json.loads((output / "summary.json").read_text())["results.jsonl"]
            self.assertEqual(summary["object_similarity_overall"], 0.7)
            self.assertEqual(summary["valid_count"], 1)
