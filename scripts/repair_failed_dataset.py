"""Repair only kernel-rejected dataset rows, with backups and a separate validation run."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiment_runner.postprocess import SYSML_RESERVED_NAMES, _TOKEN, _classify, _tokenize


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def text_digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames
        rows = list(reader)
    ids = [row["origin"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate origins in {path}")
    return fields, rows


def write_csv(path, fields, rows):
    with Path(path).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def fix_description_strings(text):
    changes = []
    lines = text.splitlines(keepends=True)
    comments = [(m.start(), m.end()) for m in _TOKEN.finditer(text)
                if m.lastgroup == "comment"]
    pattern = re.compile(r'^(\s*(?::>>\s*)?description\s*=\s*)("(?:\\.|[^"\\])*")(.*)$')
    offset = 0
    for i, line in enumerate(lines):
        line_offset = offset
        offset += len(line)
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line
        match = pattern.match(body)
        if not match or any(a <= line_offset + len(body) - len(body.lstrip()) < b
                            for a, b in comments):
            continue
        prefix, literal, tail = match.groups()
        # User-approved cleanup: retain the complete first string, audit the removed suffix.
        if not tail.lstrip().startswith(";") and tail.rstrip().endswith('";'):
            tail = ";"
        elif tail.strip() != ";" and not tail.lstrip().startswith(";"):
            raise ValueError(f"Unsupported description suffix on line {i + 1}: {body}")
        literal = re.sub(
            r"\\(.)", lambda m: m.group() if m[1] in 'btnfr"\'\\' else "\\" + m.group(),
            literal,
        )
        repaired = prefix + literal + tail
        if repaired != body:
            changes.append({"kind": "description_string", "line": i + 1,
                            "before": body, "after": repaired})
            lines[i] = repaired + ending
    return "".join(lines), changes


def fix_names(text):
    tokens = _tokenize(text)
    roles = _classify(tokens)
    for i, role in list(roles.items()):
        if role == "package" and i >= 2 and tokens[i - 2][1] not in {";", "{", "}"}:
            roles[i] = None
    scopes = []
    stack = []
    for i, token in enumerate(tokens):
        scopes.append(tuple(stack))
        if token[1] == "{":
            stack.append(i)
        elif token[1] == "}":
            if not stack:
                raise ValueError("Unbalanced source braces")
            stack.pop()
    if stack:
        raise ValueError("Unbalanced source braces")

    declarations = {}
    for i, role in roles.items():
        if role in {"package", "actiondef", "partdef", "node_decl", "inst_decl"}:
            declarations.setdefault((scopes[i], role), {}).setdefault(tokens[i][1], []).append(i)

    taken = {token[1] for token in tokens if token[0] in {"ident", "quoted"}}
    maps = {}
    changes = []

    def allocate(base):
        candidate = base
        suffix = 2
        while candidate in taken:
            candidate = f"{base}{suffix}"
            suffix += 1
        taken.add(candidate)
        return candidate

    for (scope, role), names in declarations.items():
        for name in names:
            collision = (role == "partdef"
                         and name in declarations.get((scope, "inst_decl"), {}))
            action_collision = (
                role == "node_decl"
                and any(tokens[i - 1][1] == "action" for i in names[name])
                and any(name in declarations.get((scope[:length], "inst_decl"), {})
                        for length in range(len(scope), -1, -1))
            )
            if collision:
                base = name[:1].upper() + name[1:]
                if base == name:
                    base += "Type"
                new = allocate(base)
            elif action_collision or name in SYSML_RESERVED_NAMES or (
                role == "node_decl" and name == "start"
                and any(tokens[i - 1][1] == "action" for i in names[name])
            ):
                new = allocate(name + "Action")
            else:
                continue
            maps[(scope, role, name)] = new
            changes.append({"kind": "agent_type_collision" if collision else "identifier",
                            "role": role, "old": name, "new": new,
                            "scope": list(scope)})

    def lookup(scope, role, name):
        for length in range(len(scope), -1, -1):
            parent = scope[:length]
            if name in declarations.get((parent, role), {}):
                return maps.get((parent, role, name), name)
        return name

    initial_start_sources = set()
    scopes_with_start_target = set()
    for i, token in enumerate(tokens):
        if (token[1] == "start" and i > 0 and tokens[i - 1][1] == "first"
                and [t[1] for t in tokens[i:i + 4]] == ["start", "then", "start", ";"]):
            initial_start_sources.add(i)
            scopes_with_start_target.add(scopes[i])

    replacements = []
    for i, role in roles.items():
        name = tokens[i][1]
        scope = scopes[i]
        new = name
        if role in {"package", "actiondef", "partdef", "node_decl", "inst_decl"}:
            new = maps.get((scope, role, name), name)
        elif role == "type_ref":
            new = lookup(scope, "partdef", name)
            if new == name:
                new = lookup(scope, "actiondef", name)
        elif role == "agent_ref":
            new = lookup(scope, "inst_decl", name)
        elif role == "node_ref":
            if name == "start" and tokens[i - 1][1] == "first":
                if i in initial_start_sources or scope not in scopes_with_start_target:
                    continue
            new = lookup(scope, "node_decl", name)
        if new != name:
            replacements.append((tokens[i][2], tokens[i][3], new))
    for start, end, replacement in reversed(replacements):
        text = text[:start] + replacement + text[end:]
    return text, changes


def repair(text):
    text, descriptions = fix_description_strings(text)
    text, names = fix_names(text)
    return text, descriptions + names


def repair_remaining(text, origin):
    changes = []
    tokens = _tokenize(text)
    edits = []
    for i, token in enumerate(tokens):
        if (token[1] == "thenAction" and i >= 2
                and tokens[i - 2][1] == "first"
                and tokens[i - 1][1] == "packageAction"):
            edits.append((token[2], token[3], "then"))
            changes.append({"kind": "restore_control_keyword", "old": "thenAction", "new": "then"})
    protected = [(m.start(), m.end()) for m in _TOKEN.finditer(text)
                 if m.lastgroup in {"comment", "string", "quoted"}]
    for match in re.finditer(r"[^\W\d]\w*", text):
        if not match.group().isascii() and not any(
            start <= match.start() < end for start, end in protected
        ):
            edits.append((match.start(), match.end(), "'" + match.group() + "'"))
            changes.append({"kind": "quoted_identifier", "name": match.group()})
    for start, end, value in sorted(edits, reverse=True):
        text = text[:start] + value + text[end:]
    text, names = fix_names(text)
    changes.extend(names)
    if origin == "worfbench::seal_tools::test::1531":
        reference = "        then analysisCompleteJoin;"
        if reference not in text:
            raise ValueError("Expected missing join reference not found")
        if not re.search(r"\bjoin\s+analysisCompleteJoin\s*;", text):
            text = text.replace(reference, "        join analysisCompleteJoin;\n" + reference, 1)
            changes.append({"kind": "join_declaration", "name": "analysisCompleteJoin"})
    return text, changes


def prepare_remaining(args):
    fields, rows = read_csv(args.dataset)
    current = {row["origin"]: row for row in rows}
    selected = {}
    with args.results.open(encoding="utf-8") as stream:
        for line in stream:
            result = json.loads(line)
            if result["origin"] in selected:
                raise ValueError("Duplicate invalid result")
            if result["status"] == "ok" and result["valid"] is False:
                row = current[result["origin"]]
                if text_digest(row["sysml_model"]) != result["sysml_sha256"]:
                    raise ValueError(f"Source changed: {result['origin']}")
                selected[result["origin"]] = row
    if len(selected) != 14:
        raise ValueError(f"Expected 14 remaining invalid workflows, got {len(selected)}")
    args.directory.mkdir(parents=True, exist_ok=False)
    source_hash = digest(args.dataset)
    shutil.copyfile(args.dataset, args.directory / "all_workflows.before_failed_repairs.csv")
    if digest(args.directory / "all_workflows.before_failed_repairs.csv") != source_hash:
        raise ValueError("Backup verification failed")
    original = [row for row in rows if row["origin"] in selected]
    write_csv(args.directory / "failed_original.csv", fields, original)
    fixed = []
    with (args.directory / "repairs.jsonl").open("w", encoding="utf-8") as audit:
        for row in original:
            text, changes = repair_remaining(row["sysml_model"], row["origin"])
            fixed.append(dict(row, sysml_model=text))
            audit.write(json.dumps({"origin": row["origin"], "changes": changes,
                                    "before_sha256": text_digest(row["sysml_model"]),
                                    "after_sha256": text_digest(text)}, ensure_ascii=False) + "\n")
    write_csv(args.directory / "failed_repaired.csv", fields, fixed)
    summary = {"source_sha256": source_hash, "isolated_invalid": len(original),
               "changed": sum(a != b for a, b in zip(original, fixed)), "merged": False,
               "original_validation": str(args.results)}
    (args.directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def prepare(args):
    source_hash = digest(args.dataset)
    if source_hash not in args.results.name:
        raise ValueError("Validation filename does not match the current dataset SHA-256")
    validations = {}
    with args.results.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["origin"] in validations:
                raise ValueError("Duplicate validation origin; resolve the source run first")
            validations[row["origin"]] = row
    fields, rows = read_csv(args.dataset)
    if set(validations) != {row["origin"] for row in rows}:
        raise ValueError("Validation and dataset origins do not match")
    failed = [row for row in rows if validations[row["origin"]]["valid"] is False
              and validations[row["origin"]]["status"] == "ok"]
    if not failed:
        raise ValueError("No confirmed invalid workflows")
    args.directory.mkdir(parents=True, exist_ok=False)
    backup = args.directory / "all_workflows.before_failed_repairs.csv"
    shutil.copyfile(args.dataset, backup)
    if digest(backup) != source_hash:
        raise ValueError("Backup verification failed")
    write_csv(args.directory / "failed_original.csv", fields, failed)
    repaired = []
    counts = Counter()
    with (args.directory / "repairs.jsonl").open("w", encoding="utf-8") as audit:
        for row in failed:
            text, changes = repair(row["sysml_model"])
            counts.update({change["kind"] for change in changes})
            fixed = dict(row, sysml_model=text)
            repaired.append(fixed)
            audit.write(json.dumps({
                "origin": row["origin"], "before_sha256": text_digest(row["sysml_model"]),
                "after_sha256": text_digest(text), "changed": text != row["sysml_model"],
                "changes": changes,
            }, ensure_ascii=False) + "\n")
    write_csv(args.directory / "failed_repaired.csv", fields, repaired)
    summary = {
        "source_sha256": source_hash, "original_validation": str(args.results),
        "total": len(rows), "isolated_invalid": len(failed),
        "changed": sum(a["sysml_model"] != b["sysml_model"] for a, b in zip(failed, repaired)),
        "workflow_counts_by_repair": dict(counts), "merged": False,
        "scope": "Names, description strings, agent type collisions only; no topology repair",
    }
    (args.directory / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def merge(args):
    summary_path = args.directory / "summary.json"
    summary = json.loads(summary_path.read_text())
    if summary["merged"]:
        raise ValueError("Already merged")
    if digest(args.dataset) != summary["source_sha256"]:
        raise ValueError("Dataset changed since repair extraction; merge aborted")
    fields, original = read_csv(args.directory / "failed_original.csv")
    fixed_fields, repaired = read_csv(args.directory / "failed_repaired.csv")
    old = {row["origin"]: row for row in original}
    fixed = {row["origin"]: row for row in repaired}
    if fields != fixed_fields or old.keys() != fixed.keys():
        raise ValueError("Repaired subset schema/origins changed")
    for origin, row in fixed.items():
        if any(row[key] != old[origin][key] for key in fields if key != "sysml_model"):
            raise ValueError(f"Non-SysML field changed: {origin}")
    # Keep the original CSV bytes for every untouched row, including quoting/newlines.
    fd, temporary = tempfile.mkstemp(dir=args.dataset.parent, suffix=".csv")
    try:
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as output:
            with args.dataset.open(newline="", encoding="utf-8") as source:
                consumed = []

                def recording_lines():
                    for line in source:
                        consumed.append(line)
                        yield line

                reader = csv.reader(recording_lines())
                header = next(reader)
                if header != fields:
                    raise ValueError("Full dataset schema changed")
                output.write("".join(consumed))
                consumed.clear()
                writer = csv.DictWriter(output, fieldnames=fields)
                merged = set()
                for values in reader:
                    row = dict(zip(fields, values))
                    origin = row["origin"]
                    if origin in fixed:
                        if row != old[origin]:
                            raise ValueError(f"Original failed row changed: {origin}")
                        if fixed[origin] != row:
                            writer.writerow(fixed[origin])
                        else:
                            output.write("".join(consumed))
                        merged.add(origin)
                    else:
                        output.write("".join(consumed))
                    consumed.clear()
                if merged != fixed.keys():
                    raise ValueError("Not all failed origins merged")
        if digest(args.dataset) != summary["source_sha256"]:
            raise ValueError("Dataset changed during merge")
        _, before = read_csv(args.dataset)
        _, after = read_csv(temporary)
        if len(before) != len(after) or any(
            b != fixed.get(a["origin"], a) for a, b in zip(before, after)
        ):
            raise ValueError("Merged dataset verification failed")
        os.replace(temporary, args.dataset)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    summary.update(merged=True, merged_sha256=digest(args.dataset),
                   repaired_subset_sha256=digest(args.directory / "failed_repaired.csv"))
    summary_path.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"Merged {len(fixed)} failed rows; all other rows unchanged.")


def validate(args):
    from tqdm import tqdm
    from experiment_runner.evaluators import SyntacticValidity
    from utils.sysml import ensure_required_imports

    _, rows = read_csv(args.dataset)
    if args.limit:
        rows = rows[:args.limit]
    subset_hash = digest(args.dataset)
    done = {}
    if args.output.exists():
        with args.output.open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["dataset_sha256"] != subset_hash:
                    raise ValueError("Resume output belongs to a different subset")
                if row["persistent_kernel"] != args.persistent_kernel:
                    raise ValueError("Resume kernel isolation mode changed")
                done[row["origin"]] = row
    expected = {row["origin"] for row in rows}
    if set(done) - expected:
        raise ValueError("Resume output includes origins outside this run")
    counts = Counter(valid=0, invalid=0, errors=0)
    for row in done.values():
        counts["valid" if row["valid"] is True else
               "invalid" if row["valid"] is False else "errors"] += 1
    validator = SyntacticValidity(validation_timeout=args.timeout)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        if args.persistent_kernel and len(done) < len(rows):
            print("Starting shared SysML kernel and loading MOSAICO once...", flush=True)
            validator._start("repaired")
            print("MOSAICO ready. Validating the failed subset.", flush=True)
        with args.output.open("a", encoding="utf-8") as stream, tqdm(
            total=len(rows), initial=len(done), desc="Validating failed subset",
            unit="workflow", dynamic_ncols=True
        ) as progress:
            progress.set_postfix(counts)
            for row in rows:
                if row["origin"] in done:
                    continue
                status, result = validator._check(
                    ensure_required_imports(row["sysml_model"]), "repaired")
                valid = result["valid"] if status in {"ok", "empty"} else None
                record = {
                    "origin": row["origin"], "dataset_sha256": subset_hash,
                    "sysml_sha256": text_digest(row["sysml_model"]),
                    "persistent_kernel": args.persistent_kernel, "status": status,
                    **result, "valid": valid,
                }
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
                stream.flush()
                counts["valid" if valid is True else "invalid" if valid is False else "errors"] += 1
                if not args.persistent_kernel:
                    validator.close()
                progress.update()
                progress.set_postfix(counts)
    finally:
        validator.close()
    print(f"Checked: {sum(counts.values())}\nValid: {counts['valid']}\n"
          f"Invalid: {counts['invalid']}\nTimeouts/validator errors: {counts['errors']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare_parser = sub.add_parser("prepare")
    prepare_parser.add_argument("--dataset", type=Path, required=True)
    prepare_parser.add_argument("--results", type=Path, required=True)
    prepare_parser.add_argument("--directory", type=Path, required=True)
    remaining_parser = sub.add_parser("prepare-remaining")
    remaining_parser.add_argument("--dataset", type=Path, required=True)
    remaining_parser.add_argument("--results", type=Path, required=True)
    remaining_parser.add_argument("--directory", type=Path, required=True)
    merge_parser = sub.add_parser("merge")
    merge_parser.add_argument("--dataset", type=Path, required=True)
    merge_parser.add_argument("--directory", type=Path, required=True)
    validate_parser = sub.add_parser("validate")
    validate_parser.add_argument("--dataset", type=Path, required=True)
    validate_parser.add_argument("--output", type=Path, required=True)
    validate_parser.add_argument("--timeout", type=float, default=60)
    validate_parser.add_argument("--limit", type=int)
    kernel_mode = validate_parser.add_mutually_exclusive_group()
    kernel_mode.add_argument("--persistent-kernel", dest="persistent_kernel",
                             action="store_true",
                             help="Default: load MOSAICO once and reuse the kernel")
    kernel_mode.add_argument("--fresh-kernel", dest="persistent_kernel",
                             action="store_false",
                             help="Slower: isolate every workflow in a fresh kernel")
    validate_parser.set_defaults(persistent_kernel=True)
    args = parser.parse_args()
    {"prepare": prepare, "prepare-remaining": prepare_remaining,
     "merge": merge, "validate": validate}[args.command](args)


if __name__ == "__main__":
    main()
