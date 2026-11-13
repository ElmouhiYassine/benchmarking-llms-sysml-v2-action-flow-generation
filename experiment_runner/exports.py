"""Regenerable exports. SQLite is authoritative; these files are rewritten atomically from it."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from .store import JSON_COLUMNS, Store
from .util import atomic_write_json, atomic_write_text, utc_now

CSV_SKIP = ()


def _record(row) -> dict:
    record = dict(row)
    for column in JSON_COLUMNS:
        if record.get(column) is not None:
            record[column[: -len("_json")]] = json.loads(record[column])
        record.pop(column, None)
    return record


def export_jsonl(store: Store, path) -> int:
    lines = [json.dumps(_record(r), ensure_ascii=False) for r in store.generation_rows()]
    atomic_write_text(path, "".join(line + "\n" for line in lines))
    return len(lines)


def export_csv(store: Store, path) -> int:
    rows = store.generation_rows()
    buffer = io.StringIO()
    if rows:
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))
    atomic_write_text(path, buffer.getvalue())
    return len(rows)


def build_progress(store: Store, config: dict | None = None) -> dict:
    counts = store.counts()
    totals = store.totals()
    return {
        "run_id": store.run_id,
        "model_key": (config or {}).get("model_key"),
        "strategy": (config or {}).get("strategy"),
        "updated_at": utc_now(),
        "tasks": counts,
        "input_tokens": totals["input_tokens"],
        "output_tokens": totals["output_tokens"],
        "total_cost": totals["cost"],
        "average_generation_seconds": totals["avg_duration"],
        "possibly_billed_unrecorded_requests": totals["unknown_requests"],
        "config_fingerprint": (config or {}).get("config_fingerprint"),
    }


def export_all(store: Store, run_dir, config: dict | None = None) -> dict:
    run_dir = Path(run_dir)
    n_jsonl = export_jsonl(store, run_dir / "generations.jsonl")
    n_csv = export_csv(store, run_dir / "results.csv")
    progress = build_progress(store, config)
    atomic_write_json(run_dir / "progress.json", progress)
    from .repair_artifacts import export_artifacts as export_direct_artifacts
    export_direct_artifacts(store, run_dir)
    if (config or {}).get("generation_format") == "json":
        from json_workflow.artifacts import export_artifacts
        export_artifacts(store, run_dir)
    return {"generations_jsonl": n_jsonl, "results_csv": n_csv, "progress": progress}
