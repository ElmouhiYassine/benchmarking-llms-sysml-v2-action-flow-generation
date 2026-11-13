"""Prepare separate import-only postprocessed copies of completed generation runs."""
from __future__ import annotations

import argparse
from pathlib import Path

from experiment_runner.extract import extract_sysml
from experiment_runner.postprocess import add_missing_imports
from experiments.rag_retrieval.corpus import sha256_file
from experiments.rag_retrieval.runner import (
    append_jsonl, canonical_hash, export_results, latest_rows, load_json,
    run_lock, write_json,
)
from rag_experiments.run_experiment import inside


def prepare(source, expected_count=500):
    source = inside(source)
    destination = inside(source.with_name(source.name + "_imports_only"))
    if destination.exists():
        raise FileExistsError(f"Import-completed run already exists: {destination}")
    with run_lock(source):
        rows = latest_rows(source / "results.jsonl")
        if len(rows) != expected_count or any(r.get("generation_error") for r in rows):
            raise ValueError(f"Expected {expected_count} completed generations in {source}")
        source_hash = sha256_file(source / "results.jsonl")
        configuration = load_json(source / "configuration.json")
        completed = []
        counts = {"changed_workflows": 0, "MOSAICO": 0, "ScalarValues": 0}
        for row in rows:
            text = extract_sysml(row["generated_sysml_raw"])
            result = add_missing_imports(text)
            if not result.changes and not text.strip():
                raise ValueError(f"Empty extracted output: {row['workflow_id']}")
            added = [change[2] for change in result.changes]
            counts["changed_workflows"] += bool(added)
            for library in added:
                counts[library] += 1
            completed.append({
                **row,
                "generated_sysml_raw": result.text,
                "original_generated_sysml_raw": row["generated_sysml_raw"],
                "source_generation_sha256": canonical_hash(row),
                "import_completion": {"added": added},
            })
        policy = {
            "policy": "imports_only",
            "source_directory": str(source),
            "source_results_sha256": source_hash,
            "required_imports": ["MOSAICO", "ScalarValues"],
            "no_other_repairs": True,
        }
        destination.mkdir()
        with run_lock(destination):
            write_json(destination / "configuration.json", {
                **configuration, "post_repair": True, "postprocessing": policy,
            })
            for row in completed:
                append_jsonl(destination / "results.jsonl", row)
            export_results(destination)
            write_json(destination / "import_completion_summary.json", {
                **policy, "count": len(completed), **counts,
            })
        if sha256_file(source / "results.jsonl") != source_hash:
            raise ValueError(f"Source changed during import completion: {source}")
    print(f"{destination}: {counts}")
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, default=500)
    args = parser.parse_args()
    if args.expected_count < 1:
        parser.error("--expected-count must be positive")
    prepare(args.source_dir, args.expected_count)


if __name__ == "__main__":
    main()
