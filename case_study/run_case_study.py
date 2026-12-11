"""Case study: sensitivity of the existing similarity metrics on ten controlled variants.

Each variant in ``case_study/workflows`` is compared against the reference workflow with the
project's unchanged evaluation code (``eval.metrics.evaluate_sysml_similarity`` with its default
arguments, i.e. the configuration used for the benchmark). Nothing under ``eval/`` is modified,
no threshold or weight is overridden, and syntactic validity never zeroes a score.

Lexical-bias control (profile A): every variant except the unrelated cooking workflow expresses
the same activities with paraphrased names (``collectRequest``, ``verifyRequest``,
``handlePayment``, ``scheduleShipment``; ``rejectRequest`` and ``notifyCustomer`` are kept,
except in case 1 where the notification is also renamed to ``informCustomer``),
so no case benefits from reusing the reference wording.

The workflows are written in the repository's canonical syntax (``decide D; first X then D;
first D; ...`` and ``join J; first X then J;``). The script checks this syntax
without rewriting or duplicating the input workflows.

Usage: python case_study/run_case_study.py --mosaico /path/to/MOSAICO.sysml
       python case_study/run_case_study.py --skip-kernel
"""

from __future__ import annotations

import argparse
import csv
import inspect
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

HERE = Path(__file__).resolve().parent
WORKFLOWS = HERE / "workflows"
RESULTS = HERE / "results"

CASES = [
    (0, "Golden compared with itself", "case_00_reference"),
    (1, "Same workflow, different wording", "case_01_paraphrased_equivalent"),
    (2, "Completely unrelated workflow", "case_02_unrelated_workflow"),
    (3, "Extra action at beginning", "case_03_extra_action_beginning"),
    (4, "Extra action at end", "case_04_extra_action_end"),
    (5, "Missing validity decision", "case_05_missing_validity_decision"),
    (6, "Parallel activities sequentialized", "case_06_sequential_instead_parallel"),
    (7, "Missing action", "case_07_missing_action"),
    (8, "Extra decision", "case_08_extra_decision"),
    (9, "Extra fork/join", "case_09_extra_fork"),
    (10, "Reversed execution order", "case_10_reversed_execution"),
]
REFERENCE_FILE = "case_00_reference"

# --------------------------------------------------------------------------
# Intended graphs, written independently of the parser, used to verify extraction
# --------------------------------------------------------------------------

REF_EDGES = {
    ("start", "receiveRequest"), ("receiveRequest", "validateRequest"),
    ("validateRequest", "validityDecision"),
    ("validityDecision", "parallelFork"), ("validityDecision", "rejectRequest"),
    ("rejectRequest", "done"),
    ("parallelFork", "processPayment"), ("parallelFork", "arrangeShipment"),
    ("processPayment", "parallelJoin"), ("arrangeShipment", "parallelJoin"),
    ("parallelJoin", "notifyCustomer"), ("notifyCustomer", "done"),
}
RENAMES = {
    "receiveRequest": "collectRequest", "validateRequest": "verifyRequest",
    "processPayment": "handlePayment", "arrangeShipment": "scheduleShipment",
}
# Reference graph in the paraphrased vocabulary shared by every case except 0 and 2.
PARA_EDGES = {(RENAMES.get(a, a), RENAMES.get(b, b)) for a, b in REF_EDGES}
CHAIN = ["start", "washVegetables", "chopVegetables", "heatOven", "bakeDish", "serveMeal", "done"]


