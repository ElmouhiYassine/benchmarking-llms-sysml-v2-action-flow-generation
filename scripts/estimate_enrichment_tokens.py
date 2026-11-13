"""Fast, offline token estimate for the production two-call enrichment prompts."""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.enrich_sapsam import DESCRIPTION_PROMPT, TEXT_IMPROVEMENT_PROMPT


RANDOM_SEED = 42
SAMPLE_SIZE = 100
PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT_ROOT / "token_analysis_100_samples.csv"
MODEL_IDS = ("google/gemma-3-4b-it", "google/gemma-3-1b-it", "google/gemma-2-2b-it")
DATASETS = {
    "SOPBench": {
        "source": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/SOP Bench/sopbench_sysmlv2.csv"),
        "enriched": PROJECT_ROOT / "dataset preparation/sopbench_sysmlv2_described.csv",
    },
    "WorFBench": {
        "source": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/WorFBench/worfbench_sysmlv2.csv"),
        "enriched": PROJECT_ROOT / "dataset preparation/worfbench_sysmlv2_described.csv",
    },
    "SAP-SAM": {
        "source": Path("/Users/y25elmou/Documents/D/SysML v2 Dataset/SAP-SAM BPMN/sapsam_sysmlv2.csv"),
        "enriched": PROJECT_ROOT / "dataset preparation/sapsam_sysmlv2_enriched.csv",
    },
}


def tokenizer():
    from transformers import AutoTokenizer

    for model_id in MODEL_IDS:
        try:
            return AutoTokenizer.from_pretrained(model_id, local_files_only=True), f"{model_id} (local)"
        except OSError:
            try:
                return AutoTokenizer.from_pretrained(model_id), f"{model_id} (downloaded tokenizer)"
            except OSError:
                continue
    class ApproximateTokenizer:
        def encode(self, text: str, add_special_tokens: bool = True) -> list[str]:
            import re
            # Conservative offline estimate when the gated Gemma tokenizer is unavailable.
            return re.findall(r"\w+|[^\w\s]", text, flags=re.UNICODE)

    return ApproximateTokenizer(), "regex word/punctuation estimate (Gemma tokenizer unavailable)"


