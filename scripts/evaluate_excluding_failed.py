"""Evaluate a separate snapshot with explicitly excluded failed generations."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from experiments.rag_retrieval.corpus import sha256_file
from experiments.rag_retrieval.runner import canonical_hash, latest_rows, load_json, run_lock, write_json
from rag_experiments.run_experiment import evaluate_outputs, inside


def prepare(source, excluded_ids):
    source = inside(source)
    if not (source / "configuration.json").is_file():
        raise FileNotFoundError(f"Run configuration missing: {source}")
    if not excluded_ids or len(excluded_ids) != len(set(excluded_ids)):
        raise ValueError("Provide unique failed workflow IDs to exclude")
    destination = inside(source.with_name(
        source.name + "_excluding_failed_" + canonical_hash(sorted(excluded_ids))[:12]))
    with run_lock(source):
        config = load_json(source / "configuration.json")
        rows = latest_rows(source / "results.jsonl")
        by_id = {row["workflow_id"]: row for row in rows}
        test_ids = config.get("test_ids")
        if (not isinstance(test_ids, list) or not test_ids
                or len(test_ids) != len(set(test_ids)) or set(by_id) != set(test_ids)):
            raise ValueError("Source generation IDs do not match the complete configured cohort")
        failures = {wid for wid, row in by_id.items() if row.get("generation_error")}
        if failures != set(excluded_ids):
            raise ValueError(f"Excluded IDs must match all current failures: {sorted(failures)}")
        kept = [row for row in rows if row["workflow_id"] not in failures]
        if not kept:
            raise ValueError("No successful generations remain")
        policy = {
            "policy": "exclude_failed_generations",
            "source_directory": str(source),
            "source_results_sha256": sha256_file(source / "results.jsonl"),
            "source_configuration_sha256": canonical_hash(config),
            "excluded": [{"workflow_id": wid, "generation_error": by_id[wid]["generation_error"]}
                         for wid in sorted(failures)],
            "included_count": len(kept),
        }
        snapshot_config = {
            **config, "test_ids": [wid for wid in test_ids if wid not in failures],
            "subset_selection": policy,
        }
        destination.mkdir(exist_ok=True)
        with run_lock(destination):
            config_path, result_path = destination / "configuration.json", destination / "results.jsonl"
            if config_path.exists():
                if load_json(config_path) != snapshot_config:
                    raise ValueError("Existing subset configuration differs from source")
            else:
                if result_path.exists():
                    raise ValueError("Subset results exist without a configuration")
                write_json(config_path, snapshot_config)
            if result_path.exists():
                if canonical_hash(latest_rows(result_path)) != canonical_hash(kept):
                    raise ValueError("Existing subset results differ from source")
            else:
                temporary = result_path.with_suffix(".jsonl.tmp")
                with temporary.open("w", encoding="utf-8") as handle:
                    for row in kept:
                        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, result_path)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--exclude", action="append", required=True, metavar="WORKFLOW_ID")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--skip-mosaico-library", action="store_true")
    args = parser.parse_args(argv)
    if args.workers < 1:
        parser.error("--workers must be positive")
    destination = prepare(args.run_dir, args.exclude)
    cfg = load_json(destination / "configuration.json")["experiment"]
    print(f"Evaluating subset: {destination}", flush=True)
    evaluate_outputs(destination, cfg, workers=args.workers,
                     load_mosaico_library=False if args.skip_mosaico_library else None)


if __name__ == "__main__":
    main()
