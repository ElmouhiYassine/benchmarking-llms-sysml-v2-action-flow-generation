"""Measure token usage for the production two-call enrichment pipeline.

The default provider is local Ollama because it is available in this project.
Use ``--provider openrouter`` with ``OPENROUTER_API_KEY`` for provider-reported
usage.  This script never writes to the source datasets or enrichment outputs.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import requests

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.workflow_parser import parse_sysml_workflow
from scripts.enrich_sapsam import (
    DESCRIPTION_PROMPT,
    ENRICHMENT_MODEL,
    TEXT_IMPROVEMENT_PROMPT,
    apply_text_improvements,
    parse_json_response,
)
from models.ollama_client import LocalLLMClient


RANDOM_SEED = 42
SAMPLE_SIZE = 100
MIN_SAMPLES_PER_DATASET = 5
DEFAULT_MODEL = ENRICHMENT_MODEL
DEFAULT_OUTPUT = Path("token_analysis_100_samples.csv")
PRICE_INPUT_PER_MILLION = None
PRICE_CACHED_INPUT_PER_MILLION = None
PRICE_OUTPUT_PER_MILLION = None

SOURCE_DATASETS = {
    "SOPBench": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/SOP Bench/sopbench_sysmlv2.csv"),
    "WorFBench": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/WorFBench/worfbench_sysmlv2.csv"),
    "SAP-SAM": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/SAP-SAM BPMN/sapsam_sysmlv2.csv"),
}


def load_dataset(name: str, path: Path) -> list[dict[str, Any]]:
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "sysml_model" not in reader.fieldnames:
            raise ValueError(f"{path} must contain sysml_model")
        rows = []
        for index, row in enumerate(reader):
            sysml = row["sysml_model"]
            rows.append(
                {
                    "sample_id": f"{name}:{row.get('origin', '').strip() or index}",
                    "dataset": name,
                    "origin": row.get("origin", ""),
                    "sysml_code": sysml,
                    "sysml_chars": len(sysml),
                    "source_index": index,
                }
            )
    return rows


def allocate_counts(rows_by_dataset: dict[str, list[dict[str, Any]]]) -> dict[str, int]:
    names = list(rows_by_dataset)
    total = sum(len(rows_by_dataset[name]) for name in names)
    raw = {name: SAMPLE_SIZE * len(rows_by_dataset[name]) / total for name in names}
    counts = {name: max(MIN_SAMPLES_PER_DATASET, int(raw[name])) for name in names}
    while sum(counts.values()) > SAMPLE_SIZE:
        removable = max(
            (name for name in names if counts[name] > MIN_SAMPLES_PER_DATASET),
            key=lambda name: counts[name] - raw[name],
        )
        counts[removable] -= 1
    while sum(counts.values()) < SAMPLE_SIZE:
        name = max(names, key=lambda n: raw[n] - counts[n])
        counts[name] += 1
    return counts


def stratified_sample(rows: list[dict[str, Any]], count: int, rng: random.Random) -> list[dict[str, Any]]:
    ordered = sorted(rows, key=lambda row: (row["sysml_chars"], row["source_index"]))
    buckets = [[] for _ in range(min(10, len(ordered)))]
    for rank, row in enumerate(ordered):
        bucket = min(len(buckets) - 1, rank * len(buckets) // len(ordered))
        buckets[bucket].append(row)
    selected: list[dict[str, Any]] = []
    for bucket in buckets:
        if bucket:
            selected.append(rng.choice(bucket))
    remaining = [row for row in ordered if row not in selected]
    rng.shuffle(remaining)
    selected.extend(remaining[: max(0, count - len(selected))])
    return sorted(selected[:count], key=lambda row: row["source_index"])


def choose_samples(all_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rng = random.Random(RANDOM_SEED)
    by_dataset: dict[str, list[dict[str, Any]]] = {}
    for row in all_rows:
        by_dataset.setdefault(row["dataset"], []).append(row)
    counts = allocate_counts(by_dataset)
    selected = []
    for name, rows in by_dataset.items():
        selected.extend(stratified_sample(rows, counts[name], rng))
    if len(selected) != SAMPLE_SIZE:
        raise AssertionError(f"Expected {SAMPLE_SIZE} samples, got {len(selected)}")
    return sorted(selected, key=lambda row: (row["dataset"], row["source_index"]))


def usage_from_response(response: dict[str, Any], provider: str) -> dict[str, int | None]:
    if provider == "ollama":
        return {
            "input": response.get("prompt_eval_count"),
            "output": response.get("eval_count"),
            "total": (response.get("prompt_eval_count") or 0) + (response.get("eval_count") or 0),
            "cached": None,
        }
    usage = response.get("usage", response)
    prompt = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion = usage.get("completion_tokens", usage.get("output_tokens"))
    cached = usage.get("cached_tokens")
    if cached is None:
        details = usage.get("prompt_tokens_details", usage.get("input_token_details", {})) or {}
        cached = details.get("cached_tokens", details.get("cache_read_tokens"))
    return {
        "input": prompt,
        "output": completion,
        "total": usage.get("total_tokens") or ((prompt or 0) + (completion or 0)),
        "cached": cached,
    }


class OpenRouterClient:
    def __init__(self, model: str, temperature: float) -> None:
        key = os.getenv("OPENROUTER_API_KEY")
        if not key:
            raise RuntimeError("OPENROUTER_API_KEY is required for --provider openrouter")
        self.headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        self.model = model
        self.temperature = temperature

    def generate(self, prompt: str) -> dict[str, Any]:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers=self.headers,
            json={
                "model": self.model,
                "temperature": self.temperature,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=1800,
        )
        response.raise_for_status()
        body = response.json()
        return {
            "response": body["choices"][0]["message"]["content"],
            "usage": body.get("usage", {}),
        }


def workflow_complexity(sysml: str) -> dict[str, int]:
    workflow = parse_sysml_workflow(sysml)
    return {
        "actions": len(workflow.get("actions", {})),
        "decisions": len(workflow.get("decisions", {})),
        "forks": len(workflow.get("forks", {})),
        "joins": len(workflow.get("joins", {})),
    }


def process_sample(row: dict[str, Any], provider: str, model: str, temperature: float) -> dict[str, Any]:
    if provider == "ollama":
        client: Any = LocalLLMClient(model_name=model, temperature=temperature, keep_alive="30m", num_ctx=8192, num_predict=2048)
    else:
        client = OpenRouterClient(model, temperature)
    call1 = (
        client.generate_with_metadata(TEXT_IMPROVEMENT_PROMPT.format(sysml=row["sysml_code"]))
        if provider == "ollama"
        else client.generate(TEXT_IMPROVEMENT_PROMPT.format(sysml=row["sysml_code"]))
    )
    improvements = parse_json_response(call1["response"])
    u1 = usage_from_response(call1, provider)
    result = dict(row)
    result.update(
        {
            "call1_input_tokens": u1["input"],
            "call1_cached_input_tokens": u1["cached"],
            "call1_output_tokens": u1["output"],
            "call1_total_tokens": u1["total"],
            "call2_input_tokens": 0,
            "call2_cached_input_tokens": 0,
            "call2_output_tokens": 0,
            "call2_total_tokens": 0,
            "combined_input_tokens": u1["input"] or 0,
            "combined_cached_input_tokens": u1["cached"] or 0,
            "combined_output_tokens": u1["output"] or 0,
            "combined_total_tokens": u1["total"] or 0,
            "token_source": "api_reported" if provider == "openrouter" else "ollama_reported",
            **workflow_complexity(row["sysml_code"]),
        }
    )
    try:
        improved = apply_text_improvements(row["sysml_code"], improvements)
    except Exception as exc:
        result["token_source"] = "ollama_reported_call1_only" if provider == "ollama" else "api_reported_call1_only"
        result["error"] = f"Call 1 output could not be applied: {exc}"
        return result
    call2 = (
        client.generate_with_metadata(DESCRIPTION_PROMPT.format(sysml=improved))
        if provider == "ollama"
        else client.generate(DESCRIPTION_PROMPT.format(sysml=improved))
    )
    u2 = usage_from_response(call2, provider)
    result.update(
        {
            "call2_input_tokens": u2["input"],
            "call2_cached_input_tokens": u2["cached"],
            "call2_output_tokens": u2["output"],
            "call2_total_tokens": u2["total"],
            "combined_input_tokens": (u1["input"] or 0) + (u2["input"] or 0),
            "combined_cached_input_tokens": (u1["cached"] or 0) + (u2["cached"] or 0),
            "combined_output_tokens": (u1["output"] or 0) + (u2["output"] or 0),
            "combined_total_tokens": (u1["total"] or 0) + (u2["total"] or 0),
        }
    )
    return result


def percentile(values: list[float], p: float) -> float:
    return sorted(values)[max(0, min(len(values) - 1, round((len(values) - 1) * p / 100)))]


def summarize(rows: list[dict[str, Any]], field: str) -> dict[str, float]:
    values = [float(row[field] or 0) for row in rows]
    return {key: fn(values) for key, fn in {
        "mean": statistics.mean,
        "median": statistics.median,
        "min": min,
        "max": max,
        "p25": lambda v: percentile(v, 25),
        "p75": lambda v: percentile(v, 75),
        "p90": lambda v: percentile(v, 90),
        "p95": lambda v: percentile(v, 95),
    }.items()}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "sample_id", "dataset", "origin", "source_index", "sysml_chars",
        "call1_input_tokens", "call1_cached_input_tokens", "call1_output_tokens", "call1_total_tokens",
        "call2_input_tokens", "call2_cached_input_tokens", "call2_output_tokens", "call2_total_tokens",
        "combined_input_tokens", "combined_cached_input_tokens", "combined_output_tokens",
        "combined_total_tokens", "actions", "decisions", "forks", "joins", "token_source", "error",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--provider", choices=("ollama", "openrouter"), default="ollama")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    all_rows = [row for name, path in SOURCE_DATASETS.items() for row in load_dataset(name, path)]
    selected = choose_samples(all_rows)
    print(f"Corpus rows: {len(all_rows)}")
    print(f"Selected exactly {len(selected)} samples with seed {RANDOM_SEED}: {Counter(row['dataset'] for row in selected)}")
    results = []
    for index, row in enumerate(selected, 1):
        try:
            result = process_sample(row, args.provider, args.model, args.temperature)
        except Exception as exc:
            result = dict(row)
            result.update({
                "call1_input_tokens": 0, "call1_cached_input_tokens": 0,
                "call1_output_tokens": 0, "call1_total_tokens": 0,
                "call2_input_tokens": 0, "call2_cached_input_tokens": 0,
                "call2_output_tokens": 0, "call2_total_tokens": 0,
                "combined_input_tokens": 0, "combined_cached_input_tokens": 0,
                "combined_output_tokens": 0, "combined_total_tokens": 0,
                "token_source": "failed", "error": str(exc),
                **workflow_complexity(row["sysml_code"]),
            })
            print(f"[{index}/100] {row['sample_id']} | ERROR | {exc}", flush=True)
        results.append(result)
        if result.get("token_source") != "failed":
            print(f"[{index}/100] {row['sample_id']} total={result['combined_total_tokens']}", flush=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_csv(args.output, results)
    fields = ["call1_input_tokens", "call1_output_tokens", "call2_input_tokens", "call2_output_tokens", "combined_input_tokens", "combined_output_tokens", "combined_total_tokens"]
    for field in fields:
        print(f"\n{field}: {json.dumps(summarize(results, field))}")
    print(f"\nTOTAL combined tokens: {sum(int(row['combined_total_tokens']) for row in results)}")
    print(f"Mean tokens/workflow: {statistics.mean(float(row['combined_total_tokens']) for row in results):.2f}")
    print(f"Median tokens/workflow: {statistics.median(float(row['combined_total_tokens']) for row in results):.2f}")
    cached = sum(int(row["combined_cached_input_tokens"] or 0) for row in results)
    total_input = sum(int(row["combined_input_tokens"] or 0) for row in results)
    print(f"Uncached input tokens: {total_input - cached}")
    print(f"Cached input tokens: {cached}")
    print(f"Cache hit rate: {(cached / total_input * 100) if total_input else 0:.2f}%")
    print("\nDataset sample statistics:")
    for dataset in SOURCE_DATASETS:
        dataset_rows = [row for row in results if row["dataset"] == dataset]
        print(
            f"{dataset}: n={len(dataset_rows)} "
            f"mean_input={statistics.mean(float(row['combined_input_tokens']) for row in dataset_rows):.2f} "
            f"mean_output={statistics.mean(float(row['combined_output_tokens']) for row in dataset_rows):.2f} "
            f"mean_total={statistics.mean(float(row['combined_total_tokens']) for row in dataset_rows):.2f}"
        )
    print("\nDataset-weighted projection:")
    weighted_total = 0.0
    for dataset, path in SOURCE_DATASETS.items():
        corpus_count = sum(1 for row in all_rows if row["dataset"] == dataset)
        dataset_rows = [row for row in results if row["dataset"] == dataset]
        projected = corpus_count * statistics.mean(float(row["combined_total_tokens"]) for row in dataset_rows)
        weighted_total += projected
        print(f"{dataset}: rows={corpus_count} projected_combined_total={projected:.0f}")
    print(f"Weighted corpus total: {weighted_total:.0f}")
    print(f"Global-mean corpus total ({len(all_rows)} rows): {statistics.mean(float(row['combined_total_tokens']) for row in results) * len(all_rows):.0f}")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
