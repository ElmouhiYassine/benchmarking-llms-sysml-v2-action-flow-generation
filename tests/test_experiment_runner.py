import json
import sqlite3
import threading

import pytest

from experiment_runner import runner
from experiment_runner.clients import FatalError
from experiment_runner.config import ConfigMismatchError, ConfigError
from experiment_runner.engine import backoff_delay
from experiment_runner.exports import export_all
from experiment_runner.runs import run_dir
from experiment_runner.store import RunLock, RunLockedError, Store

from helpers import VALID, MockClient, StubStrategy, make_env, no_sleep, transient

STRATEGY_FACTORY = lambda name, cfg, rows: StubStrategy()


def start(tmp_path, client, models=None, cfg=None, root=None, **kw):
    env_models, env_cfg, env_root = (models, cfg, root) if models else make_env(tmp_path)
    return runner.execute_run(
        model_key="mock", strategy_name="zero_shot", models=env_models, experiment_cfg=env_cfg, root=env_root,
        client_factory=lambda c: client, strategy_factory=STRATEGY_FACTORY, sleep=no_sleep,
        log=lambda *a: None, **kw)


def db(root, run="run_001"):
    conn = sqlite3.connect(run_dir("mock", "zero_shot", run, root) / "state.sqlite")
    conn.row_factory = sqlite3.Row
    return conn


def test_full_record_persistence(tmp_path):
    models, cfg, root = make_env(tmp_path, n=2)
    client = MockClient(default="```sysml\n" + VALID + "\n```")
    result = start(tmp_path, client, models, cfg, root)
    assert result["completed"] == 2
    row = db(root).execute("SELECT * FROM generations ORDER BY workflow_id").fetchone()
    assert row["description"] == "description 0"
    assert row["original_description"] == "original 0"
    assert row["reference_sysml"] == "package Ref0 { }"
    assert row["task_category"] == "cat"
    assert row["raw_response"].startswith("```sysml")
    assert row["generated_sysml"] == "private import MOSAICO::*;\nprivate import ScalarValues::*;\n" + VALID
    assert row["user_prompt"] == "PROMPT: description 0"
    assert row["model_id"] == "mock-model" and row["input_tokens"] == 10 and row["cost"] == 0.001
    assert row["config_fingerprint"]


def test_invalid_sysml_is_preserved_and_completed(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1)
    start(tmp_path, MockClient(default="this is not sysml {{{"), models, cfg, root)
    row = db(root).execute("SELECT g.status, g.generated_sysml, t.status AS ts FROM generations g "
                           "JOIN tasks t USING(run_id, workflow_id)").fetchone()
    assert row["status"] == "completed" and row["ts"] == "completed"
    assert row["generated_sysml"] == "this is not sysml {{{"


def test_prompts_and_retrieved_examples_preserved(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1)
    start(tmp_path, MockClient(), models, cfg, root)
    row = db(root).execute("SELECT * FROM generations").fetchone()
    retrieved = json.loads(row["retrieved_examples_json"])
    assert retrieved == [{"order": 1, "id": "ex1", "description": "d", "sysml": "s", "similarity": 0.9}]
    assert row["system_prompt"] == ""


def test_completed_workflows_are_skipped_on_resume(tmp_path):
    models, cfg, root = make_env(tmp_path, n=4)
    first = MockClient()
    start(tmp_path, first, models, cfg, root, limit=2)
    assert len(first.calls) == 2
    second = MockClient()
    result = start(tmp_path, second, models, cfg, root, resume="run_001")
    assert result["completed"] == 2 and len(second.calls) == 2
    assert not set(first.calls) & set(second.calls)
    third = MockClient()
    assert start(tmp_path, third, models, cfg, root)["nothing_to_do"] and third.calls == []


