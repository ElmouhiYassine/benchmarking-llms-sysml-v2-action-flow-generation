"""Concurrent generation and separate, resumable raw-output evaluation."""
from __future__ import annotations

import argparse
import csv
import fcntl
import hashlib
import json
import os
import signal
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .corpus import exclude_test_leakage, load_corpus, sha256_file
from .index import CorpusIndex
from .prompt import build_baseline_prompts, build_rag_prompts

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def read_jsonl(path):
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_jsonl(path, row):
    with Path(path).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


@contextmanager
def run_lock(directory):
    with (directory / "phase.lock").open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"Another process is using {directory}") from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


class GenerationFailure(RuntimeError):
    def __init__(self, cause, attempts, errors, elapsed):
        super().__init__(str(cause))
        self.cause, self.attempts, self.errors, self.elapsed = cause, attempts, errors, elapsed


def _api_call(client, request, model_config):
    from experiment_runner.clients import ClientError

    max_retries = int(model_config.get("max_api_retries", 5))
    backoff = float(model_config.get("backoff_base_seconds", 2))
    backoff_max = float(model_config.get("backoff_max_seconds", 60))
    errors = []
    started = time.perf_counter()
    for attempt in range(1, max_retries + 1):
        try:
            return client.generate(request), attempt, errors, time.perf_counter() - started
        except ClientError as exc:
            errors.append({"attempt": attempt, "type": type(exc).__name__, "error": str(exc),
                           "http_status": exc.http_status})
            if not exc.retryable or attempt == max_retries:
                raise GenerationFailure(exc, attempt, errors, time.perf_counter() - started) from exc
            delay = exc.retry_after if exc.retry_after is not None else min(backoff, backoff_max)
        print(f"retry {attempt}/{max_retries} in {delay:.1f}s", flush=True)
        time.sleep(max(0.0, delay))
        backoff = min(backoff * 2, backoff_max)
    raise ValueError("max_api_retries must be positive")


def _generate(task, model, mock=False):
    from experiment_runner.clients import GenerationRequest, GenerationResponse, create_client

    started = time.perf_counter()
    failure = None
    if mock:
        response = GenerationResponse(text=task["retrieved_examples"][0]["sysml"],
                                      cost=0.0, finish_reason="mock", actual_provider="mock")
        attempts, errors, elapsed = 0, [], time.perf_counter() - started
    else:
        client = create_client(model)
        try:
            request = GenerationRequest(
                system_prompt=task["system_prompt"], user_prompt=task["user_prompt"],
                model_id=model["model_id"], provider=model.get("provider"),
                temperature=model["temperature"], max_output_tokens=model.get("max_output_tokens"),
                timeout=model.get("timeout_seconds", 300), params=model.get("params") or {})
            try:
                response, attempts, errors, elapsed = _api_call(client, request, model)
            except GenerationFailure as exc:
                failure = exc.cause
                response, attempts, errors, elapsed = None, exc.attempts, exc.errors, exc.elapsed
        finally:
            client.session.close()
    return {
        **task, "generated_sysml_raw": response.text if response else "",
        "generation_error": {"type": type(failure).__name__, "message": str(failure)} if failure else None,
        "fatal": bool(getattr(failure, "fatal", False)), "attempts": attempts, "retry_errors": errors,
        "generation_seconds": elapsed, "evaluation_status": "not_run",
        "model_key": model["model_key"], "model_id": model["model_id"],
        "provider": model.get("provider"), "temperature": model["temperature"],
        "max_output_tokens": model.get("max_output_tokens"),
        **{key: getattr(response, attr) if response else None for key, attr in (
            ("input_tokens", "input_tokens"), ("output_tokens", "output_tokens"),
            ("api_cost", "cost"), ("finish_reason", "finish_reason"),
            ("actual_provider", "actual_provider"))},
    }


