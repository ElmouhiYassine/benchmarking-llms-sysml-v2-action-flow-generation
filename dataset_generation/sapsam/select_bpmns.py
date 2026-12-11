"""Select SAP-SAM rows using the documented BPMN and English-language filters."""

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from langdetect import DetectorFactory, LangDetectException, detect_langs

from .bpmn_into_sysml import sysml_code
from .bpmn_parser import extract_bpmn

ALLOWED_STENCILS = {
    "BPMNDiagram", "Pool", "Lane", "CollapsedPool", "Task", "Function",
    "Subprocess", "CollapsedSubprocess", "StartNoneEvent", "EndNoneEvent",
    "Exclusive_Databased_Gateway", "ParallelGateway", "SequenceFlow",
    "ControlFlow", "InputData", "DataObject",
}


def stencil_ids(shape):
    stencil = shape.get("stencil") or {}
    if stencil.get("id"):
        yield stencil["id"]
    for child in shape.get("childShapes") or []:
        yield from stencil_ids(child)


def english_tasks(bpmn):
    texts = []
    for task in bpmn.get("tasks", {}).values():
        name = " ".join(str(task.get("name", "")).split())
        doc = " ".join(str(task.get("documentation", "")).split())
        texts.append(f"{name} {doc}")
    text = " ".join(texts).strip()
    if not text:
        return False
    try:
        languages = detect_langs(text)
    except LangDetectException:
        return False
    return bool(languages) and languages[0].lang == "en" and languages[0].prob > 0.8


def select(csv_dir, output, seed=0):
    files = sorted(csv_dir.glob("*.csv"))
    if not files:
        raise ValueError(f"No CSV files found in {csv_dir}")
    DetectorFactory.seed = seed
    csv.field_size_limit(sys.maxsize)
    counts = Counter()
    first_errors = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["csv_name", "row_index"])
        for path in files:
            print(f"Processing {path}", flush=True)
            with path.open(encoding="utf-8-sig", newline="") as source:
                reader = csv.DictReader(source)
                if not reader.fieldnames or "Model JSON" not in reader.fieldnames:
                    raise ValueError(f"Missing Model JSON column in {path}")
                for index, row in enumerate(reader):
                    counts["total"] += 1
                    raw = row["Model JSON"]
                    if not raw or not raw.strip():
                        counts["empty_json"] += 1
                        continue
                    try:
                        model = json.loads(raw)
                        ids = set(stencil_ids(model))
                        if "BPMNDiagram" not in ids:
                            counts["non_bpmn"] += 1
                            continue
                        bpmn = extract_bpmn(model)
                        if not english_tasks(bpmn):
                            counts["non_english"] += 1
                            continue
                        if ids - ALLOWED_STENCILS:
                            counts["unsupported_stencil"] += 1
                            continue
                        sysml_code(bpmn)
                    except (ValueError, TypeError, KeyError, AttributeError, RecursionError, IndexError) as exc:
                        counts["model_errors"] += 1
                        first_errors.setdefault(type(exc).__name__, f"{path.name}:{index}: {exc}")
                        continue
                    writer.writerow([path.name, index])
                    counts["selected"] += 1
    print("Counts:", dict(counts))
    for error in first_errors.values():
        print(f"Example model error: {error}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0, help="langdetect seed (default: 0)")
    args = parser.parse_args()
    select(args.csv_dir, args.output, args.seed)


if __name__ == "__main__":
    main()