def intended(case):
    """Return (edges, decisions, forks, joins) for a case id."""
    decisions, forks, joins = {"validityDecision"}, {"parallelFork"}, {"parallelJoin"}
    edges = set(REF_EDGES if case == 0 else PARA_EDGES)
    if case == 1:
        edges = {("informCustomer" if a == "notifyCustomer" else a,
                  "informCustomer" if b == "notifyCustomer" else b) for a, b in edges}
    elif case == 2:
        edges = set(zip(CHAIN, CHAIN[1:]))
        decisions, forks, joins = set(), set(), set()
    elif case == 3:
        edges -= {("start", "collectRequest")}
        edges |= {("start", "recordSession"), ("recordSession", "collectRequest")}
    elif case == 4:
        edges -= {("notifyCustomer", "done")}
        edges |= {("notifyCustomer", "saveDocuments"), ("saveDocuments", "done")}
    elif case == 5:
        edges -= {("verifyRequest", "validityDecision"), ("validityDecision", "parallelFork"),
                  ("validityDecision", "rejectRequest"), ("rejectRequest", "done")}
        edges |= {("verifyRequest", "rejectRequest"), ("rejectRequest", "parallelFork")}
        decisions = set()
    elif case == 6:
        edges -= {("validityDecision", "parallelFork"), ("parallelFork", "handlePayment"),
                  ("parallelFork", "scheduleShipment"), ("handlePayment", "parallelJoin"),
                  ("scheduleShipment", "parallelJoin"), ("parallelJoin", "notifyCustomer")}
        edges |= {("validityDecision", "handlePayment"), ("handlePayment", "scheduleShipment"),
                  ("scheduleShipment", "notifyCustomer")}
        forks, joins = set(), set()
    elif case == 7:
        edges -= {("parallelJoin", "notifyCustomer"), ("notifyCustomer", "done")}
        edges |= {("parallelJoin", "done")}
    elif case == 8:
        edges -= {("parallelJoin", "notifyCustomer")}
        edges |= {("parallelJoin", "notificationDecision"),
                  ("notificationDecision", "notifyCustomer"), ("notificationDecision", "done")}
        decisions = {"validityDecision", "notificationDecision"}
    elif case == 9:
        edges -= {("start", "collectRequest"), ("collectRequest", "verifyRequest"),
                  ("verifyRequest", "validityDecision")}
        edges |= {("start", "initialFork"), ("initialFork", "collectRequest"),
                  ("initialFork", "verifyRequest"), ("collectRequest", "initialJoin"),
                  ("verifyRequest", "initialJoin"), ("initialJoin", "validityDecision")}
        forks, joins = {"parallelFork", "initialFork"}, {"parallelJoin", "initialJoin"}
    elif case == 10:
        edges = {
            ("start", "notifyCustomer"), ("notifyCustomer", "parallelFork"),
            ("parallelFork", "handlePayment"), ("parallelFork", "scheduleShipment"),
            ("handlePayment", "parallelJoin"), ("scheduleShipment", "parallelJoin"),
            ("parallelJoin", "verifyRequest"), ("verifyRequest", "collectRequest"),
            ("collectRequest", "validityDecision"),
            ("validityDecision", "done"), ("validityDecision", "rejectRequest"),
            ("rejectRequest", "done"),
        }
    return edges, decisions, forks, joins


# --------------------------------------------------------------------------
# Syntax correction
# --------------------------------------------------------------------------

THEN_DECIDE = re.compile(r"^(\s*)first\s+(\w+)\s+then\s+decide\s+(\w+)\s*;\s*$")
THEN_JOIN = re.compile(r"^(\s*)first\s+(\w+)\s+then\s+join\s+(\w+)\s*;\s*$")


def correct_syntax(text):
    """Rewrite the two unsupported inline forms into the canonical declaration + reference.

    ``first S then decide D;``  ->  ``decide D;  first S then D;  first D;``
    ``first S then join J;``    ->  ``join J;    first S then J;``
    Action names, control-flow relationships and branch conditions are untouched.
    """
    out, corrections = [], []
    for number, line in enumerate(text.splitlines(), 1):
        decide, join = THEN_DECIDE.match(line), THEN_JOIN.match(line)
        if decide:
            ind, source, name = decide.groups()
            new = [f"{ind}decide {name};", f"{ind}first {source} then {name};", f"{ind}first {name};"]
        elif join:
            ind, source, name = join.groups()
            new = [f"{ind}join {name};", f"{ind}first {source} then {name};"]
        else:
            out.append(line)
            continue
        corrections.append({"line": number, "original": line.strip(),
                            "corrected": [item.strip() for item in new]})
        out.extend(new)
    return "\n".join(out) + "\n", corrections


# --------------------------------------------------------------------------
# Kernel validation
# --------------------------------------------------------------------------

def kernel_validate(texts, mosaico_path):
    """Validate every text in one fresh kernel; returns {key: result dict}."""
    from utils.sysml import check_sysml, load_mosaico_library, start_sysml_kernel

    km, kc = start_sysml_kernel()
    try:
        load_mosaico_library(kc, mosaico_path)
        return {key: check_sysml(kc, text, timeout=120) for key, text in texts.items()}
    finally:
        kc.stop_channels()
        km.shutdown_kernel(now=True)


# --------------------------------------------------------------------------
# Graph verification
# --------------------------------------------------------------------------

