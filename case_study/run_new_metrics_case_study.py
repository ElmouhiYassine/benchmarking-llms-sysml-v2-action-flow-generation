"""Score both case studies with the nine-component metric in eval/new_metrics.py.

Each study is compared with its own reference, using the syntax-corrected workflows.
Outputs (per study, in its results directory): new_metrics.csv, new_metrics_details.json,
and the tables of "Part D" inside analysis.md (between the PART D TABLES markers).
Existing metric results are read from metrics.csv, not recomputed.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "advanced"))

from eval.new_metrics import COMPONENTS, evaluate_new_similarity  # noqa: E402
import run_case_study as study1  # noqa: E402
import run_advanced_case_study as study2  # noqa: E402

START_MARK = "<!-- PART D TABLES START -->"
END_MARK = "<!-- PART D TABLES END -->"
HEADERS = {
    "start": "Start", "end": "End", "decision": "Decision", "fork": "Fork", "join": "Join",
    "action_to_action": "a→a", "action_to_object": "a→o",
    "object_to_action": "o→a", "object_to_object": "o→o",
}


def r4(value):
    return None if value is None else round(float(value), 4)


def fmt(value):
    return "n/a" if value is None else f"{value:.4f}"


def old_metrics(results_dir):
    with open(results_dir / "metrics.csv", encoding="utf-8") as handle:
        return {int(row["Case"]): row for row in csv.DictReader(handle)}


def score_study(cases, workflows_dir, results_dir):
    texts = {stem: (workflows_dir / f"{stem}.sysml").read_text(encoding="utf-8") for _, _, stem in cases}
    reference = texts["case_00_reference"]
    old = old_metrics(results_dir)
    rows, details = [], {}
    for case, label, stem in cases:
        result = evaluate_new_similarity(reference, texts[stem])
        components = result["workflow_components"]
        row = {
            "Case": case,
            "Modification": label,
            "ActionSim": r4(result["action_similarity"]),
            "WorkflowSimNew": r4(result["workflow_similarity"]),
            "WorkflowSimPrevious": r4(float(old[case]["WorkflowSim"])),
            "StructuralSim": r4(float(old[case]["StructuralSim"])),
        }
        for name in COMPONENTS:
            row[HEADERS[name]] = r4(components[name]["f1"])
        rows.append(row)
        details[case] = {
            "label": label,
            "action_matches": result["action_matches"],
            "object_matches": result["object_matches"],
            "components": {
                name: {k: (r4(v) if isinstance(v, float) else v) for k, v in components[name].items()}
                for name in COMPONENTS
            },
            "workflow_similarity": r4(result["workflow_similarity"]),
        }
    return rows, details


def table(rows, columns, headers=None):
    headers = headers or columns
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join(
            str(row[c]) if c in ("Case", "Modification") else fmt(row[c]) for c in columns) + " |")
    return "\n".join(lines)


def headline_table(rows):
    return table(
        rows,
        ["Case", "Modification", "ActionSim", "WorkflowSimNew", "WorkflowSimPrevious", "StructuralSim"],
        ["Case", "Modification", "Action Similarity", "Workflow Similarity (new, 9 components)",
         "Workflow Similarity (previous, 6 components)", "Structural Similarity"],
    )


def component_table(rows):
    columns = ["Case"] + [HEADERS[name] for name in COMPONENTS]
    return table(rows, columns)


def tables_block(title, rows, extra=""):
    return "\n".join([
        START_MARK,
        f"## {title}",
        "",
        "Action Similarity and Structural Similarity are the existing metrics, unchanged. Workflow Similarity (new) is the mean of "
        "the defined components of `eval/new_metrics.py`; \"n/a\" means the component is empty in both workflows and is excluded.",
        "",
        headline_table(rows),
        "",
        "### Workflow Similarity components (new)",
        "",
        component_table(rows),
        extra,
        END_MARK,
        "",
    ])


def write_analysis(path, block):
    text = path.read_text(encoding="utf-8")
    if START_MARK in text:
        before, rest = text.split(START_MARK, 1)
        _, after = rest.split(END_MARK, 1)
        text = before + block + after.lstrip("\n")
    else:
        text = text.rstrip("\n") + "\n\n# Part D — New metric: nine-component Workflow Similarity\n\n" + block
    path.write_text(text, encoding="utf-8")


def write_outputs(results_dir, rows, details):
    columns = list(rows[0])
    with open(results_dir / "new_metrics.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)
    (results_dir / "new_metrics_details.json").write_text(
        json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    rows1, details1 = score_study(study1.CASES, HERE / "workflows_corrected", HERE / "results")
    rows2, details2 = score_study(study2.CASES, HERE / "advanced" / "workflows_corrected",
                                  HERE / "advanced" / "results")
    write_outputs(HERE / "results", rows1, details1)
    write_outputs(HERE / "advanced" / "results", rows2, details2)

    write_analysis(HERE / "results" / "analysis.md",
                   tables_block("Results (cases 0–10)", rows1, extra_for(rows1, rows2)))
    write_analysis(HERE / "advanced" / "results" / "analysis.md",
                   tables_block("Results (cases 11–20)", rows2, extra_for(rows1, rows2)))
    print("done")


def extra_for(rows1, rows2):
    combined = [row for row in rows1 if row["Case"] != 0] + [row for row in rows2 if row["Case"] != 0]
    reference_row = [row for row in rows1 if row["Case"] == 0]
    return "\n".join([
        "",
        "### All 20 cases",
        "",
        "Cases 1–10 are scored against the study-1 reference and cases 11–20 against the study-2 reference.",
        "",
        headline_table(reference_row + combined),
        "",
        "### All 20 cases — components",
        "",
        component_table(reference_row + combined),
        "",
    ])


if __name__ == "__main__":
    main()
