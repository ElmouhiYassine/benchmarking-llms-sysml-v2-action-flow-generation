"""Create isolated name-only action demonstrations without changing reference datasets."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

from experiment_runner.postprocess import _tokenize


def strip_action_bodies(source):
    tokens = _tokenize(source)
    edits = []
    for i, token in enumerate(tokens):
        if token[1] != "action" or token[0] != "ident":
            continue
        if i + 1 >= len(tokens) or tokens[i + 1][1] == "def":
            continue
        cursor = i + 2
        while cursor < len(tokens) and tokens[cursor][1] not in {"{", ";", "}"}:
            cursor += 1
        if cursor == len(tokens) or tokens[cursor][1] != "{":
            continue
        depth = 1
        end = cursor + 1
        outputs = []
        while end < len(tokens) and depth:
            value = tokens[end][1]
            if depth == 1 and value == "out":
                stop = end + 1
                while stop < len(tokens) and tokens[stop][1] not in {";", "{", "}"}:
                    stop += 1
                if stop == len(tokens) or tokens[stop][1] != ";":
                    raise ValueError("Unsupported action output declaration")
                outputs.append(source[tokens[end][2]:tokens[stop][3]])
            if value == "{":
                depth += 1
            elif value == "}":
                depth -= 1
            end += 1
        if depth:
            raise ValueError("Unbalanced action body")
        if outputs:
            line_start = source.rfind("\n", 0, token[2]) + 1
            indent = re.match(r"\s*", source[line_start:token[2]]).group()
            replacement = "{\n" + "".join(indent + "    " + o + "\n" for o in outputs) + indent + "}"
        else:
            replacement = ";"
        # Replace the body and its preceding horizontal whitespace, not the header.
        start = tokens[cursor][2]
        while start > tokens[cursor - 1][3] and source[start - 1] in " \t":
            start -= 1
        edits.append((start, tokens[end - 1][3], (" " if outputs else "") + replacement))
    for start, end, replacement in sorted(edits, reverse=True):
        source = source[:start] + replacement + source[end:]
    return source


def main():
    root = Path(__file__).resolve().parents[1]
    original = root / "dataset/rag/rag_new_split/corpus.csv"
    directory = root / "dataset/rag/rag_new_split_name_only"
    directory.mkdir(exist_ok=False)
    target = directory / "corpus.csv"
    with original.open(newline="", encoding="utf-8") as inp, target.open(
        "x", newline="", encoding="utf-8"
    ) as out:
        reader = csv.DictReader(inp)
        writer = csv.DictWriter(out, fieldnames=reader.fieldnames)
        writer.writeheader()
        count = changed = 0
        for row in reader:
            previous = row["target"]
            row["target"] = strip_action_bodies(previous)
            changed += previous != row["target"]
            count += 1
            writer.writerow(row)
    def sha(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()
    (directory / "audit.json").write_text(json.dumps({
        "source": str(original.relative_to(root)), "source_sha256": sha(original),
        "output_sha256": sha(target), "rows": count, "changed": changed,
        "policy": "Remove action bodies except output declarations; preserve action defs and other source",
    }, indent=2) + "\n")
    print(f"Created {target}: {count} examples, {changed} changed")


if __name__ == "__main__":
    main()
