"""Separate recovery experiment for Gemma's 30 original token-limit outputs."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag_experiments.run_experiment import evaluate_outputs, inside
from rag_experiments.report import sql_rows
from experiments.rag_retrieval.runner import (
    canonical_hash, export_results, generate_tasks, latest_rows, load_json,
    run_lock, write_json,
)

SOURCE = ROOT / "experiments/gemma4_31b_deepinfra/few_shot/run_002"
DEFAULT_OUTPUT = HERE / "results/gemma4_31b_deepinfra/few_shot_token_recovery_32768"


def recovery_inputs(max_tokens, source=SOURCE):
    if source != SOURCE:
        source_config = load_json(source / "configuration.json")
        rows = latest_rows(source / "results.jsonl")
        selected = [row for row in rows if row.get("finish_reason") == "length"]
        if not rows or not selected:
            raise ValueError("Source has no token-limit outputs to retry")
        if any(row.get("generation_error") for row in selected):
            raise ValueError("Selected source includes API failures")
        model = {**source_config["model"], "max_output_tokens": max_tokens,
                 "timeout_seconds": 600}
        if max_tokens <= source_config["model"]["max_output_tokens"]:
            raise ValueError("Recovery output limit must exceed the original limit")
        tasks = [{
            **{key: row[key] for key in
               ("workflow_id", "input", "reference_sysml", "system_prompt", "user_prompt")},
            "retrieved_examples": row.get("retrieved_examples", []),
            "original_finish_reason": row["finish_reason"],
            "original_output_sha256": canonical_hash(row["generated_sysml_raw"]),
            "original_generation_sha256": canonical_hash(row),
        } for row in selected]
        return model, tasks
    source_config = load_json(SOURCE / "config.json")
    rows = sql_rows(SOURCE)
    selected = [row for row in rows if row["finish_reason"] == "length"]
    if len(rows) != 500 or len(selected) != 30:
        raise ValueError("Expected the original 500 cases with exactly 30 token-limit outputs")
    if max_tokens <= source_config["generation"]["max_output_tokens"]:
        raise ValueError("Recovery output limit must exceed the original 16384 tokens")
    model = {
        **source_config["model"], **source_config["generation"],
        "model_key": source_config["model_key"], "max_output_tokens": max_tokens,
        "api_key_env": "OPENROUTER_API_KEY", "timeout_seconds": 600,
    }
    if model.get("base_url") is None:
        model.pop("base_url", None)
    if (model["model_id"], model["routing_provider"]) != (
            "google/gemma-4-31b-it", "deepinfra"):
        raise ValueError("Unexpected original model/provider")
    tasks = [{
        "workflow_id": row["workflow_id"], "input": row["description"],
        "reference_sysml": row["reference_sysml"],
        "system_prompt": row["system_prompt"], "user_prompt": row["user_prompt"],
        "retrieved_examples": json.loads(row["few_shot_examples_json"] or "[]"),
        "original_finish_reason": row["finish_reason"],
        "original_output_sha256": canonical_hash(row["raw_response"]),
    } for row in selected]
    return model, tasks


def check_recovery_resume(directory, config):
    path = directory / "configuration.json"
    saved = load_json(path)
    if saved == config:
        return
    normalized = {**saved, "model": dict(saved["model"])}
    if "base_url" not in normalized["model"] or normalized["model"]["base_url"] is not None:
        raise ValueError("Recovery settings changed; use a new directory")
    normalized["model"].pop("base_url")
    if normalized != config:
        raise ValueError("Recovery settings changed; use a new directory")
    backup = directory / "configuration_before_base_url_fix.json"
    if backup.exists() and load_json(backup) != saved:
        raise ValueError("Recovery configuration backup differs")
    write_json(backup, saved)
    write_json(path, config)
    print("Migrated null base_url to the standard OpenRouter default; saved outputs preserved.",
          flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--source-dir", type=Path, default=SOURCE)
    parser.add_argument("--max-output-tokens", type=int, default=32768)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        parser.error("--concurrency must be positive")
    directory = inside(args.output_dir)
    source = args.source_dir.resolve()
    if source != SOURCE:
        source = inside(source)
    if directory == source:
        parser.error("Recovery output must differ from the source directory")
    if args.evaluate:
        failures = [r for r in latest_rows(directory / "results.jsonl")
                    if r.get("generation_error")]
        if failures:
            raise RuntimeError("Recovery has generation failures; do not score them as parser-invalid")
        cfg = (load_json(source / "configuration.json")["experiment"]
               if source != SOURCE else load_json(HERE / "config_gemma.json"))
        return evaluate_outputs(directory, cfg)
    model, tasks = recovery_inputs(args.max_output_tokens, source)
    config = {
        "experiment_type": "selective_token_limit_recovery_not_controlled_comparison",
        "source": str(source.relative_to(ROOT)), "model": model,
        "tasks_sha256": canonical_hash(tasks), "test_ids": [t["workflow_id"] for t in tasks],
        "selection": "All original finish_reason=length outputs, not parser timeouts alone",
        "post_repair": False,
    }
    if not args.prepare_only:
        if not args.allow_paid:
            parser.error("Generation requires --allow-paid")
        if not os.environ.get("OPENROUTER_API_KEY"):
            parser.error("OPENROUTER_API_KEY is missing; no run has been created")
        from experiment_runner.clients import create_client
        client = create_client(model)
        try:
            client.preflight()
        finally:
            client.session.close()
    directory.mkdir(parents=True, exist_ok=True)
    with run_lock(directory):
        path = directory / "configuration.json"
        if path.exists():
            if not args.resume:
                raise ValueError("Recovery exists; use --resume")
            check_recovery_resume(directory, config)
        else:
            if args.resume:
                raise ValueError("Cannot resume a nonexistent recovery")
            write_json(path, config)
            write_json(directory / "tasks.json", tasks)
        print(f"Separate recovery: {len(tasks)} cases; max output {args.max_output_tokens}; "
              "original results unchanged.", flush=True)
        if args.prepare_only:
            return
        try:
            generate_tasks(iter({**task, "_filename": "results.jsonl"} for task in tasks),
                           model, directory, concurrency=args.concurrency)
        finally:
            export_results(directory)


if __name__ == "__main__":
    main()
