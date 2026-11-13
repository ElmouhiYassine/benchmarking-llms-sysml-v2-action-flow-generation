import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from rag_experiments.analysis import paired_comparison, structure_categories
from rag_experiments.retrieval import (
    DenseCache, EmbeddingClient, LocalReranker, Retriever, normalized, reciprocal_rank_fusion,
)


class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.cfg = {"candidate_k": 20, "rrf_k": 60}
        self.rows = [
            {"id": "a", "origin": "a", "input": "Receive an order approve payment", "target": "code"},
            {"id": "b", "origin": "b", "input": "Identify a country and capital city", "target": "code"},
            {"id": "c", "origin": "c", "input": "Inspect order payment confirmation", "target": "code"},
            {"id": "d", "origin": "a", "input": "Duplicate source workflow", "target": "code"},
        ]
        self.matrix = normalized([[1, 0], [0, 1], [0.8, 0.2], [1, 0]])

    def test_rrf_uses_ranks_and_deterministic_ties(self):
        order, scores = reciprocal_rank_fusion([["b", "a"], ["a", "b"]])
        self.assertEqual(order, ["a", "b"])
        self.assertAlmostEqual(scores["a"], 1 / 61 + 1 / 62)

    def test_all_methods_two_examples_and_no_target_code_ranking(self):
        class FakeReranker:
            def score(self, query, candidates):
                assert "code" not in query and all("code" not in s for s in candidates)
                return np.arange(len(candidates), dtype=float), {}
        retriever = Retriever(self.rows, self.matrix, self.cfg, FakeReranker())
        for method in ("dense", "hybrid", "hybrid_rerank"):
            hits, audit = retriever.retrieve("Order payment", [1, 0], method)
            self.assertEqual(len(hits), 2)
            self.assertEqual(len({h["origin"] for h in hits}), 2)
            self.assertEqual(audit["selected_ids"], [r["id"] for r in hits])
        hits, _ = retriever.retrieve("Order payment", [1, 0], "dense", exclude_id="a")
        self.assertTrue(all(r["origin"] != "a" for r in hits))

    def test_rerank_failure_never_falls_back(self):
        retriever = Retriever(self.rows, self.matrix, self.cfg)
        with self.assertRaisesRegex(RuntimeError, "refusing hybrid fallback"):
            retriever.retrieve("Order payment", [1, 0], "hybrid_rerank")

    def test_no_paid_cache_miss(self):
        with tempfile.TemporaryDirectory() as temp, patch("rag_experiments.retrieval.HERE", Path(temp)):
            cache = DenseCache({"embedding_model": "model", "embedding_dimensions": 2})
            with self.assertRaisesRegex(RuntimeError, "allow-paid"):
                cache.encode(["secret target"])

    def test_embedding_cache_reuses_complete_text_and_rejects_wrong_dimensions(self):
        from experiments.rag_retrieval.runner import canonical_hash, write_json
        cfg = {"embedding_model": "model", "embedding_dimensions": 2}
        with tempfile.TemporaryDirectory() as temp, patch("rag_experiments.retrieval.HERE", Path(temp)):
            cache = DenseCache(cfg)
            text = "A complete natural language description"
            key = canonical_hash({"text": text, **cache.identity})
            path = cache.root / f"{key}.json"
            write_json(path, {"embedding": [3.0, 4.0]})
            with patch("rag_experiments.retrieval.EmbeddingClient") as client:
                np.testing.assert_allclose(cache.encode([text, text]), [[0.6, 0.8], [0.6, 0.8]])
                client.assert_not_called()
            write_json(path, {"embedding": [1.0, 2.0, 3.0]})
            with self.assertRaisesRegex(ValueError, "dimensions"):
                cache.encode([text])

    def test_dense_does_not_run_sparse_scoring(self):
        retriever = Retriever(self.rows, self.matrix, self.cfg)
        with patch.object(retriever.bm25, "get_scores", side_effect=AssertionError("not dense")):
            hits, audit = retriever.retrieve("Order payment", [1, 0], "dense")
        self.assertEqual(len(hits), 2)
        self.assertEqual(audit["bm25"], [])

    def test_embedding_api_order_validation(self):
        cfg = {"embedding_model": "model", "embedding_dimensions": 2}
        response = type("Response", (), {"json": lambda self: {
            "data": [{"index": 1, "embedding": [0, 2]},
                     {"index": 0, "embedding": [2, 0]}], "usage": {"prompt_tokens": 2}}})()
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test-not-a-real-key"}), \
             patch("experiment_runner.clients._post", return_value=response):
            client = EmbeddingClient(cfg)
            try:
                matrix, _ = client.generate(["one", "two"])
            finally:
                client.session.close()
        np.testing.assert_array_equal(matrix, [[1, 0], [0, 1]])


