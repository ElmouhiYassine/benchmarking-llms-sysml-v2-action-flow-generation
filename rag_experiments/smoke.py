"""Offline plumbing smoke: synthetic embeddings and copied demonstrations, NOT quality evidence."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag_experiments.run_experiment import baseline_model, evaluate_outputs, inputs
from rag_experiments.retrieval import LocalReranker, Retriever, normalized
from experiments.rag_retrieval.prompt import build_rag_prompts
from experiments.rag_retrieval.runner import (
    generate_tasks, latest_rows, load_json, run_lock, write_json,
)


def main():
    from sklearn.feature_extraction.text import HashingVectorizer

    cfg = load_json(HERE / "config.json")
    corpus, tests, _ = inputs(cfg)
    model = baseline_model(cfg, tests)
    encoder = HashingVectorizer(n_features=512, alternate_sign=False)
    matrix = normalized(encoder.transform([r["input"] for r in corpus]).toarray())
    reranker = LocalReranker(cfg)
    retriever = Retriever(corpus, matrix, cfg, reranker)
    for method in ("dense", "hybrid", "hybrid_rerank"):
        directory = HERE / "results/offline_smoke" / method
        directory.mkdir(parents=True, exist_ok=True)
        write_json(directory / "configuration.json", {
            "generation_mode": "offline_mock", "embedding_mode": "synthetic_hashing_not_method_D",
            "warning": "Copies a retrieved example, not DeepSeek quality evidence",
            "method": method, "test_ids": [r["workflow_id"] for r in tests[:3]]})
        tasks = []
        for row in tests[:3]:
            vector = normalized(encoder.transform([row["description"]]).toarray())[0]
            examples, audit = retriever.retrieve(row["description"], vector, method, row["workflow_id"])
            system, user = build_rag_prompts(row["description"], examples)
            assert row["reference_sysml"] not in system + user
            assert len(examples) == 2
            tasks.append({
                "_filename": "results.jsonl", "workflow_id": row["workflow_id"],
                "input": row["description"], "reference_sysml": row["reference_sysml"],
                "system_prompt": system, "user_prompt": user, "retrieval_audit": audit,
                "retrieved_examples": [{"id": e["id"], "input": e["input"],
                                        "sysml": e["target"]} for e in examples]})
        with run_lock(directory):
            saved = {r["workflow_id"]: r for r in latest_rows(directory / "results.jsonl")}
            for task in tasks:
                old = saved.get(task["workflow_id"])
                if old and old["user_prompt"] != task["user_prompt"]:
                    raise ValueError("Offline smoke selection changed; use a fresh smoke directory")
            generate_tasks((task for task in tasks if task["workflow_id"] not in saved),
                           model, directory, concurrency=3, mock=True)
        evaluate_outputs(directory, cfg)
        assert len(latest_rows(directory / "results.jsonl")) == 3
    print("Offline 3-method x 3-case plumbing smoke complete; no API generation/embedding calls.")


if __name__ == "__main__":
    main()
