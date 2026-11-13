"""Partition the existing 2,000-example corpus using reference SysML structure."""
import csv
from collections import Counter
from pathlib import Path

from eval.workflow_parser import parse_sysml_workflow
from experiments.rag_retrieval.corpus import load_corpus, sha256_file
from experiments.rag_retrieval.runner import write_json


def stratum(workflow):
    decisions = bool(workflow["decisions"]) or any(
        a.get("type", "").lower() == "decisionstep"
        for a in workflow["actions"].values()
    )
    forks, joins = bool(workflow["forks"]), bool(workflow["joins"])
    if not decisions and not forks and not joins:
        if not workflow["actions"] or not workflow["edges"]:
            raise ValueError("Cannot classify a sequential workflow without parsed actions and edges")
        return "sequential"
    if decisions and forks:
        return "complex"
    return None


def main():
    source = Path("dataset/rag/rag_corpus_2000.csv")
    destination = Path("dataset/rag/rag_stratified")
    if destination.exists():
        raise FileExistsError(destination)
    rows, _ = load_corpus(source)
    if len(rows) != 2000:
        raise ValueError("Expected the original 2,000-example corpus")
    selected = []
    counts = Counter()
    for row in rows:
        group = stratum(parse_sysml_workflow(row["target"]))
        counts[group or "excluded"] += 1
        if group:
            selected.append({
                "id": row["id"], "origin": row["origin"], "input": row["input"],
                "target": row["target"], "rag_stratum": group,
            })
    if not counts["sequential"] or not counts["complex"]:
        raise ValueError("Both retrieval strata must be nonempty")
    destination.mkdir()
    for name in ("sequential", "complex", "corpus"):
        with (destination / f"{name}.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(selected[0]))
            writer.writeheader()
            writer.writerows(row for row in selected
                             if name == "corpus" or row["rag_stratum"] == name)
    write_json(destination / "audit.json", {
        "source": str(source), "source_sha256": sha256_file(source),
        "counts": dict(counts), "selected": len(selected),
        "classification": "Parsed reference decisions (including DecisionStep), forks, and joins",
        "corpus_sha256": sha256_file(destination / "corpus.csv"),
    })
    print(dict(counts))


if __name__ == "__main__":
    main()
