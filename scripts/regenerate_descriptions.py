"""Recover selected descriptions without modifying source SysML or benchmark data."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

from eval.workflow_parser import parse_sysml_workflow
from experiments.rag_retrieval.runner import (
    append_jsonl, load_json, run_lock, write_json,
)
from scripts.enrich_detailed_description import is_valid_description
from scripts.enrich_openrouter import OpenRouterClient
from scripts.enrich_sapsam import DESCRIPTION_PROMPT


COVERAGE_REMINDER = """
Describe EVERY declared activity, including repeated activities and activities
that are disconnected from the main execution path. Preserve each occurrence
as a distinct step rather than collapsing many activities into a vague summary.
Use a complete natural-language sentence for each activity, explaining its
description rather than listing source identifiers.
If an activity or group is disconnected, describe it separately as an activity
with unspecified placement; do not invent connections, order, or reachability.
Only describe ordering and branching where the source explicitly represents it.
"""


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_selected(path):
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle, strict=True)
        if reader.fieldnames != ["workflow_id", "sysml_model"]:
            raise ValueError("Expected workflow_id,sysml_model columns")
        rows = list(reader)
    if not rows:
        raise ValueError("No selected workflows")
    seen = set()
    for row in rows:
        if None in row or not all(row.values()):
            raise ValueError("Malformed or empty CSV field")
        if row["workflow_id"] in seen:
            raise ValueError(f"Duplicate ID: {row['workflow_id']}")
        seen.add(row["workflow_id"])
    return rows


def build_prompt(sysml, cover_all=False):
    template = DESCRIPTION_PROMPT
    if cover_all:
        template = template.replace(
            "SysML workflow:\n", COVERAGE_REMINDER + "\nSysML workflow:\n", 1
        )
    prompt = template.format(sysml=sysml)
    if not prompt.endswith(sysml + "\n"):
        raise ValueError("SysML was not inserted intact into the prompt")
    transported = json.loads(json.dumps({"content": prompt}, ensure_ascii=False))
    if transported["content"] != prompt:
        raise ValueError("Prompt JSON round-trip failed")
    return prompt


def validate_description(result, action_count):
    if result["finish_reason"] != "stop":
        raise ValueError(f"Incomplete response: finish_reason={result['finish_reason']!r}")
    text = result["text"].strip()
    if not is_valid_description(text):
        raise ValueError("Empty, error-shaped, or formatted description")
    minimum_words = max(8, action_count * 3)
    if len(text.split()) < minimum_words:
        raise ValueError(
            f"Suspiciously short: {len(text.split())} words for {action_count} actions "
            f"(screening minimum {minimum_words})"
        )
    if text[-1] not in '.!?"\u201d':
        raise ValueError("Description does not end with sentence punctuation")
    if "\x00" in text:
        raise ValueError("Description contains a NUL character")
    return text


def export_csv(path, rows, accepted):
    fields = ["workflow_id", "sysml_model", "detailed_description"]
    expected = [
        {**row, "detailed_description": accepted[row["workflow_id"]]["description"]}
        for row in rows if row["workflow_id"] in accepted
    ]
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=fields)
    writer.writeheader()
    writer.writerows(expected)
    text = buffer.getvalue()
    actual = list(csv.DictReader(io.StringIO(text, newline=""), strict=True))
    if actual != expected:
        raise ValueError("Export CSV round-trip changed IDs, SysML, or descriptions")
    temporary = path.with_suffix(".csv.tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    temporary.replace(path)


def recover(row, args):
    sysml = row["sysml_model"]
    workflow = parse_sysml_workflow(sysml)
    action_count = len(workflow["actions"])
    prompt = build_prompt(sysml, args.cover_all)
    history = []
    client = OpenRouterClient(args.model, args.provider, args.timeout)
    try:
        for attempt in range(1, args.attempts + 1):
            result = None
            try:
                result = client.generate(prompt, args.max_tokens)
                description = validate_description(result, action_count)
            except (ValueError, requests.RequestException) as exc:
                history.append({"attempt": attempt, "error": str(exc), "response": result})
                continue
            history.append({"attempt": attempt, "response": result})
            return {
                "workflow_id": row["workflow_id"], "source_sha256": digest(sysml),
                "prompt_sha256": digest(prompt), "prompt": prompt, "action_count": action_count,
                "status": "accepted", "description": description, "attempts": history,
            }
    finally:
        client.session.close()
    return {
        "workflow_id": row["workflow_id"], "source_sha256": digest(sysml),
        "prompt_sha256": digest(prompt), "prompt": prompt, "action_count": action_count,
        "status": "failed", "attempts": history,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("dataset/incomplete_descriptions_sysml.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("dataset/description_recovery/run001"))
    parser.add_argument("--model", default="nvidia/nemotron-3.5-super-vl")
    parser.add_argument("--provider", default="together")
    parser.add_argument("--max-tokens", type=int, default=16384)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--attempts", type=int, default=3)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--cover-all", action="store_true",
                        help="Explicitly describe disconnected and repeated activities")
    args = parser.parse_args()
    if min(args.max_tokens, args.timeout, args.attempts, args.concurrency) < 1:
        parser.error("Token limit, timeout, attempts, and concurrency must be positive")
    rows = load_selected(args.input)
    for row in rows:
        build_prompt(row["sysml_model"], args.cover_all)
    if not args.allow_paid or not os.environ.get("OPENROUTER_API_KEY"):
        parser.error("--allow-paid and OPENROUTER_API_KEY are required")
    config = {
        "source_sha256": digest(args.input.read_text(encoding="utf-8")),
        "prompt_sha256": digest(DESCRIPTION_PROMPT),
        "model": args.model, "provider": args.provider, "max_tokens": args.max_tokens,
        "validation": "stop-only; plain text; >= max(8, 3 * parsed actions) words; sentence ending; CSV round-trip",
    }
    if args.cover_all:
        config["coverage_reminder_sha256"] = digest(COVERAGE_REMINDER)
    directory = args.output_dir
    directory.mkdir(parents=True, exist_ok=True)
    with run_lock(directory):
        configuration = directory / "configuration.json"
        if configuration.exists() and load_json(configuration) != config:
            raise ValueError("Recovery configuration changed; use a new output directory")
        write_json(configuration, config)
        checkpoint = directory / "attempts.jsonl"
        accepted = {}
        if checkpoint.exists():
            for line in checkpoint.read_text(encoding="utf-8").splitlines():
                record = json.loads(line)
                if record["status"] == "accepted":
                    accepted[record["workflow_id"]] = record
        pending = [row for row in rows if row["workflow_id"] not in accepted]
        print(f"Preserved {len(accepted)}; regenerating {len(pending)}", flush=True)
        failures = []
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            futures = {pool.submit(recover, row, args): row["workflow_id"] for row in pending}
            for future in as_completed(futures):
                record = future.result()
                append_jsonl(checkpoint, record)
                if record["status"] == "accepted":
                    accepted[record["workflow_id"]] = record
                else:
                    failures.append(record["workflow_id"])
                export_csv(directory / "corrected_descriptions.csv", rows, accepted)
                print(
                    f"{record['workflow_id']}: {record['status']}; "
                    f"accepted {len(accepted)}/{len(rows)}; failed {len(failures)}",
                    flush=True,
                )
        export_csv(directory / "corrected_descriptions.csv", rows, accepted)
        write_json(directory / "summary.json", {
            "selected": len(rows), "accepted": len(accepted), "failed_ids": failures,
            "complete": len(accepted) == len(rows), "csv_round_trip": True,
            "source_sysml_unchanged": True,
            "semantic_completeness": "Not guaranteed by automated length/format checks; review required",
        })
        if len(accepted) != len(rows):
            raise SystemExit("Recovery incomplete; rerun the same command to retry failed cases")


if __name__ == "__main__":
    main()
