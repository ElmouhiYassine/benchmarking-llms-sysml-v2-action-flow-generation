"""Diagnostic benchmark: MiniLM vs MPNet for SysML v2 workflow object similarity.

Runs locally, no API calls. Does not modify the evaluation pipeline.
The hand-made pairs are a diagnostic benchmark, not evidence of generalization.

Usage:
    python scripts/benchmark_embedding_models.py
    python scripts/benchmark_embedding_models.py --output-dir embedding_benchmark_results
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:  # reuse the pipeline's text representation when importable
    from eval.semantic_metrics import SEMANTIC_THRESHOLD, action_to_text
except Exception:  # pragma: no cover - keeps the script independent
    SEMANTIC_THRESHOLD = 0.7

    def action_to_text(action):
        name = action.get("name", "").strip()
        description = action.get("description", "").strip()
        return f"{name}: {description}" if description else name


MODELS = {
    "MiniLM": "sentence-transformers/all-MiniLM-L6-v2",
    "MPNet": "sentence-transformers/all-mpnet-base-v2",
}
THRESHOLDS = [0.50, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90]
REPRESENTATIONS = ("pipeline", "description")  # "name: description" vs description only

CATEGORIES = {
    "A": "Opposite meaning, near-identical wording",
    "B": "Equivalent, different wording",
    "C": "Same topic, different operation",
    "D": "Equivalent, very different vocabulary",
    "E": "Decision conditions",
    "F": "Negation, direction, argument changes",
}

# (category, text_a, text_b, label) -- label 1 = equivalent, 0 = not equivalent
PAIRS = [
    # A: opposites
    ("A", "Approve payment", "Reject payment", 0),
    ("A", "Accept request", "Decline request", 0),
    ("A", "Enable account", "Disable account", 0),
    ("A", "Start process", "Stop process", 0),
    ("A", "Lock resource", "Unlock resource", 0),
    ("A", "Grant access", "Revoke access", 0),
    ("A", "Send message", "Delete message", 0),
    ("A", "Increase balance", "Decrease balance", 0),
    ("A", "Add item", "Remove item", 0),
    ("A", "Validate transaction", "Invalidate transaction", 0),
    ("A", "Open ticket", "Close ticket", 0),
    ("A", "Activate subscription", "Deactivate subscription", 0),
    ("A", "Encrypt file", "Decrypt file", 0),
    ("A", "Upload document", "Download document", 0),
    # B: equivalent, different wording
    ("B", "Retrieve document", "Fetch document", 1),
    ("B", "Validate order", "Verify order", 1),
    ("B", "Send notification", "Dispatch notification", 1),
    ("B", "Initialize workflow", "Start workflow", 1),
    ("B", "Terminate process", "End process", 1),
    ("B", "Store record", "Save record", 1),
    ("B", "Authenticate user", "Verify user identity", 1),
    ("B", "Remove item", "Delete item", 1),
    ("B", "Create invoice", "Generate invoice", 1),
    ("B", "Cancel order", "Abort order", 1),
    ("B", "Notify customer", "Inform customer", 1),
    ("B", "Approve request", "Authorize request", 1),
    # C: same topic, different operation
    ("C", "Create user account", "Delete user account", 0),
    ("C", "Check payment status", "Process payment", 0),
    ("C", "Prepare shipment", "Deliver shipment", 0),
    ("C", "Review document", "Approve document", 0),
    ("C", "Receive order", "Cancel order", 0),
    ("C", "Generate report", "Publish report", 0),
    ("C", "Package product", "Ship product", 0),
    ("C", "Register customer", "Bill customer", 0),
    ("C", "Inspect invoice", "Pay invoice", 0),
    ("C", "Schedule meeting", "Record meeting", 0),
    ("C", "Order supplies", "Inventory supplies", 0),
    # D: equivalent, very different vocabulary
    ("D", "Check whether the customer has enough funds", "Verify that the account balance covers the purchase", 1),
    ("D", "Dispatch the parcel to the customer", "Send the package to the buyer", 1),
    ("D", "Inform the applicant about the decision", "Notify the candidate of the outcome", 1),
    ("D", "Compile monthly financial figures", "Assemble the monthly accounting summary", 1),
    ("D", "Terminate the user session", "Log the user out of the system", 1),
    ("D", "Collect the signed contract", "Obtain the executed agreement", 1),
    ("D", "Remove duplicate entries from the list", "Delete repeated records from the collection", 1),
    ("D", "Reserve a seat for the passenger", "Book a place for the traveler", 1),
    ("D", "Reimburse the customer", "Refund the client's money", 1),
    ("D", "Examine the application for errors", "Review the submitted form for mistakes", 1),
    ("D", "Ask the manager for sign-off", "Request approval from the supervisor", 1),
    ("D", "Hire a new employee", "Recruit a new staff member", 1),
    # E: decision conditions
    ("E", "Return true if payment is approved", "Return true if payment is rejected", 0),
    ("E", "Check whether the account is active", "Determine if the account is enabled", 1),
    ("E", "Continue if validation succeeds", "Continue if validation fails", 0),
    ("E", "Execute action when stock is available", "Execute action when stock is unavailable", 0),
    ("E", "Return true if the order is complete", "Return true if the order is finished", 1),
    ("E", "Proceed if the user is authenticated", "Proceed if the user is not authenticated", 0),
    ("E", "Check if the amount exceeds the limit", "Check if the amount is below the limit", 0),
    ("E", "Return true if the document is signed", "Return true if the document has a signature", 1),
    ("E", "Branch when the request is valid", "Branch when the request is invalid", 0),
    ("E", "Check whether the item is in stock", "Determine if the product is available in inventory", 1),
    ("E", "Return true if the customer is eligible", "Return true if the customer is ineligible", 0),
    ("E", "Continue if the payment was successful", "Continue if the payment went through", 1),
    # F: negation, direction, argument changes
    ("F", "Allow access", "Do not allow access", 0),
    ("F", "Transfer data from A to B", "Transfer data from B to A", 0),
    ("F", "Customer sends invoice", "Customer receives invoice", 0),
    ("F", "Execute task before validation", "Execute task after validation", 0),
    ("F", "Send the report to the manager", "Send the report from the manager", 0),
    ("F", "Bank pays the customer", "Customer pays the bank", 0),
    ("F", "Notify the user", "Do not notify the user", 0),
    ("F", "Move funds from savings to checking", "Move funds from checking to savings", 0),
    ("F", "Allow access", "Permit access", 1),
    ("F", "Transfer data from A to B", "Move data from A to B", 1),
    ("F", "Customer sends invoice", "Invoice is sent by the customer", 1),
    ("F", "Run the check before approval", "Run the check prior to approval", 1),
    ("F", "Skip the review", "Perform the review", 0),
    ("F", "Supplier delivers goods to the warehouse", "Warehouse delivers goods to the supplier", 0),
]


def camel_case(text):
    words = re.findall(r"[A-Za-z0-9]+", text)
    return "".join(w.lower() if i == 0 else w.capitalize() for i, w in enumerate(words[:6]))


def build_pairs():
    pairs = []
    counters = {}
    for category, text_a, text_b, label in PAIRS:
        counters[category] = counters.get(category, 0) + 1
        pair_id = f"{category}{counters[category]:02d}"
        items = []
        for text in (text_a, text_b):
            # conditions carry no action name in the pipeline, so use a neutral one
            name = "condition" if category == "E" else camel_case(text)
            description = text if text.endswith(".") else f"{text}."
            items.append({"name": name, "description": description})
        pairs.append({
            "id": pair_id,
            "category": category,
            "text_a": text_a,
            "text_b": text_b,
            "label": label,
            "pipeline_a": action_to_text(items[0]),
            "pipeline_b": action_to_text(items[1]),
            "description_a": items[0]["description"],
            "description_b": items[1]["description"],
        })
    return pairs


def assign_split(pairs):
    """Stratified (category, label) alternation: even -> tune, odd -> held-out."""
    seen = {}
    for pair in pairs:
        key = (pair["category"], pair["label"])
        seen[key] = seen.get(key, 0) + 1
        pair["split"] = "tune" if seen[key] % 2 == 1 else "heldout"


def cosine_scores(model, texts_a, texts_b):
    unique = sorted(set(texts_a) | set(texts_b))
    embeddings = model.encode(unique, normalize_embeddings=True, show_progress_bar=False)
    index = {text: i for i, text in enumerate(unique)}
    scores = []
    for a, b in zip(texts_a, texts_b):
        if a.strip().casefold() == b.strip().casefold():
            scores.append(1.0)  # same shortcut as the pipeline
        else:
            scores.append(float(np.clip(embeddings[index[a]] @ embeddings[index[b]], 0.0, 1.0)))
    return scores


def confusion(labels, scores, threshold):
    tp = fp = tn = fn = 0
    for label, score in zip(labels, scores):
        predicted = int(score >= threshold)
        if predicted and label:
            tp += 1
        elif predicted:
            fp += 1
        elif label:
            fn += 1
        else:
            tn += 1
    return tp, fp, tn, fn


def metrics(labels, scores, threshold):
    tp, fp, tn, fn = confusion(labels, scores, threshold)
    total = tp + fp + tn + fn
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "n": total,
        "accuracy": (tp + tn) / total if total else 0.0,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def mean(values):
    return float(np.mean(values)) if values else float("nan")


def best_threshold(labels, scores):
    """Highest F1; ties go to the higher threshold (fewer false positives)."""
    candidates = sorted(set(THRESHOLDS + [SEMANTIC_THRESHOLD, 0.8]))
    return max(candidates, key=lambda t: (metrics(labels, scores, t)["f1"], t))


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", default="embedding_benchmark_results")
    parser.add_argument("--threshold", type=float, default=SEMANTIC_THRESHOLD,
                        help="reference threshold (default: current pipeline value)")
    args = parser.parse_args()

    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    pairs = build_pairs()
    assign_split(pairs)
    labels = [p["label"] for p in pairs]
    print(f"Test pairs: {len(pairs)} "
          f"({sum(labels)} equivalent, {len(labels) - sum(labels)} not equivalent)")

    scores = {}  # (model, representation) -> list
    for model_name, model_id in MODELS.items():
        print(f"\nLoading {model_id} ...")
        model = SentenceTransformer(model_id)
        for rep in REPRESENTATIONS:
            print(f"  Embedding pairs [{model_name}, {rep}] ...", flush=True)
            scores[(model_name, rep)] = cosine_scores(
                model, [p[f"{rep}_a"] for p in pairs], [p[f"{rep}_b"] for p in pairs]
            )

    reference = args.threshold

    # ---- pairwise csv
    rows = []
    for i, pair in enumerate(pairs):
        row = {
            "pair_id": pair["id"], "category": pair["category"], "split": pair["split"],
            "text_a": pair["text_a"], "text_b": pair["text_b"],
            "expected_label": pair["label"], "threshold": reference,
        }
        for rep in REPRESENTATIONS:
            for model_name in MODELS:
                score = scores[(model_name, rep)][i]
                predicted = int(score >= reference)
                prefix = f"{model_name}_{rep}"
                row[f"{prefix}_similarity"] = round(score, 4)
                row[f"{prefix}_prediction"] = predicted
                row[f"{prefix}_correct"] = int(predicted == pair["label"])
        rows.append(row)
    fields = list(rows[0].keys())
    write_csv(out / "test_pairs.csv", [
        {"pair_id": p["id"], "category": p["category"], "split": p["split"],
         "text_a": p["text_a"], "text_b": p["text_b"], "expected_label": p["label"],
         "pipeline_text_a": p["pipeline_a"], "pipeline_text_b": p["pipeline_b"]}
        for p in pairs
    ], ["pair_id", "category", "split", "text_a", "text_b", "expected_label",
        "pipeline_text_a", "pipeline_text_b"])
    write_csv(out / "pairwise_scores.csv", rows, fields)
    # false positives first, highest similarity first
    key = "MiniLM_pipeline_similarity"
    fp_rows = sorted(
        (r for r in rows if r["expected_label"] == 0),
        key=lambda r: -max(r["MiniLM_pipeline_similarity"], r["MPNet_pipeline_similarity"]),
    )
    write_csv(out / "pairwise_scores_false_positives_first.csv", fp_rows, fields)

    # ---- threshold comparison
    thr_rows = []
    all_thresholds = sorted(set(THRESHOLDS + [reference]))
    for rep in REPRESENTATIONS:
        for threshold in all_thresholds:
            for model_name in MODELS:
                m = metrics(labels, scores[(model_name, rep)], threshold)
                thr_rows.append({"representation": rep, "threshold": threshold,
                                 "model": model_name, **{k: round(v, 4) if isinstance(v, float) else v
                                                         for k, v in m.items()}})
    write_csv(out / "threshold_comparison.csv", thr_rows, list(thr_rows[0].keys()))

    # ---- category comparison (at the reference threshold)
    cat_rows = []
    for rep in REPRESENTATIONS:
        for category in CATEGORIES:
            idx = [i for i, p in enumerate(pairs) if p["category"] == category]
            for model_name in MODELS:
                s = [scores[(model_name, rep)][i] for i in idx]
                lab = [labels[i] for i in idx]
                m = metrics(lab, s, reference)
                cat_rows.append({
                    "representation": rep, "category": category,
                    "description": CATEGORIES[category], "model": model_name,
                    "threshold": reference, "n": m["n"],
                    "accuracy": round(m["accuracy"], 4), "fp": m["fp"], "fn": m["fn"],
                    "avg_similarity": round(mean(s), 4),
                })
    write_csv(out / "category_comparison.csv", cat_rows, list(cat_rows[0].keys()))

    # ---- held-out threshold selection (pipeline representation)
    tune = [i for i, p in enumerate(pairs) if p["split"] == "tune"]
    held = [i for i, p in enumerate(pairs) if p["split"] == "heldout"]
    heldout = {}
    for model_name in MODELS:
        s = scores[(model_name, "pipeline")]
        chosen = best_threshold([labels[i] for i in tune], [s[i] for i in tune])
        heldout[model_name] = {
            "threshold_chosen_on_tune_split": chosen,
            "tune_metrics": metrics([labels[i] for i in tune], [s[i] for i in tune], chosen),
            "heldout_metrics": metrics([labels[i] for i in held], [s[i] for i in held], chosen),
            "heldout_at_reference_threshold": metrics(
                [labels[i] for i in held], [s[i] for i in held], reference),
        }

    # ---- summary json
    summary = {
        "note": "Diagnostic hand-crafted benchmark; not evidence of generalization.",
        "models": MODELS,
        "n_pairs": len(pairs),
        "reference_threshold": reference,
        "split_sizes": {"tune": len(tune), "heldout": len(held)},
        "by_representation": {},
        "threshold_selection_heldout": heldout,
    }
    for rep in REPRESENTATIONS:
        summary["by_representation"][rep] = {}
        for model_name in MODELS:
            s = scores[(model_name, rep)]
            pos = [x for x, l in zip(s, labels) if l]
            neg = [x for x, l in zip(s, labels) if not l]
            summary["by_representation"][rep][model_name] = {
                "metrics_at_reference": metrics(labels, s, reference),
                "avg_similarity_equivalent": mean(pos),
                "avg_similarity_not_equivalent": mean(neg),
                "best_f1_threshold_exploratory": best_threshold(labels, s),
            }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # ---- terminal report
    names = list(MODELS)
    for rep in REPRESENTATIONS:
        label = "name: description (pipeline text)" if rep == "pipeline" else "description only"
        print(f"\n================ EMBEDDING MODEL COMPARISON | {label} ================")
        print(f"Threshold: {reference}\n")
        print(f"{'Metric':<26}{names[0]:>12}{names[1]:>12}")
        print("-" * 50)
        info = summary["by_representation"][rep]
        lines = [
            ("Number of pairs", lambda n: len(pairs)),
            ("Accuracy", lambda n: f"{info[n]['metrics_at_reference']['accuracy']:.3f}"),
            ("Precision", lambda n: f"{info[n]['metrics_at_reference']['precision']:.3f}"),
            ("Recall", lambda n: f"{info[n]['metrics_at_reference']['recall']:.3f}"),
            ("F1-score", lambda n: f"{info[n]['metrics_at_reference']['f1']:.3f}"),
            ("False positives", lambda n: info[n]["metrics_at_reference"]["fp"]),
            ("False negatives", lambda n: info[n]["metrics_at_reference"]["fn"]),
            ("Confusion TP/FP/TN/FN", lambda n: "/".join(
                str(info[n]["metrics_at_reference"][k]) for k in ("tp", "fp", "tn", "fn"))),
            ("Average similarity (+)", lambda n: f"{info[n]['avg_similarity_equivalent']:.3f}"),
            ("Average similarity (-)", lambda n: f"{info[n]['avg_similarity_not_equivalent']:.3f}"),
        ]
        for title, fn in lines:
            print(f"{title:<26}{str(fn(names[0])):>12}{str(fn(names[1])):>12}")
        print("-" * 50)

        print(f"\n{'Threshold':<12}{names[0] + ' F1':>14}{names[1] + ' F1':>14}"
              f"{names[0] + ' FP':>14}{names[1] + ' FP':>14}")
        for threshold in all_thresholds:
            ms = [metrics(labels, scores[(n, rep)], threshold) for n in names]
            print(f"{threshold:<12.2f}{ms[0]['f1']:>14.3f}{ms[1]['f1']:>14.3f}"
                  f"{ms[0]['fp']:>14}{ms[1]['fp']:>14}")

        print(f"\nPer category at threshold {reference} (accuracy, FP, FN):")
        print(f"{'Cat':<5}{'Description':<42}{names[0]:>16}{names[1]:>16}")
        for category, desc in CATEGORIES.items():
            cells = []
            for n in names:
                r = next(x for x in cat_rows if x["representation"] == rep
                         and x["category"] == category and x["model"] == n)
                cells.append(f"{r['accuracy']:.2f} ({r['fp']}/{r['fn']})")
            print(f"{category:<5}{desc:<42}{cells[0]:>16}{cells[1]:>16}")

    print("\n================ MOST PROBLEMATIC FALSE POSITIVES (pipeline text) ================")
    print(f"{'ID':<5}{'MiniLM':>8}{'MPNet':>8}  Pair")
    for r in fp_rows[:15]:
        print(f"{r['pair_id']:<5}{r['MiniLM_pipeline_similarity']:>8.3f}"
              f"{r['MPNet_pipeline_similarity']:>8.3f}  {r['text_a']}  <->  {r['text_b']}")

    print("\n================ THRESHOLD SELECTION (pipeline text) ================")
    print(f"Chosen on the tune split ({len(tune)} pairs), evaluated on the held-out split "
          f"({len(held)} pairs). Held-out results are still a small, hand-made sample.")
    for n in names:
        h = heldout[n]
        hm, rm = h["heldout_metrics"], h["heldout_at_reference_threshold"]
        print(f"{n}: chosen threshold={h['threshold_chosen_on_tune_split']:.2f} | held-out "
              f"F1={hm['f1']:.3f} FP={hm['fp']} FN={hm['fn']} | at {reference}: "
              f"F1={rm['f1']:.3f} FP={rm['fp']} FN={rm['fn']}")

    # ---- final analysis (data-driven)
    print("\n================ ANALYSIS ================")
    ref = {n: summary["by_representation"]["pipeline"][n] for n in names}
    better = max(names, key=lambda n: (ref[n]["metrics_at_reference"]["f1"],
                                       -ref[n]["metrics_at_reference"]["fp"]))
    separation = {n: ref[n]["avg_similarity_equivalent"] - ref[n]["avg_similarity_not_equivalent"]
                  for n in names}
    print(f"1. Better at the reference threshold {reference} (F1): {better}. "
          f"Mean similarity gap (+ minus -): "
          + ", ".join(f"{n}={separation[n]:.3f}" for n in names))
    neg_cats = [c for c in "ACEF"]
    for n in names:
        fp_neg = sum(
            1 for i, p in enumerate(pairs)
            if p["category"] in neg_cats and not p["label"]
            and scores[(n, "pipeline")][i] >= reference
        )
        total_neg = sum(1 for p in pairs if p["category"] in neg_cats and not p["label"])
        print(f"2. {n}: opposite/negation/direction pairs wrongly accepted at {reference}: "
              f"{fp_neg}/{total_neg}")
    for n in names:
        m = ref[n]["metrics_at_reference"]
        print(f"3/4. {n} at {reference}: FP={m['fp']}, FN={m['fn']}, "
              f"best-F1 threshold on all pairs (exploratory)={ref[n]['best_f1_threshold_exploratory']:.2f}")
    print("5. Prefer the model/threshold with the fewest false positives among those with "
          "acceptable recall, confirmed on the held-out split above and on real workflow pairs. "
          "Embeddings alone typically cannot separate opposites; consider this a diagnostic, "
          "and do not change the production metric based on it.")
    print(f"\nResults saved to {out}/")


if __name__ == "__main__":
    main()
