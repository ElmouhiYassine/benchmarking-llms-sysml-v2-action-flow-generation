"""Select 200 training + 200 validation workflows and write chat-format JSONL.

Run with the project's existing environment (needs pandas, scikit-learn, the SysML kernel):
    python finetuning/prepare_dataset.py [--no-kernel] [--config finetuning/config.yaml]

Reference workflows are the training targets; `detailed_description` is the input. The held-out
benchmark and the RAG corpus are excluded by origin, and by near-duplicate description.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
import re
import sys
from datetime import datetime, timezone

from common import (chat_example, expand, load_config, resolve, sha256_file, use_project_modules,
                    validate_chat_example, write_jsonl)

CATEGORIES = ("sequence", "decision", "fork_join", "decision_fork")
STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "into", "then", "when", "are", "was",
             "will", "its", "their", "has", "have", "been", "being", "which", "after", "before"}


def words(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) >= 3 and w not in STOPWORDS}


def normalise(text):
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def group_of(origin):
    """Original source identity: origin without its trailing item id (e.g. sapsam::<folder>)."""
    return origin.rsplit("::", 1)[0]


def category_of(workflow):
    decisions = bool(workflow["decisions"])
    forks = bool(workflow["forks"] or workflow["joins"])
    return {(False, False): "sequence", (True, False): "decision",
            (False, True): "fork_join", (True, True): "decision_fork"}[(decisions, forks)]


def analyse(row, cfg, parse, inspect):
    """(candidate dict, None) or (None, rejection reason)."""
    f = cfg["data"]["filters"]
    description, target = row["description"], row["target"]
    lo, hi = f["description_chars"]
    if not lo <= len(description.strip()) <= hi:
        return None, "description_length"
    wlo, whi = f["description_words"]
    if not wlo <= len(description.split()) <= whi:
        return None, "description_words"
    if not description.strip().endswith((".", "!", "?")):
        return None, "description_unfinished"
    if len(target) > f["target_chars_max"]:
        return None, "target_too_long"
    try:
        workflow = parse(target)
    except Exception:
        return None, "parse_error"
    actions = workflow["actions"]
    if not f["actions"][0] <= len(actions) <= f["actions"][1]:
        return None, "action_count"
    if inspect(target):
        return None, "reference_diagnostics"
    if f.get("require_canonical_dialect"):
        instances = {a["instance"] for a in workflow["agents"]}
        if "MOSAICO" not in target or not instances:
            return None, "non_canonical_dialect"
        if any(a.get("type") != "Step" or not a.get("description") or a.get("agent") not in instances
               for a in actions.values()):
            return None, "non_canonical_dialect"
    descriptions = [normalise(a["description"]) for a in actions.values()]
    if len(set(descriptions)) != len(descriptions):
        return None, "repeated_action_description"
    vocabulary = words(description)
    alignment = sum(len(words(d) & vocabulary) / max(len(words(d)), 1) for d in descriptions) / len(descriptions)
    if alignment < f["min_description_alignment"]:
        return None, "weak_description_alignment"
    return {
        "origin": row["origin"], "group": group_of(row["origin"]), "description": description.strip(),
        "target": target.strip(), "category": category_of(workflow), "actions": len(actions),
        "decisions": len(workflow["decisions"]), "forks": len(workflow["forks"]),
        "joins": len(workflow["joins"]), "alignment": round(alignment, 3),
        "signature": "|".join(sorted(descriptions)),
    }, None


class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        self.parent[self.find(a)] = self.find(b)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--config")
    parser.add_argument("--no-kernel", action="store_true", help="skip SysML kernel validation (not recommended)")
    args = parser.parse_args()
    cfg = load_config(args.config)
    use_project_modules()

    import numpy as np
    import pandas as pd
    from sklearn.feature_extraction.text import TfidfVectorizer

    from eval.workflow_parser import parse_sysml_workflow
    from experiment_runner.postprocess_rules import inspect_references

    seed, data = cfg["seed"], cfg["data"]
    sizes = {"train": data["train_size"], "valid": data["valid_size"]}
    quota = data["structure_quota"]
    if set(quota) != set(CATEGORIES) or sum(quota.values()) != sizes["train"] or sum(quota.values()) != sizes["valid"]:
        sys.exit("structure_quota must cover the four categories and sum to train_size and valid_size")
    out_dir = resolve(data["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)

    source_csv = resolve(data["source_csv"])
    frame = pd.read_csv(source_csv)
    id_f, in_f, out_f = data["id_field"], data["input_field"], data["target_field"]

    held_files = expand(data["exclude_origin_files"])
    held_origins, benchmark_frames = set(), []
    for path in held_files:
        part = pd.read_csv(path)
        held_origins |= set(part[id_f])
        if "/dataset/test/" in str(path):
            benchmark_frames.append(part)
    benchmark = pd.concat(benchmark_frames).drop_duplicates(id_f)
    benchmark_descriptions = benchmark[in_f].fillna("").tolist()
    benchmark_signatures = {normalise(t) for t in benchmark[out_f].fillna("")}
    print(f"{len(frame)} workflows, {len(held_origins)} excluded origins from {len(held_files)} files")

    frame = frame[~frame[id_f].isin(held_origins)].dropna(subset=[in_f, out_f])
    frame = frame.sample(frac=1, random_state=seed)

    rejected = collections.Counter()
    seen_text, seen_target, pool = set(), set(), []
    for _, row in frame.iterrows():
        candidate, reason = analyse({"origin": row[id_f], "description": row[in_f], "target": row[out_f]},
                                    cfg, parse_sysml_workflow, inspect_references)
        if candidate is None:
            rejected[reason] += 1
            continue
        key_d, key_t = normalise(candidate["description"]), normalise(candidate["target"])
        if key_d in seen_text or key_t in seen_target:
            rejected["exact_duplicate"] += 1
            continue
        if key_t in benchmark_signatures:
            rejected["identical_to_benchmark_target"] += 1
            continue
        seen_text.add(key_d)
        seen_target.add(key_t)
        pool.append(candidate)
        if len(pool) >= data["candidate_pool_size"]:
            break
    print(f"candidate pool: {len(pool)}; rejected {dict(rejected)}")

    vectorizer = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit(
        [c["description"] for c in pool] + benchmark_descriptions)
    matrix = vectorizer.transform([c["description"] for c in pool])
    held_matrix = vectorizer.transform(benchmark_descriptions)

    held_max = np.zeros(len(pool))
    for start in range(0, len(pool), 1000):
        held_max[start:start + 1000] = (matrix[start:start + 1000] @ held_matrix.T).max(axis=1).toarray().ravel()
    keep = [i for i, v in enumerate(held_max) if v < data["heldout_near_duplicate_threshold"]]
    print(f"dropped {len(pool) - len(keep)} candidates near-identical to a benchmark description")
    pool = [dict(pool[i], heldout_similarity=round(float(held_max[i]), 3)) for i in keep]
    matrix = matrix[keep]

    union = UnionFind(len(pool))
    if data.get("group_by_origin_prefix"):
        first_in_group = {}
        for i, candidate in enumerate(pool):
            union.union(i, first_in_group.setdefault(candidate["group"], i))
    near_pairs = 0
    for start in range(0, len(pool), 1000):
        block = (matrix[start:start + 1000] @ matrix.T).tocoo()
        for r, c, v in zip(block.row, block.col, block.data):
            if v >= data["near_duplicate_threshold"] and start + r < c:
                union.union(start + r, c)
                near_pairs += 1
    for i, candidate in enumerate(pool):
        candidate["cluster"] = union.find(i)
    sizes_by_cluster = collections.Counter(c["cluster"] for c in pool)
    print(f"near-duplicate pairs merged into groups: {near_pairs}; groups: {len(sizes_by_cluster)}; "
          f"largest group: {max(sizes_by_cluster.values())}; pool by category: "
          f"{dict(collections.Counter(c['category'] for c in pool))}")

    evaluator = None
    if data["kernel_validation"] and not args.no_kernel:
        from experiment_runner.evaluators import SyntacticValidity

        evaluator = SyntacticValidity()
        evaluator.open()

    rng = random.Random(seed)
    order = list(range(len(pool)))
    rng.shuffle(order)
    remaining = {s: dict(quota) for s in sizes}
    assigned, per_group = {}, collections.Counter()
    chosen = {"train": [], "valid": []}
    kernel_rejected = []
    try:
        for index in order:
            if all(v == 0 for s in remaining.values() for v in s.values()):
                break
            candidate = pool[index]
            cat, cluster = candidate["category"], candidate["cluster"]
            if cluster in assigned:
                split = assigned[cluster]
            else:
                split = max(sizes, key=lambda s: (remaining[s][cat], rng.random()))
            if remaining[split][cat] <= 0 or per_group[(split, cluster)] >= data["max_per_group"]:
                continue
            if evaluator is not None:
                metrics, status = evaluator.evaluate({"generated_sysml": candidate["target"]}, {})
                if not metrics["valid"]:
                    kernel_rejected.append({"origin": candidate["origin"], "errors": metrics["errors"][:2]})
                    continue
            assigned[cluster] = split
            per_group[(split, cluster)] += 1
            remaining[split][cat] -= 1
            chosen[split].append(candidate)
    finally:
        if evaluator is not None:
            evaluator.close()

    shortage = {s: {c: n for c, n in remaining[s].items() if n} for s in sizes}
    shortage = {s: v for s, v in shortage.items() if v}
    if shortage:
        print(f"SHORTAGE (no substitution performed): {shortage}", file=sys.stderr)

    system_prompt = cfg["system_prompt"].strip()
    for split in sizes:
        rng.shuffle(chosen[split])
        examples = [chat_example(system_prompt, c["description"], c["target"]) for c in chosen[split]]
        problems = [(i, p) for i, e in enumerate(examples) for p in validate_chat_example(e, system_prompt)]
        if problems:
            sys.exit(f"invalid JSONL entries in {split}: {problems[:5]}")
        name = {"train": "train.jsonl", "valid": "valid.jsonl"}[split]
        write_jsonl(out_dir / name, examples)

    train_c, valid_c = chosen["train"], chosen["valid"]
    sim = (vectorizer.transform([c["description"] for c in train_c]) @
           vectorizer.transform([c["description"] for c in valid_c]).T).toarray() if train_c and valid_c else np.zeros((1, 1))
    held_sim = max((c["heldout_similarity"] for c in train_c + valid_c), default=0.0)
    all_c = train_c + valid_c
    leakage = {
        "distinct_workflows": len({c["origin"] for c in all_c}),
        "train_valid_origin_overlap": len({c["origin"] for c in train_c} & {c["origin"] for c in valid_c}),
        "train_valid_group_overlap": len({c["cluster"] for c in train_c} & {c["cluster"] for c in valid_c}),
        "train_valid_origin_prefix_overlap": len({c["group"] for c in train_c} & {c["group"] for c in valid_c}),
        "benchmark_origin_overlap": len({c["origin"] for c in all_c} & held_origins),
        "max_train_valid_description_cosine": round(float(sim.max()), 3),
        "max_description_cosine_to_benchmark": held_sim,
        "exact_duplicate_descriptions": len(all_c) - len({normalise(c["description"]) for c in all_c}),
        "exact_duplicate_targets": len(all_c) - len({normalise(c["target"]) for c in all_c}),
    }
    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": seed,
        "config": {k: data[k] for k in ("structure_quota", "filters", "candidate_pool_size", "near_duplicate_threshold",
                                       "heldout_near_duplicate_threshold", "max_per_group", "kernel_validation")},
        "source_csv": str(source_csv), "source_sha256": sha256_file(source_csv),
        "excluded_origin_files": [str(p) for p in held_files], "excluded_origin_count": len(held_origins),
        "system_prompt": system_prompt, "kernel_validated": evaluator is not None,
        "files_sha256": {n: sha256_file(out_dir / n) for n in ("train.jsonl", "valid.jsonl")},
        "requested": sizes, "selected": {s: len(chosen[s]) for s in sizes},
        "shortage": shortage or None,
        "pool_rejections": dict(rejected), "kernel_rejections": len(kernel_rejected),
        "kernel_rejection_examples": kernel_rejected[:10],
        "leakage_checks": leakage,
        "category_counts": {s: dict(collections.Counter(c["category"] for c in chosen[s])) for s in sizes},
        "groups_per_split": {s: len({c["cluster"] for c in chosen[s]}) for s in sizes},
        "examples": {s: [{
            "line": i, "origin": c["origin"], "group": c["group"], "category": c["category"],
            "actions": c["actions"], "decisions": c["decisions"], "forks": c["forks"], "joins": c["joins"],
            "description_chars": len(c["description"]), "target_chars": len(c["target"]),
            "description_alignment": c["alignment"], "benchmark_similarity": c["heldout_similarity"],
        } for i, c in enumerate(chosen[s])] for s in sizes},
    }
    (out_dir / "selection_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("selected", "shortage", "leakage_checks", "category_counts",
                                               "groups_per_split", "kernel_rejections")}, indent=2))
    if shortage:
        sys.exit(2)


if __name__ == "__main__":
    main()
