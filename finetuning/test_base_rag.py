"""Fast, offline unit tests; do not load models, kernels, or existing benchmark results."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from rag_generate import messages_for
from run_base_rag import features, normalize, repetition, report, source_identity


class RagPromptTests(unittest.TestCase):
    def test_exact_native_turn_order_and_unchanged_target(self):
        examples = [
            {"origin": "first", "input": "example one", "target": "code one"},
            {"origin": "second", "input": "example two", "target": "code two"},
        ]
        messages = messages_for("unchanged system", "unchanged target", examples)
        self.assertEqual([m["role"] for m in messages],
                         ["system", "user", "assistant", "user", "assistant", "user"])
        self.assertEqual([m["content"] for m in messages],
                         ["unchanged system", "example one", "code one",
                          "example two", "code two", "unchanged target"])

    def test_requires_exactly_two_distinct_origins(self):
        for examples in [[], [{"origin": "same"}, {"origin": "same"}]]:
            with self.assertRaises(ValueError):
                messages_for("system", "target", examples)

    def test_origin_does_not_collapse_numeric_partition(self):
        self.assertNotEqual(source_identity("sapsam::720000::4410"),
                            source_identity("sapsam::720000::7621"))

    def test_description_normalization(self):
        self.assertEqual(normalize(" A\n  workflow. "), "a workflow.")

    def test_same_repetition_heuristic_as_prior_diagnosis(self):
        self.assertTrue(repetition("ActivityFlow" + "Definition" * 5))
        self.assertTrue(repetition("\n".join(["activity RepeatedStep {"] * 5)))
        self.assertFalse(repetition("\n".join(["private import MOSAICO::*;"] * 5)))
        self.assertFalse(repetition("package X {\n action def X {}\n}"))

    def test_syntax_flags_do_not_claim_parser_validity(self):
        text = ("private import MOSAICO::*;\nprivate import ScalarValues::*;\n"
                "action def X { part def Agent specializes SolutionAgent {} "
                "action step : Step { agent = owner; } }")
        result = features(text)
        for key in ["action_def", "required_imports", "typed_step_action",
                    "specialized_agent_definition", "agent_assignment"]:
            self.assertTrue(result[key])
        self.assertNotIn("valid", result)
        self.assertFalse(result["invented_activityNode"])

    def test_comparison_uses_saved_metrics_for_exactly_matching_ids(self):
        import pandas as pd

        with tempfile.TemporaryDirectory(prefix="sysml-rag-report-test-") as temporary:
            root = Path(temporary)
            ft = root / "finetuning"
            results = ft / "results"
            destination = results / "test_rag"
            destination.mkdir(parents=True)
            ids = [f"fixture::{i}" for i in range(500)]
            code = "package Example { action def Workflow { action task; } }"

            def jsonl(path, rows):
                path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

            config = {
                "protected_files_sha256": {}, "workflow_ids": ids,
                "experiment": {"benchmark": {"csv": "benchmark.csv", "id_field": "origin",
                                            "reference_field": "sysml_model"}},
                "rag": {"corpus": "fixture.csv", "corpus_size": 2,
                        "eligible_parser_valid_corpus_size": 2},
                "retrieval_preparation_seconds": 0.1, "limitations": ["Fixture only."],
            }
            (destination / "configuration.json").write_text(json.dumps(config))
            pd.DataFrame([{"origin": w, "sysml_model": code} for w in ids]).to_csv(
                ft / "benchmark.csv", index=False)
            generations = [{"workflow_id": w, "input": "A workflow.", "raw_output": code,
                            "generation_seconds": 2.0, "generation_tokens": 30,
                            "prompt_tokens": 100, "finish_reason": "stop"} for w in ids]
            for path in [results / "generations_base.jsonl",
                         results / "generations_finetuned.jsonl", destination / "generations.jsonl"]:
                jsonl(path, generations)
            original = []
            for tag, valid, score in [("base", False, 0.0), ("finetuned", True, 0.375)]:
                original.extend({"workflow_id": w, "tag": tag, "valid": valid,
                                 "object_similarity": score, "flow_similarity": score,
                                 "syntax_error": "" if valid else "ERROR:fixture"} for w in ids)
            original_path = results / "per_sample_metrics.csv"
            pd.DataFrame(original).to_csv(original_path, index=False)
            before = original_path.read_bytes()
            jsonl(destination / "evaluation.jsonl", [
                {"workflow_id": w, "valid": True, "object_similarity": 0.625,
                 "flow_similarity": 0.125, "syntax_errors": [], "semantic_metrics": {}}
                for w in ids])
            examples = [{"id": f"example{i}", "origin": f"example{i}", "similarity": 0.6,
                         "input": "Example description.", "target": code} for i in range(2)]
            jsonl(destination / "retrieval_requests.jsonl",
                  [{"workflow_id": w, "examples": examples} for w in ids])
            jsonl(destination / "retrieval_log.jsonl",
                  [{"workflow_id": w, "examples": examples, "retrieval_seconds": 0.01} for w in ids])
            with patch("run_base_rag.FT_DIR", ft), patch("run_base_rag.ROOT", root):
                with contextlib.redirect_stdout(io.StringIO()):
                    report(destination)
            saved = json.loads((destination / "summary.json").read_text())["summary"]
            self.assertEqual(saved["finetuned"]["object_similarity_all"], 0.375)
            self.assertEqual(saved["rag"]["object_similarity_all"], 0.625)
            self.assertEqual(saved["rag"]["flow_similarity_all"], 0.125)
            self.assertIsNone(saved["base"]["object_similarity_valid"])
            self.assertEqual(original_path.read_bytes(), before)
            self.assertEqual((destination / "comparison_report.md").read_text().count("### "), 12)


if __name__ == "__main__":
    unittest.main()
