"""Build a measured report from compatible saved raw-output results."""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from rag_experiments.analysis import aggregate, paired_comparison, structure_categories
from experiments.rag_retrieval.corpus import sha256_file
from rag_experiments.run_experiment import (
    baseline_model, corpus_audit_path, inputs, inside, latest_rows_by_id,
)
from experiments.rag_retrieval.runner import canonical_hash, latest_rows, load_json, write_json


def sql_rows(path):
    connection = sqlite3.connect(f"file:{path}/state.sqlite?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(
            "SELECT * FROM generations WHERE status='completed' ORDER BY workflow_id")]
    finally:
        connection.close()


def baseline_results(cfg, tests):
    baseline_model(cfg, tests)
    if cfg.get("native_replication"):
        return native_baseline_results(cfg, tests)
    results = {}
    for label in ("A", "B", "C"):
        path = ROOT / cfg["baselines"][label]
        if label == "C":
            if cfg.get("baseline_c_inline_evaluation"):
                if sha256_file(path / "results.jsonl") != cfg["baseline_c_results_sha256"]:
                    raise ValueError("Pinned legacy baseline C results changed")
                rows = latest_rows(path / "results.jsonl")
                if any(row["similarity_status"] not in ("ok", "skipped")
                       or (row["valid"] is True and not row["similarity"])
                       for row in rows):
                    raise ValueError("Legacy baseline C evaluation incomplete")
            else:
                evaluation = path / cfg["baseline_c_evaluation"]
                options = load_json(evaluation / "configuration.json")
                if options["scoring"] != "continuous" or options["post_repair"] is not False:
                    raise ValueError("Baseline C evaluation policy differs")
                rows = latest_rows(evaluation / "results.jsonl")
            converted = {r["workflow_id"]: convert(r) for r in rows}
        else:
            generations = sql_rows(path)
            saved_cfg = load_json(path / "config.json")
            model = baseline_model(cfg, tests)
            for key in ("model_id", "provider", "routing_provider"):
                if saved_cfg["model"].get(key) != model.get(key):
                    raise ValueError(f"{label} provider/model mismatch: {key}")
            for key in ("temperature", "max_output_tokens", "params"):
                if saved_cfg["generation"].get(key) != model.get(key):
                    raise ValueError(f"{label} decoding mismatch: {key}")
            if label == "A":
                with (path / "evaluations/raw_semantic_similarity__revised500_continuous_v1.csv").open(
                        newline="", encoding="utf-8") as handle:
                    scores = {r["workflow_id"]: r for r in csv.DictReader(handle)}
            else:
                scores = {r["workflow_id"]: r for r in load_json(
                    path / "evaluations/corrected_examples_raw_comparison.json")["records"]}
            converted = {}
            for g in generations:
                wid = g["workflow_id"]
                score = scores[wid]
                similarity = score.get("similarity", {})
                converted[wid] = {
                    "id": wid, "valid": score["valid"] if label == "B" else score["valid"] == "True",
                    "object": float(similarity.get("action_similarity", score.get("object_similarity", 0))),
                    "flow": float(similarity.get("workflow_similarity", score.get("flow_similarity", 0))),
                    "input": g["description"], "reference": g["reference_sysml"],
                    "system": g["system_prompt"], "raw": g["raw_response"],
                    "examples": json.loads(g.get("few_shot_examples_json") or "[]"),
                    "input_tokens": g["input_tokens"], "output_tokens": g["output_tokens"],
                    "generation_seconds": g["duration_seconds"], "cost": g["cost"],
                    "retrieval_seconds": 0.0, "reranking_seconds": 0.0,
                    "finish_reason": g["finish_reason"],
                    "model_id": g["model_id"], "temperature": g["temperature"],
                    "max_output_tokens": g["max_output_tokens"],
                    "params": json.loads(g["generation_params_json"]),
                }
        expected = {r["workflow_id"]: r for r in tests}
        if set(converted) != set(expected):
            raise ValueError(f"{label} baseline IDs differ")
        for wid, r in converted.items():
            if (r["input"], r["reference"]) != (
                    expected[wid]["description"], expected[wid]["reference_sysml"]):
                raise ValueError(f"{label} input/reference mismatch")
        results[label] = converted
    for wid in results["C"]:
        for label in ("A", "B"):
            for key in ("system", "model_id", "temperature", "max_output_tokens"):
                if results[label][wid][key] != results["C"][wid][key]:
                    raise ValueError(f"Incompatible baseline {label}: {key}")
    return results


