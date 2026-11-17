"""Score the case-study workflows with the Fauzan et al. (2018) metric.

Uses the syntax-corrected workflows written by run_case_study.py and the
unchanged eval/different_approach_metrics.py (MiniLM, paper weights 0.5/0.5).
Outputs: case_study/results/fauzan_metrics.csv, fauzan_details.json,
fauzan_report.md.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval import different_approach_metrics as fz  # noqa: E402
from eval.workflow_parser import parse_sysml_workflow  # noqa: E402
from run_case_study import CASES  # noqa: E402

HERE = Path(__file__).resolve().parent
CORRECTED = HERE / "workflows_corrected"
RESULTS = HERE / "results"
CATEGORIES = ["init", "fin", "des", "frk", "join", "aa"]


def r4(value):
    return None if value is None else round(float(value), 4)


def action_best_matches(nodes1, nodes2):
    a1 = [v for t, v in nodes1.values() if t == fz.ACTION]
    a2 = [v for t, v in nodes2.values() if t == fz.ACTION]
    sim = fz._default_text_similarity
    return {
        "reference_to_generated": [
            {"from": a, "best": max(a2, key=lambda b: sim(a, b)),
             "similarity": r4(max(sim(a, b) for b in a2))} for a in a1],
        "generated_to_reference": [
            {"from": b, "best": max(a1, key=lambda a: sim(a, b)),
             "similarity": r4(max(sim(a, b) for a in a1))} for b in a2],
    }


def score(reference_text, generated_text):
    ref = parse_sysml_workflow(reference_text, preserve_explicit_done=True)
    gen = parse_sysml_workflow(generated_text, preserve_explicit_done=True)
    result = fz.activity_diagram_similarity(ref, gen)
    nodes1, flows1 = fz.build_activity_diagram(ref)
    nodes2, flows2 = fz.build_activity_diagram(gen)
    cats1 = fz._flow_categories(nodes1, flows1)
    cats2 = fz._flow_categories(nodes2, flows2)
    return {
        "activity_similarity": r4(result["activity_similarity"]),
        "property_similarity": r4(result["property_similarity"]),
        "flow_similarity": r4(result["flow_similarity"]),
        "category_similarities": {k: r4(v) for k, v in result["category_similarities"].items()},
        "category_weights": {k: r4(v) for k, v in result["category_weights"].items()},
        "category_counts": {c: [len(cats1[c]), len(cats2[c])] for c in CATEGORIES},
        "ignored_categories": [
            c for c in CATEGORIES if c not in result["category_similarities"]
            and (cats1[c] or cats2[c])],
        "action_best_matches": action_best_matches(nodes1, nodes2),
    }


def main():
    RESULTS.mkdir(exist_ok=True)
    reference_text = (CORRECTED / f"{CASES[0][2]}.sysml").read_text()
    records = {}
    for case, label, stem in CASES:
        text = (CORRECTED / f"{stem}.sysml").read_text()
        records[case] = {"label": label, **score(reference_text, text)}
        print(f"case {case:2d} done")

    header = ["Case", "Modification", "ActivitySim", "PropertySim", "FlowSim"] + \
        [f"{c}_sim" for c in CATEGORIES] + [f"{c}_weight" for c in CATEGORIES]
    with open(RESULTS / "fauzan_metrics.csv", "w", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        for case, rec in records.items():
            writer.writerow(
                [case, rec["label"], rec["activity_similarity"], rec["property_similarity"],
                 rec["flow_similarity"]]
                + [rec["category_similarities"].get(c) for c in CATEGORIES]
                + [rec["category_weights"].get(c) for c in CATEGORIES])
    (RESULTS / "fauzan_details.json").write_text(json.dumps(records, indent=2))

    lines = ["# Fauzan et al. (2018) — case-study diagnostics", "",
             "Syntax-corrected workflows; `eval/different_approach_metrics.py` unchanged "
             "(MiniLM, w_prop = w_fl = 0.5).", ""]
    for case, rec in records.items():
        lines += [f"## Case {case} — {rec['label']}", "",
                  f"activitySim = {rec['activity_similarity']:.4f}  "
                  f"(propSim = {rec['property_similarity']:.4f}, flSim = {rec['flow_similarity']:.4f})", "",
                  "| category | ref / gen elements | similarity | weight |", "|---|---|---|---|"]
        for c in CATEGORIES:
            ref_n, gen_n = rec["category_counts"][c]
            s = rec["category_similarities"].get(c)
            w = rec["category_weights"].get(c)
            lines.append(f"| {c} | {ref_n} / {gen_n} | "
                         f"{'-' if s is None else f'{s:.4f}'} | {'-' if w is None else f'{w:.4f}'} |")
        if rec["ignored_categories"]:
            lines += ["", f"Categories present in only one diagram (no weight, not penalized): "
                          f"{', '.join(rec['ignored_categories'])}"]
        lines += ["", "Best-match actions (reference -> generated):", ""]
        for m in rec["action_best_matches"]["reference_to_generated"]:
            lines.append(f"- {m['from']} -> {m['best']} ({m['similarity']:.4f})")
        lines += ["", "Best-match actions (generated -> reference):", ""]
        for m in rec["action_best_matches"]["generated_to_reference"]:
            lines.append(f"- {m['from']} -> {m['best']} ({m['similarity']:.4f})")
        lines.append("")
    (RESULTS / "fauzan_report.md").write_text("\n".join(lines))

    print("| Case | Modification | ActivitySim | PropertySim | FlowSim |")
    print("|---|---|---|---|---|")
    for case, rec in records.items():
        print(f"| {case} | {rec['label']} | {rec['activity_similarity']:.4f} | "
              f"{rec['property_similarity']:.4f} | {rec['flow_similarity']:.4f} |")


if __name__ == "__main__":
    main()