class RerankerWindowTests(unittest.TestCase):
    def test_decoded_overflow_is_split_without_losing_tokens(self):
        class Tokenizer:
            def encode(self, text, other=None, add_special_tokens=True):
                if other is None:
                    return text.split()
                return list(range(3 + 2 * len(text.split()) + 2 * len(other.split())))

            def decode(self, tokens):
                return " ".join(tokens)

            def num_special_tokens_to_add(self, pair):
                return 3

        calls = []

        class Model:
            def predict(self, pairs, **kwargs):
                calls.extend(pairs)
                return np.array([len(candidate.split()) for _, candidate in pairs])

        reranker = object.__new__(LocalReranker)
        reranker.tokenizer, reranker.model = Tokenizer(), Model()
        reranker.max_length, reranker.revision = 15, "test-revision"
        scores, metadata = reranker.score("q0 q1", ["a b c d e f g h i j", "k"])
        self.assertGreater(metadata["overflow_splits"], 0)
        self.assertTrue(all(len(reranker.tokenizer.encode(*pair)) <= 15 for pair in calls))
        covered = {word for _, candidate in calls for word in candidate.split()}
        self.assertEqual(covered, set("a b c d e f g h i j k".split()))
        self.assertEqual(scores[1], 1)

    def test_fitting_pairs_are_unchanged(self):
        class Tokenizer:
            def encode(self, text, other=None, add_special_tokens=True):
                return text.split() if other is None else text.split() + other.split() + [0] * 3

            def decode(self, tokens):
                return " ".join(tokens)

            def num_special_tokens_to_add(self, pair):
                return 3

        calls = []

        class Model:
            def predict(self, pairs, **kwargs):
                calls.extend(pairs)
                return np.arange(len(pairs))

        reranker = object.__new__(LocalReranker)
        reranker.tokenizer, reranker.model = Tokenizer(), Model()
        reranker.max_length, reranker.revision = 15, "test-revision"
        _, metadata = reranker.score("query", ["short description", "another description"])
        self.assertEqual(calls, [("query", "short description"), ("query", "another description")])
        self.assertEqual(metadata["overflow_splits"], 0)


