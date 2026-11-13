"""Replicate six methods using frozen, reference-independent example selections."""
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

from rag_experiments.run_experiment import baseline_model, evaluate_outputs, inputs, inside
from rag_experiments.report import sql_rows
from experiments.rag_retrieval.corpus import sha256_file
from experiments.rag_retrieval.prompt import build_baseline_prompts, build_rag_prompts
from experiments.rag_retrieval.runner import (
    canonical_hash, export_results, generate_tasks, latest_rows, load_json,
    run_lock, write_json,
)

METHODS = ("zero_shot", "few_shot", "minilm", "dense", "hybrid", "hybrid_rerank")


def frozen_tasks(method, tests, *, current_few_shot_prompt=False):
    from prompts.few_shot_detailed_description import FIXED_EXAMPLES, build_prompts
    if current_few_shot_prompt and method != "few_shot":
        raise ValueError("Current few-shot prompt is only supported for few_shot")
    sources = {
        "zero_shot": ROOT / "experiments/deepseek_relace/zero_shot/run_009",
        "few_shot": ROOT / "experiments/deepseek_relace/few_shot/run_011",
        "minilm": ROOT / "experiments/rag_retrieval/results/deepseek_k2_parallel_v2",
    }
    if method in ("zero_shot", "few_shot"):
        rows = {r["workflow_id"]: r for r in sql_rows(sources[method])}
    else:
        path = sources.get(method, HERE / "results" / f"{method}_500")
        rows = {r["workflow_id"]: r for r in latest_rows(path / "results.jsonl")}
    if len(rows) != 500:
        raise ValueError(f"{method} requires 500 frozen source prompts")
    tasks = []
    for test in tests:
        row = rows[test["workflow_id"]]
        description = row.get("input", row.get("description"))
        reference = row.get("reference_sysml")
        if (description, reference) != (test["description"], test["reference_sysml"]):
            raise ValueError("Frozen prompt dataset differs")
        examples = row.get("retrieved_examples", [])
        if method == "zero_shot":
            rebuilt = build_baseline_prompts(description)
        elif method == "few_shot":
            rebuilt = build_prompts(user_input=description, include_examples=True)
            if current_few_shot_prompt:
                examples = [{"id": f"fixed_example_{i}", "input": example["input"],
                             "sysml": example["target"]}
                            for i, example in enumerate(FIXED_EXAMPLES, start=1)]
            else:
                examples = json.loads(row["few_shot_examples_json"])
        else:
            if len(examples) != 2:
                raise ValueError("Frozen RAG selection must contain exactly two demonstrations")
            rebuilt = build_rag_prompts(description, [
                {"id": e["id"], "input": e["input"], "target": e["sysml"]} for e in examples])
        if not current_few_shot_prompt and rebuilt != (row["system_prompt"], row["user_prompt"]):
            raise ValueError("Current prompt does not reproduce frozen prompt")
        system_prompt, user_prompt = (rebuilt if current_few_shot_prompt
                                      else (row["system_prompt"], row["user_prompt"]))
        tasks.append({
            "workflow_id": test["workflow_id"], "input": description,
            "reference_sysml": reference, "system_prompt": system_prompt,
            "user_prompt": user_prompt, "retrieved_examples": examples,
            "method": method, "frozen_source_sha256": canonical_hash(row),
            "retrieval_audit": row.get("retrieval_audit"),
            "retrieval_reused": True, "retrieval_seconds": None,
            "reranking_seconds": None, "query_embedding_seconds": None,
        })
    return tasks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "config_nemotron.json")
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--limit", type=int, choices=(3, 20, 50, 500, 1000), default=500)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--current-few-shot-prompt", action="store_true",
                        help="Use the current fixed examples and prompt for a separate few-shot test")
    args = parser.parse_args(argv)
    if not args.method or args.concurrency < 1:
        parser.error("--method is required and concurrency must be positive")
    if args.current_few_shot_prompt and args.method != "few_shot":
        parser.error("--current-few-shot-prompt requires --method few_shot")
    cfg = load_json(args.config)
    if args.limit > cfg.get("evaluation_size", 500):
        parser.error("--limit exceeds the configured evaluation size")
    if cfg.get("fresh_cohort") and args.method not in ("zero_shot", "few_shot"):
        parser.error("Fresh RAG cohorts require run_experiment.py to retrieve new examples")
    directory = inside(Path(cfg["results_dir"]) / f"{args.method}_{args.limit}")
    if args.evaluate:
        rows = latest_rows(directory / "results.jsonl")
        if len(rows) != args.limit or any(r.get("generation_error") for r in rows):
            raise ValueError("Generation incomplete or failed; do not score failed API calls as syntax errors")
        return evaluate_outputs(directory, cfg)
    corpus, tests, info = inputs(cfg)
    model = baseline_model(cfg, tests)
    if cfg.get("fresh_cohort"):
        from prompts.few_shot_detailed_description import FIXED_EXAMPLES, build_prompts
        examples = [{"id": f"fixed_example_{i}", "input": example["input"],
                     "sysml": example["target"]}
                    for i, example in enumerate(FIXED_EXAMPLES, start=1)]
        tasks = []
        for row in tests[:args.limit]:
            system, user = (build_baseline_prompts(row["description"])
                            if args.method == "zero_shot"
                            else build_prompts(row["description"], include_examples=True))
            tasks.append({
                "workflow_id": row["workflow_id"], "input": row["description"],
                "reference_sysml": row["reference_sysml"],
                "system_prompt": system, "user_prompt": user,
                "retrieved_examples": examples if args.method == "few_shot" else [],
                "method": args.method, "retrieval_seconds": 0.0,
                "reranking_seconds": 0.0, "query_embedding_seconds": 0.0,
            })
    else:
        tasks = frozen_tasks(args.method, tests[:args.limit],
                             current_few_shot_prompt=args.current_few_shot_prompt)
    config = {
        "method": args.method, "experiment": cfg, "model": model,
        "test_ids": [t["workflow_id"] for t in tasks],
        "dataset_sha256": sha256_file(ROOT / cfg["dataset"]),
        "corpus_sha256": info["sha256"], "tasks_sha256": canonical_hash(tasks),
        "post_repair": False,
        "retrieval_policy": "Frozen existing NL-only retrieval selections; no retrieval recomputation",
    }
    if args.current_few_shot_prompt:
        config["prompt_policy"] = "Current fixed few-shot prompt; separate prompting experiment"
    if cfg.get("fresh_cohort"):
        config["prompt_policy"] = "Current prompts built on fresh evaluation inputs"
        config["retrieval_policy"] = "No retrieval; zero-shot or current fixed examples"
    if not args.prepare_only:
        if not args.allow_paid or not os.environ.get(model["api_key_env"]):
            parser.error("--allow-paid and OPENROUTER_API_KEY are required; no output created")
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
            if not args.resume or load_json(path) != config:
                raise ValueError("Existing run: use --resume with identical configuration")
        else:
            if args.resume:
                raise ValueError("Cannot resume nonexistent run")
            write_json(path, config)
            write_json(directory / "frozen_tasks.json", tasks)
        print(f"{model['model_id']} / {model['routing_provider']}: {args.method}, "
              f"{len(tasks)} cases; concurrency {args.concurrency}", flush=True)
        if args.prepare_only:
            return
        try:
            generate_tasks(iter({**t, "_filename": "results.jsonl"} for t in tasks),
                           model, directory, concurrency=args.concurrency,
                           progress_total=args.limit)
        finally:
            export_results(directory)


if __name__ == "__main__":
    main()
