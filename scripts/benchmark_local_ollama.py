"""Measure the existing two-call SAP-SAM Ollama pipeline without changing it."""

from __future__ import annotations

import csv
import statistics
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.workflow_parser import parse_sysml_workflow
from models.ollama_client import LocalLLMClient
from scripts.enrich_sapsam import (
    DESCRIPTION_PROMPT,
    ENRICHMENT_MODEL,
    NUM_CTX,
    NUM_PREDICT,
    TEXT_IMPROVEMENT_PROMPT,
    apply_text_improvements,
    parse_json_response,
)
from scripts.estimate_enrichment_tokens import read_csv


INPUT = Path("dataset preparation/sapsam_sysmlv2.csv")
OUTPUT = Path("local_ollama_throughput.csv")
SAMPLE_SIZE = 30


def choose_rows(rows):
    ordered = sorted(enumerate(rows), key=lambda item: len(item[1]["sysml_model"]))
    selected = []
    for i in range(SAMPLE_SIZE):
        position = round(i * (len(ordered) - 1) / (SAMPLE_SIZE - 1))
        index, row = ordered[position]
        selected.append((index, row))
    return selected


def measure(client, sample_id, call_name, prompt):
    started = time.perf_counter()
    response = client.generate_with_metadata(prompt)
    wall = time.perf_counter() - started
    prompt_count = response.get("prompt_eval_count") or 0
    output_count = response.get("eval_count") or 0
    prompt_duration = (response.get("prompt_eval_duration") or 0) / 1e9
    generation_duration = (response.get("eval_duration") or 0) / 1e9
    return {
        "sample_id": sample_id,
        "call": call_name,
        "prompt_tokens": prompt_count,
        "output_tokens": output_count,
        "prompt_eval_seconds": prompt_duration,
        "generation_seconds": generation_duration,
        "total_seconds": wall,
        "ollama_total_seconds": (response.get("total_duration") or 0) / 1e9,
        "load_seconds": (response.get("load_duration") or 0) / 1e9,
        "prompt_tokens_per_second": prompt_count / prompt_duration if prompt_duration else 0,
        "generation_tokens_per_second": output_count / generation_duration if generation_duration else 0,
    }, response


def main():
    rows = read_csv(INPUT)
    selected = choose_rows(rows)
    client = LocalLLMClient(
        model_name=ENRICHMENT_MODEL,
        temperature=0.0,
        keep_alive="30m",
        num_ctx=NUM_CTX,
        num_predict=NUM_PREDICT,
    )
    warmup_prompt = DESCRIPTION_PROMPT.format(
        sysml="package Warmup { action def Warmup { action prepare; first start then prepare; first prepare then done; } }"
    )
    print(f"Warm-up: model={ENRICHMENT_MODEL}")
    client.generate_with_metadata(warmup_prompt)
    print(f"Measuring {len(selected)} workflows x 2 production calls")
    results = []
    for position, (index, row) in enumerate(selected, 1):
        sample_id = row.get("origin", "").strip() or f"row_{index}"
        first, first_response = measure(
            client, sample_id, "call1",
            TEXT_IMPROVEMENT_PROMPT.format(sysml=row["sysml_model"]),
        )
        results.append(first)
        try:
            improvements = parse_json_response(first_response["response"])
            improved = apply_text_improvements(row["sysml_model"], improvements)
            parse_sysml_workflow(improved)
            second, _ = measure(
                client, sample_id, "call2",
                DESCRIPTION_PROMPT.format(sysml=improved),
            )
            results.append(second)
        except Exception as exc:
            print(f"[{position}/{len(selected)}] {sample_id} call2 skipped: {exc}", flush=True)
            continue
        print(
            f"[{position}/{len(selected)}] {sample_id} "
            f"call1={first['generation_tokens_per_second']:.2f} tok/s "
            f"call2={second['generation_tokens_per_second']:.2f} tok/s",
            flush=True,
        )

    fields = list(results[0])
    with OUTPUT.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    def report(call, field):
        values = [float(row[field]) for row in results if row["call"] == call]
        return statistics.mean(values), statistics.median(values), min(values), max(values)

    print("\nPROMPT PROCESSING SPEED (tokens/s)")
    for call in ("call1", "call2"):
        print(call, report(call, "prompt_tokens_per_second"))
    print("\nGENERATION SPEED (tokens/s)")
    for call in ("call1", "call2"):
        print(call, report(call, "generation_tokens_per_second"))
    print("\nREQUEST SIZE / TIME")
    for call in ("call1", "call2"):
        prompt = [r["prompt_tokens"] for r in results if r["call"] == call]
        output = [r["output_tokens"] for r in results if r["call"] == call]
        total = [r["total_seconds"] for r in results if r["call"] == call]
        print(call, f"mean_input={statistics.mean(prompt):.1f}",
              f"mean_output={statistics.mean(output):.1f}",
              f"mean_seconds={statistics.mean(total):.3f}",
              f"median_seconds={statistics.median(total):.3f}")
    print(f"\nmodel={ENRICHMENT_MODEL} measured_workflows={len(selected)} requests={len(results)}")
    print(f"output={OUTPUT}")


if __name__ == "__main__":
    main()
