import numpy as np
import pytest

from rag_experiments.retrieval import Retriever
from scripts.prepare_rag_stratified import stratum
from experiments.rag_retrieval.prompt import build_rag_prompts


def test_reference_partition():
    w = {"actions": {"a": {"type": "Step"}}, "edges": [1],
         "decisions": {}, "forks": [], "joins": []}
    assert stratum(w) == "sequential"
    w["decisions"] = {"d": {}}
    assert stratum(w) is None
    w["forks"] = ["f"]
    assert stratum(w) == "complex"
    w["decisions"] = {}
    assert stratum(w) is None


def test_selects_global_best_per_stratum_and_excludes_duplicates():
    rows = [{"id": str(i), "origin": str(i), "input": f"description {i}",
             "metadata": {"rag_stratum": group}}
            for i, group in enumerate(["sequential", "sequential", "complex", "complex"])]
    matrix = np.array([[1, 0], [.9, .1], [.8, .2], [.2, .8]])
    cfg = {"retrieval_policy": "rag_stratified", "local_embeddings": True, "top_k": 2}
    retriever = Retriever(rows, matrix, cfg)
    examples, audit = retriever.retrieve("query", [1, 0], "dense")
    assert [r["id"] for r in examples] == ["0", "2"]
    assert audit["selected_ids"] == ["0", "2"]
    examples, _ = retriever.retrieve("query", [1, 0], "dense", "0")
    assert [r["id"] for r in examples] == ["1", "2"]
    with pytest.raises(ValueError, match="dense retrieval only"):
        retriever.retrieve("query", [1, 0], "hybrid")


def test_no_fallback_when_stratum_exhausted():
    rows = [{"id": str(i), "origin": str(i), "input": f"description {i}",
             "metadata": {"rag_stratum": group}}
            for i, group in enumerate(["sequential", "complex"])]
    retriever = Retriever(rows, np.eye(2),
                          {"retrieval_policy": "rag_stratified",
                           "local_embeddings": True, "top_k": 2})
    with pytest.raises(ValueError, match="No eligible sequential"):
        retriever.retrieve("query", [1, 0], "dense", "0")


def test_system_override_preserves_user_prompt():
    examples = [{"id": "s", "input": "Sequential", "target": "package S {}"},
                {"id": "c", "input": "Complex", "target": "package C {}"}]
    original = build_rag_prompts("Target", examples)
    overridden = build_rag_prompts("Target", examples, system_prompt="Previous prompt")
    assert overridden == ("Previous prompt", original[1])
    assert build_rag_prompts("Target", examples) == original


def test_two_sequential_one_complex():
    rows = [{"id": str(i), "origin": str(i), "input": f"description {i}",
             "metadata": {"rag_stratum": group}}
            for i, group in enumerate(["sequential", "sequential", "complex", "complex"])]
    cfg = {"retrieval_policy": "rag_stratified", "local_embeddings": True, "top_k": 3,
           "stratum_counts": {"sequential": 2, "complex": 1}}
    retriever = Retriever(rows, [[1, 0], [.9, .1], [.8, .2], [.2, .8]], cfg)
    examples, audit = retriever.retrieve("query", [1, 0], "dense")
    assert [r["id"] for r in examples] == ["0", "1", "2"]
    assert [r["rank"] for r in audit["dense"]] == [1, 2, 1]
    with pytest.raises(ValueError, match="quota"):
        retriever.retrieve("query", [1, 0], "dense", "0")
