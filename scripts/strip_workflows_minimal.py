"""Rewrite SysML workflows into the minimal format and validate them.

The minimal format keeps only what the evaluation reads: the package, the action
definition, `action NAME;` declarations (plus `out` parameters that decisions
reference) and the flow statements. Everything that comes from the MOSAICO
library is removed:

* `private import MOSAICO::*;`
* `part def X specializes SolutionAgent {}` and the agent instances
* `: Step`, `description = ...;`, `agent = ...;` and agent re-assignments
* `private import ScalarValues::*;` unless a scalar type (e.g. Boolean) is still used

Subcommands:
  transform  all_workflows.csv -> all_workflows_minimal.csv (+ audit JSON). The input is
             never modified and the output is never overwritten without --force.
  validate   run the SysML kernel on a CSV, resumable, without MOSAICO and without any
             import insertion, so a pass proves the minimal format is self-contained.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import queue
import re
import sys
import threading
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.workflow_parser import (  # noqa: E402
    _find_matching_brace,
    _mask_strings_and_comments,
    parse_sysml_workflow,
)

DEFAULT_INPUT = ROOT / "dataset" / "full" / "all_workflows.csv"
DEFAULT_OUTPUT = ROOT / "dataset" / "full" / "all_workflows_minimal.csv"

_AGENT_DEF = re.compile(
    r"\bpart\s+def\s+([A-Za-z_]\w*)\s+specializes\s+SolutionAgent\s*\{"
)
_INSTANCE = re.compile(
    r"(?m)^[ \t]*(?:part[ \t]+)?([A-Za-z_]\w*)[ \t]*:[ \t]*([A-Za-z_]\w*)[ \t]*;"
)
_ACTION = re.compile(
    r"\baction\s+(?!def\b)([A-Za-z_]\w*|'[^'\n]*')\s*(?::\s*Step\s*)?([;{])"
)
_ASSIGNMENT = re.compile(
    r"^\s*(?:(?:::>|:>>)\s*)?([A-Za-z_]\w*)\s*=(.*)$", re.DOTALL
)
_IMPORT = r"(?m)^[ \t]*private[ \t]+import[ \t]+{name}::\*[ \t]*;"
_SCALAR_TYPE = re.compile(
    r"\b(?:Boolean|Integer|Real|String|Natural|Positive|Number|Complex|Rational|"
    r"NumericalValue|ScalarValue|DateTime)\b|\bScalarValues\s*::"
)
_BLANK_RUNS = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)+")
_BARE_ACTION = r"[ \t]*action[ \t]+[A-Za-z_]\w*[ \t]*;"
_BETWEEN_BARE_ACTIONS = re.compile(
    rf"(?m)^({_BARE_ACTION})\n(?:[ \t]*\n)+(?={_BARE_ACTION})"
)


def _line_span(text, start, end):
    """Grow [start, end) to whole lines when only blanks surround it."""
    line_start = text.rfind("\n", 0, start) + 1
    if text[line_start:start].strip():
        return start, end
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end + 1
    if text[end:line_end].strip():
        return start, end
    return line_start, line_end


def _action_edit(text, masked, match, agent_instances):
    """Return (start, end, replacement) for one action declaration, or None."""
    name = match.group(1)
    start = match.start()
    if match.group(2) == ";":
        end = match.end()
        replacement = f"action {name};"
    else:
        opening = match.end() - 1
        closing = _find_matching_brace(masked, opening)
        body_masked = masked[opening + 1:closing]
        if "{" in body_masked:
            return None
        end = closing + 1
        kept = []
        position = opening + 1
        for piece in body_masked.split(";"):
            piece_start = position
            position += len(piece) + 1
            if not piece.strip():
                continue
            statement = text[piece_start:piece_start + len(piece)].strip()
            assignment = _ASSIGNMENT.match(piece)
            if assignment:
                left = assignment.group(1)
                right = assignment.group(2).strip()
                if left in ("description", "agent") or left in agent_instances \
                        or right in agent_instances:
                    continue
            kept.append(statement)
        if kept:
            line_start = text.rfind("\n", 0, start) + 1
            indent = re.match(r"[ \t]*", text[line_start:start]).group(0)
            inner = "".join(f"\n{indent}    {statement};" for statement in kept)
            replacement = f"action {name} {{{inner}\n{indent}}}"
        else:
            replacement = f"action {name};"
    if text[start:end] == replacement:
        return None
    return start, end, replacement


def strip_sysml(text: str) -> str:
    """Return the minimal-format version of one workflow. Idempotent."""
    masked = _mask_strings_and_comments(text)
    edits = []

    agent_types = {"SolutionAgent"}
    for match in _AGENT_DEF.finditer(masked):
        closing = _find_matching_brace(masked, match.end() - 1)
        agent_types.add(match.group(1))
        edits.append((*_line_span(text, match.start(), closing + 1), ""))

    agent_instances = set()
    for match in _INSTANCE.finditer(masked):
        if match.group(2) in agent_types:
            agent_instances.add(match.group(1))
            edits.append((*_line_span(text, match.start(), match.end()), ""))

    for match in _ACTION.finditer(masked):
        edit = _action_edit(text, masked, match, agent_instances)
        if edit:
            edits.append(edit)

    for match in re.finditer(_IMPORT.format(name="MOSAICO"), masked):
        edits.append((*_line_span(text, match.start(), match.end()), ""))

    edits.sort()
    for previous, current in zip(edits, edits[1:]):
        if current[0] < previous[1]:
            raise ValueError("Overlapping edits while stripping workflow")
    result = text
    for start, end, replacement in reversed(edits):
        result = result[:start] + replacement + result[end:]

    scalar_import = re.compile(_IMPORT.format(name="ScalarValues"))
    remaining = _mask_strings_and_comments(result)
    if not _SCALAR_TYPE.search(scalar_import.sub("", remaining)):
        for match in reversed(list(scalar_import.finditer(remaining))):
            start, end = _line_span(result, match.start(), match.end())
            result = result[:start] + result[end:]

    if '"' not in result:
        result = _BETWEEN_BARE_ACTIONS.sub(r"\1\n", result)
        result = _BLANK_RUNS.sub("\n\n", result)
    return result.lstrip("\n")


def parse_signature(sysml: str) -> dict:
    """Everything the evaluation reads from a workflow, minus agents and descriptions."""
    parsed = parse_sysml_workflow(sysml)
    return {
        "package": parsed["package"],
        "action_def": parsed["action_def"],
        "actions": {
            name: [(o["name"], o["type"]) for o in action["outputs"]]
            for name, action in parsed["actions"].items()
        },
        "decisions": parsed["decisions"],
        "forks": parsed["forks"],
        "joins": parsed["joins"],
        "edges": parsed["edges"],
        "terminations": parsed["terminations"],
    }


def first_difference(before: dict, after: dict):
    for key in before:
        if before[key] != after[key]:
            return key
    return None


_LEFTOVERS = {
    "MOSAICO": re.compile(r"\bMOSAICO\b"),
    "Step": re.compile(r"\bStep\b"),
    "SolutionAgent": re.compile(r"\bSolutionAgent\b"),
    "agent_assignment": re.compile(r"\bagent\s*="),
    "description_assignment": re.compile(r"\bdescription\s*="),
    "part_def": re.compile(r"\bpart\s+def\b"),
    "scalar_import": re.compile(r"\bScalarValues\b"),
}


def read_csv(path):
    csv.field_size_limit(sys.maxsize)
    with Path(path).open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


def file_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def transform(args):
    if args.output.resolve() == args.input.resolve():
        raise SystemExit("Refusing to write the output over the input file")
    if args.output.exists() and not args.force:
        raise SystemExit(f"{args.output} exists; use --force to replace it")
    from tqdm import tqdm

    fields, rows = read_csv(args.input)
    if args.limit:
        rows = rows[:args.limit]
    audit_path = args.output.with_suffix(".audit.json")

    counts = Counter()
    leftovers = Counter()
    mismatches, errors, not_idempotent = [], [], []
    chars_before = chars_after = 0
    output_rows = []
    for row in tqdm(rows, desc="Stripping", unit="workflow", dynamic_ncols=True):
        original = row["sysml_model"]
        try:
            stripped = strip_sysml(original)
            if strip_sysml(stripped) != stripped:
                not_idempotent.append(row["origin"])
            difference = first_difference(parse_signature(original), parse_signature(stripped))
        except Exception as exc:
            errors.append({"origin": row["origin"], "error": f"{type(exc).__name__}: {exc}"})
            stripped, difference = original, None
        if difference:
            mismatches.append({"origin": row["origin"], "component": difference})
        counts["changed" if stripped != original else "unchanged"] += 1
        chars_before += len(original)
        chars_after += len(stripped)
        masked = _mask_strings_and_comments(stripped)
        for label, pattern in _LEFTOVERS.items():
            if pattern.search(masked):
                leftovers[label] += 1
        output_rows.append({**row, "sysml_model": stripped})

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(output_rows)

    audit = {
        "input": str(args.input),
        "input_sha256": file_digest(args.input),
        "output": str(args.output),
        "output_sha256": file_digest(args.output),
        "rows": len(rows),
        "changed": counts["changed"],
        "unchanged": counts["unchanged"],
        "characters_before": chars_before,
        "characters_after": chars_after,
        "rows_still_containing": dict(leftovers),
        "parse_mismatches": len(mismatches),
        "parse_mismatch_examples": mismatches[:50],
        "errors": len(errors),
        "error_examples": errors[:50],
        "not_idempotent": len(not_idempotent),
        "not_idempotent_examples": not_idempotent[:50],
    }
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in audit.items() if not k.endswith("_examples")}, indent=2))
    print(f"Wrote {args.output}\nAudit: {audit_path}")


def validate(args):
    from tqdm import tqdm
    from utils.sysml import check_sysml, start_sysml_kernel

    _, rows = read_csv(args.dataset)
    if args.limit:
        rows = rows[:args.limit]
    dataset_hash = file_digest(args.dataset)
    done = {}
    if args.output.exists():
        with args.output.open(encoding="utf-8") as stream:
            for line in stream:
                record = json.loads(line)
                if record["dataset_sha256"] != dataset_hash:
                    raise SystemExit("Resume output belongs to a different dataset file")
                done[record["origin"]] = record
    pending = [row for row in rows if row["origin"] not in done]
    counts = Counter()
    for record in done.values():
        counts["valid" if record["valid"] else "invalid" if record["valid"] is False else "errors"] += 1
    args.output.parent.mkdir(parents=True, exist_ok=True)

    work = queue.Queue()
    for row in pending:
        work.put(row)
    lock = threading.Lock()
    def worker(stream, progress):
        # No MOSAICO is loaded and no imports are inserted: the text must stand alone.
        km, kc = start_sysml_kernel()
        try:
            while True:
                try:
                    row = work.get_nowait()
                except queue.Empty:
                    return
                try:
                    result = check_sysml(kc, row["sysml_model"], timeout=args.timeout)
                    status, valid = "ok", result["valid"]
                    result = {k: result[k] for k in ("errors", "warnings")}
                except Exception as exc:
                    status = "timeout" if isinstance(exc, TimeoutError) else "error"
                    valid, result = None, {"errors": [f"{type(exc).__name__}: {exc}"], "warnings": []}
                    km.shutdown_kernel(now=True)
                    km, kc = start_sysml_kernel()
                record = {
                    "origin": row["origin"],
                    "dataset_sha256": dataset_hash,
                    "sysml_sha256": hashlib.sha256(row["sysml_model"].encode("utf-8")).hexdigest(),
                    "status": status,
                    "valid": valid,
                    **result,
                }
                with lock:
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                    stream.flush()
                    counts["valid" if valid else "invalid" if valid is False else "errors"] += 1
                    progress.update()
                    progress.set_postfix(counts)
        finally:
            km.shutdown_kernel(now=True)

    with args.output.open("a", encoding="utf-8") as stream, tqdm(
        total=len(rows), initial=len(done), desc="Validating", unit="workflow", dynamic_ncols=True
    ) as progress:
        threads = [
            threading.Thread(target=worker, args=(stream, progress), daemon=True)
            for _ in range(min(args.workers, max(len(pending), 1)))
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    print(f"Valid: {counts['valid']}\nInvalid: {counts['invalid']}\n"
          f"Timeouts/validator errors: {counts['errors']}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    transform_parser = sub.add_parser("transform")
    transform_parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    transform_parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    transform_parser.add_argument("--limit", type=int)
    transform_parser.add_argument("--force", action="store_true")
    transform_parser.set_defaults(func=transform)
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--dataset", type=Path, default=DEFAULT_OUTPUT)
    validate_parser.add_argument("--output", type=Path, required=True)
    validate_parser.add_argument("--workers", type=int, default=6,
                                 help="Independent kernels validating in parallel")
    validate_parser.add_argument("--timeout", type=float, default=60)
    validate_parser.add_argument("--limit", type=int)
    validate_parser.set_defaults(func=validate)
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