def native_baseline_results(cfg, tests, limit=500):
    results = {}
    model = baseline_model(cfg, tests)
    expected = {r["workflow_id"]: r for r in tests[:limit]}
    for label, method in zip("ABC", ("zero_shot", "few_shot", "minilm")):
        path = inside(Path(cfg["results_dir"]) / f"{method}_{limit}")
        config = load_json(path / "configuration.json")
        if config["model"] != model or config["post_repair"] is not False:
            raise ValueError(f"{label} native baseline configuration differs")
        files = list(path.glob("evaluations/*/results.jsonl"))
        if not files:
            raise ValueError(f"{label} native baseline evaluation missing")
        selected = max(files, key=lambda p: p.stat().st_mtime_ns)
        options = load_json(selected.parent / "configuration.json")
        if options["scoring"] != "continuous" or options["post_repair"] is not False:
            raise ValueError("Native baseline evaluation policy differs")
        source = {r["workflow_id"]: r for r in latest_rows(path / "results.jsonl")}
        rows = latest_rows(selected)
        converted = {}
        for row in rows:
            wid = row["workflow_id"]
            if row["generation_sha256"] != canonical_hash(source[wid]) or row.get("generation_error"):
                raise ValueError("Native baseline evaluation stale or generation failed")
            if (row["input"], row["reference_sysml"]) != (
                    expected[wid]["description"], expected[wid]["reference_sysml"]):
                raise ValueError("Native baseline dataset differs")
            converted[wid] = convert(row)
        if set(converted) != set(expected):
            raise ValueError("Native baseline requires complete matching workflow IDs")
        results[label] = converted
    return results


def convert(row):
    return {"id": row["workflow_id"], "valid": row["valid"],
            "object": float(row.get("similarity", {}).get("action_similarity") or 0),
            "flow": float(row.get("similarity", {}).get("workflow_similarity") or 0),
            "input": row["input"], "reference": row["reference_sysml"],
            "system": row["system_prompt"], "raw": row["generated_sysml_raw"],
            "examples": row.get("retrieved_examples", []),
            "input_tokens": row.get("input_tokens"), "output_tokens": row.get("output_tokens"),
            "generation_seconds": row.get("generation_seconds"), "cost": row.get("api_cost"),
            "retrieval_seconds": row.get("retrieval_seconds"),
            "reranking_seconds": row.get("reranking_seconds", 0.0),
            "query_embedding_seconds": row.get("query_embedding_seconds", 0.0),
            "model_id": row["model_id"], "temperature": row["temperature"],
            "max_output_tokens": row["max_output_tokens"], "finish_reason": row.get("finish_reason"),
            "audit": row.get("retrieval_audit"), "validation": row.get("validation")}


def average(rows, key):
    values = [r[key] for r in rows if r.get(key) is not None]
    return sum(values) / len(values) if values else None


