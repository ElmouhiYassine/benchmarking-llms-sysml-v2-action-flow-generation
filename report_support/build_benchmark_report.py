"""Deterministic, read-only analysis of saved benchmark artifacts; no inference."""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from rag_experiments.analysis import aggregate, paired_comparison, structure_categories
from rag_experiments.report import baseline_results, convert, recovery_results, sql_rows
from rag_experiments.run_experiment import baseline_model, inputs
from experiments.rag_retrieval.runner import canonical_hash, latest_rows
from eval.workflow_parser import parse_sysml_workflow

MODEL_CONFIGS = {
    "Gemma 4": "rag_experiments/config_gemma.json",
    "DeepSeek": "rag_experiments/config.json",
    "Nemotron": "rag_experiments/config_nemotron.json",
    "Qwen": "rag_experiments/config_qwen.json",
    "Gemma 3 12B": "rag_experiments/config_gemma3_12b_deepinfra.json",
    "Ministral 3 14B": "rag_experiments/config_ministral3_14b_auto.json",
}
METHODS = dict(zip("ABCDEF", ("zero_shot", "few_shot", "minilm", "dense", "hybrid", "hybrid_rerank")))
LABELS = dict(zip("ABCDEF", ("Zero-shot", "Fixed few-shot", "Dense RAG (MiniLM)",
                            "Dense RAG (OpenAI)", "Hybrid RAG", "Hybrid RAG + reranking")))
EVIDENCE = {}


def register(path):
    path = Path(path)
    if not path.is_absolute():
        path = ROOT / path
    if path.exists() and path.is_file():
        name = str(path.relative_to(ROOT))
        if name not in EVIDENCE:
            EVIDENCE[name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                              "bytes": path.stat().st_size}
    return path


def load(path):
    return json.loads(register(path).read_text())


def read_rows(path):
    path = register(path)
    if path.suffix == ".csv":
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    return latest_rows(path)


def latest_evaluation(directory):
    files = list(directory.glob("evaluations/*/results.jsonl"))
    if len(files) != 1:
        raise ValueError(f"Expected one unambiguous evaluation version: {directory}")
    path = files[0]
    options = load(path.parent / "configuration.json")
    if options["scoring"] != "continuous" or options["post_repair"] is not False:
        raise ValueError(f"Incompatible evaluation policy: {path}")
    return path


def mean(rows, key):
    values = [r[key] for r in rows if r.get(key) is not None]
    return sum(values) / len(values) if values else None


def summarize(rows):
    records = list(rows.values()) if isinstance(rows, dict) else rows
    out = aggregate(records)
    for key in ("input_tokens", "output_tokens", "generation_seconds",
                "retrieval_seconds", "reranking_seconds", "query_embedding_seconds"):
        out[f"avg_{key}"] = mean(records, key)
    if any(r.get("cost") is None for r in records):
        raise ValueError("Missing generation cost; cannot extrapolate")
    out.update(cost=sum(r["cost"] for r in records),
               invalid=sum(r["valid"] is False for r in records),
               timeouts=sum(r["valid"] is None for r in records),
               truncated=sum(r.get("finish_reason") == "length" for r in records))
    return out


def diagnostics_csv(path):
    rows = read_rows(path)
    return {r["workflow_id"]: {
        "errors": json.loads(r["raw_errors"] or "[]"),
        "warnings": json.loads(r["raw_warnings"] or "[]"),
        "raw_status": r.get("raw_status"),
    } for r in rows}


def collect():
    datasets = {}
    for path in ("dataset/full/all_workflows.csv",
                 "experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv",
                 "dataset/rag/rag_corpus_2000.csv"):
        rows = read_rows(path)
        origin = "origin" if "origin" in rows[0] else "id"
        datasets[path] = {
            "count": len(rows),
            "sources": dict(collections.Counter(r[origin].split("::")[0] for r in rows)),
            "fields": list(rows[0]),
        }
    raw_models, configs, stats, paths, discrepancies = {}, {}, {}, {}, []
    for name, config_path in MODEL_CONFIGS.items():
        cfg = load(config_path)
        _, tests, _ = inputs(cfg)
        configs[name] = baseline_model(cfg, tests)
        methods = baseline_results(cfg, tests)
        result_root = ROOT / cfg.get("results_dir", "rag_experiments/results")
        paths[name] = {}
        for label in "ABC":
            path = ROOT / cfg["baselines"][label]
            register(path / ("config.json" if label != "C" and not cfg.get("native_replication")
                             else "configuration.json"))
            if label in "AB" and not cfg.get("native_replication"):
                register(path / "state.sqlite")
                scorefile = (path / "evaluations/raw_semantic_similarity__revised500_continuous_v1.csv"
                             if label == "A" else path / "evaluations/corrected_examples_raw_comparison.json")
                register(scorefile)
                matches = list(path.glob("evaluations/syntactic_validity__*.csv"))
                if len(matches) != 1:
                    raise ValueError(f"Ambiguous diagnostics in {path}")
                diags = diagnostics_csv(matches[0])
                source = {r["workflow_id"]: r for r in sql_rows(path)}
                for wid, row in methods[label].items():
                    row["validation"] = diags[wid]
                    row["user_prompt"] = source[wid]["user_prompt"]
            else:
                f = path / "results.jsonl"
                register(f)
                if cfg.get("native_replication"):
                    f = latest_evaluation(path)
                elif not cfg.get("baseline_c_inline_evaluation"):
                    f = register(path / cfg["baseline_c_evaluation"] / "results.jsonl")
                    register(f.parent / "configuration.json")
                rows = {r["workflow_id"]: r for r in read_rows(f)}
                for wid in methods[label]:
                    methods[label][wid]["user_prompt"] = rows[wid]["user_prompt"]
            paths[name][label] = str(path.relative_to(ROOT))
        for label in "DEF":
            path = result_root / f"{METHODS[label]}_500"
            saved = load(path / "configuration.json")
            for key in ("model_id", "provider", "routing_provider", "temperature", "max_output_tokens", "params"):
                if saved["model"].get(key) != configs[name].get(key):
                    raise ValueError(f"Model configuration mismatch: {name} {label} {key}")
            generation = {r["workflow_id"]: r for r in read_rows(path / "results.jsonl")}
            f = latest_evaluation(path)
            rows = read_rows(f)
            for row in rows:
                if canonical_hash(generation[row["workflow_id"]]) != row["generation_sha256"]:
                    raise ValueError("Stale evaluated generation")
                if row.get("generation_error"):
                    raise ValueError("API failure in main benchmark")
            methods[label] = {r["workflow_id"]: {**convert(r), "user_prompt": r["user_prompt"]}
                              for r in rows}
            paths[name][label] = str(path.relative_to(ROOT))
            summary_path = path / "generation_summary.json"
            if summary_path.exists():
                summary = load(summary_path)
                actual = summarize(methods[label])
                if abs(summary["api_cost_total"] - actual["cost"]) > 1e-8:
                    discrepancies.append(f"{name} {label}: generation summary cost disagrees.")
                actual["wall_seconds_last_invocation"] = summary.get("invocation_wall_seconds")
        ids = {r["workflow_id"] for r in tests}
        for label, rows in methods.items():
            if set(rows) != ids:
                raise ValueError(f"Not paired: {name} {label}")
            for test in tests:
                row = rows[test["workflow_id"]]
                if (row["input"], row["reference"]) != (test["description"], test["reference_sysml"]):
                    raise ValueError("Input/reference mismatch")
                if row["valid"] is not True and (row["object"] != 0 or row["flow"] != 0):
                    raise ValueError("Invalid/unresolved output not scored zero")
        if name == "Gemma 4":
            original_gemma_b = summarize(methods["B"])
            recovery = recovery_results(cfg, methods["B"])
            if recovery is None:
                raise ValueError("Gemma 4 few-shot recovery evidence is missing")
            recovery_path = ROOT / cfg["few_shot_recovery_dir"]
            register(recovery_path / "results.jsonl")
            register(recovery_path / "configuration.json")
            for row in read_rows(latest_evaluation(recovery_path)):
                wid = row["workflow_id"]
                corrected = {**convert(row), "user_prompt": row["user_prompt"]}
                corrected["cost"] += methods["B"][wid]["cost"]
                methods["B"][wid] = corrected
            corrected_summary = summarize(methods["B"])
            for key, value in recovery["combined_500"].items():
                if corrected_summary[key] != value:
                    raise ValueError(f"Corrected Gemma 4 B recovery mismatch: {key}")
            if corrected_summary["timeouts"] or corrected_summary["truncated"]:
                raise ValueError("Corrected Gemma 4 B still has unresolved or token-limited outputs")
            if not math.isclose(corrected_summary["cost"],
                                original_gemma_b["cost"] + recovery["additional_generation_cost"],
                                abs_tol=1e-8):
                raise ValueError("Corrected Gemma 4 B cost omits or double-counts retries")
        raw_models[name] = methods
        stats[name] = {}
        strongest = max("DEF", key=lambda label: summarize(methods[label])["flow_overall"])
        for left, right in [("B", "C"), ("C", "D"), ("D", "E"), ("E", "F"),
                            ("B", "F"), ("B", strongest)]:
            key = f"{left}->{right}"
            if any(r["valid"] is None for r in [*methods[left].values(), *methods[right].values()]):
                stats[name][key] = {"unavailable": "Unresolved parser validity; original analysis withholds pair"}
            else:
                stats[name][key] = paired_comparison(methods[left], methods[right],
                                                     seed=42, samples=10000)
        for file in ("advanced_rag_comparison.md", "advanced_rag_comparison.json"):
            report_path = result_root / file
            if report_path.exists():
                register(report_path)
                if file.endswith(".json"):
                    reported = load(report_path).get("aggregates", {})
                    for label in "ABCDEF":
                        if label not in reported:
                            discrepancies.append(f"{name}: saved report missing completed {label}.")
                        elif abs(reported[label]["flow_overall"] -
                                 summarize(methods[label])["flow_overall"]) > 1e-8:
                            discrepancies.append(f"{name} {label}: outdated saved report score.")
        cfg = load(config_path)
        if cfg.get("native_replication"):
            for label in "ABCDEF":
                path = Path(paths[name][label])
                plan = ROOT / path / "frozen_tasks.json"
                if plan.exists():
                    register(plan)
        if name == "DeepSeek":
            tests_saved = tests
    # Audit cross-model prompts, not just workflow identities.
    prompt_differences = []
    for name, methods in raw_models.items():
        for label in "ABCDEF":
            diffs = sum((r["system"], r["user_prompt"]) != (
                raw_models["DeepSeek"][label][wid]["system"],
                raw_models["DeepSeek"][label][wid]["user_prompt"])
                        for wid, r in methods[label].items())
            if diffs:
                prompt_differences.append({"model": name, "method": label, "different_prompts": diffs})
    gold_categories = {r["workflow_id"]: structure_categories(r["reference_sysml"]) for r in tests_saved}
    corpus_rows = read_rows("dataset/rag/rag_corpus_2000.csv")
    corpus_shapes = [structure_categories(r["sysml"]) for r in corpus_rows]
    import numpy as np
    sizes = np.array([meta["actions"] for _, meta in corpus_shapes])
    corpus_metadata = {
        "unique_ids": len({r["id"] for r in corpus_rows}),
        "unique_whitespace_normalized_descriptions": len({
            " ".join(r["description"].split()).casefold() for r in corpus_rows}),
        "unique_whitespace_normalized_sysml": len({
            " ".join(r["sysml"].split()).casefold() for r in corpus_rows}),
        "categories": dict(collections.Counter(r["category"] for r in corpus_rows)),
        "structures": dict(collections.Counter(c for cats, _ in corpus_shapes for c in cats)),
        "action_count": {"min": int(sizes.min()), "median": float(np.median(sizes)),
                         "p90": float(np.quantile(sizes, .9)), "max": int(sizes.max())},
        "description_chars": {"median": float(np.median([len(r["description"]) for r in corpus_rows])),
                              "max": max(len(r["description"]) for r in corpus_rows)},
    }
    audit = load("experiments/rag_retrieval/data/test_random_500_no_rag_overlap.audit.json")
    audit_files = list((ROOT / "rag_experiments/cache").glob("corpus_validation_*.jsonl"))
    corpus_audits = []
    for f in audit_files:
        register(f)
        rows = [json.loads(s) for s in f.read_text().splitlines() if s.strip()]
        corpus_audits.append({"path": str(f.relative_to(ROOT)), "count": len(rows),
                             "valid": sum(r["valid"] is True for r in rows)})
    usage_files = list((ROOT / "rag_experiments/cache").glob("*/usage.jsonl"))
    embedding = {"total_cost": 0.0, "tokens": 0, "requests": 0, "attempts": 0,
                 "corpus_cost": 0.0, "query_cost": 0.0, "corpus_tokens": 0, "query_tokens": 0}
    query_hashes = {canonical_hash({"text": r["description"], "embedding_model":
                   "openai/text-embedding-3-small", "embedding_dimensions": 1536})
                    for r in tests}
    embedding["corpus_requests"] = embedding["query_requests"] = 0
    recorded_query_hashes = set()
    corpus_hashes = {canonical_hash({"text": r["description"], "embedding_model":
                    "openai/text-embedding-3-small", "embedding_dimensions": 1536})
                     for r in corpus_rows}
    for f in usage_files:
        register(f)
        rows = [json.loads(s) for s in f.read_text().splitlines() if s.strip()]
        for row in rows:
            cost = row.get("reported_cost")
            if cost is None:
                cost = row["estimated_cost"]
            tokens = row["usage"].get("prompt_tokens", row["usage"].get("total_tokens"))
            hashes = set(row["text_hashes"])
            if hashes <= corpus_hashes:
                kind = "corpus"
            elif not hashes & corpus_hashes:
                if not hashes <= query_hashes:
                    raise ValueError("Embedding ledger includes queries outside the paired evaluation set")
                kind = "query"
                recorded_query_hashes.update(hashes)
            else:
                raise ValueError("Mixed embedding batch cannot attribute cost precisely")
            embedding[f"{kind}_cost"] += cost
            embedding[f"{kind}_tokens"] += tokens
            embedding[f"{kind}_requests"] += 1
            embedding["total_cost"] += cost
            embedding["tokens"] += tokens
            embedding["requests"] += 1
            embedding["attempts"] += row["attempts"]
    if recorded_query_hashes != query_hashes:
        raise ValueError("Embedding ledger does not cover every unique paired query")
    embedding["unique_evaluation_queries"] = len(query_hashes)
    historical = {}
    for f in ("finetuning/results/comparison.json", "finetuning/results/training_summary.json",
              "finetuning/results/base_rag_k2/summary.json", "finetuning/config.yaml"):
        if (ROOT / f).exists():
            historical[f] = load(f) if f.endswith(".json") else register(f).read_text()
    historical["enrichment_benchmarks"] = {
        p.parent.name: load(p) for p in (ROOT / "benchmark_results").glob("*/summary.json")}
    local_rows = read_rows("local_ollama_throughput.csv")
    historical["local_throughput"] = {
        "calls": len(local_rows), "workflow_ids": len({r["sample_id"] for r in local_rows}),
        "output_tokens_per_generation_second": sum(int(r["output_tokens"]) for r in local_rows) /
                                              sum(float(r["generation_seconds"]) for r in local_rows),
        "input_tokens_per_prompt_eval_second": sum(int(r["prompt_tokens"]) for r in local_rows) /
                                             sum(float(r["prompt_eval_seconds"]) for r in local_rows),
    }
    historical["embedding_diagnostic"] = load("embedding_benchmark_results/summary.json")
    register("scripts/benchmark_local_ollama.py")
    for f in ("README_EXPERIMENTS.md", "experiments/rag_retrieval/README.md",
              "rag_experiments/README.md", "finetuning/README.md",
              "finetuning/results/base_rag_k2/comparison_report.md", "benchmark_results/outputs_comparison.md",
              "scripts/build_dataset.py", "prompts/few_shot_detailed_description.py",
              "configs/models.json", "eval/metrics.py", "eval/semantic_metrics.py",
              "eval/semantic_flow_metrics.py", "eval/matching.py", "eval/graph_utils.py",
              "eval/evaluation_utils.py", "eval/workflow_parser.py", "utils/sysml.py",
              "experiment_runner/evaluators.py", "experiments/rag_retrieval/runner.py",
              "rag_experiments/retrieval.py", "rag_experiments/run_replication.py",
              "rag_experiments/run_experiment.py", "rag_experiments/analysis.py"):
        register(f)
    snapshot = {
        "models": configs, "aggregates": {name: {label: summarize(rows) for label, rows in methods.items()}
                                         for name, methods in raw_models.items()},
        "statistics": stats, "paths": paths, "datasets": datasets, "corpus": corpus_metadata,
        "categories": {c: {name: {label: aggregate([r for wid, r in rows.items()
                                                   if c in gold_categories[wid][0]])
                                 for label, rows in methods.items()}
                          for name, methods in raw_models.items()}
                       for c in sorted({c for cats, _ in gold_categories.values() for c in cats})},
        "embedding": embedding, "leakage_audit": audit, "corpus_audits": corpus_audits,
        "recovery": recovery, "original_gemma_b": original_gemma_b,
        "prompt_differences": prompt_differences,
        "discrepancies": discrepancies, "historical": historical,
    }
    return snapshot, raw_models, gold_categories


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def fmt(value, digits=4):
    return "N/A" if value is None else f"{value:,.{digits}f}"


