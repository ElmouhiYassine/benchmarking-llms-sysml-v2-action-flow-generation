"""Compare fixed OpenRouter model/provider pairs on identical SysML workflows."""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import requests

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from scripts.enrich_openrouter import (  # noqa: E402
    OpenRouterClient,
    apply_text_improvements,
    call_with_retry,
    load_rows,
    parse_json_response,
)
from scripts.enrich_sapsam import DESCRIPTION_PROMPT, TEXT_IMPROVEMENT_PROMPT  # noqa: E402


DEFAULT_INPUT = Path("dataset preparation/sapsam_sysmlv2.csv")
DEFAULT_OUTPUT = Path("benchmark_results")
DEFAULT_SAMPLE_SIZE = 20
DEFAULT_SEED = 42
DEFAULT_TIMEOUT = 1800
DEFAULT_API_RETRIES = 5
FULL_DATASET_SIZE = 56_280

MODELS = (
    {
        "key": "deepseek_relace",
        "label": "DeepSeek V4.1 Flash",
        "model": "deepseek/deepseek-v4.1-flash",
        "provider": "relace",
        "provider_label": "Relace",
    },
    {
        "key": "nemotron_together",
        "label": "Nemotron 3.5 Super VL",
        "model": "nvidia/nemotron-3.5-super-vl",
        "provider": "together",
        "provider_label": "Together AI",
    },
    {
        "key": "gemma_deepinfra",
        "label": "Gemma 4 31B",
        "model": "google/gemma-4-31b-it",
        "provider": "deepinfra",
        "provider_label": "DeepInfra Turbo",
    },
)


class BenchmarkLogger:
    def info(self, message: str, *args: Any) -> None:
        print(message % args if args else message, flush=True)

    warning = info
    error = info


@dataclass
class WorkflowResult:
    workflow_id: str
    original_sysml: str
    original_description: str
    improved_sysml: str | None = None
    detailed_description: str | None = None
    model: str = ""
    provider: str = ""
    total_duration_seconds: float = 0.0
    call1_duration_seconds: float | None = None
    call2_duration_seconds: float | None = None
    call1_input_tokens: int | None = None
    call1_output_tokens: int | None = None
    call1_total_tokens: int | None = None
    call1_cost: float | None = None
    call1_actual_provider: str | None = None
    call1_finish_reason: str | None = None
    call1_max_tokens: int | None = None
    call2_input_tokens: int | None = None
    call2_output_tokens: int | None = None
    call2_total_tokens: int | None = None
    call2_cost: float | None = None
    call2_actual_provider: str | None = None
    call2_finish_reason: str | None = None
    call2_max_tokens: int | None = None
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cost: float | None = None
    api_retries: int = 0
    error: str | None = None


