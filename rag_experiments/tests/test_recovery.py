import copy
import tempfile
import unittest
from pathlib import Path

from experiments.rag_retrieval.runner import load_json, write_json
from rag_experiments.retry_gemma_few_shot import check_recovery_resume, recovery_inputs


class RecoveryTests(unittest.TestCase):
    def test_original_config_builds_a_working_client_without_network(self):
        from experiment_runner.clients import create_client
        model, tasks = recovery_inputs(32768)
        self.assertNotIn("base_url", model)
        self.assertEqual(len(tasks), 30)
        client = create_client(model)
        try:
            self.assertEqual(client.base_url, "https://openrouter.ai/api/v1")
        finally:
            client.session.close()

    def test_null_url_migration_preserves_output(self):
        config = {"model": {"provider": "openrouter"}, "tasks_sha256": "same"}
        old = copy.deepcopy(config)
        old["model"]["base_url"] = None
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            write_json(directory / "configuration.json", old)
            output = directory / "results.jsonl"
            output.write_text('{"workflow_id":"saved"}\n')
            before = output.read_bytes()
            check_recovery_resume(directory, config)
            self.assertEqual(output.read_bytes(), before)
            self.assertEqual(load_json(directory / "configuration.json"), config)
            self.assertEqual(load_json(directory / "configuration_before_base_url_fix.json"), old)
            check_recovery_resume(directory, config)
            changed = {**config, "tasks_sha256": "different"}
            with self.assertRaises(ValueError):
                check_recovery_resume(directory, changed)