def table(headers, rows):
    rows = [list(row) for row in rows]

    def quality_metric(label):
        label = str(label).lower()
        return ("delta" not in label and "change" not in label and
                (label in {"object", "action", "flow", "valid", "valid / 500"} or
                 "validity" in label or
                 label.startswith(("object overall", "action overall", "flow overall",
                                   "object valid", "action valid", "flow valid",
                                   "object similarity", "action similarity", "flow similarity"))))

    def emphasize_best(positions):
        values = []
        for i, j in positions:
            text = str(rows[i][j]).replace(",", "").rstrip("%")
            try:
                values.append((float(text), i, j))
            except ValueError:
                continue
        if values:
            best = max(value for value, _, _ in values)
            for value, i, j in values:
                if value == best:
                    rows[i][j] = f"**{rows[i][j]}**"

    if headers[0] in {"Metric", "Outcome"}:
        for i, row in enumerate(rows):
            if quality_metric(row[0]):
                emphasize_best([(i, j) for j in range(1, len(row))])
    else:
        grouping = [headers.index(h) for h in ("Model", "Stratum") if h in headers]
        groups = collections.defaultdict(list)
        for i, row in enumerate(rows):
            groups[tuple(row[j] for j in grouping)].append(i)
        for j, header in enumerate(headers):
            if quality_metric(header):
                for indices in groups.values():
                    emphasize_best([(i, j) for i in indices])

    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")
    return "\n".join(
        ["| " + " | ".join(map(cell, headers)) + " |",
         "|" + "|".join("---" for _ in headers) + "|"] +
        ["| " + " | ".join(cell(c) for c in row) + " |" for row in rows]) + "\n"


def link(path, title=None):
    return f"[{title or path}]({str(path).replace(' ', '%20')})"


def error_inventory(models):
    patterns = {
        "Grammar/token syntax": r"no viable alternative|mismatched input|extraneous input|missing EOF|unexpected.*EOF",
        "Unresolved reference": r"couldn't resolve reference|unresolved reference",
        "Unresolved Boolean type": r"couldn't resolve reference to Type 'Boolean'",
        "Typing/feature constraint": r"must be typed|must be a valid feature",
        "Unresolved description feature": r"couldn't resolve reference to Feature 'description'",
        "Unresolved result/condition/agent": r"couldn't resolve reference to (?:Element|Feature) '(?:result|condition|solutionAgent)'",
    }
    counts, detailed = {}, {}
    for name, methods in models.items():
        counts[name], detailed[name] = {}, {}
        for label, rows in methods.items():
            flags = collections.Counter()
            messages = collections.Counter()
            warned = 0
            diagnosed = 0
            for row in rows.values():
                validation = row.get("validation") or {}
                errors = validation.get("raw_errors", validation.get("errors", []))
                warnings = validation.get("raw_warnings", validation.get("warnings", []))
                if warnings and row["valid"] is True:
                    warned += 1
                if row["valid"] is not False:
                    continue
                if errors:
                    diagnosed += 1
                text = "\n".join(errors)
                for category, pattern in patterns.items():
                    if re.search(pattern, text, re.I):
                        flags[category] += 1
                for error in errors:
                    messages[re.sub(r"\(\d+\.sysml.*", "", error).strip()] += 1
            counts[name][label] = {**{k: flags[k] for k in patterns},
                                   "invalid_with_diagnostics": diagnosed, "valid_with_warnings": warned}
            detailed[name][label] = messages.most_common(20)
    return counts, detailed