def verify_provider(model: dict[str, str], timeout: int) -> None:
    response = requests.get(
        f"https://openrouter.ai/api/v1/models/{model['model']}/endpoints",
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json().get("data", {})
    if payload.get("id") != model["model"]:
        raise RuntimeError(f"OpenRouter returned an unexpected model ID for {model['model']}")
    endpoint_names = {
        str(endpoint.get("provider_name", "")).casefold()
        for endpoint in payload.get("endpoints", [])
    }
    expected_names = {
        "relace": "relace",
        "together": "together",
        "deepinfra": "deepinfra",
    }
    expected = expected_names[model["provider"]]
    if expected not in endpoint_names:
        raise RuntimeError(
            f"Provider {model['provider']} is not available for {model['model']}; "
            f"OpenRouter reported {sorted(endpoint_names)}"
        )
    print(f"Verified OpenRouter route: {model['model']} -> {model['provider']}", flush=True)


def priced(result: dict[str, Any]) -> float | None:
    value = result.get("cost")
    return float(value) if value is not None else None


def run_workflow(
    row: dict[str, str],
    model: dict[str, str],
    client: OpenRouterClient,
    retries: int,
    timeout: int,
    logger: BenchmarkLogger,
) -> WorkflowResult:
    workflow_id = row["_workflow_id"]
    original = row["sysml_model"]
    result = WorkflowResult(
        workflow_id=workflow_id,
        original_sysml=original,
        original_description=row.get("detailed_description", ""),
        model=model["model"],
        provider=model["provider"],
    )
    started = time.perf_counter()
    args = SimpleNamespace(api_retries=retries, timeout=timeout)
    try:
        call1, call1_duration, call1_retries = call_with_retry(
            client,
            TEXT_IMPROVEMENT_PROMPT.format(sysml=original),
            args.api_retries,
            logger,
            workflow_id,
            1,
            1,
            model["model"],
            model["provider"],
        )
        improved = apply_text_improvements(original, parse_json_response(call1["text"]))
        result.improved_sysml = improved
        result.call1_duration_seconds = call1_duration
        result.call1_input_tokens = call1.get("input_tokens")
        result.call1_output_tokens = call1.get("output_tokens")
        result.call1_total_tokens = call1.get("total_tokens")
        result.call1_cost = priced(call1)
        result.call1_actual_provider = call1.get("provider")
        result.call1_finish_reason = call1.get("finish_reason")
        result.call1_max_tokens = call1.get("max_tokens")
        result.api_retries += call1_retries
        print(
            f"   Call 1: SUCCESS | {call1_duration:.1f}s | "
            f"{call1.get('output_tokens') or 0} output tokens",
            flush=True,
        )

        call2, call2_duration, call2_retries = call_with_retry(
            client,
            DESCRIPTION_PROMPT.format(sysml=improved),
            args.api_retries,
            logger,
            workflow_id,
            2,
            1,
            model["model"],
            model["provider"],
        )
        description = call2["text"].strip()
        if not description:
            raise ValueError("Call 2 returned an empty description")
        result.detailed_description = description
        result.call2_duration_seconds = call2_duration
        result.call2_input_tokens = call2.get("input_tokens")
        result.call2_output_tokens = call2.get("output_tokens")
        result.call2_total_tokens = call2.get("total_tokens")
        result.call2_cost = priced(call2)
        result.call2_actual_provider = call2.get("provider")
        result.call2_finish_reason = call2.get("finish_reason")
        result.call2_max_tokens = call2.get("max_tokens")
        result.api_retries += call2_retries
        print(
            f"   Call 2: SUCCESS | {call2_duration:.1f}s | "
            f"{call2.get('output_tokens') or 0} output tokens",
            flush=True,
        )
    except Exception as exc:
        result.error = str(exc)
        print(f"   FAILED: {result.error}", flush=True)
    finally:
        result.total_duration_seconds = time.perf_counter() - started
        result.total_input_tokens = (result.call1_input_tokens or 0) + (
            result.call2_input_tokens or 0
        )
        result.total_output_tokens = (result.call1_output_tokens or 0) + (
            result.call2_output_tokens or 0
        )
        if result.call1_cost is not None and result.call2_cost is not None:
            result.total_cost = result.call1_cost + result.call2_cost
        print(
            f"   Total: {result.total_duration_seconds:.1f}s | "
            f"Cost: ${result.total_cost:.6f}" if result.total_cost is not None
            else f"   Total: {result.total_duration_seconds:.1f}s | Cost: unavailable",
            flush=True,
        )
    return result


def summarize(results: list[WorkflowResult], model: dict[str, str]) -> dict[str, Any]:
    successful = [item for item in results if item.error is None]
    costs = [item.total_cost for item in results if item.total_cost is not None]
    return {
        "model": model["model"],
        "provider": model["provider"],
        "provider_label": model["provider_label"],
        "successful_workflows": len(successful),
        "failed_workflows": len(results) - len(successful),
        "total_time_seconds": sum(item.total_duration_seconds for item in results),
        "average_time_per_workflow_seconds": (
            sum(item.total_duration_seconds for item in results) / len(results)
            if results else 0
        ),
        "average_call1_time_seconds": _average(
            item.call1_duration_seconds for item in successful
        ),
        "average_call2_time_seconds": _average(
            item.call2_duration_seconds for item in successful
        ),
        "input_tokens": sum(item.total_input_tokens for item in results),
        "output_tokens": sum(item.total_output_tokens for item in results),
        "average_tokens_per_workflow": (
            sum(item.total_input_tokens + item.total_output_tokens for item in results)
            / len(results)
            if results else 0
        ),
        "total_cost_usd": sum(costs) if len(costs) == len(results) else None,
        "average_cost_per_workflow_usd": (
            sum(costs) / len(costs) if costs and len(costs) == len(results) else None
        ),
        "api_retries": sum(item.api_retries for item in results),
    }


def _average(values: Any) -> float:
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else 0.0


def save_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def write_comparison_csv(path: Path, summaries: list[dict[str, Any]]) -> None:
    fields = [
        "model", "provider", "successful_workflows", "failed_workflows",
        "total_time_seconds", "average_time_per_workflow_seconds",
        "average_call1_time_seconds", "average_call2_time_seconds",
        "input_tokens", "output_tokens", "average_tokens_per_workflow",
        "total_cost_usd", "average_cost_per_workflow_usd", "api_retries",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: summary.get(key) for key in fields} for summary in summaries)