def graph_summary(workflow):
    return {
        "actions": sorted(name for name, action in workflow["actions"].items()
                          if action.get("type", "").lower() != "decisionstep"),
        "decisions": sorted(workflow["decisions"]),
        "decision_branches": {
            name: [{"kind": b["kind"], "target": b["target"],
                    "condition": (b["condition"] or {}).get("raw")}
                   for b in decision["branches"]]
            for name, decision in workflow["decisions"].items()},
        "forks": sorted(workflow["forks"]),
        "joins": sorted(workflow["joins"]),
        "edges": sorted({(e["source"], e["target"]) for e in workflow["edges"]}),
    }


def verify_graph(case, summary):
    edges, decisions, forks, joins = intended(case)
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
    for name, branches in summary["decision_branches"].items():
        out_degree = sum(1 for source, _ in parsed if source == name)
        if len(branches) != out_degree:
            problems.append({"decision_branches": f"{name}: {len(branches)} parsed branches, "
                                                  f"{out_degree} intended outgoing edges"})
    return problems


# --------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------

def compute_case(reference_text, generated_text):
    import numpy as np

    from eval import semantic_metrics as sm
    from eval.matching import raw_one_to_one_matches
    from eval.metrics import evaluate_sysml_similarity

    result = evaluate_sysml_similarity(reference_text, generated_text)
    objects, flow, structure = (result["object_metrics"], result["flow_metrics"],
                                result["structural_metrics"])
    gold, generated = result["gold_workflow"], result["generated_workflow"]

    gold_names = [n for n, a in gold["actions"].items() if sm.is_regular_action(a)]
    gen_names = [n for n, a in generated["actions"].items() if sm.is_regular_action(a)]
    gold_texts = [sm.action_to_text(gold["actions"][n]) for n in gold_names]
    gen_texts = [sm.action_to_text(generated["actions"][n]) for n in gen_names]
    matrix = sm.model.encode(gold_texts, normalize_embeddings=True) @ \
        sm.model.encode(gen_texts, normalize_embeddings=True).T
    for i, g in enumerate(gold_texts):
        for j, s in enumerate(gen_texts):
            if g.strip().casefold() == s.strip().casefold():
                matrix[i, j] = 1.0
    matrix = np.clip(matrix, 0.0, 1.0)
    hungarian = [{"gold": gold_names[i], "generated": gen_names[j], "similarity": float(score)}
                 for i, j, score in raw_one_to_one_matches(matrix)]
    accepted = {(m["gold"], m["generated"]): m["similarity"] for m in objects["action_matches"]}
    for pair in hungarian:
        key = (pair["gold"], pair["generated"])
        if pair["similarity"] > 0 and abs(accepted.get(key, -1) - pair["similarity"]) > 1e-9:
            raise AssertionError(f"Recomputed Hungarian pairs differ from the metric: {key}")

    return {
        "action": {
            "gold_count": len(gold_names), "generated_count": len(gen_names),
            "gold_texts": dict(zip(gold_names, gold_texts)),
            "generated_texts": dict(zip(gen_names, gen_texts)),
            "similarity_matrix": {"rows_gold": gold_names, "cols_generated": gen_names,
                                  "values": matrix.round(6).tolist()},
            "hungarian_pairs": hungarian,
            "accepted_matches": objects["action_matches"],
            "matched_similarity_sum": sum(m["similarity"] for m in objects["action_matches"]),
            "precision": objects["action_precision"], "recall": objects["action_recall"],
            "f1": objects["action_similarity"],
        },
        "workflow": flow,
        "structural": structure,
        "object_extras": {k: objects[k] for k in objects
                          if k.startswith(("decision_", "fork_", "join_"))},
    }


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def r4(value):
    return "" if value is None else f"{value:.4f}"


def summary_row(case, label, validity, data):
    action, flow, structure = data["action"], data["workflow"], data["structural"]
    return {
        "Case": case, "Modification": label,
        "KernelValidAsGiven": validity["as_given"], "KernelValidCorrected": validity["corrected"],
        "ActionSim": action["f1"], "ActionPrecision": action["precision"],
        "ActionRecall": action["recall"],
        "RefActions": action["gold_count"], "GenActions": action["generated_count"],
        "MatchedSimilaritySum": action["matched_similarity_sum"],
        "WorkflowSim": flow["flow_similarity"],
        "StartFlowF1": flow["start_flow_similarity"], "EndFlowF1": flow["end_flow_similarity"],
        "ActionFlowF1": flow["action_to_action_flow_similarity"],
        "DecisionFlowF1": flow["decision_flow_similarity"],
        "ForkFlowF1": flow["fork_flow_similarity"], "JoinFlowF1": flow["join_flow_similarity"],
        "StructuralSim": structure["structural_similarity"],
        "NodeF1": structure["node_f1"], "EdgeF1": structure["edge_f1"],
        "LocalTopologyF1": structure["local_topology_f1"],
    }


