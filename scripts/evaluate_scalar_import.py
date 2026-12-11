"""Reevaluate invalid outputs after adding only the ScalarValues wildcard import."""
from __future__ import annotations

import argparse
import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from experiment_runner.evaluation import code_fingerprint
from experiment_runner.evaluators import SemanticSimilarity, SyntacticValidity
from experiment_runner.extract import extract_sysml
from experiment_runner.postprocess import _tokenize
from experiments.rag_retrieval.corpus import sha256_file
from experiments.rag_retrieval.runner import (
    append_jsonl, canonical_hash, export_results, latest_rows, load_json,
    run_lock, summarize_rows, write_json,
)
from rag_experiments.run_experiment import inside
from tqdm import tqdm


def add_scalar_import(text):
    """Insert a top-level wildcard import; do not modify any other text."""
    tokens = _tokenize(text)
    depth = 0
    for i, (_, value, _, _) in enumerate(tokens):
        if value == "{":
            depth += 1
        elif value == "}":
            depth = max(0, depth - 1)
        elif depth == 0 and value == "import":
            if [token[1] for token in tokens[i:i + 5]] == [
                    "import", "ScalarValues", "::", "*", ";"]:
                return text, False
    if not text.strip():
        return text, False
    return "private import ScalarValues::*;\n" + text, True


