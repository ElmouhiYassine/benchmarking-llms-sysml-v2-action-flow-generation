"""Retry one failed frozen few-shot or prepared RAG generation with OpenRouter routing."""
from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path

from experiment_runner.clients import create_client
from experiments.rag_retrieval.runner import (
    append_jsonl, canonical_hash, export_results, generate_tasks, latest_rows,
    load_json, read_jsonl, run_lock,
)
from rag_experiments.run_experiment import inside


def retry(run_dir, workflow_id, *, allow_paid=False, provider=None):
    if not allow_paid:
        raise ValueError("Paid generation requires --allow-paid")
    run_dir = inside(run_dir)
    if not (run_dir / "configuration.json").is_file():
        raise FileNotFoundError(f"Run configuration missing: {run_dir}")
    with run_lock(run_dir):
        config = load_json(run_dir / "configuration.json")
        model = config["model"]
        if model.get("provider") != "openrouter":
            raise ValueError("Automatic routing requires an OpenRouter model")
        if not os.environ.get(model["api_key_env"]):
            raise ValueError(f"Missing API key environment variable: {model['api_key_env']}")
        prepared_rag = not (run_dir / "frozen_tasks.json").exists()
        if not prepared_rag:
            tasks = load_json(run_dir / "frozen_tasks.json")
            if canonical_hash(tasks) != config["tasks_sha256"]:
                raise ValueError("Frozen task fingerprint differs from the original run")
            matches = [task for task in tasks if task["workflow_id"] == workflow_id]
            if len(matches) != 1:
                raise ValueError("Workflow must occur exactly once in frozen tasks")
            task = matches[0]
        else:
            if not (run_dir / "prepared.jsonl").is_file():
                raise FileNotFoundError("Run has neither frozen tasks nor prepared RAG tasks")
            if canonical_hash({k: v for k, v in config.items() if k != "fingerprint"}) != config.get("fingerprint"):
                raise ValueError("RAG configuration fingerprint differs")
            matches = [task for task in latest_rows(run_dir / "prepared.jsonl")
                       if task["workflow_id"] == workflow_id]
            if len(matches) != 1:
                raise ValueError("Workflow must occur exactly once in prepared RAG tasks")
            task = matches[0]
        history = [row for row in read_jsonl(run_dir / "results.jsonl")
                   if row.get("workflow_id") == workflow_id]
        if not history or not history[-1].get("generation_error"):
            raise ValueError("Workflow must have a latest failed generation")
        if any(not row.get("generation_error") for row in history):
            raise ValueError("Workflow has an earlier successful generation; refusing to overwrite it")
        if prepared_rag and any(history[-1].get(key) != value for key, value in task.items()):
            raise ValueError("Prepared task differs from the saved generation")
        model = {**model, "routing_provider": provider}
        client = create_client(model)
        try:
            client.preflight()
        finally:
            client.session.close()
        audit_path = run_dir / "provider_switches.jsonl"
        switches = read_jsonl(audit_path)
        previous = switches[-1]["new_routing_provider"] if switches else config["model"]["routing_provider"]
        if previous != provider:
            saved = latest_rows(run_dir / "results.jsonl")
            append_jsonl(audit_path, {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "original_configuration_sha256": canonical_hash(config),
                "previous_routing_provider": previous,
                "new_routing_provider": provider,
                "saved_successful_generations": sum(not row.get("generation_error") for row in saved),
                "saved_failed_generations": sum(bool(row.get("generation_error")) for row in saved),
                "policy": "Selected routing for one explicitly selected failed workflow.",
                "workflow_id": workflow_id,
            })
        task = {**task, "_filename": "results.jsonl", "routing_provider": provider,
                "routing_mode": "automatic" if provider is None else "pinned"}
        try:
            generate_tasks(iter([task]), model, run_dir, concurrency=1, retry_failed=True)
        finally:
            export_results(run_dir)
        result = next(row for row in latest_rows(run_dir / "results.jsonl")
                      if row["workflow_id"] == workflow_id)
        if result.get("generation_error"):
            raise RuntimeError(f"Retry failed for {workflow_id}: {result['generation_error']}")
        print(f"Retry succeeded for {workflow_id}; provider: {result.get('actual_provider')}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--workflow-id", required=True)
    parser.add_argument("--provider", help="Pin a provider instead of automatic routing")
    parser.add_argument("--allow-paid", action="store_true")
    args = parser.parse_args(argv)
    if args.provider is not None and not args.provider.strip():
        parser.error("--provider cannot be empty")
    retry(args.run_dir, args.workflow_id, allow_paid=args.allow_paid,
          provider=args.provider.strip() if args.provider else None)


if __name__ == "__main__":
    main()