def test_interrupted_run_resumes_and_flags_unknown_requests(tmp_path):
    models, cfg, root = make_env(tmp_path, n=3)
    start(tmp_path, MockClient(), models, cfg, root, limit=1)
    conn = db(root)
    # Simulate a crash mid-request: task left `running` with a `sent` attempt that never finished.
    conn.execute("UPDATE tasks SET status='running' WHERE workflow_id='worfbench::cat::test::1'")
    conn.execute("INSERT INTO attempts(run_id,workflow_id,task_attempt,api_try,status,started_at) "
                 "VALUES('run_001','worfbench::cat::test::1',1,1,'sent','t')")
    conn.commit()
    conn.close()
    client = MockClient()
    result = start(tmp_path, client, models, cfg, root, resume="run_001")
    assert result["completed"] == 2
    conn = db(root)
    assert conn.execute("SELECT status FROM attempts WHERE status='unknown'").fetchone() is not None
    assert {r["status"] for r in conn.execute("SELECT status FROM tasks")} == {"completed"}


def test_transient_errors_retried_then_succeed(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1)
    client = MockClient({"description 0": [transient(), transient()]})
    result = start(tmp_path, client, models, cfg, root)
    assert result["completed"] == 1 and len(client.calls) == 3
    statuses = [r["status"] for r in db(root).execute("SELECT status FROM attempts ORDER BY id")]
    assert statuses == ["failed", "failed", "succeeded"]


def test_retries_exhausted_marks_failed_and_retry_failed_requeues(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1, max_api_retries=1, max_task_attempts=1)
    client = MockClient({"description 0": [transient(), transient()]})
    start(tmp_path, client, models, cfg, root)
    row = db(root).execute("SELECT t.status, g.status AS gs, g.error, g.user_prompt FROM tasks t "
                           "JOIN generations g USING(run_id, workflow_id)").fetchone()
    assert row["status"] == "failed" and row["gs"] == "failed" and "429" in row["error"]
    assert row["user_prompt"] == "PROMPT: description 0"
    assert start(tmp_path, MockClient(), models, cfg, root)["nothing_to_do"]
    result = start(tmp_path, MockClient(), models, cfg, root, retry_failed=True)
    assert result["completed"] == 1


def test_fatal_error_aborts_without_burning_tasks(tmp_path):
    models, cfg, root = make_env(tmp_path, n=3)
    client = MockClient({"description 0": [FatalError("HTTP 401")]})
    result = start(tmp_path, client, models, cfg, root)
    assert result["aborted_reason"] and result["completed"] == 0
    counts = {r["status"]: r["n"] for r in db(root).execute("SELECT status, COUNT(*) n FROM tasks GROUP BY status")}
    assert counts.get("failed", 0) == 0


def test_backoff_is_exponential_and_capped():
    cfg = {"backoff_base_seconds": 2.0, "backoff_max_seconds": 10.0}
    delays = [backoff_delay(cfg, n, rng=lambda: 0) for n in (1, 2, 3, 4, 5)]
    assert delays == [2.0, 4.0, 8.0, 10.0, 10.0]


def test_concurrent_workers_never_duplicate_a_task(tmp_path):
    models, cfg, root = make_env(tmp_path, n=30, concurrency=8)
    client = MockClient()
    result = start(tmp_path, client, models, cfg, root)
    assert result["completed"] == 30
    assert len(client.calls) == 30 and len(set(client.calls)) == 30


def test_claim_is_atomic_across_connections(tmp_path):
    store = Store(tmp_path / "s.sqlite", "r")
    store.init_schema()
    store.register_tasks([f"w{i}" for i in range(50)])
    claimed, lock = [], threading.Lock()

    def work():
        while (c := store.claim_next("t")) is not None:
            with lock:
                claimed.append(c[0])

    threads = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == 50 and len(set(claimed)) == 50


def test_run_lock_blocks_second_holder(tmp_path):
    with RunLock(tmp_path):
        with pytest.raises(RunLockedError):
            RunLock(tmp_path).acquire()
    RunLock(tmp_path).acquire().release()


