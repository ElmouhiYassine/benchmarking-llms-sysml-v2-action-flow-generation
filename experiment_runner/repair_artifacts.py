"""Companion storage for direct-SysML raw/repaired text; generation tables stay unchanged.

Parser validity fields are `not_run` at generation time: only the evaluation phase runs the
actual SysML kernel (see evaluators.SyntacticValidity).
"""
from __future__ import annotations

import json

from .util import atomic_write_text

ARTIFACT_VERSION = 1
NOT_RUN = "not_run"

SCHEMA = """
CREATE TABLE IF NOT EXISTS direct_sysml_artifacts (
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    artifact_json TEXT NOT NULL,
    PRIMARY KEY (run_id, workflow_id),
    FOREIGN KEY (run_id, workflow_id) REFERENCES tasks (run_id, workflow_id)
);
"""


def repair_to_dict(repair) -> dict:
    as_dict = getattr(repair, "as_dict", None)
    if callable(as_dict):
        return as_dict()
    changes = [dict(zip(("type", "old_identifier", "new_identifier", "reason"), c))
               for c in (getattr(repair, "changes", None) or [])]
    return {"repair_applied": bool(changes), "repairs": changes,
            "remaining_errors": list(getattr(repair, "issues", None) or []),
            "reference_changes": [], "repair_version": None}


def build_artifact(raw_sysml, repaired_sysml, repair) -> dict:
    return {
        "artifact_version": ARTIFACT_VERSION,
        "raw_sysml": raw_sysml,
        "repaired_sysml": repaired_sysml,
        "repair": repair_to_dict(repair),
        "raw_parser_validity": NOT_RUN,
        "repaired_parser_validity": NOT_RUN,
        "parser_results": "evaluations/syntactic_validity__<version-id>.csv",
    }


def save_artifact(conn, run_id, workflow_id, artifact):
    conn.execute(SCHEMA)
    conn.execute(
        "INSERT INTO direct_sysml_artifacts VALUES(?,?,?) "
        "ON CONFLICT(run_id,workflow_id) DO UPDATE SET artifact_json=excluded.artifact_json",
        (run_id, workflow_id, json.dumps(artifact, ensure_ascii=False)),
    )


def _table_exists(conn):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='direct_sysml_artifacts'").fetchone() is not None


def load_artifacts(conn) -> dict:
    """workflow_id -> artifact dict; empty for runs without the companion table."""
    if not _table_exists(conn):
        return {}
    return {r[0]: json.loads(r[1]) for r in conn.execute(
        "SELECT workflow_id, artifact_json FROM direct_sysml_artifacts")}


def export_artifacts(store, run_dir):
    conn = store.connect()
    if not _table_exists(conn):
        return 0
    rows = conn.execute(
        "SELECT a.* FROM direct_sysml_artifacts a JOIN tasks t USING(run_id,workflow_id) "
        "WHERE a.run_id=? ORDER BY t.position", (store.run_id,)).fetchall()
    lines = [json.dumps({"run_id": r["run_id"], "workflow_id": r["workflow_id"],
                         **json.loads(r["artifact_json"])}, ensure_ascii=False) + "\n" for r in rows]
    atomic_write_text(run_dir / "direct_sysml_artifacts.jsonl", "".join(lines))
    return len(lines)
