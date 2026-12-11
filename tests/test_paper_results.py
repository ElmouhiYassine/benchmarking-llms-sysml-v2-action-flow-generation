import csv
import hashlib
import json

import pytest

from scripts.paper_results import load_run, read_rows, summarize


FIELDS = ("workflow_id", "valid", "similarity", "similarity_status")


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def test_recheck_combines_only_baseline_invalid_rows(tmp_path):
    raw = tmp_path / "run/evaluations/raw_4b60568b7cd3"
    scalar = tmp_path / "run/evaluations/scalar_test"
    raw.mkdir(parents=True)
    scalar.mkdir()
    scores = {
        "action_similarity": 0.8, "workflow_similarity": 0.6,
        "structural_similarity": 0.4,
    }
    valid = {"workflow_id": "valid", "valid": "True", "similarity": json.dumps(scores),
             "similarity_status": "ok"}
    invalid = {"workflow_id": "invalid", "valid": "False", "similarity": "{}",
               "similarity_status": "skipped"}
    recovered = {**valid, "workflow_id": "invalid"}
    write_rows(raw / "results.csv", [valid, invalid])
    write_rows(scalar / "results.csv", [recovered])
    raw_json = [
        {**valid, "valid": True, "similarity": scores},
        {**invalid, "valid": False, "similarity": {}},
    ]
    data = "".join(json.dumps(row) + "\n" for row in raw_json).encode()
    (raw / "results.jsonl").write_bytes(data)
    (scalar / "results.jsonl").write_text(
        json.dumps({**recovered, "valid": True, "similarity": scores}) + "\n")
    (scalar / "configuration.json").write_text(json.dumps({
        "policy": "scalar_values_import_on_baseline_invalid",
        "source_evaluation_sha256": hashlib.sha256(data).hexdigest(),
    }))

    combined = load_run(tmp_path, "run", "scalar_test")
    assert combined["valid"] == (True, 0.8, 0.6, 0.4)
    assert summarize("full", "model", "few_shot", combined)["valid_count"] == 2
    write_rows(scalar / "results.csv", [valid])
    with pytest.raises(ValueError, match="differ from CSV"):
        load_run(tmp_path, "run", "scalar_test")


def test_rejects_unresolved_or_duplicate_rows(tmp_path):
    path = tmp_path / "rows.csv"
    row = {"workflow_id": "x", "valid": "", "similarity": "{}",
           "similarity_status": "not_run"}
    write_rows(path, [row])
    with pytest.raises(ValueError, match="unresolved validity"):
        read_rows(path)
    row["valid"] = "False"
    write_rows(path, [row, row])
    with pytest.raises(ValueError, match="duplicate"):
        read_rows(path)
