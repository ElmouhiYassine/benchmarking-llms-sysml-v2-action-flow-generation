import json
import os
import sqlite3
import sys
import types
from pathlib import Path
from types import SimpleNamespace
import pytest

from experiment_runner import engine
from experiment_runner.evaluation import evaluate_run, export_evaluation_csv
from experiment_runner.evaluators import SyntacticValidity

from helpers import MockClient, StubStrategy, make_env, no_sleep
from experiment_runner import runner

RAW = "package P { BAD }"
FIXED = "package P { GOOD }"


def fake_repair(text):
    if "BAD" in text:
        return SimpleNamespace(text=text.replace("BAD", "GOOD"), changes=[("rename", "BAD", "GOOD", "test")],
                               as_dict=lambda: {"repair_applied": True, "repairs": [], "remaining_errors": [],
                                                "reference_changes": [], "repair_version": "t"})
    return SimpleNamespace(text=text, changes=[])


def generate(tmp_path, monkeypatch, response, n=1):
    monkeypatch.setattr(engine, "repair_identifiers", fake_repair)
    models, cfg, root = make_env(tmp_path, n=n)
    result = runner.execute_run(
        model_key="mock", strategy_name="zero_shot", models=models, experiment_cfg=cfg, root=root,
        client_factory=lambda c: MockClient(default=response), strategy_factory=lambda *a: StubStrategy(),
        sleep=no_sleep, log=lambda *a: None)
    return Path(result["run_dir"])


class FakeKC:
    """Stateful kernel client: definitions persist across checks within one kernel."""
    def __init__(self):
        self.defined = set()
        self.stopped = False

    def stop_channels(self):
        self.stopped = True


def fake_kernel(monkeypatch, calls, kernels=None):
    import re

    def start():
        kc = FakeKC()
        if kernels is not None:
            kernels.append(kc)
        km = SimpleNamespace(shutdown_kernel=lambda now=True: None)
        return km, kc

    def check(kc, text):
        calls.append(text)
        defs = set(re.findall(r"DEF (\w+)", text))
        refs = set(re.findall(r"REF (\w+)", text))
        missing = refs - defs - kc.defined
        kc.defined |= defs
        errors = [f"ERROR: undefined {m}" for m in sorted(missing)] + (["ERROR: bad"] if "BAD" in text else [])
        return {"valid": not errors, "errors": errors, "warnings": [], "output": ""}

    module = types.ModuleType("utils.sysml")
    module.check_sysml = check
    module.start_sysml_kernel = start
    module.load_mosaico_library = lambda kc, path: None
    monkeypatch.setitem(sys.modules, "utils.sysml", module)


def evaluator(monkeypatch):
    ev = SyntacticValidity()
    monkeypatch.setattr(ev, "open", lambda: None)
    return ev


def test_artifact_stored_exported_and_raw_response_preserved(tmp_path, monkeypatch):
    run = generate(tmp_path, monkeypatch, "```sysml\n" + RAW + "\n```")
    conn = sqlite3.connect(run / "state.sqlite")
    art = json.loads(conn.execute("SELECT artifact_json FROM direct_sysml_artifacts").fetchone()[0])
    row = conn.execute("SELECT raw_response, generated_sysml FROM generations").fetchone()
    assert row[0].startswith("```sysml") and row[1] == FIXED
    assert art["raw_sysml"] == RAW and art["repaired_sysml"] == FIXED
    assert art["repair"]["repair_applied"] is True
    assert art["raw_parser_validity"] == art["repaired_parser_validity"] == "not_run"
    line = json.loads((run / "direct_sysml_artifacts.jsonl").read_text().splitlines()[0])
    assert line["raw_sysml"] == RAW and line["workflow_id"]


def test_raw_and_post_repair_validity_are_independent(tmp_path, monkeypatch):
    run = generate(tmp_path, monkeypatch, RAW)
    calls = []
    fake_kernel(monkeypatch, calls)
    stats = evaluate_run(run, [evaluator(monkeypatch)], version="v1", log=lambda *a: None)
    assert stats["syntactic_validity"]["ok"] == 1
    conn = sqlite3.connect(run / "evaluations" / "evaluations.sqlite")
    m = json.loads(conn.execute("SELECT metrics_json FROM evaluations").fetchone()[0])
    assert m["valid"] is True and m["errors"] == []
    assert m["raw_valid"] is False and m["raw_errors"] == ["ERROR: bad"] and m["raw_source"] == "artifact"
    export_evaluation_csv(run, "syntactic_validity", "v1")
    summary = json.loads((run / "evaluations" / "syntactic_validity_summary__v1.json").read_text())
    assert summary["raw"]["valid_pct"] == 0.0 and summary["post_repair"]["valid_pct"] == 100.0
    assert summary["repaired_from_invalid"] == 1
    header = (run / "evaluations" / "syntactic_validity__v1.csv").read_text().splitlines()[0]
    assert "raw_valid" in header and "valid" in header


