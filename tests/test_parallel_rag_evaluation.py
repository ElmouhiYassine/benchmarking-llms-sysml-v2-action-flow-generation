import json
import threading
import time

import pytest

from experiment_runner import evaluators
from experiments.rag_retrieval.runner import canonical_hash, latest_rows
from rag_experiments import run_experiment, run_replication


@pytest.fixture
def evaluation_run(tmp_path, monkeypatch):
    monkeypatch.setattr(run_experiment, "inside", lambda path: path)
    directory = tmp_path / "run"
    directory.mkdir()
    (directory / "configuration.json").write_text("{}")
    rows = [
        {"workflow_id": str(i), "generated_sysml_raw": f"package P{i} {{}}",
         "reference_sysml": f"package P{i} {{}}"}
        for i in range(8)
    ]
    (directory / "results.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows))
    return directory, rows


def test_parallel_evaluation_is_resumable_and_separate(evaluation_run, monkeypatch, capsys):
    directory, rows = evaluation_run
    lock = threading.Lock()
    states = {"instances": [], "seen": [], "active": 0, "max_active": 0}

    class Syntax:
        def __init__(self, **kwargs):
            self.closed = False
            with lock:
                states["instances"].append(self)

        def evaluate(self, record, context):
            with lock:
                states["active"] += 1
                states["max_active"] = max(states["max_active"], states["active"])
            time.sleep(0.02)
            with lock:
                states["seen"].append(record["generated_sysml"])
                states["active"] -= 1
            return {"valid": True, "raw_status": "ok"}, "ok"

        def close(self):
            self.closed = True

    class Semantic:
        def __init__(self, **kwargs):
            pass

        def evaluate(self, record, context):
            return {"action_similarity": 0.75, "workflow_similarity": 0.5}, "ok"

    monkeypatch.setattr(evaluators, "SyntacticValidity", Syntax)
    monkeypatch.setattr(evaluators, "SemanticSimilarity", Semantic)
    cfg = {"validation_timeout": 60}
    run_experiment.evaluate_outputs(directory, cfg, load_mosaico_library=False, workers=3)
    output = next((directory / "evaluations").iterdir())
    options = json.loads((output / "configuration.json").read_text())
    assert options["validation_execution"] == {
        "mode": "parallel_persistent_kernels", "workers": 3}
    records = latest_rows(output / "results.jsonl")
    assert len(records) == len(rows)
    assert {r["workflow_id"] for r in records} == {r["workflow_id"] for r in rows}
    assert all(r["generation_sha256"] == canonical_hash(
        next(row for row in rows if row["workflow_id"] == r["workflow_id"])) for r in records)
    assert states["max_active"] > 1
    assert all(instance.closed for instance in states["instances"])
    assert "Evaluating" in capsys.readouterr().err
    states["seen"].clear()
    run_experiment.evaluate_outputs(directory, cfg, load_mosaico_library=False, workers=3)
    assert not states["seen"]
    assert len(latest_rows(output / "results.jsonl")) == len(rows)
    run_experiment.evaluate_outputs(directory, cfg, load_mosaico_library=False, workers=1)
    outputs = list((directory / "evaluations").iterdir())
    assert len(outputs) == 2
    serial = next(path for path in outputs if path != output)
    serial_options = json.loads((serial / "configuration.json").read_text())
    assert "validation_execution" not in serial_options
    assert serial.name == "raw_" + canonical_hash(serial_options)[:12]
    assert len(latest_rows(serial / "results.jsonl")) == len(rows)
    rows[0]["generated_sysml_raw"] = "package Changed {}"
    (directory / "results.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(ValueError, match="Generation changed"):
        run_experiment.evaluate_outputs(directory, cfg, load_mosaico_library=False, workers=3)


@pytest.mark.parametrize("module", [run_experiment, run_replication])
def test_workers_rejected_for_generation(module, monkeypatch):
    monkeypatch.setattr(module, "load_json", lambda path: {})
    with pytest.raises(SystemExit):
        module.main(["--method", "few_shot" if module is run_replication else "dense",
                     "--workers", "2"])


def test_invalid_worker_count_rejected(evaluation_run):
    directory, _ = evaluation_run
    with pytest.raises(ValueError, match="positive integer"):
        run_experiment.evaluate_outputs(directory, {"validation_timeout": 60}, workers=0)


def test_parallel_worker_error_preserves_saved_results(evaluation_run, monkeypatch):
    directory, rows = evaluation_run
    should_fail = [True]

    class Syntax:
        def __init__(self, **kwargs):
            pass

        def evaluate(self, record, context):
            text = record["generated_sysml"]
            if "P2" in text and should_fail[0]:
                time.sleep(0.05)
                raise RuntimeError("validation failed")
            return {"valid": False, "raw_status": "ok"}, "ok"

        def close(self):
            pass

    monkeypatch.setattr(evaluators, "SyntacticValidity", Syntax)
    cfg = {"validation_timeout": 60}
    with pytest.raises(RuntimeError, match="validation failed"):
        run_experiment.evaluate_outputs(directory, cfg, workers=2)
    output = next((directory / "evaluations").iterdir())
    saved = latest_rows(output / "results.jsonl")
    assert 0 < len(saved) < len(rows)
    should_fail[0] = False
    run_experiment.evaluate_outputs(directory, cfg, workers=2)
    assert len(latest_rows(output / "results.jsonl")) == len(rows)