def generate_tasks(tasks, model, run_dir, *, concurrency, mock=False, retry_failed=False,
                   progress_total=None, progress_filename="results.jsonl"):
    """Only the coordinator reads retrieval/model state and writes durable logs."""
    completed = {
        (name, row["workflow_id"])
        for name in ("results.jsonl", "baseline_results.jsonl")
        for row in read_jsonl(run_dir / name)
        if not (retry_failed and row.get("generation_error"))
    }
    progress_done = {workflow_id for filename, workflow_id in completed
                     if filename == progress_filename}
    if progress_total is not None:
        print(f"Progress: {len(progress_done)}/{progress_total} already saved; "
              f"{max(progress_total - len(progress_done), 0)} remaining.", flush=True)
    stopped = False
    fatal_errors = []
    worker_errors = []

    def stop(signum, frame):
        nonlocal stopped
        stopped = True
        print("Stopping submissions; saving all in-flight responses before exit.", flush=True)

    previous_handlers = {sig: signal.signal(sig, stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            active = {}
            exhausted = False
            while active or (not exhausted and not stopped):
                while len(active) < concurrency and not exhausted and not stopped:
                    try:
                        task = next(tasks, None)
                    except Exception as exc:
                        worker_errors.append(exc)
                        stopped = True
                        print(f"Task preparation failed: {exc!r}; draining in-flight responses.", flush=True)
                        break
                    if task is None:
                        exhausted = True
                        break
                    filename = task.pop("_filename")
                    if (filename, task["workflow_id"]) in completed:
                        continue
                    future = pool.submit(_generate, task, model, mock)
                    active[future] = filename
                if not active:
                    break
                done, _ = wait(active, return_when=FIRST_COMPLETED)
                for future in done:
                    filename = active.pop(future)
                    try:
                        output = future.result()
                    except Exception as exc:
                        worker_errors.append(exc)
                        stopped = True
                        print(f"Worker failed: {exc!r}; draining in-flight responses.", flush=True)
                        continue
                    append_jsonl(run_dir / filename, output)
                    if filename == progress_filename:
                        progress_done.add(output["workflow_id"])
                    print(f"{output['workflow_id']}: saved {filename}, "
                          f"tokens={output['output_tokens']}, "
                          f"generation={output['generation_seconds']:.2f}s", flush=True)
                    if progress_total is not None and filename == progress_filename:
                        print(f"Progress: {len(progress_done)}/{progress_total} complete.",
                              flush=True)
                    if output.get("generation_error"):
                        print(f"Generation error: {output['generation_error']}", flush=True)
                    if output["fatal"]:
                        fatal_errors.append(output["generation_error"])
                        stopped = True
    finally:
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)
    if fatal_errors:
        raise RuntimeError(f"Fatal generation error; responses saved: {fatal_errors}")
    if worker_errors:
        raise RuntimeError(f"Worker failed; other responses saved: {worker_errors}") from worker_errors[0]
    return stopped


def latest_rows(path):
    return list({row["workflow_id"]: row for row in read_jsonl(path)}.values())


def export_results(run_dir, filename="results.jsonl", csv_filename="results.csv"):
    rows = latest_rows(Path(run_dir) / filename)
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with (Path(run_dir) / csv_filename).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False)
                             if isinstance(value, (list, dict)) else value
                             for key, value in row.items()})


def summarize_rows(rows):
    def average(key):
        values = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
        return sum(values) / len(values) if values else None
    valid = [r for r in rows if r.get("valid")]
    evaluated = all("valid" in r for r in rows) and bool(rows)
    costs = [r["api_cost"] for r in rows if r.get("api_cost") is not None]
    return {
        "count": len(rows), "evaluation_status": "complete" if evaluated else "not_run",
        "valid_count": len(valid) if evaluated else None,
        "valid_percent": 100 * len(valid) / len(rows) if evaluated else None,
        **{f"{label}_{scope}": (
            sum(float(r.get("similarity", {}).get(key) or 0) for r in subset) / len(subset)
            if evaluated and subset else None)
           for label, key in (("object_similarity", "action_similarity"),
                              ("flow_similarity", "workflow_similarity"))
           for scope, subset in (("overall", rows), ("valid_only", valid))},
        **{f"avg_{key}": average(key) for key in
           ("input_tokens", "output_tokens", "generation_seconds", "retrieval_seconds")},
        "api_cost_total": sum(costs) if costs else None,
        "generation_errors": sum(bool(r.get("generation_error")) for r in rows),
        "outputs_reaching_max_tokens": sum(r.get("finish_reason") == "length" for r in rows),
    }


