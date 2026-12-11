"""Replicate six methods using frozen, reference-independent example selections."""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag_experiments.run_experiment import baseline_model, evaluate_outputs, inputs, inside, select_cohort
from rag_experiments.report import sql_rows
from experiments.rag_retrieval.corpus import sha256_file
from experiments.rag_retrieval.prompt import build_baseline_prompts, build_rag_prompts
from experiments.rag_retrieval.runner import (
    append_jsonl, canonical_hash, export_results, generate_tasks, latest_rows, load_json,
    read_jsonl,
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
    parser.add_argument("--limit", type=int, default=500)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--retry-failed", action="store_true",
                        help="With --resume, retry saved generation errors")
    parser.add_argument("--resume-provider",
                        help="Explicitly switch OpenRouter provider for a resumed run")
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--workers", type=int, default=1,
                        help="Number of evaluation workers (each uses a separate SysML kernel)")
    parser.add_argument("--skip-mosaico-library", action="store_true",
                        help="Evaluate generated SysML without loading the MOSAICO library")
    parser.add_argument("--current-few-shot-prompt", action="store_true",
                        help="Use the current fixed examples and prompt for a separate few-shot test")
    parser.add_argument("--workflow-ids", type=Path,
                        help="File of workflow IDs (one per line) selecting a fresh-cohort subset")
    args = parser.parse_args(argv)
    if not args.method or args.concurrency < 1:
        parser.error("--method is required and concurrency must be positive")
    if args.retry_failed and not args.resume:
        parser.error("--retry-failed requires --resume")
    if args.resume_provider and (not args.resume or args.evaluate or args.prepare_only
                                 or not args.resume_provider.strip()):
        parser.error("--resume-provider requires a paid generation --resume")
    if args.current_few_shot_prompt and args.method != "few_shot":
        parser.error("--current-few-shot-prompt requires --method few_shot")
    if args.skip_mosaico_library and not args.evaluate:
        parser.error("--skip-mosaico-library requires --evaluate")
    if args.workers < 1 or (args.workers != 1 and not args.evaluate):
        parser.error("--workers must be positive and is only used with --evaluate")
    cfg = load_json(args.config)
    if args.limit not in (3, 10, 20, 30, 50, 70, 500, 1000, cfg.get("evaluation_size", 500)):
        parser.error("--limit must be a supported pilot size or the full evaluation size")
    if cfg.get("generation_limit") is not None and args.limit != cfg["generation_limit"]:
        parser.error(f"This configuration requires --limit {cfg['generation_limit']}")
    if args.limit > cfg.get("evaluation_size", 500):
        parser.error("--limit exceeds the configured evaluation size")
    if cfg.get("fresh_cohort") and args.method not in ("zero_shot", "few_shot"):
        parser.error("Fresh RAG cohorts require run_experiment.py to retrieve new examples")
    subset_ids = None
    if args.workflow_ids:
        if not cfg.get("fresh_cohort"):
            parser.error("--workflow-ids requires a fresh-cohort configuration")
        subset_ids = [line.strip() for line in args.workflow_ids.read_text().splitlines()
                      if line.strip()]
        if len(subset_ids) != len(set(subset_ids)) or len(subset_ids) != args.limit:
            parser.error("--workflow-ids must contain exactly --limit unique IDs")
    name = (f"{args.method}_{args.workflow_ids.stem}_{args.limit}" if subset_ids
            else f"{args.method}_{args.limit}")
    directory = inside(Path(cfg["results_dir"]) / name)
    if args.evaluate:
        rows = latest_rows(directory / "results.jsonl")
        if len(rows) != args.limit or any(r.get("generation_error") for r in rows):
            raise ValueError("Generation incomplete or failed; do not score failed API calls as syntax errors")
        return evaluate_outputs(
            directory, cfg,
            load_mosaico_library=False if args.skip_mosaico_library else None,
            workers=args.workers)
    corpus, tests, info = inputs(cfg)
    model = baseline_model(cfg, tests)
    if subset_ids:
        wanted = set(subset_ids)
        selected = [row for row in tests if row["workflow_id"] in wanted]
        if len(selected) != len(wanted):
            raise ValueError("Some --workflow-ids are not in the evaluation dataset")
    else:
        selected = select_cohort(tests, cfg, args.limit)
    if cfg.get("fresh_cohort"):
        if cfg.get("prompt_variant") == "minimal":
            from prompts.minimal_workflow import FIXED_EXAMPLES, build_prompts
        elif cfg.get("prompt_variant") is None:
            from prompts.few_shot_detailed_description import FIXED_EXAMPLES, build_prompts
        else:
            raise ValueError(f"Unknown prompt variant: {cfg['prompt_variant']}")
        examples = [{"id": f"fixed_example_{i}", "input": example["input"],
                     "sysml": example["target"]}
                    for i, example in enumerate(FIXED_EXAMPLES, start=1)]
        tasks = []
        for row in selected:
            system, user = (build_prompts(row["description"], include_examples=False)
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
        tasks = frozen_tasks(args.method, selected,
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
    if subset_ids:
        config["workflow_ids_file"] = str(args.workflow_ids)
        config["workflow_ids_sha256"] = sha256_file(args.workflow_ids)
    original_model = model
    if args.resume_provider:
        if model.get("provider") != "openrouter":
            parser.error("--resume-provider requires an OpenRouter model")
        model = {**model, "routing_provider": args.resume_provider.strip()}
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
        provider_audit = directory / "provider_switches.jsonl"
        switches = read_jsonl(provider_audit)
        if switches and not args.resume_provider:
            raise ValueError("This run has a provider switch; specify --resume-provider explicitly")
        if args.resume_provider:
            previous = switches[-1]["new_routing_provider"] if switches else original_model["routing_provider"]
            if previous != model["routing_provider"]:
                saved = latest_rows(directory / "results.jsonl")
                append_jsonl(provider_audit, {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "original_configuration_sha256": canonical_hash(config),
                    "previous_routing_provider": previous,
                    "new_routing_provider": model["routing_provider"],
                    "saved_successful_generations": sum(not row.get("generation_error") for row in saved),
                    "saved_failed_generations": sum(bool(row.get("generation_error")) for row in saved),
                    "policy": "Retain successful generations; route future calls to the selected provider.",
                })
        print(f"{model['model_id']} / {model['routing_provider']}: {args.method}, "
              f"{len(tasks)} cases; concurrency {args.concurrency}", flush=True)
        if args.prepare_only:
            return
        try:
            generate_tasks(iter({**t, "_filename": "results.jsonl",
                                 **({"routing_provider": model["routing_provider"]}
                                    if args.resume_provider else {})} for t in tasks),
                           model, directory, concurrency=args.concurrency,
                           retry_failed=args.retry_failed,
                           progress_total=args.limit)
        finally:
            export_results(directory)


if __name__ == "__main__":
    main()
