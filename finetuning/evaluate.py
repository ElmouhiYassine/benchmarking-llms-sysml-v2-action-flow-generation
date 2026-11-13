"""Compare base vs fine-tuned generations with the project's existing metrics (root project interpreter).

Raw outputs are only stripped of markdown fences (no repair). Metric definitions are unchanged:
Syntactic Validity, Object Similarity (action_similarity) and Flow Similarity (workflow_similarity),
with invalid workflows contributing 0 to the "all workflows" similarity.
"""
from __future__ import annotations

import argparse
import json
import statistics

import pandas as pd

from common import load_config, resolve, use_project_modules, read_jsonl

TAGS = {"base": "Base Qwen3.5-4B", "finetuned": "Fine-tuned Qwen3.5-4B"}


def mean(values):
    values = [v for v in values if v is not None]
    return statistics.fmean(values) if values else None


def fmt(v, pct=False, suffix=""):
    if v is None:
        return "n/a"
    return f"{v * 100:.1f}%" if pct else f"{v:.3f}{suffix}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--base", default=None, help="base generations jsonl")
    ap.add_argument("--finetuned", default=None, help="fine-tuned generations jsonl")
    ap.add_argument("--results-dir", default=None)
    args = ap.parse_args()

    cfg = load_config(args.config)
    results_dir = resolve(args.results_dir or cfg["results_dir"])
    use_project_modules()
    from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity
    from experiment_runner.extract import extract_sysml

    bench = cfg["benchmark"]
    refs = dict(zip(pd.read_csv(resolve(bench["csv"]))[bench["id_field"]].astype(str),
                    pd.read_csv(resolve(bench["csv"]))[bench["reference_field"]]))

    paths = {"base": resolve(args.base) if args.base else results_dir / "generations_base.jsonl",
             "finetuned": resolve(args.finetuned) if args.finetuned else results_dir / "generations_finetuned.jsonl"}
    gens = {t: {r["workflow_id"]: r for r in read_jsonl(p)} for t, p in paths.items() if p.exists()}
    if not gens:
        raise SystemExit("No generation files found; run inference.py first.")
    ids = sorted(set.intersection(*(set(g) for g in gens.values())))
    print(f"Evaluating {len(ids)} workflows common to: {', '.join(gens)}")

    syntax = SyntacticValidity()
    semantic = SemanticSimilarity(cfg["evaluation"]["semantic_threshold"], cfg["evaluation"]["scoring"])
    rows = []
    for tag, g in gens.items():
        for n, wid in enumerate(ids, 1):
            gen = g[wid]
            sysml = extract_sysml(gen["raw_output"])
            m, _ = syntax.evaluate({"generated_sysml": sysml}, {})
            valid = bool(m.get("valid"))
            row = {"tag": tag, "workflow_id": wid, "valid": valid, "finish_reason": gen["finish_reason"],
                   "generation_seconds": gen["generation_seconds"], "generation_tokens": gen["generation_tokens"],
                   "object_similarity": 0.0, "flow_similarity": 0.0,
                   "syntax_error": None if valid else "; ".join(map(str, m.get("errors") or []))[:300]}
            if valid:
                try:
                    sm, status = semantic.evaluate({"reference_sysml": refs[wid], "generated_sysml": sysml}, {"valid": True})
                    if status == "ok":
                        row["object_similarity"] = float(sm.get("action_similarity") or 0.0)
                        row["flow_similarity"] = float(sm.get("workflow_similarity") or 0.0)
                except Exception as exc:  # scored as 0, reason kept
                    row["syntax_error"] = f"semantic evaluation failed: {exc}"[:300]
            rows.append(row)
            if n % 25 == 0:
                print(f"  {tag}: {n}/{len(ids)}")

    df = pd.DataFrame(rows)
    df.to_csv(results_dir / "per_sample_metrics.csv", index=False)

    summary = {}
    for tag, d in df.groupby("tag"):
        v = d[d.valid]
        summary[tag] = {
            "n": len(d), "n_valid": int(d.valid.sum()),
            "syntactic_validity": d.valid.mean(),
            "object_similarity_all": d.object_similarity.mean(),
            "flow_similarity_all": d.flow_similarity.mean(),
            "object_similarity_valid": v.object_similarity.mean() if len(v) else None,
            "flow_similarity_valid": v.flow_similarity.mean() if len(v) else None,
            "avg_generation_seconds": d.generation_seconds.mean(),
            "avg_generation_tokens": d.generation_tokens.mean(),
            "truncated_at_max_tokens": int((d.finish_reason == "length").sum()),
        }

    training = {}
    summary_path = results_dir / "training_summary.json"
    if summary_path.exists():
        training = json.loads(summary_path.read_text())

    cols = [t for t in TAGS if t in summary]
    lines = ["| Metric | " + " | ".join(TAGS[t] for t in cols) + " |", "|---|" + "---|" * len(cols)]
    spec = [("Syntactic Validity", "syntactic_validity", True), ("Object Similarity (all, invalid = 0)", "object_similarity_all", False),
            ("Flow Similarity (all, invalid = 0)", "flow_similarity_all", False),
            ("Object Similarity (valid only)", "object_similarity_valid", False),
            ("Flow Similarity (valid only)", "flow_similarity_valid", False),
            ("Average generation time (s)", "avg_generation_seconds", False),
            ("Average generated tokens", "avg_generation_tokens", False),
            ("Outputs cut at max tokens", "truncated_at_max_tokens", False),
            ("Valid / total", None, False)]
    for label, key, pct in spec:
        if key is None:
            cells = [f"{summary[t]['n_valid']} / {summary[t]['n']}" for t in cols]
        elif key == "truncated_at_max_tokens":
            cells = [str(summary[t][key]) for t in cols]
        else:
            cells = [fmt(summary[t][key], pct) for t in cols]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    md = "\n".join(lines)
    if training:
        md += ("\n\nTraining: "
               f"{training.get('iterations_completed')} iterations, {training.get('training_seconds', 0) / 60:.1f} min, "
               f"{training.get('trained_tokens')} trained tokens, best val loss {fmt(training.get('best_val_loss'))} "
               f"(iteration {training.get('best_val_iteration')}), peak memory {fmt(training.get('peak_memory_gb'), suffix=' GB')}, "
               f"checkpoints: {len(training.get('checkpoints', []))}.")
    md += f"\n\nEvaluated {len(ids)} held-out benchmark workflows; no post-repair applied.\n"
    (results_dir / "comparison.md").write_text(md, encoding="utf-8")
    (results_dir / "comparison.json").write_text(
        json.dumps({"n_workflows": len(ids), "summary": summary, "training": training}, indent=2, default=float), encoding="utf-8")
    print("\n" + md)


if __name__ == "__main__":
    main()
