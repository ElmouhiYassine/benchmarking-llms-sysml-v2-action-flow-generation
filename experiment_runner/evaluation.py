"""Evaluation phase: reads saved generations (read-only) and stores metrics separately.

Results live in <run_dir>/evaluations/evaluations.sqlite keyed by
(evaluator_name, evaluator_version, workflow_id); generation records are never modified
and no LLM is invoked.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from .store import open_readonly
from .util import ROOT, utc_now

EVAL_SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluator_versions (
    evaluator_name TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    code_fingerprint TEXT NOT NULL,
    options_json TEXT,
    created_at TEXT NOT NULL,
    PRIMARY KEY (evaluator_name, evaluator_version)
);
CREATE TABLE IF NOT EXISTS evaluations (
    evaluator_name TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok','skipped','error')),
    metrics_json TEXT,
    error TEXT,
    evaluated_at TEXT NOT NULL,
    PRIMARY KEY (evaluator_name, evaluator_version, workflow_id)
);
"""


class EvaluatorVersionError(RuntimeError):
    pass


def code_fingerprint() -> str:
    """Hash of the evaluation sources; detects metric code changing under a reused version id."""
    digest = hashlib.sha256()
    files = sorted((ROOT / "eval").glob("*.py")) + sorted((ROOT / "experiment_runner").glob("evaluators.py"))
    files.append(ROOT / "utils" / "sysml.py")
    for path in files:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def evaluation_db(run_dir) -> Path:
    return Path(run_dir) / "evaluations" / "evaluations.sqlite"