class ResumeTests(unittest.TestCase):
    def test_gemma_and_deepseek_default_results_are_separate(self):
        from rag_experiments.run_experiment import HERE, inside
        from experiments.rag_retrieval.runner import load_json
        deepseek = load_json(HERE / "config.json")
        gemma = load_json(HERE / "config_gemma.json")
        self.assertNotEqual(inside(gemma["results_dir"]),
                            inside(deepseek.get("results_dir", HERE / "results")))
        self.assertEqual(gemma["model_key"], "gemma4_31b_deepinfra")
        for key in ("dataset", "corpus", "embedding_model", "embedding_dimensions",
                    "candidate_k", "rrf_k", "top_k", "seed"):
            self.assertEqual(gemma[key], deepseek[key])

    def setUp(self):
        self.old = {"method": "hybrid_rerank", "model": {"temperature": 0},
                    "implementation": {
                        "retrieval.py": "7138ad778fb64debf4e4802976034873bf52cd1e6078e44308df9bb17a32a2d1",
                        "run_experiment.py": "8b1bfeda78e42c40b38b7f9981a510373202158c504c439577103a18cabf499e",
                        "report.py": "unchanged"}}
        self.new = {**self.old, "implementation": {
            **self.old["implementation"], "retrieval.py": "fixed", "run_experiment.py": "fixed"}}

    def test_explicit_migration_preserves_outputs_and_configuration_backup(self):
        from rag_experiments.run_experiment import check_resume
        from experiments.rag_retrieval.runner import canonical_hash, load_json, write_json
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            saved = {**self.old, "fingerprint": canonical_hash(self.old)}
            write_json(directory / "configuration.json", saved)
            output = directory / "results.jsonl"
            output.write_text('{"workflow_id": "done", "raw": "preserve"}\n')
            original = output.read_bytes()
            with self.assertRaisesRegex(ValueError, "configuration changed"):
                check_resume(directory, self.new)
            check_resume(directory, self.new, accept_window_fix=True)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(load_json(directory / "configuration_before_reranker_window_fix.json"), saved)
            self.assertEqual(load_json(directory / "configuration.json")["fingerprint"],
                             canonical_hash(self.new))
            check_resume(directory, self.new)

    def test_migration_rejects_unrelated_changes(self):
        from rag_experiments.run_experiment import check_resume
        from experiments.rag_retrieval.runner import canonical_hash, write_json
        for field in ("model", "implementation"):
            new = copy.deepcopy(self.new)
            new[field]["unrelated"] = "change"
            with tempfile.TemporaryDirectory() as temp:
                directory = Path(temp)
                write_json(directory / "configuration.json",
                           {**self.old, "fingerprint": canonical_hash(self.old)})
                with self.assertRaisesRegex(ValueError, "no other changes"):
                    check_resume(directory, new, accept_window_fix=True)


class StatisticsTests(unittest.TestCase):
    def test_nested_decisions_and_sequential_decisions_distinguished(self):
        def graph(nested):
            edges = ([("start", "a"), ("a", "b"), ("a", "x"), ("b", "y"), ("b", "z"),
                      ("y", "merge"), ("z", "merge"), ("x", "merge"), ("merge", "done")]
                     if nested else
                     [("start", "a"), ("a", "x"), ("a", "y"), ("x", "merge"), ("y", "merge"),
                      ("merge", "b"), ("b", "z"), ("b", "w"), ("z", "done"), ("w", "done")])
            return {"actions": {}, "decisions": {"a": {}, "b": {}}, "forks": [], "joins": [],
                    "edges": [{"source": a, "target": b} for a, b in edges]}
        with patch("eval.workflow_parser.parse_sysml_workflow", return_value=graph(True)):
            categories, _ = structure_categories("reference")
            self.assertIn("nested_control_flow", categories)
        with patch("eval.workflow_parser.parse_sysml_workflow", return_value=graph(False)):
            categories, _ = structure_categories("reference")
            self.assertNotIn("nested_control_flow", categories)

    def test_paired_statistics_known_positive_effect(self):
        left = {str(i): {"object": 0.2, "flow": 0.4, "valid": i % 2 == 0} for i in range(10)}
        right = {str(i): {"object": 0.5, "flow": 0.4, "valid": True} for i in range(10)}
        a = paired_comparison(left, right, samples=1000)
        b = paired_comparison(left, right, samples=1000)
        self.assertEqual(a, b)
        self.assertAlmostEqual(a["object"]["mean_difference"], 0.3)
        self.assertFalse(a["object"]["includes_zero"])
        self.assertTrue(a["flow"]["includes_zero"])
        self.assertEqual(a["mcnemar_exact"]["left_invalid_right_valid"], 5)

    def test_unmatched_and_unresolved_rejected(self):
        row = {"object": 0, "flow": 0, "valid": None}
        with self.assertRaises(ValueError):
            paired_comparison({"a": row}, {"b": row})
        with self.assertRaises(ValueError):
            paired_comparison({"a": row}, {"a": row})


if __name__ == "__main__":
    unittest.main()
import copy
