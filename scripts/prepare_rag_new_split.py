"""Isolate user-provided split corpora and replace overlapping test workflows."""
import csv
import sys
from collections import Counter
from pathlib import Path

from experiments.rag_retrieval.corpus import exclude_test_leakage, load_corpus, normalize, sha256_file
from experiments.rag_retrieval.prepare_test_set import (
    FIELDS, overlap_audit, replacement_pool, source_family,
)
from experiments.rag_retrieval.runner import load_json, write_json


def main():
    csv.field_size_limit(2**31 - 1)
    root = Path("dataset/rag/rag_new_split")
    config_path = Path("rag_experiments/config_gemma4_new_split_500.json")
    if root.exists() or config_path.exists():
        raise FileExistsError("New split artifacts already exist")
    sources = {
        group: Path(f"dataset/rag/rag_stratified/rag_{group}_500.csv")
        for group in ("sequential", "complex")
    }
    corpus = []
    counts = {}
    for group, path in sources.items():
        rows, _ = load_corpus(path, description_field="description", sysml_field="sysml_code")
        counts[group] = len(rows)
        corpus.extend({**row, "metadata": {**row["metadata"], "rag_stratum": group}}
                      for row in rows)
    if len({r["id"] for r in corpus}) != len(corpus):
        raise ValueError("New RAG sets contain duplicate IDs, including across strata")
    original_path = Path("experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv")
    with original_path.open() as handle:
        original = list(csv.DictReader(handle))
    if len(original) != 500:
        raise ValueError("Expected 500 original evaluation workflows")
    candidates = replacement_pool(Path("dataset/full/all_workflows.csv"), original,
                                  seed=42, per_family=1000)
    candidate_overlap = overlap_audit(candidates, corpus, .8)
    candidates = [r for r in candidates if r["origin"] not in candidate_overlap]
    initial = overlap_audit(original, corpus, .8)
    selected = list(original)
    replacements = {}
    duplicate_counts = Counter()
    used_ids = {r["origin"] for r in original}
    used_texts = {normalize(r["detailed_description"]) for r in original}
    used_targets = {normalize(r["sysml_model"]) for r in original}
    while True:
        flagged = set(overlap_audit(selected, corpus, .8))
        seen = [set(), set(), set()]
        duplicate_positions = set()
        for i, row in enumerate(selected):
            keys = [row["origin"], normalize(row["detailed_description"]),
                    normalize(row["sysml_model"])]
            for label, key, bucket in zip(("id", "description", "target"), keys, seen):
                if key in bucket:
                    duplicate_positions.add(i)
                    if not replacements:
                        duplicate_counts[label] += 1
                bucket.add(key)
        indices = [i for i, r in enumerate(selected)
                   if r["origin"] in flagged or i in duplicate_positions]
        tests = [{"workflow_id": r["origin"], "description": r["detailed_description"],
                  "reference_sysml": r["sysml_model"]} for r in selected]
        _, reverse = exclude_test_leakage(corpus, tests, threshold=.8)
        if reverse:
            ids = {r["id"] for r in reverse}
            attributable = overlap_audit(selected, [r for r in corpus if r["id"] in ids], .8)
            indices = sorted(set(indices) | {i for i, r in enumerate(selected)
                                            if r["origin"] in attributable})
            if not indices:
                raise ValueError("Cannot attribute runner-direction leakage to test workflows")
        if not indices:
            break
        for i in indices:
            family = source_family(original[i]["origin"])
            replacement = next((r for r in candidates
                                if source_family(r["origin"]) == family
                                and r["origin"] not in used_ids
                                and normalize(r["detailed_description"]) not in used_texts
                                and normalize(r["sysml_model"]) not in used_targets), None)
            if replacement is None:
                raise ValueError(f"No replacement available for {family}")
            selected[i] = replacement
            used_ids.add(replacement["origin"])
            used_texts.add(normalize(replacement["detailed_description"]))
            used_targets.add(normalize(replacement["sysml_model"]))
            replacements[i] = {"position": i + 1, "removed": original[i]["origin"],
                               "replacement": replacement["origin"]}
    root.mkdir()
    fields = ["id", "origin", "input", "target", "rag_stratum"]
    with (root / "corpus.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({"id": r["id"], "origin": r["origin"], "input": r["input"],
                          "target": r["target"], "rag_stratum": r["metadata"]["rag_stratum"]}
                         for r in corpus)
    with (root / "test_500.csv").open("x", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({f: r[f] for f in FIELDS} for r in selected)
    cfg = load_json(Path("rag_experiments/config_rag_stratified.json"))
    cfg.update(dataset=str(root / "test_500.csv"), corpus=str(root / "corpus.csv"),
               results_dir="rag_experiments/results/gemma4_new_split_500",
               embedding_cache_dir="rag_experiments/cache/gemma4_new_split_500")
    write_json(config_path, cfg)
    audit = {"counts": counts, "initial_overlapping_test_workflows": len(initial),
             "original_duplicate_counts": dict(duplicate_counts),
             "replacements": list(replacements.values()), "retained": 500 - len(replacements),
             "seed": 42, "tfidf_threshold": .8, "final_detected_overlap": 0,
             "sources": {str(p): sha256_file(p) for p in [*sources.values(), original_path]},
             "description_column": "description", "reference_column": "sysml_code"}
    write_json(root / "audit.json", audit)
    print(audit)


if __name__ == "__main__":
    main()
