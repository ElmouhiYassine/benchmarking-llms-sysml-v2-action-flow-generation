"""Re-run the deterministic repair on stored raw SysML of finished direct runs (no LLM calls).

Raw output stays untouched (artifact raw_sysml); generated_sysml and the repair log are refreshed.
    python reprocess_repairs.py experiments/<model>/<strategy>/run_NNN [...]
"""
import json
import shutil
import sqlite3
import sys
from pathlib import Path

from experiment_runner.postprocess import repair_identifiers
from experiment_runner.repair_artifacts import build_artifact


def reprocess(run_dir: Path) -> tuple[int, int]:
    db = run_dir / "state.sqlite"
    backup = run_dir / "state.before_reprocess.sqlite"
    if not backup.exists():
        shutil.copy2(db, backup)
    conn = sqlite3.connect(db)
    rows = conn.execute("SELECT workflow_id, artifact_json FROM direct_sysml_artifacts").fetchall()
    changed = 0
    for workflow_id, blob in rows:
        old = json.loads(blob)
        raw = old["raw_sysml"]
        repair = repair_identifiers(raw)
        repaired = repair.text if repair.changes else raw
        if repaired != old["repaired_sysml"]:
            changed += 1
        conn.execute("UPDATE direct_sysml_artifacts SET artifact_json=? WHERE workflow_id=?",
                     (json.dumps(build_artifact(raw, repaired, repair), ensure_ascii=False), workflow_id))
        conn.execute("UPDATE generations SET generated_sysml=? WHERE workflow_id=?", (repaired, workflow_id))
    conn.commit()
    conn.close()
    return len(rows), changed


if __name__ == "__main__":
    for path in sys.argv[1:]:
        total, changed = reprocess(Path(path))
        print(f"{path}: {total} workflows, {changed} repaired text changed")
