import json

import pytest

from rag_experiments import run_replication
from prompts import few_shot_detailed_description


@pytest.fixture
def frozen_source(monkeypatch):
    rows = [{
        "workflow_id": f"workflow_{i}", "description": f"description {i}",
        "reference_sysml": "package Reference {}",
        "system_prompt": "old system", "user_prompt": "old user",
        "few_shot_examples_json": json.dumps([]),
    } for i in range(500)]
    monkeypatch.setattr(run_replication, "sql_rows", lambda path: rows)
    return [{"workflow_id": rows[0]["workflow_id"], "description": rows[0]["description"],
             "reference_sysml": rows[0]["reference_sysml"]}]


def test_frozen_prompt_still_rejects_changes(frozen_source):
    with pytest.raises(ValueError, match="Current prompt does not reproduce"):
        run_replication.frozen_tasks("few_shot", frozen_source)


def test_current_few_shot_records_actual_prompt_and_examples(frozen_source):
    tasks = run_replication.frozen_tasks(
        "few_shot", frozen_source, current_few_shot_prompt=True)
    task = tasks[0]
    assert (task["system_prompt"], task["user_prompt"]) == (
        few_shot_detailed_description.build_prompts("description 0", include_examples=True))
    assert task["retrieved_examples"] == [
        {"id": f"fixed_example_{i}", "input": example["input"], "sysml": example["target"]}
        for i, example in enumerate(few_shot_detailed_description.FIXED_EXAMPLES, start=1)]
    assert task["reference_sysml"] == frozen_source[0]["reference_sysml"]


def test_current_prompt_keeps_dataset_guard(frozen_source):
    frozen_source[0]["description"] = "different description"
    with pytest.raises(ValueError, match="Frozen prompt dataset differs"):
        run_replication.frozen_tasks(
            "few_shot", frozen_source, current_few_shot_prompt=True)


def test_current_few_shot_flag_rejects_other_methods():
    with pytest.raises(ValueError, match="only supported for few_shot"):
        run_replication.frozen_tasks("zero_shot", [], current_few_shot_prompt=True)


@pytest.mark.parametrize("method", ["zero_shot", "few_shot"])
def test_fresh_cohort_prepares_1000_without_frozen_sources(tmp_path, monkeypatch, method):
    cfg = {"fresh_cohort": True, "evaluation_size": 1000,
           "dataset": "dataset.csv", "corpus": "corpus.csv",
           "results_dir": str(tmp_path)}
    tests = [{"workflow_id": f"workflow_{i}", "description": f"description {i}",
              "reference_sysml": "package Reference {}"} for i in range(1000)]
    monkeypatch.setattr(run_replication, "load_json", lambda path: cfg)
    monkeypatch.setattr(run_replication, "inputs", lambda config: ([], tests, {"sha256": "corpus"}))
    monkeypatch.setattr(run_replication, "baseline_model",
                        lambda config, rows: {"model_id": "test", "routing_provider": "test"})
    monkeypatch.setattr(run_replication, "inside", lambda path: path)
    monkeypatch.setattr(run_replication, "sha256_file", lambda path: "hash")
    monkeypatch.setattr(run_replication.sys, "argv",
                        ["run", "--method", method, "--limit", "1000", "--prepare-only"])
    run_replication.main()
    tasks = json.loads((tmp_path / f"{method}_1000/frozen_tasks.json").read_text())
    assert len(tasks) == 1000
    assert tasks[0]["input"] == "description 0"
    assert bool(tasks[0]["retrieved_examples"]) == (method == "few_shot")
