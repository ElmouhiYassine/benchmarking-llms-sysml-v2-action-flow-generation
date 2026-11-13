"""Advanced RAG CLI. Generation, corpus validation, and evaluation are separate."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.environ.setdefault("HF_HOME", str(HERE / "cache" / "huggingface"))
os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(HERE / "cache" / "sentence_transformers"))
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(HERE / "cache" / "tiktoken"))

from experiments.rag_retrieval.corpus import exclude_test_leakage, load_corpus, sha256_file
from experiments.rag_retrieval.prompt import build_rag_prompts
from experiments.rag_retrieval.runner import (
    append_jsonl, canonical_hash, export_results, generate_tasks,
    latest_rows, load_json, run_lock, summarize_rows, write_json,
)


def inside(path):
    resolved = Path(path).resolve()
    if not any(resolved.is_relative_to(base) for base in (HERE, ROOT / "eval_1000")):
        raise ValueError(f"All new artifacts must be inside {HERE} or {ROOT / 'eval_1000'}")
    return resolved


def inputs(cfg):
    from experiment_runner.dataset import load_dataset_rows
    corpus, info = load_corpus(ROOT / cfg["corpus"])
    tests = load_dataset_rows({
        "path": cfg["dataset"], "id_field": "origin",
        "input_field": "detailed_description", "reference_field": "sysml_model"})
    expected_count = cfg.get("evaluation_size", 500)
    if len(tests) != expected_count:
        raise ValueError(f"Expected {expected_count} complete evaluation cases, got {len(tests)}")
    eligible, exclusions = exclude_test_leakage(corpus, tests, threshold=cfg["near_duplicate_threshold"])
    # Do not silently change the approved corpus composition for a new comparison.
    if exclusions:
        raise ValueError(f"Corpus overlaps evaluation set ({len(exclusions)} cases); resolve before running")
    if cfg.get("retrieval_policy") == "rag_stratified":
        from rag_experiments.retrieval import stratified_counts
        stratified_counts(cfg)
    elif cfg["top_k"] != 2:
        raise ValueError("Main experiment requires top_k=2 and candidate_k=20")
    if cfg["candidate_k"] != 20:
        raise ValueError("Main experiment requires candidate_k=20")
    return corpus, tests, info


def baseline_model(cfg, tests):
    from experiment_runner.config import get_model, load_models
    from prompts.few_shot_detailed_description import build_system_prompt
    if cfg.get("fresh_cohort"):
        model = get_model({cfg["model_key"]: cfg["replication_model"]}, cfg["model_key"])
        expected = {
            "deepseek_relace": ("deepseek/deepseek-v4.1-flash", "relace"),
            "gemma4_31b_deepinfra": ("google/gemma-4-31b-it", "deepinfra"),
            "gemma3_12b_deepinfra": ("google/gemma-3-12b-it", "deepinfra"),
            "claude_haiku55_anthropic": ("anthropic/claude-haiku-5.5", "anthropic"),
            "ministral3_14b_openrouter_auto": ("mistralai/ministral-14b-2512", None),
        }
        if (model["model_id"], model["routing_provider"]) != expected.get(cfg["model_key"]):
            raise ValueError("Unexpected fresh-cohort model/provider")
        return model
    anchor = ROOT / cfg.get("prompt_anchor", cfg["baselines"]["C"])
    baseline = load_json(anchor / "configuration.json")
    if baseline["experiment"]["test_csv_sha256"] != sha256_file(ROOT / cfg["dataset"]):
        raise ValueError("Dataset fingerprint differs from baseline C")
    if baseline["experiment"]["corpus"]["sha256"] != sha256_file(ROOT / cfg["corpus"]):
        raise ValueError("Corpus fingerprint differs from baseline C")
    model = baseline["model"]
    models = ({cfg["model_key"]: cfg["replication_model"]}
              if cfg.get("native_replication") and "replication_model" in cfg else load_models())
    current = get_model(models, cfg["model_key"])
    if not cfg.get("native_replication"):
        for key in ("model_id", "provider", "routing_provider", "temperature", "max_output_tokens", "params"):
            if current.get(key) != model.get(key):
                raise ValueError(f"Current model {key} differs from saved C")
    else:
        model = current
    expected = {
        "deepseek_relace": ("deepseek/deepseek-v4.1-flash", "relace"),
        "gemma4_31b_deepinfra": ("google/gemma-4-31b-it", "deepinfra"),
        "nemotron_together": ("nvidia/nemotron-3.5-super-vl", "together"),
        "qwen3_30b_a3b_instruct_2507_siliconflow": (
            "qwen/qwen3-30b-a3b-instruct-2507", "siliconflow"),
        "qwen3_14b_nextbit": ("qwen/qwen3-14b", "nextbit"),
        "mistral_nemo_parasail": ("mistralai/mistral-nemo", "parasail"),
        "llama31_8b_deepinfra": ("meta-llama/llama-3.1-8b-instruct", "deepinfra"),
        "gemma3_12b_deepinfra": ("google/gemma-3-12b-it", "deepinfra"),
        "ministral3_14b_openrouter_auto": ("mistralai/ministral-14b-2512", None),
    }
    if (model["model_id"], model["routing_provider"]) != expected.get(cfg["model_key"]):
        raise ValueError("Unexpected baseline model/provider")
    rows = latest_rows(anchor / "results.jsonl")
    by_id = {r["workflow_id"]: r for r in rows}
    system = build_system_prompt()
    if set(by_id) != {r["workflow_id"] for r in tests}:
        raise ValueError("Baseline C workflow IDs differ")
    for row in tests:
        old = by_id[row["workflow_id"]]
        if (row["description"], row["reference_sysml"], system) != (
                old["input"], old["reference_sysml"], old["system_prompt"]):
            raise ValueError(f"Baseline C prompt/dataset changed for {row['workflow_id']}")
        if len(old["retrieved_examples"]) != 2:
            raise ValueError("Baseline C does not have exactly two examples")
        # Verify current builder reproduces the saved formatting exactly.
        examples = [{"id": e["id"], "input": e["input"], "target": e["sysml"]}
                    for e in old["retrieved_examples"]]
        if build_rag_prompts(old["input"], examples) != (old["system_prompt"], old["user_prompt"]):
            raise ValueError("Prompt formatting differs from baseline C")
    return current


def evaluate_outputs(directory, cfg):
    from experiment_runner.evaluation import code_fingerprint
    from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity
    from experiment_runner.extract import extract_sysml
    directory = inside(directory)
    if not (directory / "configuration.json").exists():
        raise FileNotFoundError("Run configuration missing")
    options = {"scoring": "continuous", "post_repair": False,
               "validation_timeout": cfg["validation_timeout"],
               "code_fingerprint": code_fingerprint()}
    run_configuration = load_json(directory / "configuration.json")
    if run_configuration.get("postprocessing"):
        options["post_repair"] = True
        options["postprocessing"] = run_configuration["postprocessing"]
    output = directory / "evaluations" / f"raw_{canonical_hash(options)[:12]}"
    output.mkdir(parents=True, exist_ok=True)
    with run_lock(directory):
        write_json(output / "configuration.json", options)
        done = {r["workflow_id"]: r for r in latest_rows(output / "results.jsonl")}
        syntax = SyntacticValidity(validation_timeout=cfg["validation_timeout"])
        semantic = SemanticSimilarity(scoring="continuous")
        try:
            for row in latest_rows(directory / "results.jsonl"):
                wid, digest = row["workflow_id"], canonical_hash(row)
                if wid in done:
                    if done[wid]["generation_sha256"] != digest:
                        raise ValueError(f"Generation changed after evaluation: {wid}")
                    continue
                raw = extract_sysml(row["generated_sysml_raw"])
                validation, status = syntax.evaluate({"generated_sysml": raw, "raw_response": raw}, {})
                if status != "ok" or validation["raw_status"] == "exception":
                    raise RuntimeError(f"Validator infrastructure error: {validation}")
                similarity = {"action_similarity": 0.0, "workflow_similarity": 0.0}
                if validation["valid"] is True:
                    similarity, status = semantic.evaluate(
                        {"generated_sysml": raw, "reference_sysml": row["reference_sysml"]}, {"valid": True})
                    if status != "ok":
                        raise RuntimeError(f"Semantic evaluation failed: {similarity}")
                else:
                    status = "skipped"
                append_jsonl(output / "results.jsonl", {
                    **row, "generation_sha256": digest, "valid": validation["valid"],
                    "validation": validation, "similarity": similarity, "similarity_status": status})
                print(f"Evaluated {wid}: valid={validation['valid']}, status={validation['raw_status']}",
                      flush=True)
        finally:
            syntax.close()
        export_results(output)
        records = latest_rows(output / "results.jsonl")
        summary = summarize_rows(records)
        summary["unresolved_timeouts"] = sum(r["validation"]["raw_status"] == "timeout" for r in records)
        write_json(output / "summary.json", summary)
    print(output / "summary.json")


def corpus_audit_path(info, cfg):
    from experiment_runner.evaluation import code_fingerprint
    identity = {"corpus": info["sha256"], "evaluation_code": code_fingerprint(),
                "timeout": cfg["validation_timeout"]}
    return HERE / "cache" / f"corpus_validation_{canonical_hash(identity)[:16]}.jsonl"


def validate_corpus(cfg):
    from experiment_runner.evaluators import SyntacticValidity
    corpus, _, info = inputs(cfg)
    path = corpus_audit_path(info, cfg)
    path.parent.mkdir(parents=True, exist_ok=True)
    done = {r["id"] for r in latest_rows_by_id(path)}
    validator = SyntacticValidity(validation_timeout=cfg["validation_timeout"])
    with run_lock(path.parent):
        try:
            for i, example in enumerate(corpus, 1):
                if example["id"] in done:
                    continue
                status, result = validator._check(example["target"], "raw")
                append_jsonl(path, {"id": example["id"], "status": status, **result})
                print(f"Corpus {i}/{len(corpus)} {example['id']}: {status}, valid={result['valid']}",
                      flush=True)
        finally:
            validator.close()
    records = latest_rows_by_id(path)
    print(f"Corpus audit: {path}; valid={sum(r['valid'] is True for r in records)}/{len(corpus)}")


def latest_rows_by_id(path):
    from experiments.rag_retrieval.runner import read_jsonl
    return list({row["id"]: row for row in read_jsonl(path)}.values())


def estimate(cfg):
    import requests
    import tiktoken
    corpus, tests, info = inputs(cfg)
    model = baseline_model(cfg, tests)
    directory = inside(cfg.get("results_dir", HERE / "results"))
    directory.mkdir(parents=True, exist_ok=True)
    response = requests.get("https://openrouter.ai/api/v1/embeddings/models", timeout=30)
    response.raise_for_status()
    matches = [r for r in response.json()["data"] if r["id"] == cfg["embedding_model"]]
    if not matches:
        raise ValueError("Embedding model not advertised by OpenRouter")
    embeddings = matches[0]
    response = requests.get(
        f"https://openrouter.ai/api/v1/models/{model['model_id']}/endpoints", timeout=30)
    response.raise_for_status()
    endpoints = response.json()["data"]
    provider = next((e for e in endpoints["endpoints"]
                     if e["provider_name"].lower() == model["routing_provider"]), None)
    if provider is None:
        raise ValueError("Exact model provider route unavailable")
    tokenizer = tiktoken.get_encoding("cl100k_base")
    corpus_tokens = sum(len(tokenizer.encode(r["input"])) for r in corpus)
    query_tokens = [len(tokenizer.encode(r["description"])) for r in tests]
    from rag_experiments.retrieval import DenseCache
    cache = DenseCache(cfg)
    corpus_misses = sum(not (cache.root / f"{canonical_hash({'text': r['input'], **cache.identity})}.json").exists()
                        for r in corpus)
    baseline_dir = ROOT / cfg["baselines"]["C"]
    summary_path = baseline_dir / "generation_summary.json"
    old = load_json(summary_path if summary_path.exists() else baseline_dir / "summary.json")
    pricing = provider["pricing"]
    estimate_per_request = (old["avg_input_tokens"] * float(pricing["prompt"])
                            + old["avg_output_tokens"] * float(pricing["completion"]))
    figures = {}
    for n in (3, 50, 500):
        embed = (corpus_tokens + sum(query_tokens[:n])) * float(embeddings["pricing"]["prompt"])
        figures[str(n)] = {"shared_embedding_cost_uncached_usd": embed,
                           "generation_cost_per_method_expected_usd": n * estimate_per_request,
                           "generation_cost_three_methods_expected_usd": 3 * n * estimate_per_request,
                           "total_three_methods_expected_usd": embed + 3 * n * estimate_per_request,
                           "generation_output_limit_only_cost_three_methods_usd":
                               3 * n * model["max_output_tokens"] * float(pricing["completion"])}
    result = {"corpus_count": len(corpus), "corpus_sha256": info["sha256"],
              "description_embedding_tokens_cl100k": corpus_tokens,
              "uncached_corpus_descriptions": corpus_misses,
              "embedding_model": embeddings, "deepseek_provider": provider,
              "estimates": figures, "reranking_api_cost": 0,
              "limitations": [
                  "Generation estimates use prior MiniLM RAG token averages, not future measurements.",
                  "Input tokens use the embedding tokenizer; generation estimates use observed API counts.",
                  "Retries, changed output lengths, pricing changes, and model downloads are excluded.",
                  "Output-limit cost is not a total upper bound; prompt and retry charges are additional.",
                  "Corpus and query embeddings are shared across D/E/F; do not add them three times.",
              ]}
    write_json(directory / "cost_estimate.json", result)
    print(__import__("json").dumps(figures, indent=2))
    print("No paid requests made. Await approval before --allow-paid.")


def check_resume(directory, config, *, accept_window_fix=False):
    existing = directory / "configuration.json"
    old = load_json(existing)
    fingerprint = canonical_hash(config)
    if old["fingerprint"] == fingerprint:
        return
    message = "Run configuration changed; choose another output directory"
    if not accept_window_fix:
        raise ValueError(message)
    old_config = {key: value for key, value in old.items() if key != "fingerprint"}
    if canonical_hash(old_config) != old["fingerprint"]:
        raise ValueError("Saved configuration fingerprint is inconsistent")
    expected_sources = {
        "retrieval.py": "7138ad778fb64debf4e4802976034873bf52cd1e6078e44308df9bb17a32a2d1",
        "run_experiment.py": "8b1bfeda78e42c40b38b7f9981a510373202158c504c439577103a18cabf499e",
    }
    if old_config.get("method") != "hybrid_rerank" or any(
            old_config["implementation"].get(name) != digest
            for name, digest in expected_sources.items()):
        raise ValueError("Window-fix resume requires the known original reranker implementation")
    compatible = {**old_config, "implementation": {
        **old_config["implementation"],
        **{name: config["implementation"][name] for name in expected_sources}}}
    if canonical_hash(compatible) != fingerprint:
        raise ValueError(message + "; window-fix migration permits no other changes")
    backup = directory / "configuration_before_reranker_window_fix.json"
    if backup.exists() and load_json(backup) != old:
        raise ValueError("Existing window-fix backup differs from saved configuration")
    write_json(backup, old)
    write_json(directory / "reranker_window_fix_migration.json", {
        "previous_fingerprint": old["fingerprint"], "new_fingerprint": fingerprint,
        "completed_generations_preserved": len(latest_rows(directory / "results.jsonl")),
        "prepared_tasks_preserved": len(latest_rows(directory / "prepared.jsonl")),
        "previous_sources": old_config["implementation"],
        "current_sources": config["implementation"],
        "policy": "Unchanged fitting pairs; oversized decoded pairs subdivided without truncation. "
                  "Completed and prepared tasks retained without regeneration.",
    })
    write_json(existing, {"fingerprint": fingerprint, **config})


def run(args, cfg):
    from importlib.metadata import version
    from rag_experiments.retrieval import DenseCache, LocalReranker, Retriever
    corpus, tests, info = inputs(cfg)
    model = baseline_model(cfg, tests)
    if not args.allow_paid:
        raise ValueError("Paid generation is disabled. First --estimate, obtain approval, then --allow-paid.")
    if args.limit not in (None, 3, 20, 50, cfg.get("evaluation_size", 500)):
        raise ValueError("Use a predefined pilot size or the complete evaluation cohort")
    selected = tests[:args.limit] if args.limit else tests
    result_root = inside(cfg.get("results_dir", HERE / "results"))
    directory = inside(args.output_dir or result_root / f"{args.method}_{len(selected)}")
    directory.mkdir(parents=True, exist_ok=True)
    config = {"method": args.method, "experiment": cfg, "model": model,
              "test_ids": [r["workflow_id"] for r in selected],
              "dataset_sha256": sha256_file(ROOT / cfg["dataset"]), "corpus_sha256": info["sha256"],
              "prompt_sha256": canonical_hash(build_rag_prompts(
                  "TARGET", corpus[:2], system_prompt=cfg.get("system_prompt"))),
              "implementation": {p.name: sha256_file(p) for p in sorted(HERE.glob("*.py"))},
              "software": {"python": sys.version, **{
                  name: version(name) for name in (
                      "numpy", "scipy", "sentence-transformers", "transformers",
                      "torch", "rank-bm25", "networkx", "tiktoken", "requests")}},
              "post_repair": False}
    if cfg.get("corpus_validation_attestation"):
        attestation = cfg["corpus_validation_attestation"]
        if attestation.get("corpus_sha256") != info["sha256"]:
            raise ValueError("User-confirmed corpus validation fingerprint differs")
        if attestation.get("policy") != "user_confirmed_prevalidated":
            raise ValueError("Unknown corpus validation attestation policy")
        config["corpus_validation"] = {
            **attestation, "parser_validation_performed_by_this_run": False}
    fingerprint = canonical_hash(config)
    with run_lock(directory):
        existing = directory / "configuration.json"
        if existing.exists():
            if not args.resume:
                raise ValueError("Run exists; use --resume")
            check_resume(directory, config, accept_window_fix=args.accept_reranker_window_fix)
        elif args.resume:
            raise ValueError("Cannot resume nonexistent run")
        else:
            write_json(existing, {"fingerprint": fingerprint, **config})
        # All corpus examples must be validated; never silently filter failures.
        if cfg.get("corpus_validation_attestation"):
            print("Using explicitly user-confirmed prevalidated corpus; skipping corpus parsing.",
                  flush=True)
        else:
            audit_path = corpus_audit_path(info, cfg)
            audit = latest_rows_by_id(audit_path)
            if {r["id"] for r in audit if r["status"] == "ok" and r["valid"] is True} != {
                    r["id"] for r in corpus}:
                raise ValueError("Corpus validation missing/failed. Run --validate-corpus; inspect audit before paid calls.")
        started = time.perf_counter()
        if cfg.get("local_embeddings"):
            from experiments.rag_retrieval.index import CorpusIndex
            index = CorpusIndex(corpus, cfg["embedding_model"],
                                inside(cfg["embedding_cache_dir"]), info["sha256"])
            matrix = index.embeddings
            cache = None
        else:
            cache = DenseCache(cfg, paid=True)
            matrix = cache.encode([r["input"] for r in corpus])
        indexing_seconds = time.perf_counter() - started
        reranker = LocalReranker(cfg) if args.method == "hybrid_rerank" else None
        retriever = Retriever(corpus, matrix, cfg, reranker)
        saved = {r["workflow_id"] for r in latest_rows(directory / "results.jsonl")}
        prepared_path = directory / "prepared.jsonl"
        prepared = {r["workflow_id"]: r for r in latest_rows(prepared_path)}

        def tasks():
            for row in selected:
                wid = row["workflow_id"]
                if wid in saved:
                    continue
                if wid in prepared:
                    yield {**prepared[wid], "_filename": "results.jsonl"}
                    continue
                started = time.perf_counter()
                vector = (index._retriever.model.encode(
                    [row["description"]], normalize_embeddings=True, convert_to_numpy=True)[0]
                    if cfg.get("local_embeddings") else cache.encode([row["description"]])[0])
                embedding_seconds = time.perf_counter() - started
                examples, audit = retriever.retrieve(row["description"], vector, args.method, wid)
                system, user = build_rag_prompts(
                    row["description"], examples, system_prompt=cfg.get("system_prompt"))
                # Byte-count bound exceeds any normal tokenizer's token count; no truncation.
                if len((system + user).encode("utf-8")) + model["max_output_tokens"] > cfg["context_window"]:
                    raise ValueError("Conservative context budget exceeded; prompt is not truncated")
                task = {"workflow_id": wid, "input": row["description"],
                        "reference_sysml": row["reference_sysml"], "system_prompt": system,
                        "user_prompt": user, "full_prompt": [
                            {"role": "system", "content": system}, {"role": "user", "content": user}],
                        "retrieved_examples": [{"id": e["id"], "origin": e["origin"],
                                                "input": e["input"], "sysml": e["target"],
                                                "metadata": e["metadata"]} for e in examples],
                        "retrieval_audit": audit, "query_embedding_seconds": embedding_seconds,
                        "retrieval_seconds": audit["retrieval_seconds"],
                        "reranking_seconds": audit["reranking_seconds"],
                        "selection_seconds": time.perf_counter() - started,
                        "prompt_characters": len(system) + len(user),
                        "prompt_utf8_bytes": len((system + user).encode("utf-8")),
                        "method": args.method}
                append_jsonl(prepared_path, task)
                append_jsonl(directory / "retrieval_log.jsonl", {
                    "workflow_id": wid, "query": row["description"], **audit,
                    "selected": task["retrieved_examples"]})
                yield {**task, "_filename": "results.jsonl"}
        start = time.perf_counter()
        try:
            generate_tasks(tasks(), model, directory, concurrency=args.concurrency,
                           progress_total=len(selected))
        finally:
            export_results(directory)
            summary = summarize_rows(latest_rows(directory / "results.jsonl"))
            summary.update({"invocation_wall_seconds": time.perf_counter() - start,
                            "corpus_embedding_load_build_seconds": indexing_seconds})
            write_json(directory / "generation_summary.json", summary)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=("dense", "hybrid", "hybrid_rerank"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--accept-reranker-window-fix", action="store_true",
                        help="With --resume, migrate only the known reranker window-overflow fix")
    parser.add_argument("--config", type=Path, default=HERE / "config.json")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--estimate", action="store_true")
    parser.add_argument("--validate-corpus", action="store_true")
    parser.add_argument("--evaluate", action="store_true")
    parser.add_argument("--check-reranker", action="store_true")
    args = parser.parse_args(argv)
    cfg = load_json(args.config)
    if args.concurrency < 1:
        parser.error("--concurrency must be positive")
    if args.accept_reranker_window_fix and (not args.resume or args.method != "hybrid_rerank"):
        parser.error("--accept-reranker-window-fix requires --resume --method hybrid_rerank")
    if args.estimate:
        return estimate(cfg)
    if args.check_reranker:
        from rag_experiments.retrieval import LocalReranker
        reranker = LocalReranker(cfg)
        scores, metadata = reranker.score("Receive an order and approve payment.",
                                         ["Process an incoming order and verify payment.",
                                          "Identify the capital city of France."])
        write_json(HERE / "cache/reranker_compatibility.json",
                   {"model": cfg["reranker"], "scores": scores.tolist(), **metadata})
        print("Local reranker compatible:", scores, metadata)
        return
    if args.validate_corpus:
        return validate_corpus(cfg)
    if args.evaluate:
        if not args.output_dir:
            parser.error("--evaluate requires --output-dir")
        return evaluate_outputs(inside(args.output_dir), cfg)
    if not args.method:
        parser.error("--method is required for generation")
    return run(args, cfg)


if __name__ == "__main__":
    main()