def recovery_results(cfg, baseline):
    recovery_dir = cfg.get("few_shot_recovery_dir")
    if not recovery_dir:
        return None
    directory = inside(recovery_dir)
    files = list(directory.glob("evaluations/*/results.jsonl"))
    if not files:
        return None
    config = load_json(directory / "configuration.json")
    options_path = max(files, key=lambda p: p.stat().st_mtime_ns)
    options = load_json(options_path.parent / "configuration.json")
    if options["scoring"] != "continuous" or options["post_repair"] is not False:
        raise ValueError("Recovery evaluation policy differs")
    originals = sql_rows(ROOT / cfg["baselines"]["B"])
    expected = {r["workflow_id"] for r in originals if r["finish_reason"] == "length"}
    generated = {r["workflow_id"]: r for r in latest_rows(directory / "results.jsonl")}
    evaluated = latest_rows(options_path)
    if set(generated) != expected or {r["workflow_id"] for r in evaluated} != expected:
        raise ValueError("Recovery must contain every original token-limit case exactly")
    combined = dict(baseline)
    for row in evaluated:
        wid = row["workflow_id"]
        if row.get("generation_error") or row["generation_sha256"] != canonical_hash(generated[wid]):
            raise ValueError("Recovery generation failed or evaluation is stale")
        for field, key in (("input", "input"), ("reference_sysml", "reference"),
                           ("system_prompt", "system")):
            if row[field] != baseline[wid][key]:
                raise ValueError("Recovery input/reference/system differs from original")
        original = next(r for r in originals if r["workflow_id"] == wid)
        if row["user_prompt"] != original["user_prompt"]:
            raise ValueError("Recovery user prompt differs from original")
        if row["max_output_tokens"] != config["model"]["max_output_tokens"]:
            raise ValueError("Recovery output budget differs from configuration")
        combined[wid] = convert(row)
    return {
        "label": "Selective higher-budget recovery; not an equal-budget baseline",
        "retried_count": len(expected), "max_output_tokens": config["model"]["max_output_tokens"],
        "retry_only": aggregate([convert(r) for r in evaluated]),
        "combined_500": aggregate(list(combined.values())),
        "remaining_timeouts": sum(r["valid"] is None for r in combined.values()),
        "retry_token_limit_outputs": sum(r["finish_reason"] == "length" for r in evaluated),
        "additional_generation_cost": sum(r["cost"] or 0 for r in combined.values()
                                         if r["id"] in expected),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=HERE / "config.json")
    parser.add_argument("--limit", type=int, choices=(3, 20, 50, 500), default=500)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--dense-dir", type=Path)
    parser.add_argument("--hybrid-dir", type=Path)
    parser.add_argument("--rerank-dir", type=Path)
    args = parser.parse_args(argv)
    cfg = load_json(args.config)
    result_root = inside(cfg.get("results_dir", HERE / "results"))
    corpus, tests, corpus_info = inputs(cfg)
    methods = (native_baseline_results(cfg, tests, args.limit)
               if cfg.get("native_replication") else baseline_results(cfg, tests))
    ids = [r["workflow_id"] for r in tests[:args.limit]]
    for label, method, override in (
            ("D", "dense", args.dense_dir), ("E", "hybrid", args.hybrid_dir),
            ("F", "hybrid_rerank", args.rerank_dir)):
        path = inside(override) if override else result_root / f"{method}_{args.limit}"
        files = sorted(path.glob("evaluations/*/results.jsonl"))
        if not files:
            continue
        config = load_json(path / "configuration.json")
        if config["method"] != method:
            raise ValueError(f"{label} method mismatch")
        model = baseline_model(cfg, tests)
        for key in ("model_id", "provider", "routing_provider", "temperature", "max_output_tokens", "params"):
            if config["model"].get(key) != model.get(key):
                raise ValueError(f"{label} model/provider/decoding mismatch: {key}")
        if config["corpus_sha256"] != sha256_file(ROOT / cfg["corpus"]):
            raise ValueError(f"{label} retrieval corpus differs")
        selected_file = max(files, key=lambda p: p.stat().st_mtime_ns)
        options = load_json(selected_file.parent / "configuration.json")
        if options["scoring"] != "continuous" or options["post_repair"] is not False:
            raise ValueError(f"{label} evaluation options differ")
        source = {r["workflow_id"]: r for r in latest_rows(path / "results.jsonl")}
        evaluated = latest_rows(selected_file)
        for row in evaluated:
            if row["generation_sha256"] != canonical_hash(source[row["workflow_id"]]):
                raise ValueError(f"{label} evaluations do not match saved generations")
        rows = {r["workflow_id"]: convert(r) for r in evaluated}
        if set(rows) != set(ids):
            raise ValueError(f"{label} evaluation incomplete or IDs differ; cannot compare")
        for wid, row in rows.items():
            for key in ("input", "reference", "system", "model_id", "temperature", "max_output_tokens"):
                if row[key] != methods["C"][wid][key]:
                    raise ValueError(f"{label} mismatch: {key}")
        methods[label] = rows
    methods = {label: {wid: rows[wid] for wid in ids} for label, rows in methods.items()}
    aggregates = {}
    for label, rows in methods.items():
        records = list(rows.values())
        aggregates[label] = {**aggregate(records),
                             **{f"avg_{k}": average(records, k) for k in (
                                 "input_tokens", "output_tokens", "generation_seconds",
                                 "retrieval_seconds", "reranking_seconds", "query_embedding_seconds")},
                             "api_cost": sum(r["cost"] or 0 for r in records),
                             "truncated": sum(r["finish_reason"] == "length" for r in records),
                             "timeouts": sum(r["valid"] is None for r in records)}
        totals = [sum(r.get(k) or 0 for k in ("generation_seconds", "retrieval_seconds",
                                             "reranking_seconds", "query_embedding_seconds"))
                  for r in records]
        aggregates[label]["avg_end_to_end_seconds"] = sum(totals) / len(totals)
    statistics = {}
    pairs = [("B", "C"), ("C", "D"), ("D", "E"), ("E", "F")]
    advanced = [label for label in ("D", "E", "F") if label in aggregates]
    if advanced:
        strongest = max(advanced, key=lambda label: aggregates[label]["flow_overall"])
        pairs.append(("B", strongest))
    for left, right in pairs:
        if left in methods and right in methods:
            if any(r["valid"] is None for r in [*methods[left].values(), *methods[right].values()]):
                statistics[f"{left}_vs_{right}"] = {"unavailable": "Unresolved parser outcomes"}
            else:
                statistics[f"{left}_vs_{right}"] = paired_comparison(
                    methods[left], methods[right], seed=cfg["seed"], samples=cfg["bootstrap_samples"])
    classification = {r["workflow_id"]: structure_categories(r["reference_sysml"])
                      for r in tests if r["workflow_id"] in ids}
    categories = {}
    for category in sorted({c for cats, _ in classification.values() for c in cats}):
        group = [wid for wid in ids if category in classification[wid][0]]
        categories[category] = {label: aggregate([rows[wid] for wid in group])
                                for label, rows in methods.items()}
    directory = inside(args.output_dir or result_root)
    directory.mkdir(parents=True, exist_ok=True)
    suffix = "" if args.limit == 500 else f"_pilot{args.limit}"
    corpus_audit = latest_rows_by_id(corpus_audit_path(corpus_info, cfg))
    audited_valid = sum(row["valid"] is True and row["status"] == "ok" for row in corpus_audit)
    payload = {"count": len(ids), "aggregates": aggregates, "statistics": statistics,
               "categories": categories, "reference_classification": classification,
               "corpus_audit": {"total": len(corpus), "validated": len(corpus_audit),
                                "valid": audited_valid}}
    write_json(directory / f"advanced_rag_comparison{suffix}.json", payload)
    recovery = recovery_results(cfg, methods["B"]) if args.limit == 500 else None
    header = "| Metric | Zero-shot A | Corrected few-shot B |"
    separator = "|---|---:|---:|"
    if recovery:
        header += " Few-shot + recovery* |"
        separator += "---:|"
    header += " MiniLM C | Dense D | Hybrid E | Rerank F |"
    separator += "---:|---:|---:|---:|"
    lines = ["# Advanced RAG comparison", "",
             f"Measured on {len(ids)} matched workflows; continuous scoring; no post-repair.",
             "Unavailable methods are marked **Pending**, never imputed from baselines.", "",
             header, separator]
    for title, key in (
        ("Syntactic validity (%)", "valid_percent"), ("Object overall", "object_overall"),
        ("Flow overall", "flow_overall"), ("Object valid-only", "object_valid_only"),
        ("Flow valid-only", "flow_valid_only"), ("Average input tokens", "avg_input_tokens"),
        ("Average output tokens", "avg_output_tokens"), ("Generation seconds", "avg_generation_seconds"),
        ("Retrieval seconds", "avg_retrieval_seconds"), ("Reranking seconds", "avg_reranking_seconds"),
        ("End-to-end seconds (warm, per case)", "avg_end_to_end_seconds"), ("Generation API cost ($)", "api_cost"),
        ("Token-limit outputs", "truncated"), ("Unresolved parser timeouts", "timeouts")):
        values = []
        for label in "ABCDEF":
            value = aggregates.get(label, {}).get(key)
            values.append("Pending" if label not in aggregates else
                          "N/A" if value is None else f"{value:.4f}")
        if recovery:
            recovered = {
                **recovery["combined_500"],
                "api_cost": aggregates["B"]["api_cost"] + recovery["additional_generation_cost"],
                "truncated": recovery["retry_token_limit_outputs"],
                "timeouts": recovery["remaining_timeouts"],
            }
            value = recovered.get(key)
            values.insert(2, "N/A" if value is None else f"{value:.4f}")
        lines.append("| " + title + " | " + " | ".join(values) + " |")
    if recovery:
        lines += ["",
                  "*Recovery replaces the 30 original token-limit outcomes with retries at 32,768 tokens.",
                  "It is a selective, higher-budget sensitivity analysis, not an equal-budget method.",
                  "Its cost includes the original 500 requests plus all recovery requests; token-limit",
                  "and timeout counts describe the resulting 500 outcomes. Performance averages are",
                  "N/A because the original attempts and retries have different budgets. Original B",
                  "remains unchanged and is used in the paired comparisons below."]
    model = baseline_model(cfg, tests)
    lines += ["", "## Controlled configuration",
              f"- Generation: `{model['model_id']}` via OpenRouter `{model['routing_provider']}`; "
              f"temperature {model['temperature']}, maximum output {model['max_output_tokens']} tokens.",
              f"- Additional generation parameters: `{json.dumps(model['params'], sort_keys=True)}`.",
              f"- Corpus: {len(corpus)} unchanged examples; parser audit {audited_valid}/{len(corpus)} valid.",
              f"- Corpus SHA-256: `{corpus_info['sha256']}`.",
              f"- Dataset SHA-256: `{sha256_file(ROOT / cfg['dataset'])}`.",
              f"- D–F embedding: `{cfg['embedding_model']}`, {cfg['embedding_dimensions']} dimensions.",
              f"- E/F candidates: dense {cfg['candidate_k']}, BM25 {cfg['candidate_k']}; "
              f"RRF k={cfg['rrf_k']}; exactly {cfg['top_k']} complete demonstrations.",
              f"- F reranker: `{cfg['reranker']}` revision `{cfg['reranker_revision']}`.",
              "- Exact prompts, hashes and retrieval rankings are preserved in individual run artifacts."]
    lines += ["", "## Exploratory paired statistics",
              f"Direction is right minus left. Percentile paired bootstrap, "
              f"{cfg['bootstrap_samples']:,} draws, seed {cfg['seed']}.",
              "McNemar uses the exact two-sided binomial test on discordant pairs.",
              "Intervals/p-values are unadjusted for multiple comparisons; selecting the strongest",
              "method on this test set is post hoc and does not provide confirmatory evidence.", "",
              "```json", json.dumps(statistics, indent=2), "```", "",
              "## Performance by reference structure",
              "Categories overlap. Nesting uses dominated branching nodes before an outer node's",
              "immediate postdominator (implicit merges included). References are used only here.",
              "Branch regions without a reachable exit cannot be classified for nesting.", ""]
    for category, values in categories.items():
        lines += [f"### {category}", "",
                  "| Method | N | Valid % | Object | Flow | Object Δ vs B | Flow Δ vs B |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for label, value in values.items():
            lines.append(f"| {label} | {value['count']} | {value['valid_percent']:.2f} | "
                         f"{value['object_overall']:.4f} | {value['flow_overall']:.4f} | "
                         f"{value['object_overall'] - values['B']['object_overall']:+.4f} | "
                         f"{value['flow_overall'] - values['B']['flow_overall']:+.4f} |")
    lines += ["", "## Representative paired cases",
              "Cases selected post hoc by largest positive/negative Flow score differences.",
              "Full predictions, demonstrations, scores, and validation are preserved in the adjacent examples JSON.",
              "Overlap in action names suggests possible copying, but cannot prove incorrect structural copying.", ""]
    examples = []
    for left, right in [("B", "C"), ("C", "E"), ("E", "F")]:
        if left not in methods or right not in methods:
            continue
        ordered = sorted(ids, key=lambda wid: methods[right][wid]["flow"] - methods[left][wid]["flow"])
        for wid in dict.fromkeys(ordered[:2] + ordered[-2:]):
            examples.append({"pair": f"{left}_vs_{right}", "workflow_id": wid,
                             "left": methods[left][wid], "right": methods[right][wid]})
            lines.append(f"- `{wid}`, {left} → {right}: Flow "
                         f"{methods[left][wid]['flow']:.4f} → {methods[right][wid]['flow']:.4f}; "
                         f"valid {methods[left][wid]['valid']} → {methods[right][wid]['valid']}.")
    write_json(directory / f"representative_examples{suffix}.json", examples)
    for case in examples:
        lines += ["", f"<details><summary>{case['workflow_id']} — {case['pair']}</summary>", "",
                  "**Target description**", "", case["left"]["input"], ""]
        for side in ("left", "right"):
            record = case[side]
            lines += [f"**{side}:** valid={record['valid']}; Object={record['object']:.4f}; "
                      f"Flow={record['flow']:.4f}", "", "Selected demonstrations:"]
            for example in record["examples"]:
                lines += [f"- `{example.get('id')}`; score={example.get('similarity', 'fixed example')}; "
                          f"{example.get('input', example.get('description', ''))}"]
            lines += ["", "Generated SysML:", "", "```sysml", record["raw"], "```"]
            if record.get("validation"):
                lines += ["Parser diagnostics:", "```json",
                          json.dumps(record["validation"], indent=2), "```"]
            if record.get("audit"):
                lines += ["Ranking audit:", "```json", json.dumps(record["audit"], indent=2), "```"]
        lines += ["", "**Observed difference:** "
                  f"Flow changes by {case['right']['flow'] - case['left']['flow']:+.4f}; "
                  f"Object changes by {case['right']['object'] - case['left']['object']:+.4f}. "
                  "These scores do not establish why a demonstration helped or whether structure was copied.",
                  "", "</details>"]
    lines += ["", "## Retrieved demonstrations: reference-independent inventory",
              "The following inventories describe selected demonstrations after retrieval. "
              "They are not used in ranking.", "",
              "| Method | Demonstrations | With decisions | With forks | With joins |",
              "|---|---:|---:|---:|---:|"]
    inventories = {}
    for label, rows in methods.items():
        counts = {"total": 0, "decisions": 0, "forks": 0, "joins": 0}
        from eval.workflow_parser import parse_sysml_workflow
        for row in rows.values():
            for example in row["examples"]:
                code = example.get("sysml", example.get("target", ""))
                if not code:
                    continue
                graph = parse_sysml_workflow(code)
                counts["total"] += 1
                for key in ("decisions", "forks", "joins"):
                    counts[key] += bool(graph[key])
        inventories[label] = counts
        lines.append(f"| {label} | {counts['total']} | {counts['decisions']} | "
                     f"{counts['forks']} | {counts['joins']} |")
    write_json(directory / f"retrieval_diagnostics{suffix}.json", inventories)
    if recovery:
        payload["few_shot_higher_budget_recovery"] = recovery
        write_json(directory / f"advanced_rag_comparison{suffix}.json", payload)
        lines += ["", "## Separate higher-token few-shot recovery",
                  f"Retried all {recovery['retried_count']} original token-limit outputs with the exact",
                  f"saved prompts, raising the limit from 16,384 to {recovery['max_output_tokens']:,}.",
                  "The original few-shot column above is unchanged. The combined result replaces only",
                  "these 30 outcomes for sensitivity analysis; selective retries and a larger budget",
                  "make it unsuitable as an equal-budget baseline.", "",
                  "| Metric | Original few-shot | Few-shot with selective recovery |",
                  "|---|---:|---:|"]
        original = aggregate(list(methods["B"].values()))
        for title, key in (("Valid (%)", "valid_percent"),
                           ("Object overall", "object_overall"), ("Flow overall", "flow_overall"),
                           ("Object valid-only", "object_valid_only"),
                           ("Flow valid-only", "flow_valid_only")):
            values = [original[key], recovery["combined_500"][key]]
            formatted = ["N/A" if v is None else f"{v:.4f}" for v in values]
            lines.append(f"| {title} | {' | '.join(formatted)} |")
        lines += ["",
                  f"Retry-valid outputs: {recovery['retry_only']['valid_count']}/{recovery['retried_count']}; "
                  f"retry outputs still reaching the token limit: {recovery['retry_token_limit_outputs']}; "
                  f"remaining unresolved timeouts across 500: {recovery['remaining_timeouts']}.",
                  f"Additional recorded generation charge: ${recovery['additional_generation_cost']:.6f}.",
                  "Recovery results are not substituted into the main paired statistical comparisons."]
    from rag_experiments.retrieval import DenseCache
    from experiments.rag_retrieval.runner import read_jsonl
    embedding_usage = read_jsonl(DenseCache(cfg).root / "usage.jsonl")
    embedding_cost = sum(row["reported_cost"] if row.get("reported_cost") is not None
                         else row["estimated_cost"] or 0 for row in embedding_usage)
    lines += ["", "## Shared embedding expenditure",
              f"Recorded/price-estimated successful embedding request charges: ${embedding_cost:.6f}.",
              "This cache-wide total is shared across D–F and includes any earlier smoke/pilot runs;",
              "do not charge it three times or treat it as per-method cost. Unreported failed-request",
              "charges are unknown. Generation charges are shown separately in the main table."]
    lines += ["", "## Limitations and research questions",
              "- Comparisons are single-run, exploratory measurements, not causal proof or guaranteed replication.",
              "- All candidates use NL only. Provenance is limited to corpus identifiers; paraphrase leakage may remain.",
              "- Local reranker is passage-ranking trained, not workflow-specific; window-max pooling is explicit.",
              "- Generation API costs exclude shared embedding costs/retries; see cache/*/usage.jsonl.",
              "- Warm end-to-end sums retrieval, query embedding, rerank, and generation; excludes corpus indexing,",
              "  queue waiting, model loading, evaluation, and amortized setup. Baseline C query encoding is included",
              "  in its retrieval time; baseline A/B timings may include lightweight postprocessing.",
              "- Parser timeouts are unresolved, not parser-invalid; aggregate scores conservatively use zero.",
              "- Sequential corpus validation uses the existing persistent-kernel policy; it is not isolated per example.",
              "- The exact server model revision is not guaranteed by OpenRouter's unversioned model identifier.", ""]
    if cfg.get("native_replication"):
        lines += ["- Retrieval selections and exact prompts are reused from the saved DeepSeek experiment.",
                  "  The generator receives no target reference; references remain evaluation-only.",
                  "  Retrieval/reranking latency is N/A because no new retrieval computation was timed.",
                  "  Reported end-to-end sums contain generation only for this replication and must",
                  "  not be interpreted as measured full online retrieval latency.", ""]
    if cfg.get("baseline_c_inline_evaluation"):
        lines += ["- Legacy Gemma MiniLM scores are pinned by results-file SHA-256; the old inline",
                  "  evaluation did not save explicit scoring-policy metadata. Earlier raw continuous",
                  "  measurements are reused, not independently re-evaluated in this report.",
                  "- Gemma corrected few-shot includes unresolved parser timeouts; they remain unknown,",
                  "  receive zero in overall scores, and prevent paired validity testing.", ""]
    report = directory / f"advanced_rag_comparison{suffix}.md"
    report.write_text("\n".join(lines), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
