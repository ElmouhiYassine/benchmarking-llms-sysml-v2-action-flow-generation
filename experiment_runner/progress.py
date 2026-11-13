"""Progress banner and cross-run summary. Everything is read from persisted state."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from .store import Store, open_readonly


def fmt_duration(seconds) -> str:
    if seconds is None:
        return "n/a"
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}"


def banner(config: dict, store: Store) -> str:
    counts = store.counts()
    remaining = counts["total"] - counts["completed"] - counts["failed"]
    line = "=" * 48
    return "\n".join([
        line,
        f"MODEL: {config['model_key']}  ({config['model']['model_id']})",
        f"STRATEGY: {config['strategy']}",
        f"RUN: {config['run_id']}",
        line,
        "",
        f"Total workflows:        {counts['total']}",
        f"Already completed:      {counts['completed']}",
        f"Remaining:              {remaining}",
        f"Failed:                 {counts['failed']}",
        "",
    ])


class ProgressReporter:
    def __init__(self, config: dict, store: Store, log=print):
        self.config, self.store, self.log = config, store, log
        self.started = time.monotonic()

    def update(self, current=None):
        counts = self.store.counts()
        totals = self.store.totals()
        remaining = counts["total"] - counts["completed"] - counts["failed"]
        avg = f"{totals['avg_duration']:.1f}s" if totals["avg_duration"] else "n/a"
        self.log(
            f"Current workflow:       {current or '-'}\n"
            f"Completed/Failed/Left:  {counts['completed']}/{counts['failed']}/{remaining}\n"
            f"Elapsed time:           {fmt_duration(time.monotonic() - self.started)}\n"
            f"Average generation time: {avg}\n"
            f"Input tokens:           {totals['input_tokens']}\n"
            f"Output tokens:          {totals['output_tokens']}\n"
            f"Total API cost:         {totals['cost']:.6f}"
        )


def summarize_all(root) -> str:
    """One line per run found on disk; runs without state.sqlite (templates) are skipped."""
    rows = []
    for db in sorted(Path(root).glob("*/*/run_*/state.sqlite")):
        run = db.parent
        model, strategy = run.parent.parent.name, run.parent.name
        if model.startswith("_"):
            continue
        try:
            conn = open_readonly(db)
            counts = {r["status"]: r["n"] for r in conn.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status")}
            totals = conn.execute(
                "SELECT COALESCE(SUM(input_tokens),0) i, COALESCE(SUM(output_tokens),0) o, COALESCE(SUM(cost),0) c "
                "FROM generations WHERE status='completed'").fetchone()
            unknown = conn.execute("SELECT COUNT(*) FROM attempts WHERE status='unknown'").fetchone()[0]
            conn.close()
        except sqlite3.Error as exc:
            rows.append((model, strategy, run.name, f"unreadable ({exc})"))
            continue
        total = sum(counts.values())
        done = counts.get("completed", 0)
        text = (f"{done}/{total} completed, {counts.get('failed', 0)} failed, "
                f"{counts.get('interrupted', 0) + counts.get('running', 0)} interrupted, "
                f"{counts.get('pending', 0)} pending | tokens in/out {totals['i']}/{totals['o']} | cost {totals['c']:.4f}")
        if unknown:
            text += f" | {unknown} request(s) possibly billed without a saved response"
        rows.append((model, strategy, run.name, text))
    if not rows:
        return "No runs found (no experiments/*/*/run_*/state.sqlite)."
    width_m = max(len(r[0]) for r in rows)
    width_s = max(len(r[1]) for r in rows)
    return "\n".join(f"{m:<{width_m}}  {s:<{width_s}}  {r}  {t}" for m, s, r, t in rows)
