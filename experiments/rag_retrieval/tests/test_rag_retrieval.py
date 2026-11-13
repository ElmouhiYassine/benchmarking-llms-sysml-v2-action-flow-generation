import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from experiments.rag_retrieval.corpus import exclude_test_leakage, load_corpus
from experiments.rag_retrieval.index import CorpusIndex
from experiments.rag_retrieval.prompt import build_baseline_prompts, build_rag_prompts
from experiments.rag_retrieval.prepare_test_set import clean_test_rows, overlap_audit


class CleanTestSetTests(unittest.TestCase):
    def test_replaces_overlap_preserving_positions_and_source_family(self):
        overlapping = {"origin": "sapsam::1::1", "user_prompt": "",
                       "detailed_description": "The workflow receives an order.",
                       "sysml_model": "order code"}
        retained = {"origin": "worfbench::lumos::train::7", "user_prompt": "",
                    "detailed_description": "Identify planets orbiting a distant star.",
                    "sysml_model": "astronomy code"}
        replacement = {"origin": "sapsam::2::8", "user_prompt": "",
                       "detailed_description": "Paint a wooden table and let the coating dry.",
                       "sysml_model": "painting code"}
        wrong_family = {**replacement, "origin": "worfbench::lumos::train::99"}
        corpus = [{"id": overlapping["origin"], "origin": overlapping["origin"],
                   "input": overlapping["detailed_description"], "target": "order code"}]
        original = [overlapping, retained]
        clean, changes, initial = clean_test_rows(
            original, corpus, [wrong_family, replacement])
        self.assertEqual(clean, [replacement, retained])
        self.assertEqual(original, [overlapping, retained])
        self.assertEqual(changes[0]["position"], 1)
        self.assertEqual(changes[0]["removed_id"], overlapping["origin"])
        self.assertEqual(len(initial), 1)
        self.assertEqual(overlap_audit(clean, corpus, 0.8), {})

    def test_missing_eligible_replacement_fails_explicitly(self):
        row = {"origin": "sapsam::1::1", "user_prompt": "",
               "detailed_description": "Receive an order.", "sysml_model": "order code"}
        corpus = [{"id": row["origin"], "origin": row["origin"],
                   "input": row["detailed_description"], "target": row["sysml_model"]}]
        with self.assertRaisesRegex(ValueError, "No non-overlapping replacement"):
            clean_test_rows([row], corpus, [row])


