"""JSON-only companion artifacts; existing generation tables and exports stay unchanged."""
import json

from experiment_runner.util import atomic_write_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS json_workflow_artifacts (
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    artifact_json TEXT NOT NULL,
    PRIMARY KEY (run_id, workflow_id),
    FOREIGN KEY (run_id, workflow_id) REFERENCES tasks (run_id, workflow_id)
);
"""


def save_artifact(conn, run_id, workflow_id, artifact):
    conn.execute(
        "INSERT INTO json_workflow_artifacts VALUES(?,?,?) "
        "ON CONFLICT(run_id,workflow_id) DO UPDATE SET artifact_json=excluded.artifact_json",
        (run_id, workflow_id, json.dumps(artifact, ensure_ascii=False)),
    )


def export_artifacts(store, run_dir):
    rows = store.connect().execute(
        "SELECT a.* FROM json_workflow_artifacts a JOIN tasks t USING(run_id,workflow_id) "
        "WHERE a.run_id=? ORDER BY t.position", (store.run_id,),
    ).fetchall()
    lines = []
    for row in rows:
        lines.append(json.dumps({
            "run_id": row["run_id"], "workflow_id": row["workflow_id"],
            **json.loads(row["artifact_json"]),
        }, ensure_ascii=False) + "\n")
    atomic_write_text(run_dir / "json_workflows.jsonl", "".join(lines))
