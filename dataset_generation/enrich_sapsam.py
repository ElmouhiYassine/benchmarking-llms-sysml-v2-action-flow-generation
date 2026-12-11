"""Efficient one-call SAP-SAM workflow-description enrichment."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from eval.workflow_parser import (
    _find_matching_brace,
    _mask_strings_and_comments,
    parse_sysml_workflow,
)
from dataset_generation.ollama_client import LocalLLMClient
from dataset_generation.enrich_detailed_description import is_valid_description


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "dataset preparation/sapsam_sysmlv2.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "dataset preparation/sapsam_sysmlv2_enriched.csv"
DEFAULT_CHECKPOINT = PROJECT_ROOT / "dataset preparation/sapsam_sysmlv2_enrichment_v3.checkpoint.jsonl"
ENRICHMENT_MODEL = "gemma3:12b"
KEEP_ALIVE = "30m"
NUM_CTX = 8192
NUM_PREDICT = 2048
DEFAULT_WORKERS = 2



DESCRIPTION_PROMPT = """You are given a SysML v2 workflow.

Produce a natural-language detailed description of the process represented by
the workflow. The description will later be used as input to an LLM that must
reconstruct the workflow, so preserve the important workflow semantics,
action granularity, and execution structure.

Use action names, descriptions, and workflow context to explain the process
clearly. When the purpose of an action is underspecified, describe its role
in the execution sequence without assigning unsupported functionality.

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
When a condition, loop, parallel behavior, synchronization, or termination
behavior is not explicitly represented in the workflow, do not infer it.
Do not introduce dependencies or synchronization requirements that are
not represented in the workflow.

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


TEXT_IMPROVEMENT_PROMPT = """Review this SysML v2 workflow before its natural-language description is generated.

Return JSON only:
{{"package": null, "agents": [], "actions": [], "forks": [], "joins": [], "decisions": []}}

Rename every action, fork, join, or decision whose name is unnamed, opaque,
generic, or difficult to understand. In particular, do not leave actions with
names such as action1, unnamedAction, or similar placeholders.
Use concise valid SysML identifiers that describe the existing operation.
Also provide an improved description for actions whose current description is
missing, vague, or unclear.

When an action has a generic or unclear name and description, use its position
and relationships in the workflow to propose a neutral, meaningful name.
Do not invent specific operations, responsibilities, or domain details that
cannot be inferred from the original workflow. Prefer semantic faithfulness
over descriptive richness.

Use the full workflow context to normalize generic structural identifiers.
When the package and action definition use a placeholder such as
Unspecifiedpool, propose one concise, context-derived name in the package
field. When an agent or lane uses a placeholder such as unspecifiedLane,
propose a concise context-derived role name in the agents array only when the
workflow actions reasonably support that role. Do not invent an unrelated
actor. If no specific role is supported, use a neutral semantically useful
name such as workflowCoordinator. Preserve the number of agents and do not
add agents that are not present.

Do not add, remove, reorder, or reinterpret workflow elements. Do not change
control flow, conditions, outputs, or structure. Renaming an existing package,
action definition, or agent/lane is allowed, and all references must use the
new identifier. Every original_name must refer to an explicitly declared
existing element.

Ensure that all proposed identifiers are unique within their applicable
scope and do not conflict with existing declarations. Different workflow
elements must not accidentally receive the same identifier. Preserve valid
naming relationships already present in the original SysML.

The package field is either null or one object with original_name and new_name.
The agents field contains objects with original_name and new_name.
Copy every original_name exactly as it appears in the SysML workflow,
including capitalization.

Example action item:
{{"original_name": "action1", "new_name": "fetchCostumes",
  "description": "Fetch all costumes needed for the day."}}

Example node item:
{{"original_name": "fork1", "new_name": "costumePreparationFork"}}

SysML workflow:
{sysml}
"""


def load_rows(path: Path) -> tuple[List[str], List[Dict[str, str]]]:
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "sysml_model" not in reader.fieldnames:
            raise ValueError(f"Input must contain sysml_model: {path}")
        fields = list(reader.fieldnames)
        if "detailed_description" not in fields:
            fields.append("detailed_description")
        for field in (
            "enrichment_duration_seconds",
            "enrichment_eval_count",
            "enrichment_tokens_per_second",
        ):
            if field not in fields:
                fields.append(field)
        rows = list(reader)
    for row in rows:
        row.setdefault("detailed_description", "")
        row.setdefault("enrichment_duration_seconds", "")
        row.setdefault("enrichment_eval_count", "")
        row.setdefault("enrichment_tokens_per_second", "")
    return fields, rows