def test_resume_with_changed_configuration_is_rejected(tmp_path):
    models, cfg, root = make_env(tmp_path, n=2)
    start(tmp_path, MockClient(), models, cfg, root, limit=1)
    changed = {"mock": {**models["mock"], "temperature": 0.7}}
    with pytest.raises(ConfigMismatchError, match="generation"):
        start(tmp_path, MockClient(), changed, cfg, root, resume="run_001")
    changed_model = {"mock": {**models["mock"], "model_id": "other"}}
    with pytest.raises(ConfigMismatchError, match="model"):
        start(tmp_path, MockClient(), changed_model, cfg, root, resume="run_001")


def test_changed_configuration_without_resume_opens_new_run(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1)
    start(tmp_path, MockClient(), models, cfg, root)
    changed = {"mock": {**models["mock"], "temperature": 0.7}}
    result = start(tmp_path, MockClient(), changed, cfg, root)
    assert result["run_id"] == "run_002"


def test_operational_changes_do_not_break_resume(tmp_path):
    models, cfg, root = make_env(tmp_path, n=2)
    start(tmp_path, MockClient(), models, cfg, root, limit=1)
    faster = {"mock": {**models["mock"], "concurrency": 4, "timeout_seconds": 5}}
    assert start(tmp_path, MockClient(), faster, cfg, root, resume="run_001")["completed"] == 1


def test_exports_are_regenerable_and_free_of_duplicates(tmp_path):
    models, cfg, root = make_env(tmp_path, n=3)
    start(tmp_path, MockClient(), models, cfg, root)
    path = run_dir("mock", "zero_shot", "run_001", root)
    before = (path / "generations.jsonl").read_text()
    (path / "generations.jsonl").unlink()
    (path / "results.csv").unlink()
    store = Store(path / "state.sqlite", "run_001")
    export_all(store, path, json.loads((path / "config.json").read_text()))
    export_all(store, path, None)
    after = (path / "generations.jsonl").read_text()
    assert after == before
    lines = [json.loads(l) for l in after.splitlines()]
    assert len({l["workflow_id"] for l in lines}) == 3
    assert lines[0]["retrieved_examples"][0]["id"] == "ex1"
    assert json.loads((path / "progress.json").read_text())["tasks"]["completed"] == 3
    assert (path / "results.csv").read_text().count("\n") >= 4


def test_generation_does_not_import_evaluation_code():
    import sys
    import experiment_runner.engine, experiment_runner.runner  # noqa: F401
    assert "eval.metrics" not in sys.modules
    assert "utils.sysml" not in sys.modules


def test_evaluation_reads_saved_generations_without_any_client(tmp_path):
    from experiment_runner.evaluation import evaluate_run, export_evaluation_csv
    from experiment_runner.evaluators import Evaluator

    models, cfg, root = make_env(tmp_path, n=2)
    start(tmp_path, MockClient(default="garbage"), models, cfg, root)
    path = run_dir("mock", "zero_shot", "run_001", root)

    class Length(Evaluator):
        name = "length"

        def evaluate(self, record, context):
            return {"n": len(record["generated_sysml"])}, "ok"

    snapshot = db(root).execute("SELECT raw_response, generated_sysml FROM generations").fetchall()
    stats = evaluate_run(path, [Length()], version="v1", log=lambda *a: None)
    assert stats["length"]["ok"] == 2
    assert evaluate_run(path, [Length()], version="v1", log=lambda *a: None)["length"]["ok"] == 0
    assert export_evaluation_csv(path, "length", "v1").exists()
    after = db(root).execute("SELECT raw_response, generated_sysml FROM generations").fetchall()
    assert [tuple(r) for r in snapshot] == [tuple(r) for r in after]
    assert (path / "evaluations" / "evaluations.sqlite").exists()


def test_make_env_manifest_and_unknown_model(tmp_path):
    models, cfg, root = make_env(tmp_path, n=1)
    with pytest.raises(ConfigError):
        runner.execute_run(model_key="nope", strategy_name="zero_shot", models=models, experiment_cfg=cfg,
                           root=root, strategy_factory=STRATEGY_FACTORY, log=lambda *a: None)