def select_cases(models, categories):
    cases = []
    # Six requested directions, selected on DeepSeek to avoid timeout ambiguity.
    for left, right, direction in [("B", "C", -1), ("B", "C", 1), ("C", "E", 1),
                                    ("C", "E", -1), ("E", "F", 1), ("E", "F", -1)]:
        methods = models["DeepSeek"]
        ids = sorted(methods[left])
        wid = max(ids, key=lambda i: direction * (methods[right][i]["flow"] - methods[left][i]["flow"]))
        cases.append({"model": "DeepSeek", "workflow_id": wid, "comparison": f"{left}->{right}",
                      "structure": categories[wid][0], "left": methods[left][wid],
                      "right": methods[right][wid]})
    for name in ("Gemma 4", "Nemotron", "Qwen", "Gemma 3 12B"):
        methods = models[name]
        wid = min(sorted(methods["E"]), key=lambda i: methods["F"][i]["flow"] - methods["E"][i]["flow"])
        cases.append({"model": name, "workflow_id": wid, "comparison": "E->F",
                      "structure": categories[wid][0], "left": methods["E"][wid],
                      "right": methods["F"][wid]})
    return cases


def figure(path, groups, caption):
    """Small deterministic SVG bars, no external plotting dependency."""
    from html import escape
    width, height = 940, 65 + 38 * len(groups)
    maximum = max(value for _, value in groups)
    elements = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                f'viewBox="0 0 {width} {height}" role="img">',
                f"<title>{escape(caption)}</title>",
                '<rect width="100%" height="100%" fill="white"/>',
                f'<text x="15" y="25" font-family="sans-serif" font-size="17">{escape(caption)}</text>']
    colors = ("#4169a1", "#20805c", "#ad6530", "#78529e")
    for i, (label, value) in enumerate(groups):
        y = 48 + i * 38
        bar = 470 * value / maximum
        elements += [f'<text x="15" y="{y+16}" font-family="sans-serif" font-size="13">{escape(label)}</text>',
                     f'<rect x="330" y="{y}" width="{bar:.2f}" height="22" fill="{colors[i%4]}"/>',
                     f'<text x="{340+bar:.2f}" y="{y+16}" font-family="sans-serif" font-size="13">{value:.4f}</text>']
    elements.append("</svg>")
    path.write_text("\n".join(elements) + "\n", encoding="utf-8")