def write_outputs_markdown(
    path: Path,
    rows_by_model: dict[str, list[WorkflowResult]],
    selected_ids: list[str],
) -> None:
    lookup = {
        model_key: {item.workflow_id: item for item in results}
        for model_key, results in rows_by_model.items()
    }
    labels = {item["key"]: item for item in MODELS}
    lines = ["# OpenRouter model output comparison", ""]
    for workflow_id in selected_ids:
        lines.extend([f"## Workflow `{workflow_id}`", ""])
        original = next(
            item[workflow_id].original_sysml
            for item in lookup.values()
            if workflow_id in item
        )
        lines.extend(["### Original SysML", "```sysml", original, "```", ""])
        for key, model in labels.items():
            item = lookup[key][workflow_id]
            lines.extend([
                f"### {model['label']} ({model['provider_label']})",
                f"- Status: {'success' if item.error is None else 'failed'}",
                f"- Error: {item.error or 'none'}",
                "",
                "#### Enriched SysML",
                "```sysml",
                item.improved_sysml or "(not available)",
                "```",
                "",
                "#### Detailed description",
                item.detailed_description or "(not available)",
                "",
            ])
    path.write_text("\n".join(lines), encoding="utf-8")


def print_comparison(summaries: list[dict[str, Any]]) -> None:
    metrics = [
        ("Successful workflows", "successful_workflows", ".0f"),
        ("Failed workflows", "failed_workflows", ".0f"),
        ("Total time (s)", "total_time_seconds", ".1f"),
        ("Avg time/workflow (s)", "average_time_per_workflow_seconds", ".1f"),
        ("Avg Call 1 time (s)", "average_call1_time_seconds", ".1f"),
        ("Avg Call 2 time (s)", "average_call2_time_seconds", ".1f"),
        ("Input tokens", "input_tokens", ".0f"),
        ("Output tokens", "output_tokens", ".0f"),
        ("Avg tokens/workflow", "average_tokens_per_workflow", ".1f"),
        ("Total cost ($)", "total_cost_usd", ".6f"),
        ("Avg cost/workflow ($)", "average_cost_per_workflow_usd", ".6f"),
        ("API retries", "api_retries", ".0f"),
    ]
    print("\n=================== MODEL COMPARISON ===================", flush=True)
    print(f"{'Metric':<25}" + "".join(f"{s['provider_label'][:16]:>18}" for s in summaries))
    print("-" * 79, flush=True)
    for label, key, fmt in metrics:
        values = []
        for summary in summaries:
            value = summary[key]
            values.append("unavailable" if value is None else format(value, fmt))
        print(f"{label:<25}" + "".join(f"{value:>18}" for value in values), flush=True)
    print("-" * 79, flush=True)
    for summary in summaries:
        scale_time = summary["average_time_per_workflow_seconds"] * FULL_DATASET_SIZE
        scale_cost = (
            summary["average_cost_per_workflow_usd"] * FULL_DATASET_SIZE
            if summary["average_cost_per_workflow_usd"] is not None else None
        )
        print(
            f"{summary['provider_label']}: estimated {scale_time / 3600:.1f} sequential hours, "
            f"cost {'$%.2f' % scale_cost if scale_cost is not None else 'unavailable'} "
            f"for {FULL_DATASET_SIZE:,} workflows",
            flush=True,
        )
    fastest = min(summaries, key=lambda item: item["average_time_per_workflow_seconds"])
    reliable = min(summaries, key=lambda item: (item["failed_workflows"], item["api_retries"]))
    priced_summaries = [item for item in summaries if item["average_cost_per_workflow_usd"] is not None]
    print(f"Fastest: {fastest['provider_label']}", flush=True)
    if priced_summaries:
        print(f"Cheapest: {min(priced_summaries, key=lambda item: item['average_cost_per_workflow_usd'])['provider_label']}", flush=True)
    print(f"Most reliable by failures/retries: {reliable['provider_label']}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--sample-size", type=int, default=DEFAULT_SAMPLE_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    parser.add_argument("--api-retries", type=int, default=DEFAULT_API_RETRIES)
    args = parser.parse_args()
    if args.sample_size < 1 or args.api_retries < 0:
        parser.error("sample-size must be positive and api-retries cannot be negative")
    if not os.getenv("OPENROUTER_API_KEY"):
        parser.error("OPENROUTER_API_KEY is required")

    _, rows = load_rows(args.input)
    if args.sample_size > len(rows):
        parser.error(f"sample-size exceeds dataset size ({len(rows)})")
    selected = random.Random(args.seed).sample(rows, args.sample_size)
    selected_ids = [row["_workflow_id"] for row in selected]
    save_json(args.output_dir / "selected_workflows.json", selected_ids)

    for model in MODELS:
        verify_provider(model, args.timeout)

    all_results: dict[str, list[WorkflowResult]] = {}
    summaries = []
    for index, model in enumerate(MODELS, start=1):
        print(f"\n{'=' * 56}\nMODEL {index}/3: {model['label']} ({model['provider_label']})\n{'=' * 56}", flush=True)
        client = OpenRouterClient(model["model"], model["provider"], args.timeout)
        logger = BenchmarkLogger()
        results = []
        model_started = time.perf_counter()
        for position, row in enumerate(selected, start=1):
            print(f"\n[{position}/{len(selected)}] Processing workflow {row['_workflow_id']}...", flush=True)
            result = run_workflow(row, model, client, args.api_retries, args.timeout, logger)
            results.append(result)
            elapsed = time.perf_counter() - model_started
            cost = sum(item.total_cost or 0 for item in results)
            print(
                f"Progress: {position}/{len(selected)} | Elapsed: {elapsed:.1f}s | "
                f"Cost so far: ${cost:.6f}",
                flush=True,
            )
        all_results[model["key"]] = results
        summary = summarize(results, model)
        summaries.append(summary)
        save_json(args.output_dir / model["key"] / "results.json", [asdict(item) for item in results])
        save_json(args.output_dir / model["key"] / "summary.json", summary)
        print(f"Model summary: {json.dumps(summary, indent=2)}", flush=True)

    comparison = {"seed": args.seed, "sample_size": args.sample_size, "summaries": summaries}
    save_json(args.output_dir / "comparison.json", comparison)
    write_comparison_csv(args.output_dir / "comparison.csv", summaries)
    write_outputs_markdown(args.output_dir / "outputs_comparison.md", all_results, selected_ids)
    print_comparison(summaries)


if __name__ == "__main__":
    main()
