import unittest

from experiments.rag_retrieval.runner import load_json
from rag_experiments.run_experiment import HERE, baseline_model, inputs
from rag_experiments.run_replication import METHODS, frozen_tasks


class ReplicationTests(unittest.TestCase):
    def test_isolated_qwen_model_and_route(self):
        cfg = load_json(HERE / "config_qwen.json")
        _, tests, _ = inputs(cfg)
        model = baseline_model(cfg, tests)
        self.assertEqual(model["model_id"], "qwen/qwen3-30b-a3b-instruct-2507")
        self.assertEqual(model["routing_provider"], "siliconflow")
        self.assertEqual(model["max_output_tokens"], 16384)
        self.assertEqual(model["params"], {})
        self.assertNotEqual(cfg["results_dir"],
                            load_json(HERE / "config_nemotron.json")["results_dir"])

    def test_all_methods_reproduce_frozen_prompts_and_keep_references_separate(self):
        cfg = load_json(HERE / "config_nemotron.json")
        _, tests, _ = inputs(cfg)
        model = baseline_model(cfg, tests)
        self.assertEqual(model["model_id"], "nvidia/nemotron-3.5-super-vl")
        self.assertEqual(model["routing_provider"], "together")
        for method in METHODS:
            tasks = frozen_tasks(method, tests[:3])
            self.assertEqual([r["workflow_id"] for r in tasks],
                             [r["workflow_id"] for r in tests[:3]])
            for task in tasks:
                self.assertNotIn(task["reference_sysml"],
                                 task["system_prompt"] + task["user_prompt"])
                if method != "zero_shot":
                    self.assertEqual(len(task["retrieved_examples"]), 2)
                self.assertIsNone(task["retrieval_seconds"])