def read_csv(path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def row_id(row: dict[str, str], index: int) -> str:
    return row.get("origin", "").strip() or f"row_{index}"


def allocate_counts(groups: dict[str, list[dict[str, Any]]]) -> dict[str, int]:
    total = sum(len(rows) for rows in groups.values())
    raw = {name: SAMPLE_SIZE * len(rows) / total for name, rows in groups.items()}
    counts = {name: max(5, int(value)) for name, value in raw.items()}
    while sum(counts.values()) > SAMPLE_SIZE:
        name = max((n for n in counts if counts[n] > 5), key=lambda n: counts[n] - raw[n])
        counts[name] -= 1
    while sum(counts.values()) < SAMPLE_SIZE:
        name = max(counts, key=lambda n: raw[n] - counts[n])
        counts[name] += 1
    return counts


def select_samples(groups: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    import random

    rng = random.Random(RANDOM_SEED)
    counts = allocate_counts(groups)
    selected = []
    for dataset, rows in groups.items():
        ordered = sorted(rows, key=lambda r: (len(r["sysml_code"]), r["source_index"]))
        buckets = [[] for _ in range(min(10, len(ordered)))]
        for rank, row in enumerate(ordered):
            buckets[min(len(buckets) - 1, rank * len(buckets) // len(ordered))].append(row)
        chosen = [rng.choice(bucket) for bucket in buckets if bucket]
        remaining = [row for row in ordered if row not in chosen]
        rng.shuffle(remaining)
        chosen.extend(remaining[: counts[dataset] - len(chosen)])
        selected.extend(chosen[: counts[dataset]])
    if len(selected) != SAMPLE_SIZE:
        raise RuntimeError(f"Expected {SAMPLE_SIZE} samples, got {len(selected)}")
    return sorted(selected, key=lambda r: (r["dataset"], r["source_index"]))


def token_count(tokenizer_obj: Any, text: str) -> int:
    return len(tokenizer_obj.encode(text, add_special_tokens=True))


def enrich_index(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    return {row_id(row, i): row for i, row in enumerate(rows)}


def analyze_row(row: dict[str, Any], counterpart: dict[str, str] | None, tok: Any, tokenizer_name: str) -> dict[str, Any]:
    original = row["sysml_code"]
    call1_prompt = TEXT_IMPROVEMENT_PROMPT.format(sysml=original)
    stored_sysml = counterpart.get("sysml_model", "") if counterpart else ""
    improved_available = bool(stored_sysml and stored_sysml.strip() != original.strip())
    call2_sysml = stored_sysml if improved_available else original
    call2_prompt = DESCRIPTION_PROMPT.format(sysml=call2_sysml)
    description = counterpart.get("detailed_description", "") if counterpart else ""
    workflow_tokens = token_count(tok, original)
    complexity = {
        "actions": original.count("action "),
        "decisions": original.count("decide "),
        "forks": original.count("fork "),
        "joins": original.count("join "),
    }
    # The raw Call 1 JSON response is not persisted. This is a schema-sized
    # proxy, not an observed provider count; Call 2 uses stored descriptions.
    call1_output_estimate = 20 + 12 * complexity["actions"] + 8 * (
        complexity["decisions"] + complexity["forks"] + complexity["joins"]
    )
    result = dict(row)
    result.update({
        "tokenizer": tokenizer_name,
        "sysml_chars": len(original),
        "call1_input_tokens": token_count(tok, call1_prompt),
        "call1_output_tokens": call1_output_estimate,
        "call2_input_tokens": token_count(tok, call2_prompt),
        "call2_output_tokens": token_count(tok, description) if description else "",
        "combined_input_tokens": token_count(tok, call1_prompt) + token_count(tok, call2_prompt),
        "combined_output_tokens": call1_output_estimate + (token_count(tok, description) if description else 0),
        "combined_total_tokens": token_count(tok, call1_prompt) + token_count(tok, call2_prompt) + call1_output_estimate + (token_count(tok, description) if description else 0),
        "call1_output_status": "estimated_schema_proxy",
        "call2_output_status": "stored" if description else "estimated_dataset_mean_pending",
        "call2_input_status": "stored_call1_output" if improved_available else "original_sysml_fallback",
    })
    return result


def values(rows: list[dict[str, Any]], field: str) -> list[float]:
    return [float(row[field]) for row in rows if row[field] != ""]


def stats(rows: list[dict[str, Any]], field: str) -> dict[str, float | None]:
    data = sorted(values(rows, field))
    if not data:
        return {key: None for key in ("mean", "median", "p75", "p95", "min", "max")}
    return {
        "mean": statistics.mean(data),
        "median": statistics.median(data),
        "p75": data[round(.75 * (len(data) - 1))],
        "p95": data[round(.95 * (len(data) - 1))],
        "min": min(data),
        "max": max(data),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    try:
        tok, tokenizer_name = tokenizer()
    except RuntimeError as exc:
        print(f"OFFLINE ESTIMATE BLOCKED: {exc}")
        return

    groups = {}
    enriched = {}
    output_pools = {}
    corpus_counts = {}
    for dataset, paths in DATASETS.items():
        source = read_csv(paths["source"])
        groups[dataset] = [
            {"sample_id": f"{dataset}:{row_id(row, i)}", "dataset": dataset,
             "origin": row.get("origin", ""), "sysml_code": row["sysml_model"], "source_index": i}
            for i, row in enumerate(source)
        ]
        corpus_counts[dataset] = len(source)
        enriched_rows = read_csv(paths["enriched"]) if paths["enriched"].exists() else []
        enriched[dataset] = enrich_index(enriched_rows)
        output_pools[dataset] = [row.get("detailed_description", "") for row in enriched_rows if row.get("detailed_description", "").strip()]
    selected = select_samples(groups)
    results = []
    for row in selected:
        counterpart = enriched[row["dataset"]].get(row["origin"])
        result = analyze_row(row, counterpart, tok, tokenizer_name)
        if not result["call2_output_tokens"] and output_pools[row["dataset"]]:
            result["call2_output_tokens"] = round(statistics.mean(
                token_count(tok, text) for text in output_pools[row["dataset"]]
            ))
            result["combined_output_tokens"] = result["call1_output_tokens"] + result["call2_output_tokens"]
            result["combined_total_tokens"] = result["combined_input_tokens"] + result["combined_output_tokens"]
        results.append(result)

    fields = list(results[0].keys())
    with args.output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    print(f"OFFLINE ESTIMATE ONLY; tokenizer={tokenizer_name}; no LLM calls made")
    print(f"Corpus rows: {sum(corpus_counts.values())}; selected: {Counter(r['dataset'] for r in results)}")
    print("Call 1 output: deterministic schema-size proxy; raw Call 1 JSON was not stored")
    print("Call 2 output: stored description token counts where available, otherwise dataset enriched-file mean")
    for dataset in DATASETS:
        subset = [r for r in results if r["dataset"] == dataset]
        print(f"\n{dataset}: corpus={corpus_counts[dataset]} sample={len(subset)}")
        for field in ("call1_input_tokens", "call1_output_tokens", "call2_input_tokens", "call2_output_tokens", "combined_input_tokens", "combined_output_tokens", "combined_total_tokens"):
            print(f"  {field}: {stats(subset, field)}")
        mean_in = statistics.mean(values(subset, "combined_input_tokens"))
        mean_out_values = values(subset, "combined_output_tokens")
        mean_out = statistics.mean(mean_out_values) if mean_out_values else 0
        print(f"  weighted corpus estimate: input={corpus_counts[dataset] * mean_in:.0f} output={corpus_counts[dataset] * mean_out:.0f}")
    for field in ("combined_input_tokens", "combined_output_tokens", "combined_total_tokens"):
        print(f"\nCOMBINED {field}: {stats(results, field)}")
    print(f"\nOutput: {args.output}")


if __name__ == "__main__":
    main()
