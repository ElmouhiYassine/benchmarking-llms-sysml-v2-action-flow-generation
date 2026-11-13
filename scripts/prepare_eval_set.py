"""Draw a fresh random evaluation set without detected RAG-corpus overlap."""
import argparse
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rag_retrieval.corpus import exclude_test_leakage, load_corpus, sha256_file
from experiments.rag_retrieval.prepare_test_set import FIELDS, overlap_audit


def sample_rows(pool, corpus, excluded_ids, *, size, seed, threshold):
    if size < 1:
        raise ValueError("Evaluation size must be positive")
    candidates = [row for row in pool
                  if row["origin"] not in excluded_ids
                  and all(row[field].strip() for field in
                          ("origin", "detailed_description", "sysml_model"))]
    ids = [row["origin"] for row in candidates]
    if len(set(ids)) != len(ids):
        raise ValueError("Sampling pool contains duplicate workflow IDs")
    random.Random(seed).shuffle(candidates)
    selected, rejected = [], set()
    position = 0
    while True:
        while len(selected) < size:
            batch = candidates[position:position + size]
            position += len(batch)
            if not batch:
                raise ValueError("Insufficient non-overlapping workflows in the pool")
            overlaps = overlap_audit(batch, corpus, threshold)
            rejected.update(overlaps)
            selected.extend(row for row in batch if row["origin"] not in overlaps)
        selected = selected[:size]
        overlaps = overlap_audit(selected, corpus, threshold)
        tests = [{"workflow_id": row["origin"], "description": row["detailed_description"],
                  "reference_sysml": row["sysml_model"]} for row in selected]
        _, excluded_corpus = exclude_test_leakage(corpus, tests, threshold=threshold)
        if not overlaps and not excluded_corpus:
            return selected, len(rejected)
        # Check in the experiment's direction too: IDF and source-identity checks differ.
        if excluded_corpus:
            excluded = {entry["id"] for entry in excluded_corpus}
            flagged = [row for row in corpus if row["id"] in excluded]
            overlaps.update(overlap_audit(selected, flagged, threshold))
        if not overlaps:
            raise ValueError("Corpus overlap could not be attributed to test workflows")
        rejected.update(overlaps)
        selected = [row for row in selected if row["origin"] not in overlaps]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool", type=Path, default=ROOT / "dataset/full/all_workflows.csv")
    parser.add_argument("--corpus", type=Path, default=ROOT / "dataset/rag/rag_corpus_2000.csv")
    parser.add_argument("--exclude", type=Path,
                        default=ROOT / "experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv")
    parser.add_argument("--output", type=Path,
                        default=ROOT / "eval_1000/data/test_random_1000_no_rag_overlap.csv")
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=43)
    parser.add_argument("--threshold", type=float, default=0.8)
    args = parser.parse_args()
    audit_path = args.output.with_suffix(".audit.json")
    if args.output.exists() or audit_path.exists():
        raise FileExistsError("Evaluation output/audit exists; choose a new output")
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with args.pool.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError(f"Pool requires columns {FIELDS}")
        pool = list(reader)
    with args.exclude.open(newline="", encoding="utf-8") as handle:
        excluded_ids = {row["origin"] for row in csv.DictReader(handle)}
    corpus, corpus_info = load_corpus(args.corpus)
    selected, rejected = sample_rows(
        pool, corpus, excluded_ids, size=args.size, seed=args.seed, threshold=args.threshold)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows({field: row[field] for field in FIELDS} for row in selected)
    audit = {
        "pool": str(args.pool.relative_to(ROOT)), "pool_sha256": sha256_file(args.pool),
        "corpus": corpus_info, "excluded_old_set": str(args.exclude.relative_to(ROOT)),
        "excluded_old_set_sha256": sha256_file(args.exclude),
        "output_sha256": sha256_file(args.output), "size": len(selected),
        "seed": args.seed, "tfidf_threshold": args.threshold,
        "sampling": "Seeded shuffled pool; reject detected corpus overlaps; no source stratification",
        "sources": dict(Counter(row["origin"].split("::")[0] for row in selected)),
        "rejected_overlap_count": rejected, "overlap_with_old_set": 0,
        "final_detected_corpus_overlaps": 0,
        "limitations": ["Lexical TF-IDF checks do not rule out all semantic paraphrases."],
    }
    with audit_path.open("x", encoding="utf-8") as handle:
        json.dump(audit, handle, indent=2)
        handle.write("\n")
    print(f"Saved {len(selected)} fresh workflows to {args.output}", flush=True)
    print(f"Sources: {audit['sources']}; detected corpus overlap: 0; old-set overlap: 0")


if __name__ == "__main__":
    main()
