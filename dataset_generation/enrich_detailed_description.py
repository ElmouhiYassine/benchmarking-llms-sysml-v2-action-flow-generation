"""Shared detailed-description enrichment for already-enriched workflow CSVs."""

from __future__ import annotations

import csv
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List

from dataset_generation.ollama_client import LocalLLMClient


DESCRIPTION_PROMPT = """You are given a SysML v2 workflow.

Produce a natural-language detailed description of the process represented by
the workflow. The description will later be used as input to an LLM that must
reconstruct the workflow, so preserve the important workflow semantics,
action granularity, and execution structure.

Describe:
- how the process begins and the first activity performed;
- the actions that occur and their logical order;
- conditions and the alternative paths they create;
- repeated behavior, including what is repeated and the condition for
  continuing or ending the repetition;
- activities that occur in parallel and what must complete before processing
  continues;
- the final activity or result, when explicitly represented, and how the
  process ends.

Preserve distinct workflow actions as distinct semantic steps when they
represent different operations. Do not unnecessarily merge several actions
into a single vague statement.

Use natural process language rather than translating the syntax line by line.
Describe the meaning of the actions rather than mechanically repeating SysML
identifiers when natural wording is clear.

When a condition, loop, parallel behavior, synchronization, or termination
behavior is not explicitly represented in the workflow, do not infer it.

Do not:
- mention SysML syntax, action definitions, control-flow notation, or
  decision/fork/join nodes;
- describe Boolean outputs, variable names, or implementation details;
- invent actors, actions, conditions, error handling, retries, loops,
  parallelism, synchronization, or termination behavior;
- change, improve, simplify, or criticize the workflow;
- mention that you are analyzing code.

Return only the detailed description as plain text. Do not use Markdown,
code fences, headings, bullet points, or prefatory commentary.

SysML workflow:
{sysml}
"""


def build_description_prompt(sysml: str) -> str:
    return DESCRIPTION_PROMPT.format(sysml=sysml)


def is_valid_description(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    text = value.strip().lower()
    if text.startswith(("error:", "exception:", "failed:")):
        return False
    if "```" in value:
        return False
    return True


def load_rows(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    if path.suffix.lower() == ".json":
        with path.open(encoding="utf-8") as handle:
            records = json.load(handle)
        if not isinstance(records, list) or not records:
            raise ValueError(f"JSON dataset must contain a non-empty list: {path}")
        if not all(isinstance(record, dict) for record in records):
            raise ValueError(f"JSON dataset rows must be objects: {path}")
        fieldnames = list(records[0].keys())
        rows = [
            {
                field: "" if record.get(field) is None else str(record.get(field))
                for field in fieldnames
            }
            for record in records
        ]
    else:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise ValueError(f"CSV has no header: {path}")
            fieldnames = list(reader.fieldnames)
            rows = list(reader)

    if "sysml_model" not in fieldnames:
        raise ValueError(f"Dataset is missing sysml_model: {path}")
    if "detailed_description" not in fieldnames:
        raise ValueError(f"Dataset is missing detailed_description: {path}")
    return fieldnames, rows


def load_csv(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    """Backward-compatible alias for callers using the old helper name."""
    return load_rows(path)


def write_csv(path: Path, fieldnames: Iterable[str], rows: List[Dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(fieldnames))
        writer.writeheader()
        writer.writerows(rows)


def checkpoint_key(row: Dict[str, str], index: int) -> str:
    return row.get("origin", "").strip() or f"row_{index}"


def source_hash(sysml: str) -> str:
    return hashlib.sha256(sysml.encode("utf-8")).hexdigest()


def load_checkpoint(path: Path) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}
    latest: Dict[str, Dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                latest[str(record["key"])] = record
    return latest


def append_checkpoint(handle, record: Dict[str, Any]) -> None:
    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def enrich_csv(
    input_path: str | Path,
    output_path: str | Path,
    checkpoint_path: str | Path,
    model_name: str,
    temperature: float = 0.0,
    max_retries: int = 3,
    limit: int | None = None,
    resume: bool = False,
) -> None:
    input_path = Path(input_path)
    output_path = Path(output_path)
    checkpoint_path = Path(checkpoint_path)
    fieldnames, source_rows = load_rows(input_path)
    rows = [dict(row) for row in source_rows]
    latest = load_checkpoint(checkpoint_path) if resume else {}
    client = LocalLLMClient(model_name, temperature)
    count = len(rows) if limit is None else min(limit, len(rows))
    processed = 0
    errors = 0
    print(
        f"Starting enrichment: 0/{count} | processed=0 | errors=0 | "
        f"input={input_path}"
    )

    with checkpoint_path.open("a", encoding="utf-8") as checkpoint:
        for index, row in enumerate(rows[:count]):
            key = checkpoint_key(row, index)
            prior = latest.get(key, {})
            if prior.get("status") == "processed" and is_valid_description(
                prior.get("detailed_description")
            ) and prior.get("source_hash") == source_hash(row["sysml_model"]):
                row["detailed_description"] = prior["detailed_description"]
                processed += 1
                print(
                    f"[{index + 1}/{count}] {key} | "
                    f"RESUMED | processed={processed} | errors={errors}"
                )
                continue

            try:
                sysml = row["sysml_model"]
                prompt = build_description_prompt(sysml)
                description = ""
                last_error = ""
                for _ in range(max_retries):
                    try:
                        candidate = client.generate(prompt).strip()
                        if not is_valid_description(candidate):
                            raise ValueError(
                                "LLM returned empty, error-shaped, or formatted text"
                            )
                        description = candidate
                        break
                    except Exception as exc:
                        last_error = str(exc)
                if not description:
                    raise RuntimeError(
                        f"description generation failed after {max_retries} attempts: "
                        f"{last_error}"
                    )

                row["detailed_description"] = description
                append_checkpoint(
                    checkpoint,
                    {
                        "key": key,
                        "status": "processed",
                        "source_hash": source_hash(sysml),
                        "detailed_description": description,
                    },
                )
                processed += 1
                print(
                    f"[{index + 1}/{count}] {key} | "
                    f"PROCESSED | processed={processed} | errors={errors}"
                )
            except Exception as exc:
                errors += 1
                append_checkpoint(
                    checkpoint,
                    {"key": key, "status": "error", "error": str(exc)},
                )
                print(
                    f"[{index + 1}/{count}] {key} | ERROR | {exc} | "
                    f"processed={processed} | errors={errors}"
                )

            write_csv(output_path, fieldnames, rows)

    write_csv(output_path, fieldnames, rows)
    print(f"Input: {input_path}")
    print(f"Output: {output_path}")
    print(f"Checkpoint: {checkpoint_path}")
    print(f"Rows: {len(rows)} | processed: {processed} | errors: {errors}")