def evaluate(run_dir, baseline_dir, workers=1):
    if type(workers) is not int or workers < 1:
        raise ValueError("workers must be a positive integer")
    run_dir, baseline_dir = inside(run_dir), inside(baseline_dir)
    if baseline_dir.parent != run_dir / "evaluations":
        raise ValueError("Baseline must be an evaluation within the generation directory")
    with run_lock(run_dir):
        run_cfg = load_json(run_dir / "configuration.json")
        baseline_cfg = load_json(baseline_dir / "configuration.json")
        if baseline_cfg.get("post_repair") is not False:
            raise ValueError("Baseline must be a raw evaluation")
        if baseline_cfg.get("code_fingerprint") != code_fingerprint():
            raise ValueError("Current evaluation code differs from the baseline")
        if type(baseline_cfg.get("load_mosaico_library")) is not bool:
            raise ValueError("Baseline must explicitly record its MOSAICO setting")
        source = latest_rows(run_dir / "results.jsonl")
        baseline = latest_rows(baseline_dir / "results.jsonl")
        source_by_id = {r["workflow_id"]: r for r in source}
        base_by_id = {r["workflow_id"]: r for r in baseline}
        test_ids = run_cfg.get("test_ids")
        if (not source or not isinstance(test_ids, list) or len(test_ids) != len(set(test_ids))
                or set(test_ids) != set(source_by_id) or set(source_by_id) != set(base_by_id)
                or any(r.get("generation_error") for r in source)):
            raise ValueError("Baseline or generation run is incomplete or contains failed generations")
        for wid, record in base_by_id.items():
            if record.get("valid") not in (True, False) or type(record.get("valid")) is not bool:
                raise ValueError(f"Unresolved baseline validity: {wid}")
            if record.get("generation_sha256") != canonical_hash(source_by_id[wid]):
                raise ValueError(f"Baseline generation fingerprint differs: {wid}")
        policy = {
            "policy": "scalar_values_import_on_baseline_invalid",
            "source_evaluation": str(baseline_dir),
            "source_evaluation_sha256": sha256_file(baseline_dir / "results.jsonl"),
            "source_configuration": baseline_cfg,
            "evaluation_code_fingerprint": code_fingerprint(),
            "script_sha256": sha256_file(Path(__file__)),
            "workers": workers,
            "valid_outputs_reused": True,
            "no_other_repairs": True,
        }
        output = run_dir / "evaluations" / f"scalar_{canonical_hash(policy)[:12]}"
        output.mkdir(exist_ok=True)
        config_path = output / "configuration.json"
        if config_path.exists() and load_json(config_path) != policy:
            raise ValueError("Saved scalar evaluation configuration differs")
        write_json(config_path, policy)
        done = {r["workflow_id"]: r for r in latest_rows(output / "results.jsonl")}
        invalid = [r for r in baseline if r["valid"] is False]
        invalid_ids = {r["workflow_id"] for r in invalid}
        if set(done) - invalid_ids:
            raise ValueError("Saved scalar results include unexpected workflows")
        for wid, record in done.items():
            if record.get("baseline_sha256") != canonical_hash(base_by_id[wid]):
                raise ValueError(f"Baseline result changed after scalar evaluation: {wid}")
        pending = [row for row in invalid if row["workflow_id"] not in done]
        local = threading.local()
        validators = []
        validators_lock, semantic_lock = threading.Lock(), threading.Lock()
        semantic = SemanticSimilarity(scoring=baseline_cfg["scoring"])

        def recheck(base):
            if not hasattr(local, "syntax"):
                local.syntax = SyntacticValidity(
                    validation_timeout=baseline_cfg["validation_timeout"],
                    load_mosaico_library=baseline_cfg["load_mosaico_library"])
                with validators_lock:
                    validators.append(local.syntax)
            raw = extract_sysml(base["generated_sysml_raw"])
            repaired, added = add_scalar_import(raw)
            validation, status = local.syntax.evaluate(
                {"generated_sysml": repaired, "raw_response": repaired}, {})
            if status != "ok" or validation["raw_status"] in ("exception", "timeout"):
                raise RuntimeError(f"Validator infrastructure failure for {base['workflow_id']}: {validation}")
            if type(validation.get("valid")) is not bool:
                raise RuntimeError(f"Unresolved validity for {base['workflow_id']}: {validation}")
            similarity = {"action_similarity": 0.0, "workflow_similarity": 0.0}
            if validation["valid"]:
                with semantic_lock:
                    similarity, status = semantic.evaluate(
                        {"generated_sysml": repaired, "reference_sysml": base["reference_sysml"]},
                        {"valid": True})
                if status != "ok":
                    raise RuntimeError(f"Semantic evaluation failed for {base['workflow_id']}: {similarity}")
            else:
                status = "skipped"
            return {
                **base, "baseline_sha256": canonical_hash(base),
                "scalar_import_added": added, "scalar_evaluated_sysml": repaired,
                "valid": validation["valid"], "validation": validation,
                "similarity": similarity, "similarity_status": status,
            }

        try:
            with tqdm(total=len(invalid), initial=len(done), desc="Rechecking invalid", unit="workflow") as bar:
                if workers == 1:
                    for row in pending:
                        append_jsonl(output / "results.jsonl", recheck(row))
                        bar.update()
                else:
                    with ThreadPoolExecutor(max_workers=workers) as pool:
                        iterator = iter(pending)
                        active = {pool.submit(recheck, next(iterator))
                                  for _ in range(min(workers, len(pending)))}
                        while active:
                            finished, active = wait(active, return_when=FIRST_COMPLETED)
                            for future in finished:
                                append_jsonl(output / "results.jsonl", future.result())
                                bar.update()
                                row = next(iterator, None)
                                if row is not None:
                                    active.add(pool.submit(recheck, row))
        finally:
            for validator in validators:
                validator.close()
        reevaluated = {r["workflow_id"]: r for r in latest_rows(output / "results.jsonl")}
        if set(reevaluated) != invalid_ids:
            raise RuntimeError("Scalar evaluation is incomplete")
        if invalid:
            export_results(output)
        combined = [reevaluated.get(row["workflow_id"], row) for row in baseline]
        before, after = summarize_rows(baseline), summarize_rows(combined)
        for summary, rows in ((before, baseline), (after, combined)):
            valid = [r for r in rows if r["valid"]]
            summary["structural_similarity_overall"] = sum(
                float(r.get("similarity", {}).get("structural_similarity") or 0) for r in rows) / len(rows)
            summary["structural_similarity_valid_only"] = (
                sum(float(r.get("similarity", {}).get("structural_similarity") or 0)
                    for r in valid) / len(valid) if valid else None)
        recovered = sum(r["valid"] for r in reevaluated.values())
        summary = {
            "policy": policy, "baseline": before, "after_scalar_import": after,
            "reused_baseline_valid": len(baseline) - len(invalid),
            "rechecked_baseline_invalid": len(invalid),
            "scalar_import_added": sum(r["scalar_import_added"] for r in reevaluated.values()),
            "newly_valid": recovered,
            "validity_gain_percentage_points": after["valid_percent"] - before["valid_percent"],
            "caveat": "Previously valid results are reused; rechecked results use fresh persistent kernels.",
        }
        write_json(output / "summary.json", summary)
    print(output / "summary.json")
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--baseline-dir", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    evaluate(args.run_dir, args.baseline_dir, args.workers)


if __name__ == "__main__":
    main()
