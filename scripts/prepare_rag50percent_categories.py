"""Sample half of each category without changing prior RAG sets."""
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rag_retrieval.corpus import exclude_test_leakage, sha256_file


def main():
    pool_path = ROOT / "dataset/full/all_workflows.csv"
    categories_path = ROOT / "dataset/workflow_assignments.csv"
    tests_path = ROOT / "experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv"
    output = ROOT / "dataset/rag/rag50percent_categories/corpus.csv"
    if output.exists():
        raise FileExistsError("Corpus exists; refusing to overwrite")
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with categories_path.open(newline="") as handle:
        categories = {r["origin"]: r["category"] for r in csv.DictReader(handle)}
    with pool_path.open(newline="") as handle:
        pool = list(csv.DictReader(handle))
    with tests_path.open(newline="") as handle:
        tests = list(csv.DictReader(handle))
    test_ids = {r["origin"] for r in tests}
    groups = defaultdict(list)
    for row in pool:
        category = categories.get(row["origin"])
        if not category:
            raise ValueError(f"Missing category: {row['origin']}")
        groups[category].append(row)
    references = [{"workflow_id": r["origin"], "description": r["detailed_description"],
                   "reference_sysml": r["sysml_model"]} for r in tests]
    rng = random.Random(42)
    selected, counts, reserves = [], {}, {}
    for category in sorted(groups):
        source = groups[category]
        candidates = [{"id": r["origin"], "origin": r["origin"],
                       "input": r["detailed_description"], "target": r["sysml_model"]}
                      for r in source if r["origin"] not in test_ids]
        rng.shuffle(candidates)
        target = len(source) // 2
        chosen, position = [], 0
        while True:
            needed = target - len(chosen)
            chosen.extend(candidates[position:position + needed])
            position += needed
            if len(chosen) != target:
                raise ValueError(f"Insufficient leakage-free examples for {category}")
            chosen, excluded = exclude_test_leakage(chosen, references, threshold=0.8)
            if not excluded:
                break
        selected.extend({**r, "category": category} for r in chosen)
        reserves[category] = candidates[position:]
        counts[category] = {"full_count": len(source), "selected_count": len(chosen)}
    # IDF must be verified on the combined corpus as used during generation.
    while True:
        _, excluded = exclude_test_leakage(selected, references, threshold=0.8)
        if not excluded:
            break
        removed = {r["id"] for r in excluded}
        for i, row in enumerate(selected):
            if row["id"] not in removed:
                continue
            category = row["category"]
            if not reserves[category]:
                raise ValueError(f"No remaining leakage-free candidates for {category}")
            selected[i] = {**reserves[category].pop(), "category": category}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("id", "category", "description", "sysml"))
        writer.writeheader()
        writer.writerows({"id": r["id"], "category": r["category"],
                          "description": r["input"], "sysml": r["target"]} for r in selected)
    output.with_suffix(".audit.json").write_text(json.dumps({
        "seed": 42, "counts": counts, "count": len(selected),
        "policy": "floor(50% of full category count); exclude old 500 and detected leakage, refill within category",
        "pool_sha256": sha256_file(pool_path), "categories_sha256": sha256_file(categories_path),
        "evaluation_sha256": sha256_file(tests_path), "corpus_sha256": sha256_file(output),
        "final_detected_overlap": 0, "complexity_restrictions": False,
    }, indent=2) + "\n")
    print(f"Created {len(selected)} examples across {len(counts)} categories: {output}")


if __name__ == "__main__":
    main()