def test_unchanged_text_checked_once_and_restart_skips(tmp_path, monkeypatch):
    run = generate(tmp_path, monkeypatch, FIXED)
    calls = []
    fake_kernel(monkeypatch, calls)
    ev = evaluator(monkeypatch)
    evaluate_run(run, [ev], version="v1", log=lambda *a: None)
    assert calls == [FIXED]
    again = evaluate_run(run, [ev], version="v1", log=lambda *a: None)
    assert again["syntactic_validity"]["ok"] == 0 and calls == [FIXED]


def test_legacy_run_without_artifacts_uses_raw_response(tmp_path, monkeypatch):
    run = generate(tmp_path, monkeypatch, "```sysml\n" + RAW + "\n```")
    conn = sqlite3.connect(run / "state.sqlite")
    conn.execute("DROP TABLE direct_sysml_artifacts")
    conn.commit()
    conn.close()
    fake_kernel(monkeypatch, [])
    evaluate_run(run, [evaluator(monkeypatch)], version="v1", log=lambda *a: None)
    m = json.loads(sqlite3.connect(run / "evaluations" / "evaluations.sqlite")
                   .execute("SELECT metrics_json FROM evaluations").fetchone()[0])
    assert m["raw_source"] == "extracted_raw_response" and m["raw_valid"] is False


def test_json_records_have_no_raw_sysml_claim(monkeypatch):
    ev = evaluator(monkeypatch)
    fake_kernel(monkeypatch, [])
    metrics, status = ev.evaluate({"generated_sysml": FIXED, "raw_response": '{"a": 1}', "_json_format": True}, {})
    assert metrics["raw_valid"] is None and metrics["raw_status"] == "not_applicable" and metrics["valid"] is True


def test_no_state_leakage_between_raw_and_repaired(tmp_path, monkeypatch):
    # Repaired text defines out1; raw (checked in the same session before) would see it if state leaked.
    raw = "REF out1"
    fixed = "DEF out1 REF out1"
    monkeypatch.setattr(engine, "repair_identifiers", lambda t: SimpleNamespace(
        text=fixed, changes=[("output", "a.out1", "out1", "t")]))
    models, cfg, root = make_env(tmp_path, n=1)
    result = runner.execute_run(
        model_key="mock", strategy_name="zero_shot", models=models, experiment_cfg=cfg, root=root,
        client_factory=lambda c: MockClient(default=raw), strategy_factory=lambda *a: StubStrategy(),
        sleep=no_sleep, log=lambda *a: None)
    run = Path(result["run_dir"])
    calls, kernels = [], []
    fake_kernel(monkeypatch, calls, kernels)
    ev = evaluator(monkeypatch)
    evaluate_run(run, [ev], version="v1", log=lambda *a: None)
    m = json.loads(sqlite3.connect(run / "evaluations" / "evaluations.sqlite")
                   .execute("SELECT metrics_json FROM evaluations").fetchone()[0])
    assert m["valid"] is True and m["raw_valid"] is False
    assert m["raw_errors"] == ["ERROR: undefined out1"]
    assert len(kernels) == 2 and kernels[0] is not kernels[1]
    assert all(k.stopped for k in kernels)
    assert m["broken_by_repair"] is False and m["repair_type_counts"] == {"output": 1}


def test_broken_by_repair_is_explicit_and_logged(monkeypatch, caplog):
    fake_kernel(monkeypatch, [])
    ev = evaluator(monkeypatch)
    record = {"workflow_id": "w", "generated_sysml": "BAD", "raw_response": "DEF x", "_json_format": False}
    with caplog.at_level("WARNING", logger="experiment"):
        metrics, _ = ev.evaluate(record, {})
    assert metrics["raw_valid"] is True and metrics["valid"] is False and metrics["broken_by_repair"] is True
    assert "repair made kernel-valid raw SysML invalid" in caplog.text


@pytest.mark.skipif(os.environ.get("RUN_SYSML_KERNEL_TESTS") != "1", reason="Opt-in real SysML kernel")
def test_real_clean_kernel_raw_invalid_repaired_valid():
    preloaded = "utils.sysml" in sys.modules
    ev = SyntacticValidity()
    try:
        ev.open()
        raw = "package P { part x : T; }"
        fixed = "package P { part def T; part x : T; }"
        metrics, status = ev.evaluate({"generated_sysml": fixed, "raw_response": raw}, {})
    finally:
        if not preloaded:  # keep the generation-doesn't-import-kernel test order independent
            sys.modules.pop("utils.sysml", None)
    assert status == "ok"
    assert metrics["raw_status"] == "ok" and metrics["valid"] is True, metrics
    assert metrics["raw_valid"] is False, metrics


def test_kernels_started_once_per_variant_for_many_workflows(tmp_path, monkeypatch):
    run = generate(tmp_path, monkeypatch, RAW, n=5)
    kernels = []
    fake_kernel(monkeypatch, [], kernels)
    evaluate_run(run, [evaluator(monkeypatch)], version="v1", log=lambda *a: None)
    assert len(kernels) == 2 and all(k.stopped for k in kernels)