def run(args):
    from experiment_runner.clients import create_client
    from experiment_runner.config import get_model, load_models
    from experiment_runner.dataset import load_dataset_rows

    cfg = load_json(args.config)
    corpus_path = (ROOT / (args.corpus or cfg["corpus_path"])).resolve()
    model = get_model(load_models(), args.model or cfg["default_model_key"])
    if model["provider"] != "openrouter" or model["client"] != "openai_compatible":
        raise ValueError("Select a configured OpenRouter model")
    top_k = args.top_k or cfg["top_k"]
    all_tests = load_dataset_rows({"path": cfg["test_dataset"], "id_field": cfg["test_id_field"],
                                  "input_field": cfg["test_input_field"],
                                  "reference_field": cfg["test_reference_field"]})
    tests = all_tests[:args.limit] if args.limit else all_tests
    if not tests:
        raise ValueError("Test dataset is empty")
    corpus, info = load_corpus(corpus_path, id_field=args.id_field,
                               description_field=args.description_field, sysml_field=args.sysml_field)
    eligible, exclusions = exclude_test_leakage(
        corpus, all_tests, threshold=cfg["near_duplicate_tfidf_threshold"])
    if len(eligible) < top_k:
        raise ValueError(f"Only {len(eligible)} eligible examples for k={top_k}")
    experiment = {
        "pipeline_version": 2, "corpus": info, "test_csv_sha256": sha256_file(ROOT / cfg["test_dataset"]),
        "test_ids": [r["workflow_id"] for r in tests], "top_k": top_k,
        "embedding_model": cfg["embedding_model"], "seed": cfg["seed"],
        "near_duplicate_tfidf_threshold": cfg["near_duplicate_tfidf_threshold"],
        "model_key": model["model_key"], "model_config_sha256": canonical_hash(model),
        "prompt_source_sha256": sha256_file(ROOT / "prompts/few_shot_detailed_description.py"),
        "compare_baseline": args.compare_baseline,
        "generation_mode": "mock_retrieved_example" if args.mock_generation else "openrouter",
    }
    fingerprint = canonical_hash(experiment)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = (ROOT / args.run_dir).resolve() if args.run_dir else (
        ROOT / cfg["output_root"] / f"{stamp}_{model['model_key']}_k{top_k}_{fingerprint[:8]}")
    if not directory.is_relative_to((ROOT / cfg["output_root"]).resolve()):
        raise ValueError(f"Results must be inside {cfg['output_root']}")
    directory.mkdir(parents=True, exist_ok=True)
    with run_lock(directory):
        config_path = directory / "configuration.json"
        if config_path.exists():
            if load_json(config_path)["fingerprint"] != fingerprint:
                raise ValueError("Run configuration differs; choose a fresh --run-dir")
        else:
            write_json(config_path, {"fingerprint": fingerprint, "experiment": experiment,
                                    "model": model, "corpus_exclusions": exclusions})
        cache_key = canonical_hash({"corpus_sha256": info["sha256"],
                                    "embedding_model": cfg["embedding_model"]})[:24]
        leakage = {row["id"]: row["leakage"] for row in eligible}
        index = CorpusIndex([{**row, "leakage": leakage.get(row["id"])} for row in corpus],
                            cfg["embedding_model"], ROOT / cfg["index_root"] / cache_key,
                            info["sha256"], eligible_ids=set(leakage), rebuild=args.rebuild_index)
        print(f"Run directory: {directory}\nCorpus: {len(corpus)}, eligible: {len(eligible)}; "
              f"cache_reused={index.cache_reused}; concurrency={args.concurrency}", flush=True)
        write_json(directory / "run_info.json", {
            **experiment, "index_backend": index.backend, "index_cache_reused": index.cache_reused,
            "concurrency": args.concurrency})
        if args.show_retrieval:
            for hit in index.search(tests[0]["description"], top_k=top_k):
                print(f"{hit['id']} | {hit['similarity']:.4f} | {hit['input'][:220]}", flush=True)
        if args.show_only:
            return directory
        if not args.mock_generation:
            client = create_client(model)
            try:
                client.preflight()
            finally:
                client.session.close()

        def tasks():
            saved = {(name, r["workflow_id"]) for name in ("results.jsonl", "baseline_results.jsonl")
                     for r in latest_rows(directory / name)
                     if not (args.retry_failed and r.get("generation_error"))}
            for row in tests:
                base = {"workflow_id": row["workflow_id"], "input": row["description"],
                        "reference_sysml": row["reference_sysml"]}
                for filename in ("results.jsonl", "baseline_results.jsonl") if args.compare_baseline else ("results.jsonl",):
                    if (filename, row["workflow_id"]) in saved:
                        continue
                    started = time.perf_counter()
                    examples = index.search(row["description"], top_k=top_k,
                                            exclude_ids={row["workflow_id"]}) if filename == "results.jsonl" else []
                    retrieval_seconds = time.perf_counter() - started if examples else 0.0
                    system, user = (build_rag_prompts(row["description"], examples) if examples
                                    else build_baseline_prompts(row["description"]))
                    retrieved = [{"id": e["id"], "origin": e["origin"], "similarity": e["similarity"],
                                  "input": e["input"], "sysml": e["target"],
                                  "metadata": e["metadata"], "leakage": e["leakage"]} for e in examples]
                    if examples:
                        append_jsonl(directory / "retrieval_log.jsonl", {
                            "workflow_id": row["workflow_id"], "query": row["description"],
                            "examples": retrieved, "retrieval_seconds": retrieval_seconds})
                    yield {**base, "_filename": filename, "system_prompt": system, "user_prompt": user,
                           "full_prompt": [{"role": "system", "content": system},
                                           {"role": "user", "content": user}],
                           "retrieved_examples": retrieved, "retrieval_seconds": retrieval_seconds}

        try:
            stopped = generate_tasks(tasks(), model, directory, concurrency=args.concurrency,
                                     mock=args.mock_generation, retry_failed=args.retry_failed)
        finally:
            for filename in ("results.jsonl", "baseline_results.jsonl"):
                if (directory / filename).exists():
                    export_results(directory, filename, filename.replace(".jsonl", ".csv"))
            write_json(directory / "generation_summary.json",
                       summarize_rows(latest_rows(directory / "results.jsonl")))
        if stopped:
            print("Generation interrupted. Resume using the same options and --run-dir.", flush=True)
        else:
            print("Generation complete; run --evaluate-only --run-dir PATH next.", flush=True)
    return directory