def render(snapshot, models, categories):
    a = snapshot["aggregates"]
    names = list(models)
    blocks = []

    def add(text):
        blocks.append(text.strip() + "\n")

    def metric_table(label):
        specs = [
            ("Syntactic validity (%)", "valid_percent", 1), ("Valid / 500", "valid_count", 0),
            ("Object Similarity - valid only", "object_valid_only", 4),
            ("Flow Similarity - valid only", "flow_valid_only", 4),
            ("Object Similarity - overall", "object_overall", 4),
            ("Flow Similarity - overall", "flow_overall", 4),
            ("Average input tokens", "avg_input_tokens", 1),
            ("Average output tokens", "avg_output_tokens", 1),
            ("Generation latency (s)", "avg_generation_seconds", 3),
            ("Generation API cost, 500 ($)", "cost", 6),
            ("Cost/workflow ($)", None, 7),
            ("Token-limit outputs", "truncated", 0), ("Parser timeouts", "timeouts", 0)]
        return table(["Metric"] + names,
                     [[title] + [fmt(a[n][label]["cost"] / 500 if key is None else a[n][label][key], digits)
                                  for n in names]
                      for title, key, digits in specs])

    cheapest = min(((a[n][l]["cost"], n, l) for n in names for l in "ABCDEF"))
    add(f"""# SysML v2 Generation Benchmark Report — 500-workflow evaluation

**Evidence snapshot:** completed saved experimental runs; generated deterministically from
read-only artifacts by {link('report_support/build_benchmark_report.py')}.
**Scope:** six remote LLMs, six generation methods, 500 paired workflow IDs per cell;
36 evaluated configurations / 18,000 primary recorded generations.
Gemma 4 B includes its 30 corrected higher-budget retry outputs; original outcomes are
retained in the recovery audit. Older pilots remain separate.

## Table of contents

1. [Executive summary](#1-executive-summary)
2. [Research context and objectives](#2-research-context-and-objectives)
3. [Dataset and evidence audit](#3-dataset-and-evidence-audit)
4. [Evaluated language models](#4-evaluated-language-models)
5. [Generation and retrieval methods](#5-generation-and-retrieval-methods)
6. [RAG corpus and contamination controls](#6-rag-corpus-and-contamination-controls)
7. [Evaluation methodology](#7-evaluation-methodology)
8. [Six-model matched-method comparison](#8-six-model-matched-method-comparison)
9. [Complete six-method results](#9-complete-six-method-results)
10. [Paired statistical analysis](#10-paired-statistical-analysis)
11. [Performance by reference structure](#11-performance-by-reference-structure)
12. [Error analysis and recovery](#12-error-analysis-and-recovery)
13. [Qualitative retrieval cases](#13-qualitative-retrieval-cases)
14. [Resources and scaling to 74000 workflows](#14-resources-and-scaling-to-74000-workflows)
15. [Comparative interpretation](#15-comparative-interpretation)
16. [Historical fine-tuning context](#16-historical-fine-tuning-context)
17. [Threats to validity](#17-threats-to-validity)
18. [Reproducibility and artifact inventory](#18-reproducibility-and-artifact-inventory)
19. [Conclusions](#19-conclusions)

## 1. Executive summary

This study benchmarks the generation of SysML v2 collaboration workflows from
natural-language descriptions. It examines the reconstruction of actions, agents,
decision guards, sequential ordering, parallel execution and synchronization in SysML v2.

We evaluated **Gemma 4, DeepSeek, NVIDIA Nemotron, Qwen, Gemma 3 12B and Ministral 3 14B**
using six methods:
zero-shot, fixed few-shot with two demonstrations, Dense RAG (MiniLM), Dense RAG (OpenAI),
Hybrid RAG, and Hybrid RAG + reranking.
Each configuration was evaluated on the same 500 workflow identifiers, with matched
per-method prompts and reference workflows.

Evaluation covers syntactic validity, continuous Object Similarity and semantic-aware
Flow Similarity, alongside generation latency, token usage and recorded API expenditure.
The report documents the dataset and retrieval corpus, experimental configurations,
paired statistical analyses, performance by workflow structure, parser errors and
qualitative retrieval cases. It also provides resource extrapolations for approximately
74,000 workflows and presents earlier fine-tuning experiments as separate historical context.
The purpose is to characterize model and retrieval-method behavior and their tradeoffs,
not to select a single model or generation strategy.

## 2. Research context and objectives

Natural-language-to-SysML generation requires consistent, typed declarations and graph
reconstruction, not simply plausible code. An output must distinguish type definitions
from agent instances; name every action occurrence consistently; attach agent assignments
and descriptions; declare scalar outputs used by guards; preserve sequential successions,
mutually exclusive branches, nested parallel branches, joins and termination paths.
Different syntax-valid implementations may realize equivalent behavior, while a missing
guard can silently alter collaboration semantics.

Research questions:

1. To what extent can LLMs generate syntactically valid and semantically faithful SysML v2 workflows from natural-language descriptions?
2. How does the use of in-context examples affect the syntactic validity and semantic fidelity of generated workflows across different LLMs?
3. How do different retrieval strategies influence the quality and efficiency of SysML v2 workflow generation?

This is a single-run comparative study, not a demonstration that any strategy solves
semantic correctness or that statistical associations establish the cause of every gain.

## 3. Dataset and evidence audit

### 3.1 Dataset origins and formats

The consolidated dataset contains `origin`, `user_prompt`, `sysml_model`, and
`detailed_description`. `origin` preserves source lineage; the generation input in this
benchmark is `detailed_description`, not `user_prompt`; `sysml_model` is the gold reference.
The build script combines enriched SAP-SAM, WorFBench and SOPBench rows, retaining nonempty
descriptions and references: {link('scripts/build_dataset.py')}. These are enriched/generated
reference artifacts, not necessarily independently certified human gold models.
WorFBench includes tool/task and procedural subdatasets; SAP-SAM provides process-derived
workflows; SOPBench contributes procedure workflows. Origin labels establish membership,
not full external dataset provenance or original license/quality verification.
""")
    data_paths = list(snapshot["datasets"])
    add(table(["Source", "Full saved dataset", "Revised evaluation", "RAG corpus"],
              [[source] + [snapshot["datasets"][p]["sources"].get(source, 0) for p in data_paths]
               for source in ("sapsam", "worfbench", "sopbench")] +
              [["Total"] + [snapshot["datasets"][p]["count"] for p in data_paths]]))
    add(f"""The full CSV has **74,596 rows**, not exactly 74,000. Resource projections below
deliberately use the requested 74,000 target; multiply by 74,596/74,000 for all current rows.
Files: {', '.join(link(p) for p in data_paths)}.

### 3.2 Structural composition

Reference-only strata are computed by the existing {link('rag_experiments/analysis.py')};
they are never used to rank query examples. Presence of a join alone is labeled synchronization,
even when it functions as a terminal join rather than substantive parallel synchronization.
Categories overlap; counts must not be summed as mutually exclusive partitions.
""")
    add(table(["Stratum", "Reference workflows", "Operational definition"],
              [[c, snapshot["categories"][c]["DeepSeek"]["A"]["count"], definition]
               for c, definition in [
                   ("sequential", "No recognized decision, fork or join"),
                   ("decisions", "At least one recognized decide node"),
                   ("parallel", "At least one fork"),
                   ("synchronization", "At least one join"),
                   ("decisions_and_parallelism", "At least one decision and fork"),
                   ("nested_control_flow", "Inner branching node dominated by outer branch before its immediate postdominator"),
               ]]))
    add(f"""Full dataset source sampling is imbalanced; only three SOPBench cases are in the evaluation
set, so SOPBench-specific conclusions would be especially weak.

## 4. Evaluated language models

All primary comparisons are remote OpenRouter calls with an explicitly selected provider
route and no fallback substitution. The existing client sets provider routing with
`allow_fallbacks=False`. Models use temperature 0, but this does not guarantee deterministic
server inference. The same system/user prompts are sent in separate roles.
Unversioned model endpoints do not certify immutable backend revisions.
""")
    contexts = {"Gemma 4": 262144, "DeepSeek": 1048576, "Nemotron": 262144,
                "Qwen": 262144}
    add(table(["Model", "Exact API identifier", "Route", "Temperature", "Output limit",
               "Reasoning parameters", "Recorded context budget"],
              [[n, f"`{snapshot['models'][n]['model_id']}`",
                snapshot["models"][n]["routing_provider"], 0,
                snapshot["models"][n]["max_output_tokens"],
                "effort=none" if snapshot["models"][n].get("params") else "No extra reasoning parameter",
                f"{contexts[n]:,}" if n in contexts else "Not recorded"] for n in names]))
    add("""Context values are recorded experiment budgets, not empirical context-limit tests.
The DeepSeek output limit is 32,768 while the other primary models use 16,384. Each model's
budget is fixed across A-F, but cross-model budget equivalence is not exact. No primary
advanced output reaches those caps. Gemma 4 B's 30 original token-limited outputs were
replaced by corrected 32,768-token retries; no final B output reaches the cap.
Qwen's selected provider catalog tag is `siliconflow/fp8`; the request route is `siliconflow`.
Weight precision/version is not comprehensively recorded for the other providers.
Concurrency 20 was requested for remote benchmarks, but saved default model registry fields
may still say 4. In particular Gemma dense was interrupted and resumed with greater concurrency;
the default registry is not evidence that every historical invocation used the same concurrency.
""")
    for index, n in enumerate(names, 1):
        m = snapshot["models"][n]
        s = a[n]["C"]
        add(f"""### 4.{index} {n}

`{m['model_id']}` is the benchmarked variant on `{m['routing_provider']}` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
{s['valid_count']}/500 parser-valid, {s['invalid']} parser-invalid and {s['timeouts']} unresolved;
Action/Flow valid-only {s['object_valid_only']:.4f}/{s['flow_valid_only']:.4f};
overall {s['object_overall']:.4f}/{s['flow_overall']:.4f}.
Mean API tokens are {s['avg_input_tokens']:.1f} input and {s['avg_output_tokens']:.1f} output;
mean generation latency is {s['avg_generation_seconds']:.3f} s and recorded charge ${s['cost']:.6f}.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: {link(snapshot['paths'][n]['C'])}.
""")
    add("""## 5. Generation and retrieval methods

All four RAG methods supply **two retrieved examples** to the generator. They differ in
**how those examples are selected**, not in how many examples are provided.
The same names are used for shared stages throughout this report:

- **Dense retrieval:** semantic similarity search using description embeddings.
  Dense RAG (MiniLM) and Dense RAG (OpenAI) use this stage with different embedding models.
- **Hybrid retrieval:** Dense retrieval using OpenAI embeddings + BM25 keyword search +
  Reciprocal Rank Fusion. This is the shared retrieval stage in E and F.
- **Reranking:** cross-encoder rescoring of the Hybrid retrieval shortlist, added only in F.

**Dense RAG (MiniLM)** names method C and **Dense RAG (OpenAI)** names method D.
**Dense retrieval** names their shared operation.

### A. Zero-shot

The model receives the workflow description and instructions for generating SysML v2,
without example workflows. This provides the baseline for comparison with methods that
supply demonstrations.

### B. Fixed few-shot

The model receives two predefined natural-language/SysML example pairs alongside the target
description. These illustrate sequential execution, decisions and parallel control flow.
The same examples are used for every workflow, regardless of its content.

### C. Dense RAG (MiniLM)

This method uses **Dense retrieval with MiniLM embeddings**. MiniLM represents workflow descriptions as semantic vectors: descriptions with similar
meaning should have nearby representations, even when they use different words. The two
examples with the highest cosine similarity to the target description are supplied.
This method uses **semantic similarity only**, with no separate keyword search or reranking.

### D. Dense RAG (OpenAI)

This method uses **Dense retrieval with OpenAI embeddings**. It follows the
**same retrieval procedure as Dense RAG (MiniLM)**, but replaces MiniLM
with OpenAI's text-embedding-3-small to represent descriptions. The two examples with the
highest cosine similarity are supplied. Thus **C versus D isolates the embedding-model
change in example selection**; it does not add keyword search or a second ranking stage.

### E. Hybrid RAG

This method uses **Hybrid retrieval**: D's Dense retrieval with OpenAI embeddings,
BM25 keyword search and Reciprocal Rank Fusion. Dense retrieval
can find paraphrases; BM25 favors shared terms, such as a specific business operation.
Each retrieves 20 candidates, and Reciprocal Rank Fusion combines their ranked lists.
The two best examples in the combined ranking are supplied, without further relevance scoring.
Unlike D, an example can therefore be selected because of its keyword rank as well as its
semantic rank.

### F. Hybrid RAG + reranking

This method starts with **the same Hybrid retrieval stage as E**.
Instead of immediately taking the top two, it passes the best 20 fused candidates to a
cross-encoder, which reads each target/candidate description pair together and assigns a
new relevance score. The top two by this new score become the demonstrations, so they may
differ from E's choices. The reranker assesses general passage relevance, not workflow
structure, and is not guaranteed to improve generation.
""")
    add(table(["Method", "How examples are selected", "Change from preceding method", "Examples supplied"],
              [["A: Zero-shot", "No examples", "Baseline", 0],
               ["B: Fixed few-shot", "Same predefined pair for every target", "Adds fixed demonstrations", 2],
               ["C: Dense RAG (MiniLM)", "Dense retrieval (MiniLM) -> top two", "Replaces fixed pair with target-specific retrieval", 2],
               ["D: Dense RAG (OpenAI)", "Dense retrieval (OpenAI) -> top two", "Changes only the embedding model used for Dense retrieval", 2],
               ["E: Hybrid RAG", "Hybrid retrieval -> top two", "Combines D's Dense retrieval with BM25 and rank fusion", 2],
               ["F: Hybrid RAG + reranking", "Hybrid retrieval -> Reranking -> top two", "Keeps E's Hybrid retrieval and adds Reranking", 2]]))
    add("""## 6. RAG corpus and contamination controls

The corpus has **2,000** rows: **1,000 SAP-SAM + 1,000 WorFBench**, and no SOPBench rows.
Fields are `id`, `category`, `description`, `sysml`. No separate source-origin field exists,
so IDs are the available provenance. The corpus remains unchanged across C-F and all models.
""")
    corpus = snapshot["corpus"]
    add(f"""The additional corpus audit finds {corpus['unique_ids']} unique IDs,
{corpus['unique_whitespace_normalized_descriptions']} distinct whitespace-normalized,
case-folded descriptions and {corpus['unique_whitespace_normalized_sysml']} distinct SysML texts.
This documents current exact/normalized duplication, not proof that all semantically
near-identical examples were removed by the original corpus selection. No separate
standalone manifest was found; saved run corpus metadata and the corpus CSV provide
the reproducible corpus identity.
""")
    add("""
The parser audit validates all 2,000 examples under the persistent-kernel policy and
configured workflow-library environment, not an isolated semantic verification per example.

Three sizes must not be confused: 2,000 knowledge-base examples; up to 40 distinct candidates
from dense20/BM2520; **exactly two full examples in each generation prompt**.
""")
    add(table(["Corpus domain/category", "Examples"],
              sorted(snapshot["corpus"]["categories"].items(), key=lambda x: (-x[1], x[0]))))
    add(table(["Corpus structure (overlapping)", "Examples"],
              sorted(snapshot["corpus"]["structures"].items())))
    sizes = snapshot["corpus"]["action_count"]
    add(f"""Recognized action-count distribution: min {sizes['min']}, median {sizes['median']:.1f},
90th percentile {sizes['p90']:.1f}, max {sizes['max']}. NL descriptions have median
{snapshot['corpus']['description_chars']['median']:.0f} characters and max
{snapshot['corpus']['description_chars']['max']}. These are IR/length measurements, not proof
of behavioral complexity. Domain labels are corpus metadata, distinct from reference
structural strata. Corpus audit: {link(snapshot['corpus_audits'][0]['path'])}.
The overlap tests are conservative string/lexical tests; undocumented derived workflows
and semantic paraphrases may remain. The corpus is not claimed universally leakage-free.

## 7. Evaluation methodology

### 7.1 Syntactic validity

We use a SysML v2 parser to check the syntactic validity of each generated workflow.

### 7.2 Action Similarity

Action Similarity measures semantic correspondence between generated and reference actions,
using embedding similarity and one-to-one matching. Scores range from 0 to 1.

### 7.3 Flow Similarity

Flow Similarity measures agreement in workflow connections and control flow after semantic
action matching, including sequences, decisions, forks and joins. Scores range from 0 to 1.

### 7.4 Overall versus valid-only aggregation

Overall similarity averages all evaluated workflows, assigning zero to invalid or unresolved
outputs. Valid-only similarity averages only parser-valid workflows. Both retain continuous scores.

### 7.5 Latency, tokens and charges

We report generation, retrieval and reranking times where available, input/output token
usage, and recorded API charges. Generation and embedding costs are reported separately.

## 8. Six-model matched-method comparison

### 8.1 Primary common configuration: Dense RAG (MiniLM) (C)

Dense RAG (MiniLM), method C, is the neutral common retrieval baseline, **not** one model's best method
compared against another model's weakest method. All entries are 500 matched workflows.
""")
    add(metric_table("C"))
    add(f"""    On C, Gemma 4 has the highest parser yield (99.0%) and overall Action (0.8701).
Valid-only scores are shown before overall scores because invalid workflows have no meaningful
similarity score and contribute zero only in the overall aggregation.

![MiniLM overall quality](report_support/assets/minilm_quality.svg)

*Figure 1. Overall Object/Flow under Dense RAG (MiniLM); invalid outcomes are zero.*
""")
    for label in "ABDEF":
        add(f"### 8.{2 + 'ABDEF'.index(label)} Matched {LABELS[label]} ({label})\n")
        if label == "B":
            add("""The Gemma 4 column uses the corrected 500-case set after **selective higher-budget
retries of all 30 token-limited outputs**, using a 32,768-token limit instead of 16,384.
These same final outputs are used in every result, statistical and structural table.
Total spending includes original and retry charges. Token and latency averages describe
final outputs only, not cumulative retry effort. This is not an equal-budget comparison.
""")
        add(metric_table(label))
        winner = max(names, key=lambda n: a[n][label]["object_overall"])
        flow_winner = max(names, key=lambda n: a[n][label]["flow_overall"])
        add(f"Within {label}, overall Object leads numerically for **{winner}**, while overall Flow "
            f"leads for **{flow_winner}**. Cross-model differences have not been subjected to "
            "a new confirmatory hypothesis test; these are matched descriptive comparisons.")
    add("""    ## 9. Complete six-method results

All six models have completed A-F results; none is marked pending. These tables complement the
matched-model tables above with the full within-model retrieval progression. Each column has
500 workflows. Timing components reflect saved data; N/A is not replaced by zero.
""")
    metrics = [("Validity (%)", "valid_percent", 1),
                   ("Object valid-only", "object_valid_only", 4),
                   ("Flow valid-only", "flow_valid_only", 4),
                   ("Object overall", "object_overall", 4),
                   ("Flow overall", "flow_overall", 4), ("Input tokens", "avg_input_tokens", 1),
               ("Output tokens", "avg_output_tokens", 1), ("Generation (s)", "avg_generation_seconds", 3),
               ("Retrieval (s)", "avg_retrieval_seconds", 4), ("Query embedding (s)", "avg_query_embedding_seconds", 4),
               ("Reranking (s)", "avg_reranking_seconds", 4), ("Generation API cost ($)", "cost", 6),
               ("Token-limit outputs", "truncated", 0), ("Unresolved timeouts", "timeouts", 0)]
    for name in names:
        add(f"### {name}: A-F")
        add(table(["Metric"] + [
                    "B: Fixed few-shot (after selective retries)" if name == "Gemma 4" and l == "B"
                    else f"{l}: {LABELS[l]}" for l in "ABCDEF"],
                  [[title] + [
                      fmt(a[name][l][key], digits) for l in "ABCDEF"]
                   for title, key, digits in metrics]))
    add("""### 9.1 Numerical changes and timing consistency

Absolute score differences are preferred to "percentage improvement in correctness".
Validity differences are percentage points. Relative Flow change below is explicitly the
ratio of two numeric metric means, not a fraction of workflows repaired.
Gemma 4 B deltas use the corrected outputs, consistently with all comparison tables.
""")
    improvement_rows = []
    for n in names:
        for left, right in [("A", "B"), ("B", "C"), ("C", "D"), ("D", "E"), ("E", "F"), ("A", "F"), ("B", "F")]:
            x, y = a[n][left], a[n][right]
            improvement_rows.append([n, f"{left}->{right}",
                                     fmt(y["valid_percent"]-x["valid_percent"], 1),
                                     fmt(y["object_overall"]-x["object_overall"]),
                                     fmt(y["flow_overall"]-x["flow_overall"]),
                                     fmt(100*(y["flow_overall"]/x["flow_overall"]-1), 1)])
    add(table(["Model", "Comparison", "Validity delta (pp)", "Object delta", "Flow delta",
               "Relative Flow metric change (%)"], improvement_rows))
    add("""DeepSeek's larger dense query-embedding time reflects uncached query API calls;
Gemma reused that cache. Hybrid/F query embeddings are cache reads. Nemotron/Qwen's existing
reports label generation-only sums "end-to-end" after turning missing timing into zero.
This report preserves **unmeasured retrieval components as N/A** and labels that subtotal
generation-only; it is not online end-to-end retrieval latency. The report also does not
force wall times to equal summed request latencies divided by concurrency.

Gemma 4 B uses the corrected higher-budget outputs throughout. Original outcomes remain
in Section 12.2; recorded costs include both original and retry requests. Tokens and
generation latency describe the final outputs, not cumulative retry effort. Selective
recovery does not establish equal-budget superiority.

## 10. Paired statistical analysis

The existing analysis computes right-minus-left per-workflow differences, then a percentile
paired bootstrap of the mean with **10,000 draws, seed 42**, keeping cases paired.
95% intervals excluding zero support a directional difference under this resampling model,
not causality or universal generalization. McNemar uses the exact two-sided binomial test
on discordant valid/invalid pairs. All tests are **exploratory, unadjusted** for multiple
comparisons. Choosing the highest-Flow advanced method on the same test set is post hoc.
""")
    statrows = []
    mcnemar_rows = []
    for n, pairs in snapshot["statistics"].items():
        for pair, result in pairs.items():
            if "unavailable" in result:
                statrows.append([n, pair, "N/A", "N/A", "N/A", "N/A", "Unresolved B validity"])
                mcnemar_rows.append([n, pair, "N/A", "N/A", "N/A"])
                continue
            o, f = result["object"], result["flow"]
            statrows.append([n, pair, fmt(o["mean_difference"]),
                             f"[{fmt(o['ci95'][0])}, {fmt(o['ci95'][1])}]",
                             fmt(f["mean_difference"]), f"[{fmt(f['ci95'][0])}, {fmt(f['ci95'][1])}]",
                             f"Object: {'yes' if o['includes_zero'] else 'no'}; Flow: {'yes' if f['includes_zero'] else 'no'}"])
            test = result["mcnemar_exact"]
            mcnemar_rows.append([n, pair, test["left_valid_right_invalid"],
                                 test["left_invalid_right_valid"], f"{test['p_value']:.6g}"])
    add(table(["Model", "Pair", "Object mean delta", "Object 95% CI",
               "Flow mean delta", "Flow 95% CI", "CI includes zero?"], statrows))
    add(table(["Model", "Pair", "Left valid/right invalid", "Left invalid/right valid",
               "Exact McNemar p"], mcnemar_rows))
    add("""Most **incremental advanced retrieval comparisons C->D, D->E, E->F include zero**.
The tables above identify individual exceptions; they do not establish a consistent advantage
for stronger embeddings, hybrid fusion or reranking across all models.
Nemotron/Qwen/Gemma 3 12B B->C changes are much larger and their reported intervals exclude zero;
the poor fixed demonstrations remain a plausible model-specific explanation, not an isolated
causal proof. DeepSeek B->C Flow barely excludes zero; multiplicity makes this marginal.
DeepSeek B->F intervals exclude zero, but F was also selected post hoc as its strongest
advanced method. Gemma 4 B comparisons use the corrected 500-workflow set, with no unresolved
validity outcomes. Its selectively increased output budget remains a comparison limitation.
""")
    add("""## 11. Performance by reference structure

Definitions and denominators are identical for all models. Delta columns subtract the
**fixed few-shot B** for that model. Strata overlap. The 14 combined and
11 nested cases are particularly small; point differences there should not be interpreted
as reliable subgroup effects. A join-presence stratum is not a complete semantic
synchronization classification.
""")
    for n in names:
        add(f"### {n}: overlapping structure strata")
        category_rows = []
        for c, grouped in snapshot["categories"].items():
            values = grouped[n]
            for l in "ABCDEF":
                v, b = values[l], values["B"]
                category_rows.append([c, l, v["count"], fmt(v["valid_percent"], 1),
                                      fmt(v["object_valid_only"]), fmt(v["flow_valid_only"]),
                                      fmt(v["object_overall"]), fmt(v["flow_overall"]),
                                      fmt(v["object_overall"]-b["object_overall"]),
                                      fmt(v["flow_overall"]-b["flow_overall"])])
        add(table(["Stratum", "Method", "N", "Validity (%)",
                   "Object valid-only", "Flow valid-only", "Object overall", "Flow overall",
                   "Object delta vs B", "Flow delta vs B"], category_rows))
    add("""Sequential workflows dominate the sample and can benefit from demonstration syntax
without requiring complex control reconstruction. Decisions and combined/nested structures
show larger failures for several configurations. Advanced retrieval sometimes improves
parallel Flow numerically, but reranking can lose parser yield and therefore overall scores.
The category tables are descriptive and post hoc, not adjusted interaction tests.
To test "RAG helps complexity more", a prospectively stratified holdout with sufficient
combined/nested cases is necessary.

## 12. Error analysis and recovery

### 12.1 Parser diagnostics

The following counts are **workflows** with at least one matching saved raw error message,
not error-line totals. Classes are explicit regex groupings in the report-support script;
they overlap. No taxonomy claims to identify all semantic faults or to infer an omitted
`specializes` solely from a generic typing message.
""")
    diagnostic_models = models
    errors, messages = error_inventory(diagnostic_models)
    write_json(SUPPORT / "parser_error_inventory.json", {"counts": errors, "top_messages": messages})
    error_rows = []
    for n in names:
        for l in "ABCDEF":
            flags = errors[n][l]
            rows = diagnostic_models[n][l].values()
            invalid = sum(row["valid"] is False for row in rows)
            unknown = sum(row["valid"] is None for row in diagnostic_models[n][l].values())
            error_rows.append([n, l, invalid, unknown,
                               flags["Grammar/token syntax"], flags["Unresolved reference"],
                               flags["Unresolved Boolean type"], flags["Typing/feature constraint"],
                               flags["Unresolved description feature"], flags["Unresolved result/condition/agent"]])
    add(table(["Model", "Method", "Confirmed invalid", "Unknown", "Grammar",
               "Unresolved ref.", "Boolean type", "Typing/feature", "Description feature",
               "Result/condition/agent ref."], error_rows))
    add("""Gemma B includes the selective higher-budget retry results, consistent with Section 9;
its original parser timeouts are not counted as remaining unknown outcomes.
""")
    add("""Nemotron and Qwen commonly emit unresolved `Boolean`, `result` or `description` references,
typing/feature constraints, and grammar errors at `then`, `first`, `if` or `else`.
Unresolved Boolean often indicates a missing scalar import, not necessarily a missing output;
full code inspection is required. Invalid `agent ...` declarations, undeclared instances,
type/instance collisions, nonstandard forks/joins and missing outputs are distinguishable
in representative outputs, but their causal subtype counts are not inferred from all
generic parser messages. Disconnected actions can be parser-valid and are a flow/IR issue,
not counted as grammar failure. Warnings on valid workflows are retained and nonfatal.
Full diagnostic grouping: [parser_error_inventory.json](report_support/parser_error_inventory.json).

### 12.2 Gemma fixed few-shot recovery
""")
    r = snapshot["recovery"]
    add(table(["Outcome", "Original B", "B with selective higher-budget recovery"],
              [[title, fmt(snapshot["original_gemma_b"][key], digits), fmt(r["combined_500"][key], digits)]
               for title, key, digits in [("Validity (%)", "valid_percent", 1),
                                          ("Object valid-only", "object_valid_only", 4),
                                          ("Flow valid-only", "flow_valid_only", 4),
                                          ("Object overall", "object_overall", 4),
                                          ("Flow overall", "flow_overall", 4)]] +
              [["Token-limit outcomes", 30, r["retry_token_limit_outputs"]],
               ["Unresolved parser timeouts", 25, r["remaining_timeouts"]],
               ["Total incurred generation cost ($)", fmt(snapshot["original_gemma_b"]["cost"], 6),
                fmt(a["Gemma 4"]["B"]["cost"], 6)]]))
    add(f"""All **30** original `finish_reason=length` outputs were retried, not just the 25
parser timeouts. The output budget increased 16,384->32,768 while exact saved prompts,
temperature and provider were preserved; request timeout also increased to 600 seconds.
{r['retry_only']['valid_count']}/30 retries passed, none hit the new cap, and no unresolved
timeouts remain in the combined500. Additional recorded charge was
${r['additional_generation_cost']:.6f}. The observed success does not prove that more tokens
caused recovery: retries at the same limit were not tested and server generations may vary.

This is **selective retry/higher-budget sensitivity analysis**, not an equal-budget B cell.
Keep both original and recovered results; total cost includes original failed/capped attempts.
The original null endpoint configuration bug failed client initialization before API calls;
it is infrastructure failure, not an LLM output failure.
Artifacts: {link('rag_experiments/results/gemma4_31b_deepinfra/few_shot_token_recovery_32768')}.

## 13. Qualitative retrieval cases

Cases are selected **post hoc by extreme Flow differences**, not representative population
sampling. They show that helpful and harmful retrieval coexist. Full targets, selected NL/code
examples, generated SysML and diagnostics are in
[case_studies.json](report_support/case_studies.json); no oversized warning logs are pasted here.
""")
    cases = select_cases(models, categories)
    write_json(SUPPORT / "case_studies.json", cases)
    for i, case in enumerate(cases, 1):
        left, right = case["left"], case["right"]
        add(f"""### Case {i}: {case['model']} `{case['workflow_id']}` ({case['comparison']})

Reference strata: {', '.join(case['structure']) or 'unclassified'}.
**Target excerpt:** {left['input'][:340].replace(chr(10), ' ')}{"..." if len(left['input']) > 340 else ""}
""")
        add(table(["Side", "Valid", "Object", "Flow", "Selected demonstrations"],
                  [[side, row["valid"], fmt(row["object"]), fmt(row["flow"]),
                    ", ".join(f"`{ex.get('id')}`" for ex in row["examples"])]
                   for side, row in [("Before", left), ("After", right)]]))
        for side, row in [("Before", left), ("After", right)]:
            validation = row.get("validation") or {}
            diag = validation.get("raw_errors", validation.get("errors", []))
            if row["valid"] is False and diag:
                add(f"**{side} diagnostic excerpt:** `{diag[0][:210]}`.")
        code_left = parse_sysml_workflow(left["raw"])
        code_right = parse_sysml_workflow(right["raw"])
        add(f"""Recognized output structure before->after: actions
{len(code_left['actions'])}->{len(code_right['actions'])}, decisions
{len(code_left['decisions'])}->{len(code_right['decisions'])}, forks
{len(code_left['forks'])}->{len(code_right['forks'])}, joins
{len(code_left['joins'])}->{len(code_right['joins'])}.
Observed Flow delta: {right['flow']-left['flow']:+.4f}; Object delta:
{right['object']-left['object']:+.4f}. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.
""")
        excerpts = [line.strip() for line in right["raw"].splitlines()
                    if re.match(r"\s*(first |if |else |decide |fork |join )", line)]
        if excerpts:
            add("After-generation control-flow excerpt (full output in linked JSON):\n\n```sysml\n" +
                "\n".join(excerpts[:6]) + "\n```")
    add("""## 14. Resources and scaling to 74000 workflows

### 14.1 Measured-cost extrapolation

Primary formula: **generation cost74k = recorded cost500 / 500 * 74,000 = cost500 * 148**.
These are linear estimates, not measured 74k bills. Use the same model/provider/method;
do not substitute a cost from another cell. Cache discounts, output lengths, retry rates,
pricing, input distribution and server revision can change. Gemma 4 B includes
original+retry spending throughout these tables.
""")
    costs = []
    tokens = []
    runtimes = []
    budgets = []
    query_cost = snapshot["embedding"]["query_cost"] * 148
    corpus_cost = snapshot["embedding"]["corpus_cost"]
    for n in names:
        for l in "ABCDEF":
            s = a[n][l]
            costs.append([n, l, fmt(s["cost"], 6), 500, fmt(s["cost"]/500, 7), fmt(s["cost"]*148, 2)])
            inp, out = s["avg_input_tokens"]*74000, s["avg_output_tokens"]*74000
            tokens.append([n, l, fmt(inp/1e6, 3), fmt(out/1e6, 3), fmt((inp+out)/1e6, 3)])
            hours = s["avg_generation_seconds"]*74000/3600
            runtimes.append([n, l, fmt(hours, 2), fmt(hours/4, 2), fmt(hours/8, 2),
                             fmt(hours/16, 2), fmt(hours/20, 2)])
            external = query_cost + corpus_cost if l in "DEF" else 0
            budgets.append([n, l, fmt(s["cost"]*148, 2), fmt(external, 4),
                            "0 API; local compute unpriced" if l == "F" else "Not used",
                            fmt(s["cost"]*148+external, 2)])
    add(table(["Model", "Method", "Measured generation ($)", "N", "$/workflow",
               "Generation 74k ($)"], costs))
    add("""![Projected generation spending](report_support/assets/cost_74k.svg)

*Figure 2. Measured-cost extrapolation for Dense RAG (MiniLM), C, and Hybrid RAG, E, excluding embeddings.*

### 14.2 Token estimates

Input74k = average input tokens * 74,000; output74k likewise. Units below are millions
of provider-reported tokens. Prompt examples increase input tokens; capped repetitive
Gemma B's original capped attempts increased incurred consumption; the averages below use
final corrected outputs only. Tokenizer differences mean equal prompt
characters do not imply equal token counts across models.
""")
    add(table(["Model", "Method", "Input tokens (M)", "Output tokens (M)", "Combined (M)"], tokens))
    add("""### 14.3 Runtime and concurrency scenarios

Sequential generation hours = mean request latency * 74,000 / 3,600.
Ideal concurrent hours divide that by 4, 8, 16 or 20. These **idealized service-time**
projections are not guaranteed wall time: coordinator retrieval, API limits, queuing,
network latency, retry/backoff and server saturation are excluded. Syntax/semantic
evaluation requires additional local runtime and can stall; no validated 74k evaluation
throughput projection is available.
""")
    add(table(["Model", "Method", "Sequential h", "Ideal C4 h", "Ideal C8 h",
               "Ideal C16 h", "Ideal C20 h"], runtimes))
    add("""Recorded `invocation_wall_seconds` in resumed DeepSeek/Gemma generation summaries can
refer only to the final invocation, not all earlier work. For example, a finished resumed
F summary contains a short final invocation despite 500 durable records. Nemotron/Qwen
replication does not persist full batch throughput timing. Therefore a comparable full-run
throughput-based 74k projection is **N/A**, rather than treating partial wall times as total.
Local full-model inference is not the six-model experiment; local memory/compute limits
belong to the historical MLX pilot and cannot be extrapolated from remote API latency.
""")
    local = snapshot["historical"]["local_throughput"]
    add(f"""A separate local Ollama enrichment CSV records {local['calls']} calls across
{local['workflow_ids']} workflow IDs: aggregate output tokens / generation seconds =
{local['output_tokens_per_generation_second']:.2f} tokens/s; aggregate input tokens /
prompt-evaluation seconds = {local['input_tokens_per_prompt_eval_second']:.2f} tokens/s.
These are measured token-throughput ratios, not remote SysML generation throughput.
The CSV lacks a recorded model identifier/hardware configuration and is not a complete
60-call batch. Current script settings do not establish its historical backend.
No six-model 74k wall-time projection is derived from it.
Sources: {link('local_ollama_throughput.csv')}, {link('scripts/benchmark_local_ollama.py')}.

### 14.4 Embedding and local retrieval expenditure
""")
    emb = snapshot["embedding"]
    add(table(["Recorded component", "Tokens", "API charge ($)", "Interpretation"],
              [["Corpus description embeddings", emb["corpus_tokens"], fmt(emb["corpus_cost"], 8), "One-time fixed corpus"],
               ["Target-description/query embeddings", emb["query_tokens"], fmt(emb["query_cost"], 8), "Shared benchmark cache"],
               ["Total", emb["tokens"], fmt(emb["total_cost"], 8), f"{emb['requests']} requests / {emb['attempts']} attempts"]]))
    add(f"""This audit attributes each saved usage batch by matching its recorded texts to the corpus and evaluation set,
verifying that the ${emb['total_cost']:.8f} figure includes **both corpus and query** embeddings.
The ledger contains {emb['corpus_requests']} corpus batches and {emb['query_requests']}
query requests covering all {emb['unique_evaluation_queries']} unique revised500 descriptions;
the two duplicate evaluation descriptions reuse vectors. No unrelated queries are
silently included in this projection.
It is not a generation bill and is not charged once per retrieval method or model.
The benchmark queries total {emb['query_tokens']:,} tokens, about
{emb['query_tokens']/500:.3f} tokens per evaluated case. At the recorded $0.02/M-token
embedding rate, another 74k comparable uncached descriptions project to **${query_cost:.6f}**.
This assumes description lengths represent the deployment workload and ignores further
duplicate cache savings. The recorded query spend came from the shared cache, not 74k
actually embedded workflows.

- Existing deployment: corpus and benchmark query vectors are cached; incremental reuse of
  those exact descriptions has no new API charge, not zero CPU/lookup cost.
- New 74k descriptions with fixed cached corpus: query estimate ${query_cost:.6f}.
- Cold deployment of the same 2k corpus plus 74k queries: ${query_cost+corpus_cost:.6f}.
- MiniLM embedding/index and local reranking: zero external API charge; compute/RAM/energy
  prices were not recorded and are **N/A**, not free infrastructure.
- Reused frozen Nemotron/Qwen benchmark retrieval is not an online deployment. Scaling those
  methods assumes running the same retrieval algorithm or preparing frozen examples offline.

Usage source: {link('rag_experiments/cache/40bbdaa1f191d9569556/usage.jsonl')}.
Do not multiply fixed indexing/query embeddings by six models or by D/E/F when shared.

### 14.5 Complete external-API budget estimate

The cold-deployment table adds measured generation extrapolation, fixed corpus embedding
once and a single 74k query pass for D-F. MiniLM has no external embedding fee. Local
compute and parser evaluation costs are excluded because no monetary measurements exist.
Each row is a stand-alone deployment; summing D-F rows would double-count shared retrieval.
""")
    add(table(["Model", "Method", "Generation 74k ($)", "Embedding ($)",
               "Reranking API", "External API total ($)"], budgets))
    recovery_cost = a["Gemma 4"]["B"]["cost"]
    add(table(["Corrected few-shot cost audit", "Original + retry cost ($)", "Cost per evaluated workflow ($)",
               "Generation cost for 74k ($)"],
              [["Gemma fixed few-shot + selective higher-budget retries",
                fmt(recovery_cost, 6), fmt(recovery_cost / 500, 7), fmt(recovery_cost * 148, 2)]]))
    add("""This cost audit repeats the corrected Gemma 4 B cost used above; it is not an additional charge.
The linear projection includes the original 500 requests and 30 additional
requests. It assumes the same token-limit incidence and selective retry policy at scale;
it is not the price of a fresh 500-case run performed entirely at the higher output limit.
""")
    add(f"""No payment fees/taxes are added: the repository's `api_cost` records usage, not payment
processing. Unknown billed failed attempts and future provider price changes cannot be
quantified here. Low/central/high future-spend scenarios are **not assigned arbitrary
multipliers**: the empirically observed configurations provide a ${cheapest[0]*148:.2f} to
${max(s['cost'] for v in a.values() for s in v.values())*148:.2f} measured-generation range,
but not a prediction interval or a spending cap. Retrying every invalid result could add
cost; actual retry success rates are known only for the selective Gemma recovery.

**Illustrative budget comparison:** DeepSeek F generation ${a['DeepSeek']['F']['cost']*148:.2f}
and cold fixed-corpus/query embedding ${query_cost+corpus_cost:.4f}, approximately
${a['DeepSeek']['F']['cost']*148+query_cost+corpus_cost:.2f} external API cost.
DeepSeek C is simpler at ${a['DeepSeek']['C']['cost']*148:.2f} generation without external
embedding charges, essentially the same recorded external-API budget rather than a cheaper
configuration. Local validation and contingency remain separate from these recorded API charges.

## 15. Comparative interpretation
""")
    add(table(["Comparison dimension", "Observed configuration", "Measurement", "Important qualification"],
              [["Highest parser yield", "Gemma 4 D/E", "99.2% valid", "Higher latency/cost than DeepSeek; not highest Flow"],
               ["Highest overall Object", "DeepSeek F", "0.8776", "F vs E interval includes zero"],
               ["Highest overall Flow", "Qwen F", "0.6740", "91.0% valid; 9.711s vs DeepSeek F 2.244s"],
               ["Lowest generation cost", "Ministral 3 14B A", "$0.061371/500", "87.0% valid; Flow 0.5034"],
               ["Lowest generation latency", "DeepSeek B", "1.667s", "Flow 0.6258 below RAG cells"],
               ["DeepSeek retrieval variants", "DeepSeek C/E/F", "High validity, low API cost, fast requests", "Added retrieval complexity is not consistently supported by paired differences"],
               ["Gemma 4 hybrid", "Gemma 4 E", "99.2%; Object 0.8725", "8.430s mean request"],
               ["Gemma 3 12B retrieval variants", "C versus F", "C validity 82.0%; F Flow 0.5783",
                "C has higher overall Action; F has higher overall Flow"],
               ["Nemotron retrieval variants", "Nemotron C/E", "C 2.269s; E Flow 0.6537", "E validity 91.2%; higher cost than DeepSeek"]]))
    add("""### 15.1 Descriptive Pareto analysis

Pareto dimensions here are validity, overall Object, overall Flow (maximize), mean
generation latency and recorded generation charge (minimize). No arbitrary weighted score
is introduced. This is descriptive and ignores statistical uncertainty, local retrieval
cost and provider changes. Dominance in a matched method does not establish universal
model-family dominance.
""")
    pareto_rows = []
    for label in "ABCDEF":
        for n in names:
            s = a[n][label]
            dominators = []
            for other in names:
                if other == n:
                    continue
                t = a[other][label]
                advantages = [t[k] >= s[k] for k in ("valid_percent", "object_overall", "flow_overall")]
                advantages += [t[k] <= s[k] for k in ("avg_generation_seconds", "cost")]
                if all(advantages) and any(t[k] != s[k] for k in (
                        "valid_percent", "object_overall", "flow_overall", "avg_generation_seconds", "cost")):
                    dominators.append(other)
            pareto_rows.append([label, n, ", ".join(dominators) or "None (nondominated within method)"])
    add(table(["Method", "Model", "Descriptive dominators"], pareto_rows))
    add("""### 15.2 Synthesis of research findings

**Measured:** zero-shot can yield high syntax validity for DeepSeek/Gemma 4, but Nemotron
zero-shot is substantially lower. Fixed demonstrations are not uniformly beneficial;
Qwen's original B has only 69.0% validity. RAG C improves overall Object and Flow relative
to B in every model, strongly for Nemotron/Qwen; Gemma 4 B includes corrected outputs. Dense RAG (OpenAI), D, does not consistently beat Dense RAG (MiniLM), C. Hybrid E is the
numerical best overall Object/Flow retrieval setting for Gemma 4/Nemotron, while DeepSeek
F and Qwen F have higher Flow than E. Reranking is therefore **not consistently best**.

Gemma 3 12B has its highest validity in zero-shot A (82.8%), highest overall Action
in Dense RAG (MiniLM), C (0.7051), and highest overall Flow in F (0.5783).
Fixed few-shot B lowers validity to 71.6%; C raises it to 82.0%, with Action and Flow
improvements whose paired intervals exclude zero. Its incremental C->D, D->E and E->F
Action/Flow intervals all include zero. No output reaches the token limit in any of
its six methods. Ministral 3 14B shows a different prompting pattern: fixed few-shot
reduces validity from 87.0% in A to 79.6% in B, while valid-only Action/Flow rise slightly
from 0.8289/0.5787 to 0.8350/0.6084; Dense RAG (MiniLM), C, reaches 88.8% validity and
0.8716/0.6350 valid-only Action/Flow. This illustrates that example effects depend on the
model and method, rather than supporting a uniform benefit from fixed examples.

**Plausible hypotheses:** example syntax consistency and domain/control-flow relevance
may reduce grammar errors and improve reconstruction; text relevance may favor action
meaning without demonstrating useful synchronization. A passage-trained reranker can
prefer lexically relevant but structurally less useful demonstrations. These are hypotheses,
not direct experimental measurements of causes.

These comparisons characterize the recorded benchmark rather than establish a preferred
deployment configuration. Repeated generations, more complex holdouts and expert behavioral
assessment remain outside the scope of the present evidence.

## 16. Historical fine-tuning context

This project also contains an **MLX QLoRA-style Qwen3.5-4B** pilot, separate from remote
Qwen3-30B-A3B-Instruct-2507. The original500 benchmark, short prompt, local quantized weights
and dialect differences prevent pooling it with the current six-model benchmark.
Training used 200 train + 200 validation SAP-SAM examples, balanced by four structural
selection strata, seed42 and exclusion/grouping checks.
""")
    historical = snapshot["historical"]
    comparison = historical["finetuning/results/comparison.json"]
    hist_summary = historical["finetuning/results/base_rag_k2/summary.json"]["summary"]
    add(table(["Historical configuration", "Valid / 500", "Object valid-only", "Flow valid-only",
               "Object overall", "Flow overall"],
              [[title, hist_summary[key]["n_valid"],
                fmt(hist_summary[key]["object_similarity_valid"], 3),
                fmt(hist_summary[key]["flow_similarity_valid"], 3),
                fmt(hist_summary[key]["object_similarity_all"], 3),
                fmt(hist_summary[key]["flow_similarity_all"], 3)]
               for key, title in [
                   ("base", "Short-prompt local base Qwen3.5-4B"),
                   ("rag", "Local base + Dense RAG (MiniLM), top-2"), ("finetuned", "Local fine-tuned Qwen3.5-4B")]]))
    add("""
These rounded historical values are from the saved local comparison report and summaries,
not remote Qwen results. The base failures include invented syntax and truncation; local RAG
improves grammar but can replace decisions with unguarded ordinary Step successions.
""")
    training = historical["finetuning/results/training_summary.json"]
    add(f"""Training completed {training['iterations_completed']} iterations in
{training['training_seconds']/60:.1f} minutes, with {training['trained_tokens']:,} trained tokens,
peak memory {training['peak_memory_gb']:.3f} GB, best validation loss
{training['best_val_loss']:.4f} at iteration {training['best_val_iteration']}, and eight saved checkpoints.
LoRA rank8/alpha16, learning rate1e-4, two epochs, batch1, gradient checkpointing.
The README's pre-run 2.5-3h/~20GB estimate is superseded by this actual 68.0min/23.871GB
training summary. Optimizer moments are not restored on resume, another historical limitation.
API cost for local inference is zero external calls, not zero hardware cost.
Sources: {link('finetuning/README.md')}, {link('finetuning/results/comparison.json')},
{link('finetuning/results/training_summary.json')},
{link('finetuning/results/base_rag_k2/comparison_report.md')}.

### 16.1 Older two-call enrichment benchmarks

`benchmark_results/` contains a separate 20-workflow, two-call description/enrichment
comparison. Its timing and costs do not represent one-call NL-to-SysML generation on
revised500. It is excluded from the primary comparison and 74k generation projections.
""")
    add(table(["Historical enrichment run", "Successful / sampled", "Mean two-call seconds", "Recorded charge ($)", "Source"],
              [[name, f"{data['successful_workflows']}/{data['successful_workflows']+data['failed_workflows']}",
                fmt(data["average_time_per_workflow_seconds"], 3),
                fmt(data["total_cost_usd"], 6), link(f"benchmark_results/{name}/summary.json")]
               for name, data in historical["enrichment_benchmarks"].items()]))
    diagnostic = historical["embedding_diagnostic"]
    add(f"""
### 16.2 Historical semantic-embedding diagnostic

The project also contains a **{diagnostic['n_pairs']}-pair hand-crafted diagnostic** comparing
MiniLM and MPNet semantic action embeddings. It is not a workflow-generation experiment
or a dense/RAG-retriever comparison. Its reference threshold of
{diagnostic['reference_threshold']} belongs to that separate binary diagnostic and is
not applied to the continuous Object/Flow scores in this report.
""")
    add(table(["Diagnostic representation", "Encoder", "Accuracy at diagnostic threshold", "False positives", "False negatives"],
              [[representation, model, fmt(data["metrics_at_reference"]["accuracy"], 4),
                data["metrics_at_reference"]["fp"], data["metrics_at_reference"]["fn"]]
               for representation, encoders in diagnostic["by_representation"].items()
               for model, data in encoders.items()]))
    add(f"""The low diagnostic accuracy and false positives caution against interpreting
cosine similarity as logical/behavioral equivalence. The diagnostic has
{diagnostic['split_sizes']['tune']} tuning pairs and {diagnostic['split_sizes']['heldout']}
held-out pairs, but its manually constructed sample does not establish population-wide
metric validity or justify changing the current evaluator retrospectively.
Source: {link('embedding_benchmark_results/summary.json')}.
""")
    add("""
## 17. Threats to validity

- **Representativeness:** 500 cases, source imbalance, only 3 SOPBench cases, 14 combined
  and 11 nested cases; inherited internal duplicates weaken independent-case assumptions.
- **Reference quality:** enriched/generated SysML and potentially incomplete descriptions;
  multiple equivalent implementations can be penalized. External provenance is limited.
- **Contamination:** no overlap detected by the recorded exact/TF-IDF audit, but that is
  not proof against paraphrases, undocumented derivations or model pretraining exposure.
- **Measurement:** parser warnings are nonfatal; persistent kernels accumulate definitions;
  IR extraction is not the grammar parser; action embeddings ignore some agent/type semantics.
  Flow depends on semantic correspondence and projection, not behavior-preserving equivalence.
  MiniLM is used both for C retrieval and for semantic evaluation; this is not an independent
  human assessment of workflow fidelity. The separate hand-crafted embedding diagnostic
  illustrates limitations but does not quantify metric error in the 500-workflow benchmark.
- **Evaluation selection:** valid-only means condition on different subsets; overall zeros
  intertwine syntax and reconstruction. Corrected Gemma 4 B has no unresolved validity.
- **Configuration:** providers, tokenizer, backend precision, output budgets, invocation
  concurrency and unversioned server revisions differ; temperature0 is not deterministic proof.
- **Retrieval:** exactly2 full examples can vary widely in token size; no demonstration
  count ablation; passage relevance need not match control structure; max pooling may privilege
  a short relevant window rather than complete workflow analogy.
- **Inference:** one recorded generation per primary cell/case; server variability and rerun
  effects are unmeasured. Gemma recovery changes budget and retry policy selectively.
- **Statistics:** bootstrap CIs/McNemar are unadjusted and exploratory; many pairs, strata
  and post hoc best-method selections invite optimistic interpretation.
- **Cost/runtime:** recorded response cost may omit lost/billed failed attempts; cached
  discounts, latency drift, coordinator overhead and queue limits make 74k extrapolation uncertain.
  No 74k generation run, complete billing invoice, parser-throughput benchmark or hardware
  energy price is claimed.

## 18. Reproducibility and artifact inventory

### 18.1 Authoritative artifacts and historical/default distinctions

SQL `state.sqlite` is authoritative for old standard A/B generations; selected raw score
CSVs/JSON and raw diagnostics govern no-repair comparisons. New generation/evaluation JSONL
is authoritative per workflow. Saved run configurations, not current defaults, establish
historic model/decoding. Existing README reports provide context, never override completed
raw results. A/B standard runs may store repaired outputs too; only `raw_response` and raw
evaluation scores enter these tables. Gemma 4 B replaces the 30 original token-limited
outputs with validated raw higher-budget retries; original scores remain in Section 12.2.

The audit compares recomputed scores with saved aggregate JSON reports. Older Gemma 4 B
reports may still reflect the original token-limited run rather than the corrected results
used here. It also identified methodological/reporting limitations:
legacy Gemma C lacks explicit inline scoring-policy metadata;
`README_EXPERIMENTS.md` now points to a different 200 no-decision default, not revised500;
some old reports contain pending statements despite completed files; Nemotron/Qwen
"end-to-end" excludes unmeasured reused retrieval; final-invocation wall time is not a full
resumed-run throughput measure. None of the underlying artifacts was changed to reconcile this.
""")
    inventory_rows = []
    for n in names:
        for l in "ABCDEF":
            path = snapshot["paths"][n][l]
            scope = "500 completed raw/no-repair scores"
            if n == "Gemma 4" and l == "B":
                path = (link(path) + " + " +
                        link(load(MODEL_CONFIGS[n])["few_shot_recovery_dir"]))
                scope += "; 30 higher-budget retry replacements"
            else:
                path = link(path)
            inventory_rows.append([n, l, path, scope])
    add(table(["Model", "Method", "Run directory", "Evidence scope"], inventory_rows))
    add("""Additional evidence/support:

- [Source artifact inventory](report_support/source_inventory.json).
- [Recomputed aggregates, statistics and projections inputs](report_support/evidence_summary.json).
- [Exact 74k cost, token and idealized-runtime projections](report_support/projections_74000.json).
- [Diagnostic counts and exact top messages](report_support/parser_error_inventory.json).
- [Post hoc case study records](report_support/case_studies.json).
- [Report-support script](report_support/build_benchmark_report.py) and SVG figures in
  [report_support/assets](report_support/assets).
- [Model registry](configs/models.json), [DeepSeek config](rag_experiments/config.json),
  [Gemma config](rag_experiments/config_gemma.json),
  [Nemotron config](rag_experiments/config_nemotron.json), [Qwen config](rag_experiments/config_qwen.json),
  [Gemma 3 12B config](rag_experiments/config_gemma3_12b_deepinfra.json).
- [Original experiment README](README_EXPERIMENTS.md),
  [isolated RAG README](experiments/rag_retrieval/README.md),
  [advanced RAG README](rag_experiments/README.md),
  [fine-tuning README](finetuning/README.md).

### 18.2 Reproduce this document without model calls

From the project root using the existing virtual environment:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python report_support/build_benchmark_report.py
```

This reads saved source artifacts and recalculates summaries, paired statistics,
strata, diagnostic counts and 74k projections. It only writes `benchmark_report_500.md` and
`report_support/` outputs; it does not start inference, paid HTTP calls, syntax kernels,
training, repair or prediction generation. IR extraction is reused offline. The bootstrap
uses seed42/10,000 draws; selection audit uses seed42/TF-IDF0.8; reranker revision and
model, dataset and prompt metadata are saved in the original configuration artifacts.

### 18.3 Actual experiment entry points (paid generation: reference only)

Do not run the following merely to regenerate this document. Existing runs reject changed
configurations and must be resumed or given a fresh isolated output directory.

```bash
# DeepSeek/Gemma online advanced retrieval: select the matching config.
.venv/bin/python rag_experiments/run_experiment.py \
  --config rag_experiments/config_gemma.json \
  --method hybrid --limit 500 --allow-paid --concurrency 20 --resume

# Frozen six-method Nemotron/Qwen replication.
.venv/bin/python rag_experiments/run_replication.py \
  --config rag_experiments/config_qwen.json \
  --method hybrid --limit 500 --allow-paid --concurrency 20 --resume

# Saved-output evaluation only (no generation API).
.venv/bin/python rag_experiments/run_replication.py \
  --config rag_experiments/config_qwen.json --method hybrid --limit 500 --evaluate

# Existing per-model report: this writes that model's report, not raw generations.
.venv/bin/python rag_experiments/report.py --config rag_experiments/config_qwen.json
```

Those public CLIs/configs are real existing project paths. API credentials belong only in
the environment, never report text or source files. Parallel requests share no target
reference information with the generator. A resumed run may reject subsequent source changes;
that protection is part of reproducibility, not permission to alter saved configurations.

## 19. Conclusions

The benchmark supports using retrieved demonstrations to improve natural-language-to-SysML
generation, particularly versus model-specific poor fixed few-shot outcomes. It does
**not** establish a universal superiority ordering from dense to hybrid to reranking.
Gemma 4 yields the best syntax, DeepSeek offers a low-cost/fast comparison point and
highest overall Object at F, and Qwen offers the highest reported overall Flow at F with
lower parser yield. Nemotron is fast but its primary syntax failure rate is substantial.
Ministral 3 14B zero-shot has the lowest recorded generation charge; its validity and
valid-only Action/Flow improve under Dense RAG (MiniLM), while fixed few-shot reduces its
validity. This is a model-dependent prompting pattern, not a universal advantage for examples.

The study characterizes differences across models and prompting/retrieval methods without
selecting one configuration. Gemma 4 B uses corrected selective-retry results throughout,
with original outcomes retained in the recovery audit and unequal budgets explicitly noted.
High parser validity or a slightly higher
mean does not establish semantic correctness for every collaboration workflow.
The resource extrapolations are estimates, not measured 74k invoices or guarantees of
complete end-to-end research cost.
""")
    # Figures derive solely from the audited aggregates.
    assets = SUPPORT / "assets"
    assets.mkdir(exist_ok=True)
    figure(assets / "minilm_quality.svg",
           [(f"{n} / {metric}", a[n]["C"][key]) for n in names for metric, key in
            (("Action", "object_overall"), ("Flow", "flow_overall"))],
           "Dense RAG (MiniLM): overall Action and Flow Similarity")
    figure(assets / "cost_74k.svg", [(f"{n} / {l}", a[n][l]["cost"]*148) for n in names for l in "CE"],
           "74,000 workflows: measured generation-cost extrapolation ($)")
    figure(assets / "rag_flow_progression.svg",
           [(f"{n} / {l}", a[n][l]["flow_overall"]) for n in names for l in "CDEF"],
           "RAG C-F: overall Flow Similarity")
    report = "\n".join(blocks)
    report = report.replace("Object", "Action")
    report = report.replace("## 10. Paired statistical analysis",
                            "![RAG progression](report_support/assets/rag_flow_progression.svg)\n\n"
                            "*Figure 3. Overall Flow progression; bars are means, not significance tests.*\n\n"
                            "## 10. Paired statistical analysis")
    (ROOT / "benchmark_report_500.md").write_text(report, encoding="utf-8")
    projection = {}
    for name in names:
        projection[name] = {}
        for label, s in a[name].items():
            gen = s["cost"] * 148
            retrieval = query_cost + corpus_cost if label in "DEF" else 0
            projection[name][label] = {
                "sample_size": 500, "target_size": 74000,
                "cost_per_workflow": s["cost"]/500, "generation_cost": gen,
                "input_tokens": s["avg_input_tokens"]*74000,
                "output_tokens": s["avg_output_tokens"]*74000,
                "generation_hours_sequential": s["avg_generation_seconds"]*74000/3600,
                "generation_hours_ideal_concurrency": {
                    str(c): s["avg_generation_seconds"]*74000/3600/c for c in (4,8,16,20)},
                "cold_same_corpus_embedding_and_query_cost": retrieval,
                "external_api_total": gen + retrieval,
                "excludes": ["local compute", "evaluation", "unknown failed request charges",
                             "fees/taxes", "provider/dataset drift"],
            }
    write_json(SUPPORT / "projections_74000.json", projection)
    return errors, cases


def main():
    snapshot, rows, categories = collect()
    render(snapshot, rows, categories)
    write_json(SUPPORT / "evidence_summary.json", snapshot)
    write_json(SUPPORT / "source_inventory.json", EVIDENCE)
    print("Created benchmark_report_500.md and deterministic report_support artifacts.")


if __name__ == "__main__":
    main()
