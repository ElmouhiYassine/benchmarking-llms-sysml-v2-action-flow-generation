"""Run an isolated, resumable base + RAG(2) benchmark without modifying prior results.

Run from the project root using the project interpreter. Retrieval/evaluation use
that interpreter; MLX generation uses finetuning/.venv/bin/python.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

from common import FT_DIR, ROOT, load_config, read_jsonl, sha256_file, use_project_modules


def normalize(text):
    return re.sub(r"\s+", " ", str(text)).strip().casefold()


def source_identity(origin):
    """Keep complete source ID; SAP-SAM folders and WorFBench subsets are not workflow IDs."""
    return str(origin).strip()


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def append_json(path, value):
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(value, ensure_ascii=False) + "\n")
        handle.flush()


def existing(path):
    return read_jsonl(path) if path.exists() else []


def unique_records(path):
    rows = read_jsonl(path)
    by_id = {r["workflow_id"]: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError(f"Duplicate workflow IDs in {path}")
    return by_id


def protect_files():
    paths = [
        FT_DIR / "config.yaml", FT_DIR / "data/valid.jsonl", FT_DIR / "data/train.jsonl",
        FT_DIR / "data/selection_manifest.json",
        FT_DIR / "adapters/qwen3.5-4b-lora/adapter_config.json",
        FT_DIR / "adapters/qwen3.5-4b-lora/adapters.safetensors",
        *sorted((FT_DIR / "results").glob("generations_*.jsonl")),
        *[FT_DIR / "results" / name for name in
          ["comparison.md", "comparison.json", "per_sample_metrics.csv", "training_summary.json"]],
        *sorted((ROOT / "dataset/rag").glob("*.csv")),
        *sorted((ROOT / "dataset/test").glob("*.csv")),
    ]
    return {str(p.relative_to(ROOT)): sha256_file(p) for p in paths if p.exists()}


def verify_inputs(directory):
    cfg = json.loads((directory / "configuration.json").read_text())
    for name, digest in cfg["protected_files_sha256"].items():
        if sha256_file(ROOT / name) != digest:
            raise ValueError(f"Original input changed since experiment planning: {name}")
    return cfg


def syntax_check(evaluator, text):
    from experiment_runner.extract import extract_sysml

    code = extract_sysml(text)
    metrics, _ = evaluator.evaluate({"generated_sysml": code, "raw_response": text}, {})
    if metrics["post_repair_status"] != "ok":
        raise RuntimeError(f"Validator infrastructure failure: {metrics['errors']}")
    return metrics


def prepare(directory):
    use_project_modules()
    import numpy as np
    import pandas as pd
    from sklearn.feature_extraction.text import TfidfVectorizer

    from data.loaders import load_quality_instances
    from experiment_runner.evaluators import SyntacticValidity
    from retrieval.semantic import SemanticRetriever

    directory.mkdir(parents=True, exist_ok=True)
    config_path = directory / "configuration.json"
    requests_path = directory / "retrieval_requests.jsonl"
    if config_path.exists():
        verify_inputs(directory)
        if len(existing(requests_path)) != 500:
            raise ValueError("Incomplete preparation; choose a fresh output directory")
        print("Reusing verified retrieval plan.", flush=True)
        return
    cfg = load_config()
    if cfg["generation"] != {
        "max_tokens": 3072, "temperature": 0.0, "top_p": 1.0, "enable_thinking": False
    }:
        raise ValueError("Generation settings differ from the original experiment")
    base = unique_records(FT_DIR / "results/generations_base.jsonl")
    fine = unique_records(FT_DIR / "results/generations_finetuned.jsonl")
    benchmark = pd.read_csv(FT_DIR / cfg["benchmark"]["csv"])
    ids = benchmark[cfg["benchmark"]["id_field"]].astype(str).tolist()
    if len(ids) != 500 or len(set(ids)) != 500 or set(ids) != set(base) or set(ids) != set(fine):
        raise ValueError("Benchmark and original runs must share exactly 500 unique IDs")
    queries = []
    for row in benchmark.to_dict("records"):
        wid, description = str(row[cfg["benchmark"]["id_field"]]), row[cfg["benchmark"]["input_field"]]
        for tag, record in [("base", base[wid]), ("finetuned", fine[wid])]:
            if (record["input"] != description or record["decoding"] != cfg["generation"]
                    or record["model"] != cfg["model"]["id"]):
                raise ValueError(f"{tag}: original configuration/input differs for {wid}")
        if base[wid]["adapter"] is not None:
            raise ValueError("Original base run unexpectedly used adapters")
        queries.append({"workflow_id": wid, "input": description})
    manifest = json.loads((FT_DIR / "data/selection_manifest.json").read_text())
    if manifest["system_prompt"] != cfg["system_prompt"]:
        raise ValueError("System prompt changed since fine-tuning")

    corpus_path = ROOT / "dataset/rag/rag_selected_workflows.csv"
    corpus = load_quality_instances(corpus_path, input_field="enriched_description")
    annotations = pd.read_csv(corpus_path).set_index("origin")
    protected_ids, protected_descriptions = set(), []
    for path in sorted((ROOT / "dataset/test").glob("*.csv")):
        frame = pd.read_csv(path)
        protected_ids.update(frame["origin"].astype(str))
        protected_descriptions.extend(frame["detailed_description"].dropna().astype(str))
    for split in ["train", "valid"]:
        protected_ids.update(e["origin"] for e in manifest["examples"][split])
        protected_descriptions.extend(r["messages"][1]["content"]
                                      for r in read_jsonl(FT_DIR / f"data/{split}.jsonl"))
    protected_descriptions = list(dict.fromkeys(protected_descriptions))
    exact = {normalize(t) for t in protected_descriptions}
    start = time.perf_counter()
    retriever = SemanticRetriever("all-MiniLM-L6-v2")
    # Eligibility uses descriptions only; the same retriever and cosine ranking
    # are used below. The extra screen does not rerank the remaining candidates.
    retriever.build_index(corpus)
    protected_embeddings = retriever.model.encode(protected_descriptions, normalize_embeddings=True)
    semantic_max = (retriever.embeddings @ protected_embeddings.T).max(axis=1)
    tfidf = TfidfVectorizer(lowercase=True, ngram_range=(1, 2), sublinear_tf=True)
    matrix = tfidf.fit_transform([e["input"] for e in corpus] + protected_descriptions)
    lexical_max = (matrix[:len(corpus)] @ matrix[len(corpus):].T).toarray().max(axis=1)
    exclusion_log, eligible = [], []
    seen_descriptions, seen_targets = set(), set()
    for index, example in enumerate(corpus):
        reasons = []
        if source_identity(example["origin"]) in protected_ids:
            reasons.append("protected_origin")
        if normalize(example["input"]) in exact:
            reasons.append("exact_protected_description")
        if lexical_max[index] >= 0.80:
            reasons.append("description_tfidf_cosine_ge_0.80")
        if semantic_max[index] >= 0.95:
            reasons.append("description_minilm_cosine_ge_0.95")
        if normalize(example["input"]) in seen_descriptions or normalize(example["target"]) in seen_targets:
            reasons.append("duplicate_corpus_example")
        if int(annotations.loc[example["origin"], "parser_valid"]) != 1:
            reasons.append("corpus_metadata_not_parser_valid")
        record = {"id": example["id"], "origin": example["origin"], "reasons": reasons,
                  "max_tfidf_protected_similarity": float(lexical_max[index]),
                  "max_semantic_protected_similarity": float(semantic_max[index])}
        exclusion_log.append(record)
        if not reasons:
            eligible.append({**example, "leakage_checks": record})
            seen_descriptions.add(normalize(example["input"]))
            seen_targets.add(normalize(example["target"]))
    print(f"Leakage screen: {len(corpus)} corpus entries -> {len(eligible)} eligible. "
          "Checking their SysML with the existing kernel.", flush=True)
    validator = SyntacticValidity()
    valid_corpus = []
    corpus_checks = directory / "corpus_validation.jsonl"
    prior_checks = {r["id"]: r for r in existing(corpus_checks)}
    try:
        for index, example in enumerate(eligible, 1):
            digest = hashlib.sha256(example["target"].encode()).hexdigest()
            if example["id"] in prior_checks:
                result = prior_checks[example["id"]]
                if result["target_sha256"] != digest:
                    raise ValueError("Corpus validation cache content changed")
            else:
                checked = syntax_check(validator, example["target"])
                result = {"id": example["id"], "origin": example["origin"],
                          "target_sha256": digest, **checked}
                append_json(corpus_checks, result)
            if result["valid"]:
                valid_corpus.append({**example, "parser_valid": True})
            else:
                example["leakage_checks"]["reasons"].append("live_parser_invalid")
            print(f"  corpus {index}/{len(eligible)}: {example['id']} valid={result['valid']}",
                  flush=True)
    finally:
        validator.close()
    if len(valid_corpus) < 2:
        raise ValueError("Fewer than two leakage-screened, parser-valid corpus entries")
    # Reuse the already computed embeddings without changing preprocessing.
    positions = {e["id"]: i for i, e in enumerate(corpus)}
    retriever.examples = valid_corpus
    retriever.embeddings = retriever.embeddings[[positions[e["id"]] for e in valid_corpus]]
    requests = []
    for index, query in enumerate(queries, 1):
        tick = time.perf_counter()
        found = retriever.retrieve_with_scores(
            query["input"], top_k=2, exclude_id=query["workflow_id"],
            exclude_origin=query["workflow_id"], exclude_text=query["input"])
        seconds = time.perf_counter() - tick
        if len(found) != 2:
            raise ValueError(f"Not enough examples for {query['workflow_id']}")
        requests.append({**query, "examples": found, "retrieval_seconds": seconds})
        if index % 50 == 0:
            print(f"  retrieval {index}/500", flush=True)
    # Smoke sampling uses only input/source and original stop behavior, never gold structure.
    smoke_ids = []
    for source in ["sapsam", "sopbench", "worfbench"]:
        for finish in ["stop", "length"]:
            candidate = next((q["workflow_id"] for q in queries
                              if q["workflow_id"].startswith(source + "::")
                              and base[q["workflow_id"]]["finish_reason"] == finish
                              and q["workflow_id"] not in smoke_ids), None)
            if candidate:
                smoke_ids.append(candidate)
    for query in queries:
        if len(smoke_ids) >= 5:
            break
        if query["workflow_id"] not in smoke_ids:
            smoke_ids.append(query["workflow_id"])
    smoke_ids = smoke_ids[:5]
    config = {
        "experiment": cfg,
        "rag": {"enabled": True, "top_k": 2, "corpus": str(corpus_path.relative_to(ROOT)),
                "input_field": "enriched_description", "method": "retrieval.semantic.SemanticRetriever",
                "embedding_model": "all-MiniLM-L6-v2", "corpus_size": len(corpus),
                "eligible_parser_valid_corpus_size": len(valid_corpus),
                "eligibility_tfidf_threshold": 0.80, "eligibility_minilm_threshold": 0.95,
                "ranking": "existing normalized MiniLM embeddings, numpy dot cosine, no reranking"},
        "workflow_ids": ids, "smoke_ids": smoke_ids, "protected_files_sha256": protect_files(),
        "retrieval_preparation_seconds": time.perf_counter() - start,
        "corpus_exclusions": exclusion_log,
        "limitations": [
            "Near-duplicate detection is a conservative description heuristic, not a proof of semantic independence.",
            "Complete origin identifies the available source workflow; folders/subsets are not source identities.",
            "No finer lineage metadata exists here; undocumented cross-origin derivations cannot be ruled out.",
            "Original baseline runs did not record immutable model/tokenizer revisions or full prompts.",
        ],
    }
    save_json(directory / "leakage_audit.json",
              {"protected_origin_count": len(protected_ids), "screened_description_count":
               len(protected_descriptions), "entries": exclusion_log, "limitations": config["limitations"]})
    requests_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests),
                             encoding="utf-8")
    save_json(config_path, config)
    print(f"Prepared all 500 requests, {len(valid_corpus)} valid eligible examples; "
          f"smoke IDs: {smoke_ids}", flush=True)


def evaluate(directory, smoke=False):
    use_project_modules()
    import pandas as pd
    from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity

    config = verify_inputs(directory)
    cfg = config["experiment"]
    destination = directory / "smoke" if smoke else directory
    generations = unique_records(destination / "generations.jsonl")
    expected = set(config["smoke_ids"] if smoke else config["workflow_ids"])
    if set(generations) != expected:
        raise ValueError("Generation IDs do not exactly match the requested evaluation set")
    frame = pd.read_csv(FT_DIR / cfg["benchmark"]["csv"])
    references = dict(zip(frame[cfg["benchmark"]["id_field"]], frame[cfg["benchmark"]["reference_field"]]))
    syntax = SyntacticValidity()
    semantic = SemanticSimilarity(**cfg["evaluation"])
    results_path = destination / "evaluation.jsonl"
    completed = {r["workflow_id"]: r for r in existing(results_path)}
    try:
        if smoke and not (destination / "parser_sanity.json").exists():
            # Same public parser call, known-valid adapter output and original base output.
            fine = unique_records(FT_DIR / "results/generations_finetuned.jsonl")
            base = unique_records(FT_DIR / "results/generations_base.jsonl")
            old = pd.read_csv(FT_DIR / "results/per_sample_metrics.csv")
            valid_ids = set(old[(old.tag == "finetuned") & old.valid.astype(str).str.lower().eq("true")].workflow_id)
            wid = next(w for w in config["smoke_ids"] if w in valid_ids)
            good = syntax_check(syntax, fine[wid]["raw_output"])
            bad = syntax_check(syntax, base[wid]["raw_output"])
            save_json(destination / "parser_sanity.json",
                      {"workflow_id": wid, "fine_tuned_through_shared_path": good,
                       "base_through_shared_path": bad})
            if not good["valid"] or bad["valid"]:
                raise RuntimeError("Parser sanity check disagrees with saved known-valid/invalid texts")
            syntax.close()
            print("Parser sanity: known fine-tuned code accepted; original base code rejected.",
                  flush=True)
        for index, (wid, generation) in enumerate(generations.items(), 1):
            if wid in completed:
                if completed[wid]["raw_output_sha256"] != hashlib.sha256(
                        generation["raw_output"].encode()).hexdigest():
                    raise ValueError("Evaluation resume generation mismatch")
                continue
            print(f"[{'smoke' if smoke else 'full'} evaluation {index}/{len(generations)}] "
                  f"{wid}", flush=True)
            checked = syntax_check(syntax, generation["raw_output"])
            from experiment_runner.extract import extract_sysml
            metrics = {}
            if checked["valid"]:
                metrics, status = semantic.evaluate(
                    {"generated_sysml": extract_sysml(generation["raw_output"]),
                     "reference_sysml": references[wid]}, {"valid": True})
                if status != "ok":
                    raise RuntimeError(f"Unexpected semantic evaluator status: {status}")
                for key in ["action_similarity", "workflow_similarity"]:
                    if key not in metrics:
                        raise ValueError(f"Missing existing semantic metric: {key}")
            row = {
                "workflow_id": wid, "tag": "base_rag_k2", "valid": checked["valid"],
                "object_similarity": float(metrics["action_similarity"]) if checked["valid"] else 0.0,
                "flow_similarity": float(metrics["workflow_similarity"]) if checked["valid"] else 0.0,
                "syntax_errors": checked["errors"], "syntax_warnings": checked["warnings"],
                "parser_status": checked["post_repair_status"], "semantic_metrics": metrics,
                "generation_seconds": generation["generation_seconds"],
                "prompt_tokens": generation["prompt_tokens"],
                "generation_tokens": generation["generation_tokens"],
                "finish_reason": generation["finish_reason"],
                "raw_output_sha256": hashlib.sha256(generation["raw_output"].encode()).hexdigest(),
            }
            append_json(results_path, row)
            completed[wid] = row
            print(f"  valid={row['valid']} object={row['object_similarity']:.3f} "
                  f"flow={row['flow_similarity']:.3f}", flush=True)
    finally:
        syntax.close()
    rows = [completed[wid] for wid in generations]
    table = [{**r, "syntax_errors": json.dumps(r["syntax_errors"]),
              "syntax_warnings": json.dumps(r["syntax_warnings"]),
              "semantic_metrics": json.dumps(r["semantic_metrics"])} for r in rows]
    pd.DataFrame(table).to_csv(destination / "evaluation.csv", index=False)
    if smoke:
        loading = json.loads((destination / "loading_verification.json").read_text())
        gate = {"passed": len(rows) == 5 and loading["adapter_layer_count"] == 0,
                "n": len(rows), "valid": sum(r["valid"] for r in rows),
                "criterion": "Infrastructure/eligibility/prompt/parser checks, not a model-quality threshold",
                "post_repair": False}
        save_json(destination / "smoke_gate.json", gate)
        print(f"Smoke gate: {gate}", flush=True)
    return rows


def repetition(text):
    lines = [line.strip() for line in text.splitlines()
             if len(line.strip()) >= 12 and line.strip() not in
             ["private import MOSAICO::*;", "private import ScalarValues::*;"]]
    return max(collections.Counter(lines).values(), default=0) >= 5 or bool(
        re.search(r"(Definition){5}", text))


def repetition_detail(text):
    counts = collections.Counter(line.strip() for line in text.splitlines()
                                 if len(line.strip()) >= 12 and line.strip() not in
                                 ["private import MOSAICO::*;", "private import ScalarValues::*;"])
    repeated = [line for line, count in counts.items() if count >= 5]
    return {
        "only_repeated_agent_assignments": bool(repeated) and all(
            re.fullmatch(r"agent\s*=\s*\w+;", line) for line in repeated),
        "definition_chain": bool(re.search(r"(Definition){5}", text)),
    }


def features(text):
    return {
        "action_def": bool(re.search(r"\baction\s+def\b", text)),
        "required_imports": all(re.search(rf"\bimport\s+{name}::\*", text)
                                for name in ["MOSAICO", "ScalarValues"]),
        "typed_step_action": bool(re.search(r"\baction\s+\w+\s*:\s*Step\b", text)),
        "specialized_agent_definition": bool(re.search(
            r"\bpart\s+def\s+\w+\s+specializes\s+SolutionAgent\b", text)),
        "agent_assignment": bool(re.search(r"\bagent\s*=\s*\w+\s*;", text)),
        "invented_activityNode": bool(re.search(r"\bactivityNode\b", text)),
        "invented_participant": bool(re.search(r"\bparticipant\b", text)),
        "invented_extends_Activity": bool(re.search(r"\bextends\s+Activity\b", text)),
        "repetition_heuristic": repetition(text),
        "unbalanced_raw_braces": text.count("{") != text.count("}"),
        "think_marker": bool(re.search(r"</?think>", text)),
        "markdown_fence": "```" in text,
    }


def report(directory):
    import pandas as pd
    from eval.workflow_parser import parse_sysml_workflow

    config = verify_inputs(directory)
    cfg = config["experiment"]
    raw = {"base": unique_records(FT_DIR / "results/generations_base.jsonl"),
           "rag": unique_records(directory / "generations.jsonl"),
           "finetuned": unique_records(FT_DIR / "results/generations_finetuned.jsonl")}
    original = pd.read_csv(FT_DIR / "results/per_sample_metrics.csv").fillna("")
    data = {}
    for tag in ["base", "finetuned"]:
        rows = original[original.tag == tag].to_dict("records")
        data[tag] = {r["workflow_id"]: {**r, "valid": str(r["valid"]).lower() == "true"} for r in rows}
    data["rag"] = {r["workflow_id"]: r for r in read_jsonl(directory / "evaluation.jsonl")}
    expected = set(config["workflow_ids"])
    if any(set(group) != expected for group in [*raw.values(), *data.values()]):
        raise ValueError("Comparison requires exactly the same 500 IDs in all runs")
    summary, observations = {}, {}
    for tag in ["base", "rag", "finetuned"]:
        rows, generations = list(data[tag].values()), list(raw[tag].values())
        valid = [r for r in rows if r["valid"]]
        summary[tag] = {
            "n": len(rows), "n_valid": len(valid), "syntactic_validity": len(valid) / len(rows),
            "object_similarity_all": sum(r["object_similarity"] for r in rows) / len(rows),
            "flow_similarity_all": sum(r["flow_similarity"] for r in rows) / len(rows),
            "object_similarity_valid": sum(r["object_similarity"] for r in valid) / len(valid) if valid else None,
            "flow_similarity_valid": sum(r["flow_similarity"] for r in valid) / len(valid) if valid else None,
            "avg_generation_seconds": sum(r["generation_seconds"] for r in generations) / len(rows),
            "avg_prompt_tokens": sum(r["prompt_tokens"] for r in generations) / len(rows),
            "avg_generation_tokens": sum(r["generation_tokens"] for r in generations) / len(rows),
            "truncated": sum(r["finish_reason"] == "length" for r in generations),
        }
        feature_rows = [features(r["raw_output"]) for r in generations]
        observations[tag] = {key: sum(row[key] for row in feature_rows) for key in feature_rows[0]}
        details = [repetition_detail(r["raw_output"]) for r in generations]
        observations[tag].update({key: sum(row[key] for row in details) for key in details[0]})
    retrieval = read_jsonl(directory / "retrieval_log.jsonl")
    summary["rag"]["avg_retrieval_seconds"] = sum(r["retrieval_seconds"] for r in retrieval) / len(retrieval)
    summary["rag"]["retrieval_preparation_seconds"] = config["retrieval_preparation_seconds"]
    error_patterns = {
        "grammar": r"no viable alternative|mismatched input|missing EOF|extraneous input|missing .+ at",
        "unexpected_eof": r"<EOF>", "unresolved_reference": r"Couldn't resolve reference",
        "semantic_constraint": r"ERROR:Must be|ERROR:A transition",
        "validator_exception": r"Validator exception",
    }
    error_counts = {}
    for tag in summary:
        error_counts[tag] = {}
        for label, pattern in error_patterns.items():
            error_counts[tag][label] = sum(
                bool(re.search(pattern, "\n".join(r["syntax_errors"]) if tag == "rag"
                               else str(r["syntax_error"]))) for r in data[tag].values())

    frame = pd.read_csv(FT_DIR / cfg["benchmark"]["csv"])
    structure_rows = []
    structure_by_id = {}
    requests = {r["workflow_id"]: r for r in read_jsonl(directory / "retrieval_requests.jsonl")}
    example_ir = {e["id"]: parse_sysml_workflow(e["target"])
                  for request in requests.values() for e in request["examples"]}
    for record in frame.to_dict("records"):
        wid = record[cfg["benchmark"]["id_field"]]
        gold = parse_sysml_workflow(record[cfg["benchmark"]["reference_field"]])
        category = ("decision_parallel" if gold["decisions"] and (gold["forks"] or gold["joins"])
                    else "decision" if gold["decisions"]
                    else "parallel" if gold["forks"] or gold["joins"] else "sequence")
        structure_by_id[wid] = category
        generated = parse_sysml_workflow(raw["rag"][wid]["raw_output"])
        row = {"workflow_id": wid, "category": category, "valid": data["rag"][wid]["valid"],
               "object_similarity": data["rag"][wid]["object_similarity"],
               "flow_similarity": data["rag"][wid]["flow_similarity"]}
        for key in ["actions", "decisions", "forks", "joins"]:
            row[f"reference_{key}"] = len(gold[key])
            row[f"generated_{key}"] = len(generated[key])
        row["retrieved_count_signature_match"] = any(
            all(len(generated[k]) == len(example_ir[ex["id"]][k])
                for k in ["actions", "decisions", "forks", "joins"])
            for ex in requests[wid]["examples"])
        structure_rows.append(row)
    pd.DataFrame(structure_rows).to_csv(directory / "structure_observations.csv", index=False)
    strata = {}
    for category in sorted(set(structure_by_id.values())):
        ids = [w for w in expected if structure_by_id[w] == category]
        strata[category] = {
            "n": len(ids), **{tag: {
                "valid": sum(data[tag][w]["valid"] for w in ids),
                "object_all": sum(data[tag][w]["object_similarity"] for w in ids) / len(ids),
                "flow_all": sum(data[tag][w]["flow_similarity"] for w in ids) / len(ids),
            } for tag in summary}}

    def fmt(number, digits=3):
        return "N/A" if number is None else f"{number:.{digits}f}"

    tags = ["base", "rag", "finetuned"]
    lines = [
        "# Base Qwen3.5-4B + RAG(2) versus base and fine-tuned models",
        "",
        "500 identical held-out workflow IDs. No post-repair, no JSON intermediate, no retraining.",
        "Original baseline and fine-tuned metrics are loaded from their saved per-sample results.",
        "",
        "| Metric | Base | Base + RAG (2) | Fine-tuned |",
        "|---|---:|---:|---:|",
        "| Syntactic validity | " + " | ".join(
            f"{summary[t]['syntactic_validity']*100:.1f}% ({summary[t]['n_valid']}/500)" for t in tags) + " |",
    ]
    for title, key in [
        ("Object Similarity (overall, invalid = 0)", "object_similarity_all"),
        ("Flow Similarity (overall, invalid = 0)", "flow_similarity_all"),
        ("Object Similarity (valid only)", "object_similarity_valid"),
        ("Flow Similarity (valid only)", "flow_similarity_valid"),
        ("Average generation time (s)", "avg_generation_seconds"),
        ("Average input tokens", "avg_prompt_tokens"), ("Average generated tokens", "avg_generation_tokens"),
    ]:
        lines.append(f"| {title} | " + " | ".join(fmt(summary[t][key]) for t in tags) + " |")
    lines += ["| Outputs reaching token limit | " + " | ".join(
        f"{summary[t]['truncated']} ({summary[t]['truncated']/5:.1f}%)" for t in tags) + " |", "",
        "## Measured effects and research questions", "",
        f"**RQ1:** RAG validity is {summary['rag']['syntactic_validity']*100:.1f}%, "
        f"a change of {(summary['rag']['syntactic_validity']-summary['base']['syntactic_validity'])*100:+.1f} "
        "percentage points versus the short-prompt base.",
        f"**RQ2:** RAG minus fine-tuned overall Object Similarity is "
        f"{summary['rag']['object_similarity_all']-summary['finetuned']['object_similarity_all']:+.3f}; "
        f"Flow Similarity is {summary['rag']['flow_similarity_all']-summary['finetuned']['flow_similarity_all']:+.3f}. "
        "These are results for this model/corpus/prompt setup, not general superiority claims. "
        "Invalid-output zeros are gating, not a direct assessment of semantic quality.",
        f"**RQ3:** RAG has {summary['rag']['truncated']} token-limit outputs versus "
        f"{summary['base']['truncated']} for base. Grammar/repetition observations are below.",
        f"**RQ4:** Mean RAG generation time is {summary['rag']['avg_generation_seconds']:.3f}s "
        f"versus {summary['base']['avg_generation_seconds']:.3f}s base and "
        f"{summary['finetuned']['avg_generation_seconds']:.3f}s fine-tuned. "
        f"Mean retrieval query time is {summary['rag']['avg_retrieval_seconds']:.4f}s; "
        f"retrieval preparation (including safety screening/validation) took "
        f"{config['retrieval_preparation_seconds']:.1f}s. Generation timing excludes retrieval. "
        "Fine-tuning cost is separate from inference and available in the original training summary.",
        "", "## Syntax and repetition observations", "",
        "These regex flags are observations, not proof of correct syntax. Overall parser validity "
        "is authoritative; a matched agent assignment or decision token alone does not establish correctness.",
        "", "| Observation | Base | RAG (2) | Fine-tuned |", "|---|---:|---:|---:|"]
    for key in observations["base"]:
        lines.append(f"| {key} | " + " | ".join(str(observations[t][key]) for t in tags) + " |")
    lines += ["", "Repetition uses the previous diagnosis heuristic: a stripped non-import line "
              "of at least 12 characters appears at least five times, or `Definition` repeats "
              "consecutively at least five times. Raw brace counts are only a completeness proxy.",
              "", "### Parser error distribution", "",
              "Categories overlap. Original errors were saved only to 300 characters; RAG errors "
              "are retained in full, so subtype counts have unequal diagnostic completeness.",
              "", "| Parser error class | Base | RAG (2) | Fine-tuned |", "|---|---:|---:|---:|"]
    for key in error_patterns:
        lines.append(f"| {key} | " + " | ".join(str(error_counts[t][key]) for t in tags) + " |")
    lines += ["", "## Post-hoc workflow-structure strata", "",
              "Gold structure is used only here after generation, never for retrieval or smoke selection.",
              "", "| Stratum | N | Base valid | RAG valid | Fine-tuned valid | RAG object (all) | RAG flow (all) |",
              "|---|---:|---:|---:|---:|---:|---:|"]
    for category, values in strata.items():
        lines.append(f"| {category} | {values['n']} | {values['base']['valid']} | "
                     f"{values['rag']['valid']} | {values['finetuned']['valid']} | "
                     f"{values['rag']['object_all']:.3f} | {values['rag']['flow_all']:.3f} |")
    valid_structure = [r for r in structure_rows if r["valid"]]
    lines += ["", "### Action, branch and parallelism count observations", "",
              "Counts are IR-parser proxies, not new similarity metrics and not proof of action-occurrence "
              "preservation or correct connectivity. Existing Object/Flow Similarity retain their definitions.",
              "", f"Among {len(valid_structure)} parser-valid RAG outputs:"]
    for key in ["actions", "decisions", "forks", "joins"]:
        count = sum(r[f"reference_{key}"] == r[f"generated_{key}"] for r in valid_structure)
        lines.append(f"- Exact {key} count match: {count}/{len(valid_structure)}.")
    decision_ids = [r["workflow_id"] for r in structure_rows if r["reference_decisions"] > 0]
    decision_example_queries = sum(
        any(example_ir[e["id"]]["decisions"] for e in request["examples"])
        for request in requests.values())
    covered_decision_ids = sum(
        any(example_ir[e["id"]]["decisions"] for e in requests[wid]["examples"])
        for wid in decision_ids)
    linear_decision_ids = sum(
        all(not example_ir[e["id"]]["decisions"] and not example_ir[e["id"]]["forks"]
            for e in requests[wid]["examples"]) for wid in decision_ids)
    raw_decide = sum(bool(re.search(r"\bdecide\b", r["raw_output"])) for r in raw["rag"].values())
    lines += ["",
              f"**Conditional-branch limitation:** {raw_decide}/500 RAG outputs contain the "
              f"`decide` token; {sum(r['generated_decisions'] > 0 for r in structure_rows)}/500 "
              "have a decision node recognized by the existing workflow IR parser. "
              f"The reference has decisions in {len(decision_ids)} workflows. "
              "Representative code substitutes ordinary Step actions and unguarded outgoing "
              "successions for formal conditional routing; syntax validity does not establish "
              "preserved branching.",
              "",
              "| Existing metric, valid RAG outputs only | Mean | Contributing outputs |",
              "|---|---:|---:|"]
    semantic_details = {}
    for key in ["action_precision", "action_recall", "decision_similarity",
                "decision_flow_similarity", "fork_flow_similarity", "join_flow_similarity"]:
        values = [r["semantic_metrics"][key] for r in data["rag"].values()
                  if r["valid"] and r["semantic_metrics"].get(key) is not None]
        average = sum(values) / len(values) if values else None
        semantic_details[key] = {"mean": average, "n_non_null": len(values)}
        lines.append(f"| {key} | {fmt(average)} | {len(values)} |")
    lines += ["", "These are unchanged component metrics, excluding null/non-applicable entries; "
              "their denominators differ. Decision-flow zeros are consistent with the missing "
              "formal decision nodes, rather than proof that action descriptions are unrelated."]
    lines += ["", "## Retrieval safety and relevance", "",
              f"Approved corpus: `{config['rag']['corpus']}`; "
              f"{config['rag']['eligible_parser_valid_corpus_size']}/{config['rag']['corpus_size']} "
              "entries remain after eligibility filtering and live parser validation. "
              "The corpus itself was not changed. Retrieval reuses `SemanticRetriever` with "
              "`all-MiniLM-L6-v2`, normalized embeddings and dot-product cosine ranking.",
              "All held-out test sets plus fine-tuning train/validation descriptions and origins were "
              "screened globally. Near-duplicate cutoffs: TF-IDF cosine >= 0.80 or MiniLM cosine >= 0.95. "
              "No reference SysML or gold structural metadata is used for queries, ranking or eligibility.",
              f"Mean retrieved cosine: "
              f"{sum(e['similarity'] for r in retrieval for e in r['examples'])/1000:.3f}. "
              "Similarity indicates description relevance, not guaranteed structural appropriateness.",
              f"**Post-hoc demonstration coverage:** {decision_example_queries}/500 queries received "
              f"at least one demonstration with a decision. Among the {len(decision_ids)} "
              f"decision-reference workflows, only {covered_decision_ids} received such a demonstration; "
              f"{linear_decision_ids} received two examples with neither decisions nor forks. "
              "This is an observed coverage limitation, not a causal isolation of why decisions "
              "were omitted. No structural reranking was added.",
              "The prompt uses the unchanged short system instruction, two native user/assistant "
              "demonstrations, then the unchanged target description. All examples and target text fit "
              "without truncation, retaining the original 3,072-token output allowance.",
              "", "## Representative examples", "",
              "Selection spans successful/failed outputs, token-limit cases, low/high fidelity and "
              "different workflow strata where present. Missing outcome classes are stated, not invented."]
    selected = []
    def pick(candidates):
        wid = next((w for w in candidates if w not in selected), None)
        if wid:
            selected.append(wid)
    for valid in [True, False]:
        candidates = sorted([w for w in config["workflow_ids"] if data["rag"][w]["valid"] == valid],
                            key=lambda w: data["rag"][w]["flow_similarity"])
        pick(candidates)
        pick(reversed(candidates))
    pick(w for w in config["workflow_ids"] if raw["rag"][w]["finish_reason"] == "length")
    for category in strata:
        pick(w for w in config["workflow_ids"] if structure_by_id[w] == category)
    for w in sorted(config["workflow_ids"],
                    key=lambda w: data["rag"][w]["object_similarity"]-data["finetuned"][w]["object_similarity"]):
        if len(selected) >= 10:
            break
        pick([w])
    if not any(not r["valid"] for r in data["rag"].values()):
        lines += ["", "No RAG failures were observed; failure examples are unavailable."]
    if not any(r["valid"] for r in data["rag"].values()):
        lines += ["", "No RAG successes were observed; successful examples are unavailable."]
    for index, wid in enumerate(selected[:10], 1):
        lines += ["", f"### {index}. `{wid}` ({structure_by_id[wid]})", "",
                  raw["rag"][wid]["input"], "", "**Retrieved examples:**"]
        for ex in requests[wid]["examples"]:
            lines.append(f"- `{ex['id']}` / origin `{ex['origin']}`, cosine {ex['similarity']:.4f}. "
                         f"Description: {ex['input']}")
        lines += ["", "| Configuration | Valid | Object | Flow | Stop |", "|---|---|---:|---:|---|"]
        for tag in tags:
            r = data[tag][wid]
            lines.append(f"| {tag} | {r['valid']} | "
                         f"{fmt(r['object_similarity']) if r['valid'] else 'N/A (invalid)'} | "
                         f"{fmt(r['flow_similarity']) if r['valid'] else 'N/A (invalid)'} | "
                         f"{raw[tag][wid]['finish_reason']} |")
        for tag in tags:
            r = data[tag][wid]
            error = "; ".join(r["syntax_errors"]) if tag == "rag" else str(r["syntax_error"])
            lines += ["", f"**{tag} excerpt:**", "", "```text", raw[tag][wid]["raw_output"][:1200],
                      "```", "", f"Parser errors: {error or 'None'}", ""]
        observed = next(r for r in structure_rows if r["workflow_id"] == wid)
        lines += [
            "Observed RAG syntax flags: " + json.dumps(features(raw["rag"][wid]["raw_output"])),
            "Count comparison (reference -> RAG): " + ", ".join(
                f"{k} {observed[f'reference_{k}']} -> {observed[f'generated_{k}']}"
                for k in ["actions", "decisions", "forks", "joins"]) + ".",
            ("Key difference: RAG is parser-valid but does not preserve formal decision nodes."
             if observed["valid"] and observed["reference_decisions"] > observed["generated_decisions"]
             else "Key difference: RAG syntax is accepted, but action occurrence/count differs from the reference."
             if observed["valid"] and observed["reference_actions"] != observed["generated_actions"]
             else "Key difference: RAG resolves syntax failure, but topology/meaning fidelity must be judged by the scores above."
             if observed["valid"]
             else "Key difference: RAG still fails the parser; the full diagnostics above identify the rejection."),
            f"RAG count signature matches at least one retrieved example: "
            f"{observed['retrieved_count_signature_match']}. This is only a possible copying "
            "indicator: matching counts alone do not prove copied topology.",
        ]
    lines += ["", "## Reproducibility and limitations", "",
              "Original generations/results/corpus/adapters are fingerprinted and left unchanged. "
              "New model revision, tokenizer hashes, EOS IDs, package versions, prompts/hashes, "
              "retrieval scores and prompt/example token counts are saved separately.",
              "The five-workflow smoke test and parser sanity results are under `smoke/`. "
              "The full run generates all 500 again; smoke performance is not mixed into its metrics.",
              "Repetition caveat: the prior heuristic frequently detects a legitimate identical "
              "agent assignment in multiple actions. The `only_repeated_agent_assignments` "
              "and `definition_chain` rows distinguish these observations. An unchanged raw "
              "heuristic count is not evidence that pathological repetition is unchanged.",
              "Timing caveat: RAG generation timing starts after host-side chat-template rendering; "
              "the original script starts timing just before rendering. Retrieval and safety "
              "preparation are reported separately; these are not identical end-to-end timings.",
              "Corpus validation and RAG evaluation use the existing persistent-kernel utility and "
              "close it explicitly. Definitions can accumulate within a kernel, as in the existing "
              "benchmark; this is a validity-infrastructure limitation.",
              *["- " + item for item in config["limitations"]],
              "", "No inference-cost conclusion includes model training amortization, and timings "
              "can depend on machine load. No general RAG-versus-fine-tuning superiority is established."]
    failures = existing(directory / "execution_failures.jsonl")
    lines += ["", "## Execution history", "",
              "Command used from the project root:",
              "", "```bash",
              "python -u finetuning/run_base_rag.py > finetuning/results/base_rag_k2/execution.log 2>&1",
              "```", "",
              "The completed full pipeline exited successfully. Earlier failed attempts, if any, "
              "are retained below; they do not represent silently substituted model outputs."]
    for failure in failures:
        lines.append(f"- Phase `{failure['phase']}`: `{failure['error_type']}`: "
                     f"{failure['error']}")
    if failures:
        lines.append("The initial combined preparation attempt lost its MLX child to SIGKILL. "
                     "Independent prompt planning succeeded, and the final orchestration uses "
                     "separate retrieval/generation/evaluation processes. The exact SIGKILL cause "
                     "was not established; no claim of a diagnosed out-of-memory condition is made.")
    save_json(directory / "summary.json", {"summary": summary, "observations": observations,
                                         "error_counts": error_counts, "strata": strata,
                                         "rag_semantic_details": semantic_details,
                                         "decision_example_coverage": {
                                             "all_queries_with_decision_example": decision_example_queries,
                                             "decision_reference_queries": len(decision_ids),
                                             "decision_reference_with_decision_example": covered_decision_ids,
                                             "decision_reference_with_no_decision_or_fork_examples":
                                                 linear_decision_ids}})
    (directory / "comparison_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:20]), flush=True)
    print(f"Report: {directory / 'comparison_report.md'}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=FT_DIR / "results/base_rag_k2")
    parser.add_argument("--phase", choices=["all", "prepare", "smoke", "generate", "evaluate", "report"],
                        default="all")
    args = parser.parse_args()
    use_project_modules()
    directory = args.directory.resolve()
    if not directory.is_relative_to(FT_DIR / "results") or directory == FT_DIR / "results":
        raise ValueError("Use a dedicated subdirectory inside finetuning/results")

    def generate(phase):
        subprocess.run([str(FT_DIR / ".venv/bin/python"), "-u", str(FT_DIR / "rag_generate.py"),
                        "--directory", str(directory), "--phase", phase], check=True)

    try:
        if args.phase == "all":
            # Separate processes release retrieval/evaluation GPU allocations
            # before loading MLX weights for the next phase.
            for phase in ["prepare", "smoke", "generate", "evaluate", "report"]:
                print(f"\n=== RAG experiment phase: {phase} ===", flush=True)
                subprocess.run([sys.executable, "-u", str(Path(__file__).resolve()),
                                "--directory", str(directory), "--phase", phase], check=True)
        if args.phase == "prepare":
            prepare(directory)
        if args.phase == "smoke":
            generate("plan")
            generate("smoke")
            evaluate(directory, smoke=True)
        if args.phase == "generate":
            generate("full")
        if args.phase == "evaluate":
            evaluate(directory)
        if args.phase == "report":
            report(directory)
        if (directory / "configuration.json").exists():
            verify_inputs(directory)
    except Exception as exc:
        if directory.exists():
            append_json(directory / "execution_failures.jsonl",
                        {"time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                         "phase": args.phase, "error_type": type(exc).__name__, "error": str(exc)})
        raise


if __name__ == "__main__":
    main()
