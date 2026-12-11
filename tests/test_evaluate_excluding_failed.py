import json

import pytest

from experiments.rag_retrieval.runner import latest_rows
from scripts import evaluate_excluding_failed as subset


def test_snapshot_excludes_only_declared_failure_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(subset, "inside", lambda p: p)
    run = tmp_path / "run"
    run.mkdir()
    cfg = {"test_ids": ["one", "two"], "experiment": {"validation_timeout": 60}}
    rows = [{"workflow_id": "one", "generation_error": None, "generated_sysml_raw": "package X {}"},
            {"workflow_id": "two", "generation_error": {"message": "no text"}}]
    (run / "configuration.json").write_text(json.dumps(cfg))
    (run / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    source = (run / "results.jsonl").read_text()
    out = subset.prepare(run, ["two"])
    snapshot = json.loads((out / "configuration.json").read_text())
    assert snapshot["test_ids"] == ["one"]
    assert snapshot["subset_selection"]["excluded"] == [
        {"workflow_id": "two", "generation_error": {"message": "no text"}}]
    assert latest_rows(out / "results.jsonl") == [rows[0]]
    assert (run / "results.jsonl").read_text() == source
    assert subset.prepare(run, ["two"]) == out
    with pytest.raises(ValueError, match="match all current failures"):
        subset.prepare(run, ["one"])
    rows[0]["generated_sysml_raw"] = "changed"
    (run / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    with pytest.raises(ValueError, match="configuration differs"):
        subset.prepare(run, ["two"])
