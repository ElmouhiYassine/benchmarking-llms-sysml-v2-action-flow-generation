"""Reconstruct paper aggregates from archived raw and ScalarValues evaluations.

This script reads saved evaluations only; it does not validate or generate models.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

EXCLUDED = "sapsam::510000::3956"
RAW = "raw_4b60568b7cd3"
METRICS = ("action_similarity", "workflow_similarity", "structural_similarity")
RUNS = (
    ("Ministral", "few_shot", "ministral3_historical_minimal/few_shot_64971", "scalar_67cb68d78944"),
    ("Ministral", "rag", "ministral3_historical_minimal/dense_64971", "scalar_9082aa015548"),
    ("Gemma", "few_shot", "gemma4_historical_minimal/few_shot_64971", "scalar_f10f531884e3"),
    ("Gemma", "rag", "gemma4_historical_minimal/dense_64971", "scalar_0b630ae3cf22"),
    ("DeepSeek", "few_shot", "deepseek_historical_minimal/few_shot_64971_excluding_failed_067780753ffd", "scalar_993010922576"),
    ("DeepSeek", "rag", "deepseek_baidu_historical_minimal/dense_64971", "scalar_b9ec862612f6"),
)
ZERO_RUNS = (
    ("Gemma", "zero_shot", "gemma4_historical_minimal/zero_shot_set_for_zero_shots_1000", "scalar_27bdc1a1b92e"),
    ("DeepSeek", "zero_shot", "deepseek_baidu_historical_minimal/zero_shot_set_for_zero_shots_1000", "scalar_80b4ec6786df"),
)
FIELDS = ("scope", "model", "strategy", "count", "valid_count", "valid_percent", *METRICS)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_rows(path: Path) -> dict[str, dict]:
    result = {}
    with path.open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            wid = row["workflow_id"]
            if not wid or wid in result:
                raise ValueError(f"{path}: missing or duplicate workflow ID {wid!r}")
            validity = row["valid"].lower()
            if validity not in ("true", "false"):
                raise ValueError(f"{path}: unresolved validity for {wid}")
            valid = validity == "true"
            similarity = json.loads(row["similarity"]) if valid else {}
            if valid and (row["similarity_status"] != "ok" or
                          any(similarity.get(metric) is None for metric in METRICS)):
                raise ValueError(f"{path}: incomplete similarity for {wid}")
            scores = tuple(float(similarity[metric]) for metric in METRICS) if valid else (0.0, 0.0, 0.0)
            if any(not 0 <= score <= 1 for score in scores):
                raise ValueError(f"{path}: invalid similarity for {wid}")
            result[wid] = (valid, *scores)
    return result


def check_jsonl_export(path: Path, exported: dict[str, tuple]) -> None:
    latest = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            wid, valid = row["workflow_id"], row["valid"]
            if type(valid) is not bool:
                raise ValueError(f"{path}: unresolved validity for {wid}")
            similarity = row.get("similarity") or {}
            if valid and (row.get("similarity_status") != "ok" or
                          any(similarity.get(metric) is None for metric in METRICS)):
                raise ValueError(f"{path}: incomplete similarity for {wid}")
            scores = tuple(float(similarity[metric]) for metric in METRICS) if valid else (0.0, 0.0, 0.0)
            latest[wid] = (valid, *scores)
    if latest != exported:
        raise ValueError(f"{path}: latest JSONL rows differ from CSV export")


def load_run(runs_root: Path, relative: str, scalar: str) -> dict[str, tuple]:
    evaluations = runs_root / relative / "evaluations"
    baseline_dir = evaluations / RAW
    scalar_dir = evaluations / scalar
    policy = json.loads((scalar_dir / "configuration.json").read_text(encoding="utf-8"))
    if policy["policy"] != "scalar_values_import_on_baseline_invalid":
        raise ValueError(f"{scalar_dir}: unexpected recheck policy")
    if sha256_file(baseline_dir / "results.jsonl") != policy["source_evaluation_sha256"]:
        raise ValueError(f"{baseline_dir}: baseline JSONL hash does not match recheck policy")
    baseline = read_rows(baseline_dir / "results.csv")
    rechecked = read_rows(scalar_dir / "results.csv")
    check_jsonl_export(baseline_dir / "results.jsonl", baseline)
    check_jsonl_export(scalar_dir / "results.jsonl", rechecked)
    invalid = {wid for wid, values in baseline.items() if not values[0]}
    if set(rechecked) != invalid:
        raise ValueError(f"{scalar_dir}: rechecked IDs differ from baseline invalid IDs")
    baseline.update(rechecked)
    return baseline


def summarize(scope: str, model: str, strategy: str, rows: dict[str, tuple]) -> dict:
    if not rows:
        raise ValueError(f"{model} {strategy} {scope}: empty cohort")
    count = len(rows)
    valid_count = sum(values[0] for values in rows.values())
    return {
        "scope": scope, "model": model, "strategy": strategy, "count": count,
        "valid_count": valid_count, "valid_percent": f"{100 * valid_count / count:.6f}",
        **{metric: f"{sum(row[index + 1] for row in rows.values()) / count:.9f}"
           for index, metric in enumerate(METRICS)},
    }


def build(runs_root: Path, cohort_file: Path) -> list[dict]:
    ids = cohort_file.read_text(encoding="utf-8").splitlines()
    cohort = set(ids)
    if len(ids) != 1000 or len(cohort) != 1000 or EXCLUDED in cohort:
        raise ValueError("Preliminary cohort must contain 1,000 distinct IDs and exclude the failed generation")
    results = []
    common = None
    for model, strategy, relative, scalar in RUNS:
        rows = load_run(runs_root, relative, scalar)
        if EXCLUDED in rows:
            del rows[EXCLUDED]
        if len(rows) != 64970 or not cohort <= rows.keys():
            raise ValueError(f"{model} {strategy}: unexpected full or preliminary cohort")
        if common is not None and rows.keys() != common:
            raise ValueError(f"{model} {strategy}: workflow IDs differ across full runs")
        common = rows.keys()
        results.append(summarize("full", model, strategy, rows))
        results.append(summarize("preliminary", model, strategy,
                                 {wid: rows[wid] for wid in ids}))
    for model, strategy, relative, scalar in ZERO_RUNS:
        rows = load_run(runs_root, relative, scalar)
        if rows.keys() != cohort:
            raise ValueError(f"{model} zero-shot IDs differ from the preliminary cohort")
        results.append(summarize("preliminary", model, strategy, rows))
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-root", type=Path, required=True,
                        help="Directory containing the historical-minimal run directories")
    parser.add_argument("--cohort", type=Path, default=Path("rag_experiments/set_for_zero_shots.txt"))
    parser.add_argument("--output", type=Path, required=True,
                        help="New CSV path; existing files are never overwritten")
    args = parser.parse_args()
    csv.field_size_limit(sys.maxsize)
    rows = build(args.runs_root, args.cohort)
    with args.output.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