def evaluate_saved(directory):
    from experiment_runner.evaluation import code_fingerprint
    from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity
    from experiment_runner.extract import extract_sysml

    directory = Path(directory).resolve()
    if not (directory / "configuration.json").is_file():
        raise FileNotFoundError(f"No RAG run at {directory}")
    with run_lock(directory):
        evaluation_dir = directory / "evaluations"
        evaluation_dir.mkdir(exist_ok=True)
        options = {"code_fingerprint": code_fingerprint(), "scoring": "continuous",
                   "semantic_threshold": 0.8, "post_repair": False}
        version_dir = evaluation_dir / f"raw_continuous_{canonical_hash(options)[:12]}"
        version_dir.mkdir(exist_ok=True)
        write_json(version_dir / "configuration.json", options)
        summaries = {}
        syntax, semantic = SyntacticValidity(), SemanticSimilarity(scoring="continuous")
        try:
            for filename in ("results.jsonl", "baseline_results.jsonl"):
                if not (directory / filename).exists():
                    continue
                source = latest_rows(directory / filename)
                output = version_dir / filename
                saved = {r["workflow_id"]: r for r in latest_rows(output)}
                for row in source:
                    digest = canonical_hash(row)
                    if row["workflow_id"] in saved:
                        if saved[row["workflow_id"]]["generation_sha256"] != digest:
                            raise ValueError("Generation changed since evaluation; use a new run directory")
                        continue
                    raw = extract_sysml(row["generated_sysml_raw"])
                    metrics, status = syntax.evaluate({"generated_sysml": raw, "raw_response": raw}, {})
                    if status != "ok" or metrics["raw_status"] not in ("ok", "empty"):
                        raise RuntimeError(f"Parser failed for {row['workflow_id']}: {metrics}")
                    similarity = {"action_similarity": 0.0, "workflow_similarity": 0.0}
                    similarity_status = "skipped"
                    if metrics["valid"]:
                        similarity, similarity_status = semantic.evaluate(
                            {"generated_sysml": raw, "reference_sysml": row["reference_sysml"]},
                            {"valid": True})
                        if similarity_status != "ok":
                            raise RuntimeError(f"Semantic evaluation failed: {similarity}")
                    append_jsonl(output, {**row, "generation_sha256": digest, "validation": metrics,
                                         "valid": metrics["valid"], "similarity": similarity,
                                         "similarity_status": similarity_status, "evaluation_status": "complete"})
                    print(f"Evaluated {row['workflow_id']}: valid={metrics['valid']}", flush=True)
                export_results(version_dir, filename, filename.replace(".jsonl", ".csv"))
                summaries[filename] = summarize_rows(latest_rows(output))
        finally:
            syntax.close()
        write_json(version_dir / "summary.json", summaries)
        print(f"Evaluation saved: {version_dir / 'summary.json'}", flush=True)
    return version_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "config.json")
    parser.add_argument("--corpus")
    parser.add_argument("--id-field")
    parser.add_argument("--description-field")
    parser.add_argument("--sysml-field")
    parser.add_argument("--top-k", type=int, choices=[1, 2, 3, 5])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--model")
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--rebuild-index", action="store_true")
    parser.add_argument("--compare-baseline", action="store_true")
    parser.add_argument("--show-retrieval", action="store_true")
    parser.add_argument("--show-only", action="store_true")
    parser.add_argument("--mock-generation", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--evaluate-only", action="store_true",
                        help="evaluate saved raw outputs; no generation, retrieval, or API key needed")
    args = parser.parse_args(argv)
    if args.concurrency < 1 or (args.limit is not None and args.limit < 1):
        parser.error("--concurrency and --limit must be positive")
    if args.evaluate_only:
        if args.run_dir is None:
            parser.error("--evaluate-only requires --run-dir")
        return evaluate_saved(args.run_dir)
    if args.show_only and not args.show_retrieval:
        parser.error("--show-only requires --show-retrieval")
    if args.mock_generation and (args.limit != 3 or args.compare_baseline):
        parser.error("--mock-generation requires --limit 3 without --compare-baseline")
    return run(args)


if __name__ == "__main__":
    main()