class CorpusTests(unittest.TestCase):
    def test_loads_actual_project_corpus_schema_and_preserves_metadata(self):
        root = Path(__file__).resolve().parents[3]
        rows, info = load_corpus(root / "dataset/rag/rag_corpus_2000.csv")
        self.assertEqual(info["columns"], ["id", "category", "description", "sysml"])
        self.assertGreater(info["record_count"], 0)
        self.assertTrue(rows[0]["id"])
        self.assertTrue(rows[0]["input"])
        self.assertTrue(rows[0]["target"])
        self.assertEqual(rows[0]["metadata"]["category"], rows[0]["category"])

    def test_column_mapping_reports_missing_schema(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "corpus.csv"
            path.write_text("id,description,sysml\none,description,code\n", encoding="utf-8")
            rows, info = load_corpus(path)
            self.assertEqual(rows[0]["id"], "one")
            self.assertEqual(info["sysml_field"], "sysml")
            path.write_text("a,b,c\n1,2,3\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "actual columns"):
                load_corpus(path)

    def test_metadata_origin_is_preserved_as_source_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "corpus.csv"
            path.write_text(
                "id,origin,description,sysml\n"
                "example-1,source-workflow-7,description,code\n",
                encoding="utf-8",
            )
            rows, _ = load_corpus(path)
            self.assertEqual(rows[0]["id"], "example-1")
            self.assertEqual(rows[0]["origin"], "source-workflow-7")

    def test_excludes_exact_identity_description_target_and_near_duplicate(self):
        test = [{"workflow_id": "source::train::1",
                 "description": "The workflow receives an order and completes the request.",
                 "reference_sysml": "private import MOSAICO::*; package Order { }"}]
        candidates = [
            {"id": "source::train::1", "origin": "source::train::1",
             "input": "Unrelated workflow one", "target": "other 1"},
            {"id": "other", "origin": "other", "input": test[0]["description"], "target": "other 2"},
            {"id": "same-gold", "origin": "same-gold", "input": "unrelated text",
             "target": test[0]["reference_sysml"]},
            {"id": "near", "origin": "near",
             "input": "The workflow receives an order and completes the order request.",
             "target": "unrelated target"},
            {"id": "safe", "origin": "safe", "input": "A unique description for processing a parcel.",
             "target": "unique SysML target"},
            {"id": "alternate-id", "origin": "source::train::1",
             "input": "A safe unique unrelated shipment description.", "target": "alternate target"},
        ]
        kept, excluded = exclude_test_leakage(candidates, test, threshold=0.8)
        self.assertEqual([row["id"] for row in kept], ["safe"])
        self.assertEqual(len(excluded), 5)


class PromptTests(unittest.TestCase):
    def test_rag_examples_are_separate_and_precede_unmodified_target(self):
        test_reference = "GOLD_REFERENCE_SENTINEL"
        examples = [
            {"id": "e1", "input": "Example description one.", "target": "example SysML one"},
            {"id": "e2", "input": "Example description two.", "target": "example SysML two"},
        ]
        system, user = build_rag_prompts("UNIQUE TARGET DESCRIPTION", examples)
        self.assertIn("You are an expert in SysML v2 workflow modeling.", system)
        self.assertIn("Examples of description-to-SysML v2 conversion.", user)
        self.assertLess(user.index("Example 1"), user.index("Example 2"))
        self.assertLess(user.index("Example 2"), user.index("UNIQUE TARGET DESCRIPTION"))
        self.assertIn("not any behavior absent from the current workflow", user)
        self.assertNotIn(test_reference, system + user)

    def test_baseline_uses_same_system_prompt_without_demonstrations(self):
        rag_system, _ = build_rag_prompts(
            "target", [{"id": "e", "input": "demo", "target": "code"}])
        base_system, base_user = build_baseline_prompts("target")
        self.assertEqual(rag_system, base_system)
        self.assertNotIn("Example 1", base_user)


class IndexTests(unittest.TestCase):
    @staticmethod
    def fake_retriever_module():
        class FakeModel:
            def __init__(self):
                self.calls = 0

            def encode(self, texts, **kwargs):
                self.calls += 1
                vectors = {
                    "one": [1.0, 0.0], "two": [0.0, 1.0], "three": [0.7, 0.7],
                    "query": [1.0, 0.0],
                }
                result = np.asarray([vectors[text] for text in texts], dtype=np.float32)
                return result / np.linalg.norm(result, axis=1, keepdims=True)

            def eval(self):
                return self

        class FakeRetriever:
            def __init__(self, _name):
                self.model = FakeModel()
                self.examples = []
                self.embeddings = None

        module = types.ModuleType("retrieval.semantic")
        module.SemanticRetriever = FakeRetriever
        return module

    def test_persistent_embedding_cache_reuse_and_deterministic_search(self):
        rows = [
            {"id": "a", "origin": "a", "input": "one", "target": "code A", "metadata": {}},
            {"id": "b", "origin": "b", "input": "two", "target": "code B", "metadata": {}},
            {"id": "c", "origin": "c", "input": "three", "target": "code C", "metadata": {}},
        ]
        with tempfile.TemporaryDirectory() as temp:
            module = self.fake_retriever_module()
            with patch.dict(sys.modules, {"retrieval.semantic": module}):
                first = CorpusIndex(rows, "local-test-model", temp, "corpus-hash")
                self.assertFalse(first.cache_reused)
                self.assertEqual(first.backend, "numpy")
                self.assertEqual([x["id"] for x in first.search("query", top_k=2)], ["a", "c"])
                first_calls = first._retriever.model.calls
                self.assertEqual(first_calls, 2)
                second = CorpusIndex(rows, "local-test-model", temp, "corpus-hash")
                self.assertTrue(second.cache_reused)
                self.assertEqual(second._retriever.model.calls, 0)
                self.assertEqual([x["id"] for x in second.search("query", top_k=2)], ["a", "c"])
                self.assertEqual(second._retriever.model.calls, 1)

    def test_search_honors_eligibility_and_self_exclusion(self):
        rows = [{"id": x, "origin": x, "input": x, "target": f"code-{x}", "metadata": {}}
                for x in ["one", "two", "three"]]
        module = self.fake_retriever_module()
        with patch.dict(sys.modules, {"retrieval.semantic": module}):
            with tempfile.TemporaryDirectory() as temp:
                index = CorpusIndex(rows, "local-test-model", temp, "hash",
                                    eligible_ids={"two", "three"})
                results = index.search("query", top_k=1, exclude_ids={"two"})
                self.assertEqual(results[0]["id"], "three")
                self.assertNotIn(results[0]["id"], {"one", "two"})


if __name__ == "__main__":
    unittest.main()
