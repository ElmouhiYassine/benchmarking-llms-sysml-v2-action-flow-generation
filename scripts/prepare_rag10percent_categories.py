"""Create a bounded category-stratified RAG corpus without running an experiment."""
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rag_retrieval.corpus import exclude_test_leakage, sha256_file


def main():
    pool_path = ROOT / "dataset/full/all_workflows.csv"
    assignment_path = ROOT / "dataset/workflow_assignments.csv"
    tests_path = ROOT / "experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv"
    output = ROOT / "dataset/rag/rag10percent_categories/corpus.csv"
    audit_path = output.with_suffix(".audit.json")
    if output.exists() or audit_path.exists():
        raise FileExistsError("Corpus or audit exists; refusing to overwrite")
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with assignment_path.open(newline="", encoding="utf-8") as handle:
        assignments = {}
        for row in csv.DictReader(handle):
            if row["origin"] in assignments:
                raise ValueError(f"Duplicate assignment: {row['origin']}")
            assignments[row["origin"]] = row
    with pool_path.open(newline="", encoding="utf-8") as handle:
        pool = list(csv.DictReader(handle))
    with tests_path.open(newline="", encoding="utf-8") as handle:
        tests = list(csv.DictReader(handle))
    if len(tests) != 500:
        raise ValueError("Expected the original 500 evaluation workflows")
    test_ids = {r["origin"] for r in tests}
    references = [{"workflow_id": r["origin"], "description": r["detailed_description"],
                   "reference_sysml": r["sysml_model"]} for r in tests]
    groups, counts = defaultdict(list), {}
    for row in pool:
        assignment = assignments[row["origin"]]
        category = assignment["category"]
        if not category:
            raise ValueError(f"Missing category: {row['origin']}")
        counts.setdefault(category, {"full_count": 0, "eligible_before_leakage": 0})
        counts[category]["full_count"] += 1
        actions, decisions, forks = [
            int(assignment[key]) for key in ("num_actions", "num_decisions", "num_forks")]
        if min(actions, decisions, forks) < 0:
            raise ValueError(f"Negative structural counts: {row['origin']}")
        if row["origin"] in test_ids or actions > 6 or decisions > 4 or forks > 4:
            continue
        counts[category]["eligible_before_leakage"] += 1
        groups[category].append({
            "id": row["origin"], "origin": row["origin"],
            "input": row["detailed_description"], "target": row["sysml_model"],
            "category": category, "actions": actions, "decisions": decisions, "forks": forks,
        })
    rng = random.Random(42)
    selected, reserves = [], {}
    for category in sorted(counts):
        candidates = groups[category]
        rng.shuffle(candidates)
        limit = counts[category]["full_count"] // 10
        chosen, position = [], 0
        while len(chosen) < limit and position < len(candidates):
            needed = limit - len(chosen)
            batch = candidates[position:position + needed]
            position += len(batch)
            chosen, _ = exclude_test_leakage(chosen + batch, references, threshold=0.8)
        selected.extend(chosen)
        reserves[category] = candidates[position:]
        counts[category]["category_cap"] = limit
    while selected:
        kept, excluded = exclude_test_leakage(selected, references, threshold=0.8)
        if not excluded:
            break
        removed_ids = {r["id"] for r in excluded}
        removed = [r for r in selected if r["id"] in removed_ids]
        selected = kept
        for row in removed:
            category = row["category"]
            if reserves[category]:
                selected.append(reserves[category].pop())
    if not selected:
        raise ValueError("No eligible corpus workflows")
    selected_counts = Counter(r["category"] for r in selected)
    for category, stats in counts.items():
        stats["selected_count"] = selected_counts[category]
        if stats["selected_count"] > stats["category_cap"]:
            raise ValueError(f"Category cap exceeded: {category}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("id", "category", "description", "sysml"))
        writer.writeheader()
        writer.writerows({"id": r["id"], "category": r["category"],
                          "description": r["input"], "sysml": r["target"]} for r in selected)
    audit = {
        "seed": 42, "count": len(selected), "full_count": len(pool),
        "counts": counts, "limits": {"actions": 6, "decisions": 4, "forks": 4},
        "count_source": "workflow_assignments.csv regex-based counts; conditions means decision nodes",
        "policy": "At most floor(10% of each full category); fewer if eligibility/leakage constraints exhaust candidates",
        "evaluation_id_overlap": 0, "final_detected_leakage": 0, "tfidf_threshold": 0.8,
        "pool_sha256": sha256_file(pool_path), "assignments_sha256": sha256_file(assignment_path),
        "evaluation_sha256": sha256_file(tests_path), "corpus_sha256": sha256_file(output),
        "distributions": {key: dict(sorted(Counter(r[key] for r in selected).items()))
                          for key in ("actions", "decisions", "forks")},
        "sources": dict(Counter(r["id"].split("::")[0] for r in selected)),
    }
    with audit_path.open("x", encoding="utf-8") as handle:
        json.dump(audit, handle, indent=2)
        handle.write("\n")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