def markdown_table(rows):
    columns = ["Case", "Modification", "ActionSim", "WorkflowSim", "StructuralSim"]
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        lines.append("| " + " | ".join(
            str(row[c]) if c in ("Case", "Modification") else r4(row[c]) for c in columns) + " |")
    return "\n".join(lines)


def case_section(case, label, record):
    data, out = record["metrics"], []
    out.append(f"## Case {case} — {label}\n")
    validity = record["kernel"]
    out.append(f"Kernel validity: as given = **{validity['as_given']}**, "
               f"after syntax correction = **{validity['corrected']}**. "
               f"Graph check against intended structure: "
               f"**{'OK' if not record['graph_problems'] else record['graph_problems']}**.\n")
    if record["corrections"]:
        out.append("Syntax corrections applied:\n")
        for c in record["corrections"]:
            out.append(f"- line {c['line']}: `{c['original']}` → `{' '.join(c['corrected'])}`")
        out.append("")
    g = record["graph"]
    out.append(f"Graph: {len(g['actions'])} actions; decisions {g['decisions']}; "
               f"forks {g['forks']}; joins {g['joins']}.\n")
    out.append("Edges: " + ", ".join(f"`{a}→{b}`" for a, b in g["edges"]) + "\n")

    a = data["action"]
    out.append(f"### Action Similarity — reference {a['gold_count']} / generated "
               f"{a['generated_count']} actions\n")
    cols = a["similarity_matrix"]["cols_generated"]
    out.append("| reference \\ generated | " + " | ".join(cols) + " |")
    out.append("|---|" + "---|" * len(cols))
    chosen = {(p["gold"], p["generated"]) for p in a["hungarian_pairs"]}
    for name, row in zip(a["similarity_matrix"]["rows_gold"], a["similarity_matrix"]["values"]):
        cells = [f"**{v:.4f}**" if (name, c) in chosen else f"{v:.4f}" for c, v in zip(cols, row)]
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    out.append("\n(bold = optimal Hungarian pair)\n")
    out.append("Hungarian pairs: " + "; ".join(
        f"{p['gold']}↔{p['generated']} = {p['similarity']:.4f}" for p in a["hungarian_pairs"]) + "\n")
    out.append(f"Matched similarity sum = {a['matched_similarity_sum']:.4f}; "
               f"P = sum/{a['generated_count']} = {r4(a['precision'])}, "
               f"R = sum/{a['gold_count']} = {r4(a['recall'])}, F1 = {r4(a['f1'])}\n")

    f = data["workflow"]
    out.append("### Workflow Similarity\n")
    out.append("| component | precision | recall | F1 |\n|---|---|---|---|")
    for label_, key, pk, rk in (
            ("start flow", "start_flow_similarity", "start_flow_precision", "start_flow_recall"),
            ("end flow", "end_flow_similarity", "end_flow_precision", "end_flow_recall"),
            ("action→action", "action_to_action_flow_similarity", "action_flow_precision",
             "action_flow_recall"),
            ("decision", "decision_flow_similarity", "decision_flow_precision",
             "decision_flow_recall"),
            ("fork", "fork_flow_similarity", "fork_flow_precision", "fork_flow_recall"),
            ("join", "join_flow_similarity", "join_flow_precision", "join_flow_recall")):
        out.append(f"| {label_} | {r4(f.get(pk))} | {r4(f.get(rk))} | {r4(f.get(key))} |")
    out.append(f"\n**Workflow Similarity = {r4(f['flow_similarity'])}** "
               f"(mean of the defined components; undefined = both sides empty)\n")
    for name in ("start_flow_details", "end_flow_details"):
        d = f[name]
        out.append(f"- {name.split('_')[0]}: reference {d['gold']} vs generated {d['generated']}")
    d = f["action_flow_details"]
    out.append(f"- action→action: reference edges {[tuple(e) for e in d['gold_edges']]}")
    out.append(f"  generated edges {[tuple(e) for e in d['generated_edges']]}")
    for kind in ("decision", "fork", "join"):
        matches = f.get(f"{kind}_flow_matches", [])
        out.append(f"- {kind} matches: " + (", ".join(
            f"{m['gold']}↔{m['generated']} = {m['similarity']:.4f}" for m in matches) or "none"))
    out.append("")

    s = data["structural"]
    out.append("### Structural Similarity\n")
    out.append(f"Nodes {s['gold_node_count']} vs {s['generated_node_count']}, edges "
               f"{s['gold_edge_count']} vs {s['generated_edge_count']}. "
               f"Node F1 = {r4(s['node_f1'])}, Edge F1 = {r4(s['edge_f1'])}, "
               f"Local-topology F1 = {r4(s['local_topology_f1'])} → "
               f"**Structural Similarity = {r4(s['structural_similarity'])}**\n")
    out.append("| reference node | ↔ generated node | type | profile similarity | identical profile |")
    out.append("|---|---|---|---|---|")
    for m in s["node_matches"]:
        out.append(f"| {m['gold']} | {m['generated']} | {m['type']} | {m['similarity']:.4f} | "
                   f"{m['local_match']} |")
    out.append("\nMatched edges (reference side): " + ", ".join(
        f"`{a}→{b}`" for a, b in s["edge_matches"]) + "\n")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-kernel", action="store_true",
                        help="Skip SysML kernel validation (validity reported as null)")
    parser.add_argument("--mosaico", type=Path, help="Path to the external MOSAICO.sysml library")
    args = parser.parse_args()
    if not args.skip_kernel and (args.mosaico is None or not args.mosaico.is_file()):
        parser.error("--mosaico must point to an existing MOSAICO.sysml unless --skip-kernel is used")

    RESULTS.mkdir(exist_ok=True)
    originals = {stem: (WORKFLOWS / f"{stem}.sysml").read_text(encoding="utf-8")
                 for _, _, stem in CASES}
    corrected, corrections = {}, {}
    for stem, text in originals.items():
        corrected[stem], corrections[stem] = correct_syntax(text)
        if corrections[stem]:
            raise ValueError(f"{stem} is not in canonical syntax")

    if args.skip_kernel:
        kernel_given = kernel_fixed = {stem: None for stem in originals}
        kernel_detail = {}
    else:
        given_results = kernel_validate(originals, args.mosaico)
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
        summary = graph_summary(parse_sysml_workflow(corrected[stem]))
        as_given = graph_summary(parse_sysml_workflow(originals[stem]))
        record = {
            "case": case, "modification": label, "file": f"{stem}.sysml",
            "kernel": {"as_given": kernel_given[stem], "corrected": kernel_fixed[stem],
                       **kernel_detail.get(stem, {})},
            "corrections": corrections[stem],
            "graph": summary, "graph_problems": verify_graph(case, summary),
            "graph_as_given_problems": verify_graph(case, as_given),
            "metrics": compute_case(reference_text, corrected[stem]),
        }
        records[case] = record
        rows.append(summary_row(case, label, record["kernel"], record["metrics"]))
        print(f"case {case:2d} done", flush=True)

    with (RESULTS / "metrics.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: (round(v, 4) if isinstance(v, float) else ("" if v is None else v))
                             for k, v in row.items()})
    (RESULTS / "details.json").write_text(json.dumps(
        {"evaluate_sysml_similarity_defaults": defaults, "reference": REFERENCE_FILE,
         "cases": records}, indent=2, default=str, ensure_ascii=False) + "\n", encoding="utf-8")

    report = ["# Case study — diagnostic report\n",
              "Generated by `case_study/run_case_study.py`. Reference: "
              "`case_00_reference.sysml`; metrics: `eval.metrics.evaluate_sysml_similarity` "
              f"with its default arguments {defaults}.\n",
              "## Summary\n", markdown_table(rows), ""]
    report += [case_section(case, label, records[case]) for case, label, _ in CASES]
    (RESULTS / "diagnostic_report.md").write_text("\n".join(report), encoding="utf-8")

    print(markdown_table(rows))
    print("\nsyntax-corrected files:", sum(1 for c in corrections.values() if c))
    print("kernel valid as given:", {k: v for k, v in kernel_given.items() if not v})
    print("kernel invalid after correction:", [k for k, v in kernel_fixed.items() if v is False])
    print("graph problems:", {c: r["graph_problems"] for c, r in records.items() if r["graph_problems"]})


if __name__ == "__main__":
    main()