def write_rows(path: Path, fields: List[str], rows: List[Dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def eligible(workflow: Dict[str, Any]) -> bool:
    regular_actions = sum(
        action.get("type", "").lower() != "decisionstep"
        for action in workflow.get("actions", {}).values()
    )
    return regular_actions >= 4 and (
        bool(workflow.get("forks")) or bool(workflow.get("decisions"))
    )


def row_key(row: Dict[str, str], index: int) -> str:
    return row.get("origin", "").strip() or f"row_{index}"


def source_hash(sysml: str) -> str:
    return hashlib.sha256(sysml.encode("utf-8")).hexdigest()


def load_checkpoint(path: Path) -> Dict[str, Dict[str, Any]]:
    if not path.exists():
        return {}
    latest = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                latest[record["key"]] = record
    return latest


def append_checkpoint(handle, record: Dict[str, Any]) -> None:
    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.flush()
    os.fsync(handle.fileno())


def parse_json_response(response: str) -> Dict[str, Any]:
    text = response.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("name-improvement response must be an object")
    return value


SYSML_KEYWORDS = {
    "fork", "join", "merge", "decide", "action", "done", "start", "then",
    "first", "if", "else", "def", "part", "package", "import", "private",
}


def replace_identifier(sysml: str, old: str, new: str) -> str:
    masked = _mask_strings_and_comments(sysml)
    matches = list(re.finditer(rf"\b{re.escape(old)}\b", masked))
    for match in reversed(matches):
        sysml = sysml[:match.start()] + new + sysml[match.end():]
    return sysml


def resolve_identifier(sysml: str, proposed: str) -> str:
    masked = _mask_strings_and_comments(sysml)
    identifiers = {
        match.group(0)
        for match in re.finditer(r"\b[A-Za-z_]\w*\b", masked)
    }
    if proposed in identifiers:
        return proposed
    matches = sorted(
        identifier
        for identifier in identifiers
        if identifier.casefold() == proposed.casefold()
    )
    if len(matches) == 1:
        return matches[0]
    return proposed


def resolve_action_identifier(sysml: str, proposed: str) -> str:
    masked = _mask_strings_and_comments(sysml)
    declared = [
        match.group(1)
        for match in re.finditer(
            r"\baction\s+([A-Za-z_]\w*)\b[^{]*\{", masked, re.DOTALL
        )
    ]
    if proposed in declared:
        return proposed
    matches = sorted(
        name for name in set(declared) if name.casefold() == proposed.casefold()
    )
    return matches[0] if len(matches) == 1 else proposed


def normalize_unspecified_lane(sysml: str) -> str:
    lane = resolve_identifier(sysml, "unspecifiedLane")
    if lane == "unspecifiedLane" and not re.search(
        rf"\b{re.escape(lane)}\b", _mask_strings_and_comments(sysml)
    ):
        matches = [
            identifier
            for identifier in set(
                match.group(0)
                for match in re.finditer(
                    r"\b[A-Za-z_]\w*\b", _mask_strings_and_comments(sysml)
                )
            )
            if identifier.casefold() == "unspecifiedlane"
        ]
        if len(matches) != 1:
            return sysml
        lane = matches[0]
    if lane.casefold() != "unspecifiedlane":
        return sysml
    identifiers = {
        match.group(0)
        for match in re.finditer(r"\b[A-Za-z_]\w*\b", _mask_strings_and_comments(sysml))
    }
    suffix = 1
    replacement = f"workflowCoordinator{suffix}"
    while replacement in identifiers:
        suffix += 1
        replacement = f"workflowCoordinator{suffix}"
    return replace_identifier(sysml, lane, replacement)


def replace_action_description(sysml: str, name: str, description: str) -> str:
    masked = _mask_strings_and_comments(sysml)
    match = re.search(
        rf"\baction\s+{re.escape(name)}\b[^\{{]*\{{",
        masked,
    )
    if not match:
        raise ValueError(f"action declaration not found: {name}")
    opening = masked.find("{", match.start(), match.end())
    closing = _find_matching_brace(masked, opening)
    body = sysml[opening + 1:closing]
    escaped = description.replace("\\", "\\\\").replace('"', '\\"')
    assignment = re.compile(
        r'(\b(?:::>>\s*)?description\s*=\s*)"(?:[^"\\]|\\.)*"',
        re.DOTALL,
    )
    if assignment.search(body):
        body = assignment.sub(
            lambda m: f'{m.group(1)}"{escaped}"', body, count=1
        )
    else:
        body = f'\n            description = "{escaped}";{body}'
    return sysml[:opening + 1] + body + sysml[closing:]


def apply_text_improvements(sysml: str, changes: Dict[str, Any]) -> str:
    original_sysml = sysml
    structural = []
    package_change = changes.get("package")
    if package_change:
        if not isinstance(package_change, dict):
            raise ValueError(f"invalid package improvement: {package_change}")
        structural.append(package_change)
    action_def_change = changes.get("action_def")
    if action_def_change:
        if not isinstance(action_def_change, dict):
            raise ValueError(f"invalid action_def improvement: {action_def_change}")
        structural.append(action_def_change)
    structural.extend(changes.get("agents", []))
    all_nodes = (
        list(changes.get("actions", []))
        + list(changes.get("forks", []))
        + list(changes.get("joins", []))
        + list(changes.get("decisions", []))
    )
    rename_map = {}
    used_targets = set()
    for item in structural + all_nodes:
        proposed_old = item.get("original_name")
        old = proposed_old
        new = item.get("new_name", old)
        if not old or not re.fullmatch(r"[A-Za-z_]\w*", new):
            raise ValueError(f"invalid improved identifier: {item}")
        if old in SYSML_KEYWORDS:
            continue
        old = (
            resolve_action_identifier(sysml, old)
            if any(item is action for action in changes.get("actions", []))
            else resolve_identifier(sysml, old)
        )
        if new != old:
            if old in rename_map:
                continue
            base = new
            suffix = 2
            while new.casefold() in used_targets:
                new = f"{base}{suffix}"
                suffix += 1
            rename_map[old] = new
            used_targets.add(new.casefold())
    if len(set(rename_map.values())) != len(rename_map):
        raise ValueError("improved identifiers collide")
    for old, new in rename_map.items():
        sysml = replace_identifier(sysml, old, new)
    sysml = normalize_unspecified_lane(sysml)
    described_actions = set()
    for item in changes.get("actions", []):
        description = item.get("description", "").strip()
        if description:
            original_name = resolve_action_identifier(
                original_sysml, item["original_name"]
            )
            if original_name in described_actions:
                continue
            described_actions.add(original_name)
            name = rename_map.get(
                original_name, original_name
            )
            sysml = replace_action_description(sysml, name, description)
    return sysml


def make_client(args: argparse.Namespace) -> LocalLLMClient:
    return LocalLLMClient(
        model_name=ENRICHMENT_MODEL,
        temperature=args.temperature,
        keep_alive=KEEP_ALIVE,
        num_ctx=NUM_CTX,
        num_predict=NUM_PREDICT,
        seed=args.seed,
    )


def generate_one(
    index: int,
    row: Dict[str, str],
    args: argparse.Namespace,
) -> Dict[str, Any]:
    client = make_client(args)
    original_sysml = row["sysml_model"]
    started = time.perf_counter()
    response = None
    last_error = ""
    for _ in range(args.max_retries):
        try:
            response = client.generate_with_metadata(
                TEXT_IMPROVEMENT_PROMPT.format(sysml=original_sysml)
            )
            break
        except Exception as exc:
            last_error = str(exc)
    if response is None:
        raise RuntimeError(
            f"Ollama request failed after {args.max_retries} attempts: {last_error}"
        )
    improvements = parse_json_response(response.get("response", ""))
    improved_sysml = apply_text_improvements(original_sysml, improvements)
    parse_sysml_workflow(improved_sysml)

    description_response = None
    for _ in range(args.max_retries):
        try:
            description_response = client.generate_with_metadata(
                DESCRIPTION_PROMPT.format(sysml=improved_sysml)
            )
            break
        except Exception as exc:
            last_error = str(exc)
    if description_response is None:
        raise RuntimeError(
            f"description request failed after {args.max_retries} attempts: "
            f"{last_error}"
        )
    duration = time.perf_counter() - started
    description = str(description_response.get("response", "")).strip()
    if not is_valid_description(description):
        raise ValueError("Ollama returned an empty, error-shaped, or formatted description")
    eval_duration = (
        (response.get("eval_duration") or 0)
        + (description_response.get("eval_duration") or 0)
    )
    eval_count = (
        (response.get("eval_count") or 0)
        + (description_response.get("eval_count") or 0)
    )
    tokens_per_second = (
        eval_count / (eval_duration / 1_000_000_000)
        if eval_count and eval_duration
        else None
    )
    return {
        "index": index,
        "description": description,
        "sysml_model": improved_sysml,
        "duration": duration,
        "total_duration": response.get("total_duration"),
        "load_duration": response.get("load_duration"),
        "prompt_eval_duration": response.get("prompt_eval_duration"),
        "eval_duration": eval_duration,
        "prompt_eval_count": response.get("prompt_eval_count"),
        "eval_count": eval_count,
        "tokens_per_second": tokens_per_second,
    }


def process(args: argparse.Namespace) -> None:
    fields, rows = load_rows(Path(args.input))
    latest = load_checkpoint(Path(args.checkpoint)) if args.resume else {}
    selected = []
    for index, row in enumerate(rows):
        if eligible(parse_sysml_workflow(row["sysml_model"])):
            selected.append((index, row))

    total = len(selected) if args.limit is None else min(args.limit, len(selected))
    pending = []
    processed = 0
    errors = 0
    durations: List[float] = []
    print(
        f"SAPSAM eligible workflows: {len(selected)}/{len(rows)} | "
        f"model={ENRICHMENT_MODEL} | workers={args.workers}"
    )
    warmup_client = make_client(args)
    warmup_client.generate_with_metadata(
        DESCRIPTION_PROMPT.format(
            sysml=(
                "package Warmup { action def Warmup { "
                "action prepare; first start then prepare; first prepare then done; "
                "} }"
            )
        )
    )
    print("Warm-up complete; normal request timing starts now.")

    with Path(args.checkpoint).open("a", encoding="utf-8") as checkpoint:
        for position, (index, row) in enumerate(selected[:total], start=1):
            key = row_key(row, index)
            digest = source_hash(row["sysml_model"])
            prior = latest.get(key, {})
            if (
                args.resume
                and prior.get("status") == "processed"
                and prior.get("source_hash") == digest
                and is_valid_description(prior.get("detailed_description"))
            ):
                row["detailed_description"] = prior["detailed_description"]
                row["sysml_model"] = prior.get(
                    "sysml_model", row["sysml_model"]
                )
                row["enrichment_duration_seconds"] = prior.get("duration", "")
                row["enrichment_eval_count"] = prior.get("eval_count", "")
                row["enrichment_tokens_per_second"] = prior.get(
                    "tokens_per_second", ""
                )
                processed += 1
                durations.append(prior.get("duration", 0.0))
                print(
                    f"[{position}/{total}] {key} | RESUMED | "
                    f"processed={processed} errors={errors}"
                )
            else:
                pending.append((position, index, row, key, digest))

        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {
                executor.submit(generate_one, index, row, args): (
                    position, index, row, key, digest
                )
                for position, index, row, key, digest in pending
            }
            for future in as_completed(futures):
                position, index, row, key, digest = futures[future]
                try:
                    result = future.result()
                    row["detailed_description"] = result["description"]
                    row["sysml_model"] = result["sysml_model"]
                    row["enrichment_duration_seconds"] = result["duration"]
                    row["enrichment_eval_count"] = result.get("eval_count", "")
                    row["enrichment_tokens_per_second"] = result.get(
                        "tokens_per_second", ""
                    )
                    append_checkpoint(
                        checkpoint,
                        {
                            "key": key,
                            "status": "processed",
                            "source_hash": digest,
                            "sysml_model": result["sysml_model"],
                            **result,
                        },
                    )
                    processed += 1
                    durations.append(result["duration"])
                    print(
                        f"[{position}/{total}] {key} | PROCESSED | "
                        f"processed={processed} errors={errors} "
                        f"seconds={result['duration']:.2f}"
                    )
                except Exception as exc:
                    errors += 1
                    append_checkpoint(
                        checkpoint,
                        {"key": key, "status": "error", "error": str(exc)},
                    )
                    print(
                        f"[{position}/{total}] {key} | ERROR | {exc} | "
                        f"processed={processed} errors={errors}"
                    )
                write_rows(Path(args.output), fields, [row for _, row in selected[:total]])

    write_rows(Path(args.output), fields, [row for _, row in selected[:total]])
    average = statistics.mean(durations) if durations else 0.0
    median = statistics.median(durations) if durations else 0.0
    rate = 3600 / average if average else 0.0
    print(
        f"Output: {args.output} | processed={processed} errors={errors} | "
        f"avg_seconds={average:.2f} median_seconds={median:.2f} "
        f"samples_per_hour={rate:.2f}"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--resume", action="store_true")
    return parser


if __name__ == "__main__":
    process(build_parser().parse_args())
