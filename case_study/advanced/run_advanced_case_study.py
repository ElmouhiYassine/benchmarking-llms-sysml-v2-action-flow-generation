"""Advanced case study (cases 11-20) using the benchmark metrics.

Reuses the unchanged helpers of ``case_study/run_case_study.py`` and the unchanged metrics
(``eval.metrics.evaluate_sysml_similarity`` defaults).
Workflows live in ``case_study/advanced/workflows`` and use the paraphrased vocabulary of
profile A (see ``run_case_study.py``), so no case reuses the reference wording. They are
already in canonical syntax. Outputs: ``case_study/advanced/results/``.

Usage: python case_study/advanced/run_advanced_case_study.py [--skip-kernel]
"""
from __future__ import annotations

import argparse
import csv
import inspect
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE.parent))

import run_case_study as base  # noqa: E402

WORKFLOWS = HERE / "workflows"
RESULTS = HERE / "results"
REFERENCE_FILE = "case_00_reference"

CASES = [
    (0, "Golden compared with itself", "case_00_reference"),
    (11, "Same structure, different semantics", "case_11_same_topology_unrelated_semantics"),
    (12, "Inverted decision branches", "case_12_inverted_decision_branches"),
    (13, "Opposite action semantics (cancelPayment)", "case_13_opposite_action_semantics"),
    (14, "Extra intermediate action", "case_14_extra_intermediate_action"),
    (15, "Incorrect execution dependencies", "case_15_incorrect_dependencies"),
    (16, "Notification inside parallel branch", "case_16_notification_before_synchronization"),
    (17, "Incorrect synchronization", "case_17_incorrect_synchronization"),
    (18, "Duplicated payment activity", "case_18_duplicated_payment"),
    (19, "Related but incorrect action (verifyPayment)", "case_19_related_incorrect_action"),
    (20, "Redundant decision", "case_20_redundant_decision"),
]

REF_EDGES = base.REF_EDGES
PARA_EDGES = base.PARA_EDGES
REF_BRANCHES = {"validityDecision": {("if", "parallelFork"), ("else", "rejectRequest")}}
# Case 11 keeps the reference control-node names and replaces only the actions.
COOKING = {"receiveRequest": "gatherIngredients", "validateRequest": "inspectProduce",
           "rejectRequest": "discardProduce", "processPayment": "boilWater",
           "arrangeShipment": "chopVegetables", "notifyCustomer": "serveDinner"}


def intended(case):
    """Return (edges, decisions, forks, joins, branches) written independently of the parser."""
    edges = set(REF_EDGES if case == 0 else PARA_EDGES)
    branches = {k: set(v) for k, v in REF_BRANCHES.items()}
    decisions, forks, joins = {"validityDecision"}, {"parallelFork"}, {"parallelJoin"}

    def swap(old, pairs):
        nonlocal edges
        edges = (edges - set(old)) | set(pairs)

    def rename(old, new):
        nonlocal edges
        edges = {(new if a == old else a, new if b == old else b) for a, b in edges}

    if case == 11:
        edges = {(COOKING.get(a, a), COOKING.get(b, b)) for a, b in REF_EDGES}
        branches = {"validityDecision": {("if", "parallelFork"), ("else", "discardProduce")}}
    elif case == 12:
        branches = {"validityDecision": {("if", "rejectRequest"), ("else", "parallelFork")}}
    elif case == 13:
        rename("handlePayment", "cancelPayment")
    elif case == 14:
        swap({("collectRequest", "verifyRequest")}, {("collectRequest", "saveDocuments"),
                                                     ("saveDocuments", "verifyRequest")})
    elif case == 15:
        swap({("start", "collectRequest"), ("collectRequest", "verifyRequest"),
              ("verifyRequest", "validityDecision")},
             {("start", "verifyRequest"), ("verifyRequest", "collectRequest"),
              ("collectRequest", "validityDecision")})
    elif case == 16:
        swap({("handlePayment", "parallelJoin"), ("parallelJoin", "notifyCustomer"),
              ("notifyCustomer", "done")},
             {("handlePayment", "notifyCustomer"), ("notifyCustomer", "parallelJoin"),
              ("parallelJoin", "done")})
    elif case == 17:
        swap({("scheduleShipment", "parallelJoin")}, {("scheduleShipment", "done")})
    elif case == 18:
        swap({("handlePayment", "parallelJoin")},
             {("handlePayment", "reprocessPayment"), ("reprocessPayment", "parallelJoin")})
    elif case == 19:
        rename("handlePayment", "verifyPayment")
    elif case == 20:
        swap({("parallelJoin", "notifyCustomer")},
             {("parallelJoin", "notificationDecision"), ("notificationDecision", "notifyCustomer")})
        decisions = {"validityDecision", "notificationDecision"}
        branches["notificationDecision"] = {("if", "notifyCustomer"), ("else", "notifyCustomer")}
    return edges, decisions, forks, joins, branches


