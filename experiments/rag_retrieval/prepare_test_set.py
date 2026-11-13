"""Create a separate test set without detected overlap with the RAG corpus."""
from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

from .corpus import exclude_test_leakage, load_corpus, normalize, sha256_file

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIELDS = ("origin", "user_prompt", "sysml_model", "detailed_description")


def source_family(workflow_id):
    parts = workflow_id.split("::")
    return "::".join(parts[:2]) if parts[0] == "worfbench" else parts[0]


def overlap_audit(rows, corpus, threshold):
    """Reuse the experiment leakage checks with test samples as candidates."""
    candidates = [
        {"id": row["origin"], "origin": row["origin"],
         "input": row["detailed_description"], "target": row["sysml_model"]}
        for row in rows
    ]
    references = [
        {"workflow_id": row["origin"], "description": row["input"],
         "reference_sysml": row["target"]}
        for row in corpus
    ]
    _, exclusions = exclude_test_leakage(candidates, references, threshold=threshold)
    return {entry["id"]: entry for entry in exclusions}


def replacement_pool(path, original, *, seed, per_family=100):
    """Seeded reservoir sampling bounds memory while scanning the full pool."""
    families = {source_family(row["origin"]) for row in original}
    original_ids = {row["origin"] for row in original}
    reservoirs = {family: [] for family in families}
    counts = Counter()
    rng = random.Random(seed)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not set(FIELDS).issubset(reader.fieldnames or []):
            raise ValueError(f"Replacement pool requires columns {FIELDS}")
        for row in reader:
            family = source_family(row["origin"])
            if family not in families or row["origin"] in original_ids:
                continue
            if not all(row[field].strip() for field in
                       ("origin", "sysml_model", "detailed_description")):
                continue
            counts[family] += 1
            bucket = reservoirs[family]
            if len(bucket) < per_family:
                bucket.append(row)
            else:
                position = rng.randrange(counts[family])
                if position < per_family:
                    bucket[position] = row
    candidates = [row for family in sorted(reservoirs) for row in reservoirs[family]]
    rng.shuffle(candidates)
    return candidates


def clean_test_rows(original, corpus, candidates, *, threshold=0.8):
    original_ids = [row["origin"] for row in original]
    if len(set(original_ids)) != len(original_ids):
        raise ValueError("Original test set contains duplicate workflow IDs")
    initial = overlap_audit(original, corpus, threshold)
    candidate_overlap = overlap_audit(candidates, corpus, threshold) if candidates else {}
    available = [row for row in candidates
                 if row["origin"] not in candidate_overlap and row["origin"] not in original_ids]
    result = list(original)
    replacements = {}
    used_ids = set(original_ids)
    used_texts = {normalize(row["detailed_description"]) for row in original}
    used_targets = {normalize(row["sysml_model"]) for row in original}
    remaining = initial
    while remaining:
        for index, row in enumerate(result):
            if row["origin"] not in remaining:
                continue
            family = source_family(original[index]["origin"])
            replacement = next(
                (item for item in available
                 if source_family(item["origin"]) == family
                 and item["origin"] not in used_ids
                 and normalize(item["detailed_description"]) not in used_texts
                 and normalize(item["sysml_model"]) not in used_targets),
                None,
            )
            if replacement is None:
                raise ValueError(f"No non-overlapping replacement remains for {family}")
            result[index] = replacement
            used_ids.add(replacement["origin"])
            used_texts.add(normalize(replacement["detailed_description"]))
            used_targets.add(normalize(replacement["sysml_model"]))
            entry = replacements.setdefault(index, {
                "position": index + 1, "removed_id": original[index]["origin"],
                "source_family": family, "overlap": remaining[row["origin"]],
            })
            entry["replacement_id"] = replacement["origin"]
        # Refit on exactly the final 500 inputs: IDF changes cannot bypass checks.
        remaining = overlap_audit(result, corpus, threshold)
    return result, [replacements[index] for index in sorted(replacements)], initial


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, default=ROOT / "dataset/test/test_random_500.csv")
    parser.add_argument("--corpus", type=Path, default=ROOT / "dataset/rag/rag_corpus_2000.csv")
    parser.add_argument("--pool", type=Path, default=ROOT / "dataset/full/all_workflows.csv")
    parser.add_argument("--output", type=Path, default=HERE / "data/test_random_500_no_rag_overlap.csv")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threshold", type=float, default=0.8)
    args = parser.parse_args(argv)
    audit_path = args.output.with_suffix(".audit.json")
    if args.output.exists() or audit_path.exists():
        raise FileExistsError("Output/audit already exists; choose a fresh --output")
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    with args.original.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames
        if not set(FIELDS).issubset(columns or []):
            raise ValueError(f"Original test set requires columns {FIELDS}")
        original = list(reader)
    corpus, corpus_info = load_corpus(args.corpus)
    candidates = replacement_pool(args.pool, original, seed=args.seed)
    clean, replacements, initial = clean_test_rows(
        original, corpus, candidates, threshold=args.threshold)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows({key: row.get(key, "") for key in columns} for row in clean)
    audit = {
        "original": str(args.original), "original_sha256": sha256_file(args.original),
        "corpus": corpus_info, "replacement_pool": str(args.pool),
        "replacement_pool_sha256": sha256_file(args.pool),
        "output": str(args.output), "output_sha256": sha256_file(args.output),
        "seed": args.seed, "tfidf_threshold": args.threshold,
        "original_count": len(original), "output_count": len(clean),
        "original_overlapping_test_count": len(initial),
        "replacement_count": len(replacements), "final_detected_overlaps": 0,
        "replacements": replacements,
        "limitations": [
            "Near-duplicate detection is lexical TF-IDF, not proof against all paraphrases.",
            "Source identity checks use available identifiers; no additional provenance is present.",
            "Changed workflow IDs require new paired baseline measurements.",
        ],
    }
    with audit_path.open("x", encoding="utf-8") as handle:
        json.dump(audit, handle, indent=2)
        handle.write("\n")
    print(f"Saved {len(clean)} workflows to {args.output}")
    print(f"Replaced {len(replacements)} overlapping tests; final detected overlaps: 0")
    print(f"Audit: {audit_path}")


if __name__ == "__main__":
    main()
