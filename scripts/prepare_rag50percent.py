"""Create a separate random half-dataset RAG corpus; no embedding API calls."""
import csv
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rag_retrieval.corpus import exclude_test_leakage, sha256_file


def main():
    pool_path = ROOT / "dataset/full/all_workflows.csv"
    evaluation_path = ROOT / "experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv"
    output = ROOT / "dataset/rag/rag50percent/corpus.csv"
    audit_path = output.with_suffix(".audit.json")
    if output.exists() or audit_path.exists():
        raise FileExistsError("rag50percent exists; refusing to overwrite")
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with pool_path.open(newline="", encoding="utf-8") as handle:
        pool = list(csv.DictReader(handle))
    with evaluation_path.open(newline="", encoding="utf-8") as handle:
        evaluation = list(csv.DictReader(handle))
    if len(evaluation) != 500:
        raise ValueError("Expected the original 500 evaluation workflows")
    reference = [{"workflow_id": r["origin"],
                  "description": r["detailed_description"], "reference_sysml": r["sysml_model"]}
                 for r in evaluation]
    size = len(pool) // 2
    excluded_ids = {r["origin"] for r in evaluation}
    candidates = [{"id": r["origin"], "origin": r["origin"],
                   "input": r["detailed_description"], "target": r["sysml_model"]}
                  for r in pool if r["origin"] not in excluded_ids]
    random.Random(42).shuffle(candidates)
    selected, rejected, position = [], set(), 0
    while True:
        needed = size - len(selected)
        selected.extend(candidates[position:position + needed])
        position += needed
        if len(selected) != size:
            raise ValueError("Insufficient leakage-free workflows for half the dataset")
        selected, exclusions = exclude_test_leakage(selected, reference, threshold=0.8)
        rejected.update(r["id"] for r in exclusions)
        if not exclusions:
            break
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("id", "description", "sysml"))
        writer.writeheader()
        writer.writerows({"id": r["id"], "description": r["input"],
                          "sysml": r["target"]} for r in selected)
    audit = {
        "full_dataset_count": len(pool), "corpus_count": len(selected),
        "seed": 42, "fraction_of_full_dataset": len(selected) / len(pool),
        "pool_sha256": sha256_file(pool_path),
        "evaluation_sha256": sha256_file(evaluation_path),
        "corpus_sha256": sha256_file(output),
        "sampling": "Seeded shuffled pool, rejection of evaluation leakage, refill to half of full dataset",
        "evaluation_id_overlap": 0, "detected_leakage_overlap": 0,
        "tfidf_threshold": 0.8, "rejected_leakage_count": len(rejected),
        "complexity_action_count_category_restrictions": False,
        "embeddings": "Not generated; separate cache populated by the Dense RAG command",
    }
    audit_path.write_text(json.dumps(audit, indent=2) + "\n")
    print(f"Created {len(selected)}/{len(pool)} workflows: {output}", flush=True)


if __name__ == "__main__":
    main()