def verify_graph(case, summary):
    edges, decisions, forks, joins, branches = intended(case)
    parsed = {tuple(edge) for edge in summary["edges"]}
    problems = []
    if parsed != edges:
        problems.append({"missing_edges": sorted(edges - parsed),
                         "unexpected_edges": sorted(parsed - edges)})
    for label, want, got in (("decisions", decisions, set(summary["decisions"])),
                             ("forks", forks, set(summary["forks"])),
                             ("joins", joins, set(summary["joins"]))):
        if want != got:
            problems.append({label: {"missing": sorted(want - got), "unexpected": sorted(got - want)}})
    parsed_branches = {name: {(b["kind"], b["target"]) for b in items}
                       for name, items in summary["decision_branches"].items()}
    if parsed_branches != branches:
        problems.append({"branches": {"intended": {k: sorted(v) for k, v in branches.items()},
                                      "parsed": {k: sorted(v) for k, v in parsed_branches.items()}}})
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-kernel", action="store_true")
    parser.add_argument("--mosaico", type=Path, help="Path to the external MOSAICO.sysml library")
    args = parser.parse_args()
    if not args.skip_kernel and (args.mosaico is None or not args.mosaico.is_file()):
        parser.error("--mosaico must point to an existing MOSAICO.sysml unless --skip-kernel is used")

    RESULTS.mkdir(exist_ok=True)
    originals = {stem: (WORKFLOWS / f"{stem}.sysml").read_text(encoding="utf-8") for _, _, stem in CASES}
    corrected, corrections = {}, {}
    for stem, text in originals.items():
        corrected[stem], corrections[stem] = base.correct_syntax(text)
        if corrections[stem]:
            raise ValueError(f"{stem} is not in canonical syntax")

    if args.skip_kernel:
        kernel_given = kernel_fixed = {stem: None for stem in originals}
        kernel_detail = {}
    else:
        given_results = base.kernel_validate(originals, args.mosaico)
        fixed_results = given_results
        kernel_given = {k: v["valid"] for k, v in given_results.items()}
        kernel_fixed = {k: v["valid"] for k, v in fixed_results.items()}
        kernel_detail = {k: {"as_given_diagnostics": {"errors": given_results[k]["errors"],
                                                      "warnings": given_results[k]["warnings"]},
                             "corrected_diagnostics": {"errors": fixed_results[k]["errors"],
                                                       "warnings": fixed_results[k]["warnings"]}}
                         for k in originals}

    from eval.metrics import evaluate_sysml_similarity
    from eval.workflow_parser import parse_sysml_workflow

    defaults = {name: p.default for name, p in
                inspect.signature(evaluate_sysml_similarity).parameters.items()
                if p.default is not inspect.Parameter.empty}
    reference_text = corrected[REFERENCE_FILE]
    records, rows = {}, []
    for case, label, stem in CASES:
        summary = base.graph_summary(parse_sysml_workflow(corrected[stem]))
        as_given = base.graph_summary(parse_sysml_workflow(originals[stem]))
        record = {
            "case": case, "modification": label, "file": f"{stem}.sysml",
            "kernel": {"as_given": kernel_given[stem], "corrected": kernel_fixed[stem],
                       **kernel_detail.get(stem, {})},
            "corrections": corrections[stem],
            "graph": summary, "graph_problems": verify_graph(case, summary),
            "graph_as_given_problems": verify_graph(case, as_given),
            "metrics": base.compute_case(reference_text, corrected[stem]),
        }
        records[case] = record
        rows.append(base.summary_row(case, label, record["kernel"], record["metrics"]))
        print(f"case {case:2d} done", flush=True)

    with (RESULTS / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (round(v, 4) if isinstance(v, float) else ("" if v is None else v))
                             for k, v in row.items()})
    (RESULTS / "details.json").write_text(json.dumps(
        {"evaluate_sysml_similarity_defaults": defaults, "reference": REFERENCE_FILE, "cases": records},
        indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")
    report = ["# Advanced case study — diagnostic report (our metrics)\n",
              "## Summary\n", base.markdown_table(rows), ""]
    report += [base.case_section(case, label, records[case]) for case, label, _ in CASES]
    (RESULTS / "diagnostic_report.md").write_text("\n".join(report), encoding="utf-8")
    print(base.markdown_table(rows))
    print("\nsyntax-corrected files:", sum(1 for c in corrections.values() if c))
    print("kernel valid as given:", {k: v for k, v in kernel_given.items() if v})
    print("kernel invalid after correction:", [k for k, v in kernel_fixed.items() if v is False])
    print("graph problems:", {c: r["graph_problems"] for c, r in records.items() if r["graph_problems"]})


if __name__ == "__main__":
    main()
