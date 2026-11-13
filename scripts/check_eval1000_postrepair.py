"""Evaluate deterministic repairs of invalid Gemma 4 and Claude outputs separately."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.rag_retrieval.runner import append_jsonl, canonical_hash, latest_rows, write_json
from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity
from experiment_runner.postprocess import repair_identifiers


def main():
    validator = SyntacticValidity(validation_timeout=60)
    semantic = SemanticSimilarity(scoring="continuous")
    summaries = []
    try:
        for model, methods in [
            ("gemma4_31b_deepinfra", ("zero_shot", "few_shot", "dense")),
            ("claude_haiku55_anthropic", ("zero_shot", "dense")),
        ]:
            for method in methods:
                root = ROOT / "eval_1000/results" / model
                files = list((root / f"{method}_1000").glob("evaluations/*/results.jsonl"))
                if len(files) != 1:
                    raise ValueError(f"Ambiguous source evaluations: {files}")
                rows = {r["workflow_id"]: r for r in latest_rows(files[0])}
                recovery = root / f"{method}_token_recovery_32768"
                if recovery.exists():
                    files = list(recovery.glob("evaluations/*/results.jsonl"))
                    if len(files) != 1:
                        raise ValueError("Ambiguous recovery evaluations")
                    rows.update({r["workflow_id"]: r for r in latest_rows(files[0])})
                if len(rows) != 1000 or any(r["valid"] is None for r in rows.values()):
                    raise ValueError("Incomplete or unresolved source cohort")
                directory = root / f"{method}_postrepair_check"
                directory.mkdir(parents=True, exist_ok=True)
                output = directory / "results.jsonl"
                done = {r["workflow_id"]: r for r in latest_rows(output)}
                failed = [r for r in rows.values() if r["valid"] is False]
                for row in failed:
                    wid = row["workflow_id"]
                    digest = canonical_hash(row)
                    if wid in done:
                        if done[wid]["source_sha256"] != digest:
                            raise ValueError("Repair source changed")
                        continue
                    repair = repair_identifiers(row["generated_sysml_raw"])
                    status, validation = validator._check(repair.text, "repaired")
                    if status != "ok":
                        raise RuntimeError(f"Repair validation infrastructure error: {validation}")
                    scores = {}
                    if validation["valid"]:
                        scores, status = semantic.evaluate(
                            {"generated_sysml": repair.text,
                             "reference_sysml": row["reference_sysml"]}, {"valid": True})
                        if status != "ok":
                            raise RuntimeError(f"Semantic evaluation failed: {scores}")
                    append_jsonl(output, {
                        "workflow_id": wid, "source_sha256": digest,
                        "repaired_sysml": repair.text, "repair": repair.as_dict(),
                        "valid": validation["valid"], "validation": validation,
                        "similarity": scores,
                    })
                    print(f"{model}/{method} {wid}: repaired_valid={validation['valid']}", flush=True)
                repaired = latest_rows(output)
                rescued = sum(r["valid"] is True for r in repaired)
                summary = {
                    "model": model, "method": method, "count": 1000,
                    "original_valid": 1000 - len(failed), "attempted": len(failed),
                    "rescued": rescued, "remaining_invalid": len(failed) - rescued,
                    "postrepair_valid": 1000 - len(failed) + rescued,
                    "scope": "Repair invalid outputs only; raw and token-recovery artifacts unchanged",
                }
                write_json(directory / "summary.json", summary)
                summaries.append(summary)
                print(summary, flush=True)
    finally:
        validator.close()
    write_json(ROOT / "eval_1000/postrepair_summary.json", summaries)


if __name__ == "__main__":
    main()
