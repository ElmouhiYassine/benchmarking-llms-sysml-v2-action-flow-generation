"""Compare existing weighted flow with identical mappings but unit action weights.

This is an isolated analysis: parsing, projection, matching, and condition scoring
are unchanged. Saved kernel validity is reused; invalid workflows score zero.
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


def unit_weight_mapping(mapping):
    """Copy correspondences without the WeightedActionMapping weight attribute."""
    return dict(mapping)


def normalized_action_name(action):
    from eval.semantic_metrics import normalized_action_name as normalize

    return normalize(action)


def source_paths():
    results = ROOT / "rag_experiments/results"
    return {
        ("few_shot", "with_descriptions"): results / (
            "deepseek_new_3examples_500/few_shot_500_imports_only/"
            "evaluations/raw_d32e70da692d/results.jsonl"),
        ("few_shot", "without_descriptions"): results / (
            "deepseek_name_only_500/few_shot_500/evaluations/raw_c54eff175db3/results.jsonl"),
        ("rag", "with_descriptions"): results / (
            "deepseek_new_3examples_500/dense_500_imports_only/"
            "evaluations/raw_da89b04e7717/results.jsonl"),
        ("rag", "without_descriptions"): results / (
            "deepseek_name_only_500/dense_500/evaluations/raw_c54eff175db3/results.jsonl"),
    }


def benchmark_paths():
    results = ROOT / "rag_experiments/results"
    runs = {
        "Ministral 3 14B": {
            "zero_shot": "ministral3_new_split_500/zero_shot_500_imports_only",
            "few_shot": "ministral3_few_shot_examples_run002_500/few_shot_500_imports_only",
            "rag": "ministral3_new_split_2simple_1complex_500/dense_500_imports_only",
        },
        "Gemma 4 31B": {
            "zero_shot": "gemma4_new_split_500/zero_shot_500_imports_only",
            "few_shot": "gemma4_new_3examples_500/few_shot_500_imports_only",
            "rag": "gemma4_new_3examples_500/dense_500_imports_only",
        },
        "DeepSeek V4.1 Flash": {
            method: f"deepseek_new_3examples_500/{folder}_500_imports_only"
            for method, folder in (("zero_shot", "zero_shot"),
                                   ("few_shot", "few_shot"), ("rag", "dense"))
        },
    }
    paths = {}
    for method in ("zero_shot", "few_shot", "rag"):
        for model, methods in runs.items():
            candidates = list((results / methods[method]).glob("evaluations/*/results.jsonl"))
            if len(candidates) != 1:
                raise ValueError(f"Ambiguous benchmark evaluation: {model}/{method}")
            paths[(method, model)] = candidates[0]
    return paths


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / (
        "rag_experiments/results/deepseek_name_only_500/unweighted_flow_comparison"))
    parser.add_argument("--all-models", action="store_true",
                        help="Compare the original nine-run, three-model benchmark")
    parser.add_argument("--normalize-action-names", action="store_true",
                        help="Split camelCase/acronym boundaries and lowercase names before embedding")
    parser.add_argument("--direct-boundaries", action="store_true",
                        help="Preserve explicit done edges and compare direct boundary neighbors with unit-credit F1")
    args = parser.parse_args()
    paths = benchmark_paths() if args.all_models else source_paths()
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
    args.output_dir.mkdir(parents=True, exist_ok=False)

    from eval import semantic_metrics
    from eval.metrics import evaluate_sysml_similarity
    from eval.semantic_flow_metrics import workflow_flow_similarity
    from eval.workflow_parser import parse_sysml_workflow

    original_action_to_text = semantic_metrics.action_to_text
    semantic_metrics.action_to_text = (
        normalized_action_name if args.normalize_action_names
        else lambda action: action.get("name", "").strip()
    )
    summaries = []
    try:
        with (args.output_dir / "results.jsonl").open("x", encoding="utf-8") as stream:
            for (method, version), rows in datasets.items():
                sums = defaultdict(float)
                components = defaultdict(list)
                valid_count = sum(r["valid"] for r in rows.values())
                for position, row in enumerate(rows.values(), 1):
                    record = {
                        "method": method, "demonstrations": version,
                        "workflow_id": row["workflow_id"], "valid": row["valid"],
                        "action": 0.0, "weighted_flow": 0.0, "unit_action_weight_flow": 0.0,
                    }
                    if args.all_models:
                        record["model"] = version
                    if row["valid"]:
                        result = evaluate_sysml_similarity(
                            row["reference_sysml"], row["generated_sysml_raw"],
                            scoring="continuous", debug=False,
                            preserve_explicit_done=args.direct_boundaries,
                            direct_boundaries=args.direct_boundaries,
                            semantic_flow_weights=True,
                        )
                        mapping = result["object_metrics"]["action_mapping"]
                        if args.direct_boundaries:
                            result["gold_workflow"] = parse_sysml_workflow(
                                row["reference_sysml"], preserve_explicit_done=True)
                            result["generated_workflow"] = parse_sysml_workflow(
                                row["generated_sysml_raw"], preserve_explicit_done=True)
                        unweighted = workflow_flow_similarity(
                            result["gold_workflow"], result["generated_workflow"],
                            action_mapping=unit_weight_mapping(mapping),
                            direct_boundaries=args.direct_boundaries,
                        )
                        weighted = (
                            workflow_flow_similarity(
                                result["gold_workflow"], result["generated_workflow"], mapping,
                                direct_boundaries=True, semantic_weights=True)
                            if args.direct_boundaries else result["flow_metrics"]
                        )
                        record.update(
                            action=result["object_metrics"]["action_similarity"] or 0.0,
                            weighted_flow=weighted["flow_similarity"] or 0.0,
                            unit_action_weight_flow=unweighted["flow_similarity"] or 0.0,
                            mapping=dict(mapping), action_weights=getattr(mapping, "weights", {}),
                            weighted_components=weighted, unit_action_weight_components=unweighted,
                            unmatched_gold_actions=sorted(
                                set(result["gold_workflow"]["actions"]) - set(mapping)),
                            unmatched_generated_actions=sorted(
                                set(result["generated_workflow"]["actions"]) - set(mapping.values())),
                        )
                        for label, scores in (("weighted", weighted), ("unit", unweighted)):
                            for name, value in scores.items():
                                if name.endswith("similarity") and value is not None:
                                    components[f"{label}_{name}"].append(value)
                    for name in ("action", "weighted_flow", "unit_action_weight_flow"):
                        sums[name] += record[name]
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                    if position % 100 == 0:
                        print(f"{method}/{version}: {position}/500", flush=True)
                summary = {
                    "method": method, "demonstrations": version, "count": len(rows),
                    "valid_count": valid_count, "valid_percent": 100 * valid_count / len(rows),
                    **{f"{name}_{scope}": sums[name] / denominator if denominator else None
                       for name in sums
                       for scope, denominator in (("valid", valid_count), ("overall", len(rows)))},
                    "defined_valid_component_means": {
                        name: sum(values) / len(values) for name, values in components.items()},
                }
                summaries.append(summary)
                if args.all_models:
                    summary["model"] = version
                    summary["demonstrations"] = "original benchmark"
                stream.flush()
                print(json.dumps(summary), flush=True)
    finally:
        semantic_metrics.action_to_text = original_action_to_text
    sources = {}
    for (method, version), path in paths.items():
        with path.open("rb") as stream:
            sources[f"{method}/{version}"] = {
                "path": str(path.relative_to(ROOT)),
                "sha256": hashlib.file_digest(stream, "sha256").hexdigest(),
            }
    (args.output_dir / "summary.json").write_text(
        json.dumps({"runs": summaries, "sources": sources,
                    "scoring": "Names only on both sides; same Hungarian mapping",
                    "action_name_preprocessing": (
                        "Split camelCase/acronym boundaries and lowercase"
                        if args.normalize_action_names else "Strip whitespace only"),
                    "direct_boundaries": args.direct_boundaries,
                    "boundary_scoring": (
                        "Direct neighbor unit-credit F1; control types matched with multiplicity; "
                        "unmatched actions retained; both empty excluded"
                        if args.direct_boundaries else "Existing nearest-matched projection"),
                    "limitations": [
                        "Existing projection skips unmatched intermediate actions",
                        "Decision-condition semantic similarities remain in flow comparisons",
                        ("Explicit done edges retained; other parser limitations unchanged"
                         if args.direct_boundaries else
                         "Existing parser behavior, including explicit done-edge omission, unchanged"),
                        "Saved validity reused; valid-only subsets differ",
                    ]}, indent=2) + "\n", encoding="utf-8",
    )


if __name__ == "__main__":
    main()
