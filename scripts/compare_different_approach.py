"""Score the nine-run, three-model benchmark with the Fauzan et al. (2018) metric.

Independent of the Action / Workflow / Structural metrics. Saved kernel validity is
reused: invalid workflows score 0 in the "overall" figures and are skipped in the
"valid" figures. Existing output directories are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.compare_unweighted_flow import benchmark_paths  # noqa: E402

DEFAULT_OUTPUT = ROOT / "rag_experiments/results/different_approach_three_models_500"
METRICS = ("activity_similarity", "property_similarity", "flow_similarity")


def load_cohort(paths):
    """Load runs and check they cover the same 500 workflows and references."""
    datasets = {}
    for key, path in paths.items():
        with path.open(encoding="utf-8") as stream:
            records = [json.loads(line) for line in stream]
        rows = {r["workflow_id"]: r for r in records}
        if len(records) != len(rows) or len(rows) != 500:
            raise ValueError(f"Expected 500 unique evaluations: {path}")
        if any(type(row["valid"]) is not bool or row.get("generation_error")
               for row in rows.values()):
            raise ValueError(f"Incomplete generation/validation: {path}")
        datasets[key] = rows
    reference = next(iter(datasets.values()))
    for rows in datasets.values():
        if rows.keys() != reference.keys() or any(
            (r["input"], r["reference_sysml"]) !=
            (reference[wid]["input"], reference[wid]["reference_sysml"])
            for wid, r in rows.items()
        ):
            raise ValueError("Comparison cohorts differ")
    return datasets


def summarize(method, model, rows, defined):
    valid_count = sum(r["valid"] for r in rows.values())
    summary = {
        "method": method, "model": model, "count": len(rows),
        "valid_count": valid_count, "valid_percent": 100 * valid_count / len(rows),
    }
    for name in METRICS:
        values = defined[name]
        total = sum(values) if name == "activity_similarity" else None
        if name == "activity_similarity":
            summary[f"{name}_valid"] = total / valid_count if valid_count else None
            summary[f"{name}_overall"] = total / len(rows)
        else:
            summary[f"{name}_valid_defined_mean"] = (
                sum(values) / len(values) if values else None)
            summary[f"{name}_defined_count"] = len(values)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matching", choices=("best_match", "one_to_one"),
                        default="best_match",
                        help="Pairing inside every collection (see eval module docstring)")
    parser.add_argument("--property-aggregation", choices=("paper", "action_f1"),
                        default="paper",
                        help="paper: Eq. 3; action_f1: the project's Action Similarity (F1)")
    parser.add_argument("--output-dir", type=Path, default=None,
                        help="Default: the standard directory, with _<matching> and "
                             "_<property-aggregation> suffixes when not the paper defaults")
    parser.add_argument("--w-prop", type=float, default=0.5,
                        help="Weight of property similarity in Eq. 1")
    parser.add_argument("--w-fl", type=float, default=0.5,
                        help="Weight of flow similarity in Eq. 1")
    args = parser.parse_args()
    if args.output_dir is None:
        suffix = "" if args.matching == "best_match" else f"_{args.matching}"
        if args.property_aggregation != "paper":
            suffix += f"_{args.property_aggregation}"
        args.output_dir = DEFAULT_OUTPUT.with_name(DEFAULT_OUTPUT.name + suffix)

    paths = benchmark_paths()
    datasets = load_cohort(paths)
    args.output_dir.mkdir(parents=True, exist_ok=False)

    from eval.different_approach_metrics import evaluate_different_approach_similarity

    summaries = []
    with (args.output_dir / "results.jsonl").open("x", encoding="utf-8") as stream:
        for (method, model), rows in datasets.items():
            defined = defaultdict(list)
            for position, row in enumerate(rows.values(), 1):
                record = {
                    "method": method, "model": model,
                    "workflow_id": row["workflow_id"], "valid": row["valid"],
                    "activity_similarity": 0.0,
                    "property_similarity": None, "flow_similarity": None,
                }
                if row["valid"]:
                    result = evaluate_different_approach_similarity(
                        row["reference_sysml"], row["generated_sysml_raw"],
                        w_prop=args.w_prop, w_fl=args.w_fl, matching=args.matching,
                        property_aggregation=args.property_aggregation)
                    record.update(
                        {name: result[name] for name in METRICS},
                        category_similarities=result["category_similarities"],
                        category_weights=result["category_weights"],
                    )
                    for name in METRICS:
                        if record[name] is not None:
                            defined[name].append(record[name])
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                if position % 100 == 0:
                    print(f"{method}/{model}: {position}/500", flush=True)
            summary = summarize(method, model, rows, defined)
            summaries.append(summary)
            stream.flush()
            print(json.dumps(summary), flush=True)

    sources = {}
    for (method, model), path in paths.items():
        with path.open("rb") as stream:
            sources[f"{method}/{model}"] = {
                "path": str(path.relative_to(ROOT)),
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            }
    (args.output_dir / "summary.json").write_text(
        json.dumps({
            "runs": summaries, "sources": sources,
            "metric": "Fauzan et al. (2018), eval/different_approach_metrics.py",
            "weights": {"w_prop": args.w_prop, "w_fl": args.w_fl},
            "matching": args.matching,
            "property_aggregation": args.property_aggregation,
            "text_similarity": "all-MiniLM-L6-v2 cosine on normalized action names",
            "limitations": [
                "Invalid workflows score 0 in *_overall; saved validity is reused",
                "property/flow similarity means are over valid workflows where defined",
                "Flow categories present in only one diagram are not penalized",
            ],
        }, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