def _open_eval_db(run_dir) -> sqlite3.Connection:
    path = evaluation_db(run_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.executescript(EVAL_SCHEMA)
    return conn


def _register_version(conn, name, version, options, fingerprint):
    row = conn.execute(
        "SELECT code_fingerprint FROM evaluator_versions WHERE evaluator_name=? AND evaluator_version=?",
        (name, version)).fetchone()
    if row is None:
        conn.execute("INSERT INTO evaluator_versions VALUES(?,?,?,?,?)",
                     (name, version, fingerprint, json.dumps(options or {}), utc_now()))
    elif row["code_fingerprint"] != fingerprint:
        raise EvaluatorVersionError(
            f"Evaluation code changed since version '{version}' of '{name}' was recorded. "
            f"Use a new --version-id so old and new metric results are kept apart.")


def evaluate_run(run_dir, evaluators, *, version, options=None, force=False, only_completed=True, log=print) -> dict:
    """Evaluate every stored generation not yet evaluated under (evaluator, version)."""
    run_dir = Path(run_dir)
    source = open_readonly(run_dir / "state.sqlite")
    from .repair_artifacts import load_artifacts
    artifacts = load_artifacts(source)
    json_ids = set()
    if source.execute("SELECT 1 FROM sqlite_master WHERE name='json_workflow_artifacts'").fetchone():
        json_ids = {r[0] for r in source.execute("SELECT workflow_id FROM json_workflow_artifacts")}
    target = _open_eval_db(run_dir)
    fingerprint = code_fingerprint()
    for ev in evaluators:
        _register_version(target, ev.name, version, (options or {}).get(ev.name), fingerprint)

    query = "SELECT * FROM generations"
    if only_completed:
        query += " WHERE status='completed'"
    records = [dict(r) for r in source.execute(query + " ORDER BY workflow_id")]
    source.close()
    for r in records:
        r["_direct_artifact"] = artifacts.get(r["workflow_id"])
        r["_json_format"] = r["workflow_id"] in json_ids

    done = {}
    for ev in evaluators:
        done[ev.name] = {r["workflow_id"] for r in target.execute(
            "SELECT workflow_id FROM evaluations WHERE evaluator_name=? AND evaluator_version=?",
            (ev.name, version))}

    stats = {ev.name: {"ok": 0, "skipped": 0, "error": 0, "already_done": 0} for ev in evaluators}
    pending = [r for r in records if force or any(r["workflow_id"] not in done[e.name] for e in evaluators)]
    if pending:
        opened = []
        try:
            for ev in evaluators:
                ev.open()
                opened.append(ev)
            for record in pending:
                context = {}
                for ev in evaluators:
                    wid = record["workflow_id"]
                    if not force and wid in done[ev.name]:
                        stats[ev.name]["already_done"] += 1
                        # Re-derive context (e.g. validity) from the stored result.
                        stored = target.execute(
                            "SELECT metrics_json FROM evaluations WHERE evaluator_name=? AND evaluator_version=? "
                            "AND workflow_id=?", (ev.name, version, wid)).fetchone()
                        if ev.name == "syntactic_validity" and stored and stored["metrics_json"]:
                            context["valid"] = bool(json.loads(stored["metrics_json"]).get("valid"))
                        continue
                    try:
                        metrics, status = ev.evaluate(record, context)
                        error = None
                    except Exception as exc:
                        metrics, status, error = None, "error", repr(exc)
                    target.execute(
                        "INSERT INTO evaluations VALUES(?,?,?,?,?,?,?) ON CONFLICT(evaluator_name,evaluator_version,"
                        "workflow_id) DO UPDATE SET status=excluded.status, metrics_json=excluded.metrics_json, "
                        "error=excluded.error, evaluated_at=excluded.evaluated_at",
                        (ev.name, version, wid, status, json.dumps(metrics, ensure_ascii=False) if metrics is not None else None,
                         error, utc_now()))
                    stats[ev.name][status] += 1
                log(f"evaluated {record['workflow_id']}")
        finally:
            for ev in opened:
                ev.close()
    target.close()
    return stats


def _pct(valid, total):
    return None if not total else round(100.0 * valid / total, 4)


def syntactic_validity_summary(run_dir, version) -> dict:
    """Raw vs post-repair kernel validity; rows evaluated before raw tracking are counted separately."""
    conn = _open_eval_db(run_dir)
    rows = conn.execute(
        "SELECT status, metrics_json FROM evaluations WHERE evaluator_name='syntactic_validity' "
        "AND evaluator_version=?", (version,)).fetchall()
    conn.close()
    metrics = [json.loads(r["metrics_json"]) for r in rows if r["status"] == "ok" and r["metrics_json"]]
    post = [m for m in metrics if m.get("valid") is not None]
    raw = [m for m in metrics if m.get("raw_valid") is not None]
    post_valid = sum(1 for m in post if m["valid"])
    raw_valid = sum(1 for m in raw if m["raw_valid"])
    return {
        "evaluator_version": version,
        "post_repair": {"evaluated": len(post), "valid": post_valid, "valid_pct": _pct(post_valid, len(post))},
        "raw": {"evaluated": len(raw), "valid": raw_valid, "valid_pct": _pct(raw_valid, len(raw))},
        "raw_not_tracked": sum(m.get("raw_status") == "not_applicable" or
                               "raw_status" not in m for m in metrics),
        "post_repair_timeouts": sum(m.get("post_repair_status") == "timeout" for m in metrics),
        "raw_timeouts": sum(m.get("raw_status") == "timeout" for m in metrics),
        "repaired_from_invalid": sum(1 for m in raw if m["raw_valid"] is False and m.get("valid") is True),
        "broken_by_repair": sum(1 for m in raw if m["raw_valid"] is True and m.get("valid") is False),
    }


def export_evaluation_csv(run_dir, evaluator_name, version, path=None) -> Path:
    """Flat per-evaluator CSV (one row per workflow) regenerated from the evaluation DB."""
    conn = _open_eval_db(run_dir)
    rows = conn.execute(
        "SELECT workflow_id, status, metrics_json, error FROM evaluations "
        "WHERE evaluator_name=? AND evaluator_version=? ORDER BY workflow_id", (evaluator_name, version)).fetchall()
    conn.close()
    metric_keys = []
    parsed = []
    for r in rows:
        metrics = json.loads(r["metrics_json"]) if r["metrics_json"] else {}
        for key in metrics:
            if key not in metric_keys:
                metric_keys.append(key)
        parsed.append((r, metrics))
    out = Path(path) if path else Path(run_dir) / "evaluations" / f"{evaluator_name}__{version}.csv"
    with open(out, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["workflow_id", "status", "error", *metric_keys])
        for r, metrics in parsed:
            writer.writerow([r["workflow_id"], r["status"], r["error"],
                             *[json.dumps(metrics[k]) if isinstance(metrics.get(k), (list, dict)) else metrics.get(k)
                               for k in metric_keys]])
    if evaluator_name == "syntactic_validity":
        summary = syntactic_validity_summary(run_dir, version)
        (Path(run_dir) / "evaluations" / f"syntactic_validity_summary__{version}.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8")
    return out
