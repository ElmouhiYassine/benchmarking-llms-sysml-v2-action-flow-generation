"""SQLite persistence: tasks, complete generation records, and per-request attempt log.

SQLite (WAL, synchronous=FULL) is the authoritative store. Every exported file is
regenerable from it. A task becomes `completed` only in the same transaction that
stores its full generation record.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from .util import utc_now

STATUSES = ("pending", "running", "completed", "failed", "interrupted")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending','running','completed','failed','interrupted')),
    attempts INTEGER NOT NULL DEFAULT 0,
    worker TEXT,
    claimed_at TEXT,
    finished_at TEXT,
    last_error TEXT,
    PRIMARY KEY (run_id, workflow_id)
);
CREATE INDEX IF NOT EXISTS idx_tasks_claim ON tasks (run_id, status, position);

CREATE TABLE IF NOT EXISTS generations (
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    dataset_source TEXT,
    task_category TEXT,
    description TEXT NOT NULL,
    original_description TEXT,
    reference_sysml TEXT NOT NULL,
    input_field TEXT,
    strategy TEXT NOT NULL,
    model_key TEXT NOT NULL,
    model_id TEXT NOT NULL,
    provider TEXT,
    actual_provider TEXT,
    execution TEXT,
    system_prompt TEXT,
    user_prompt TEXT,
    temperature REAL,
    max_output_tokens INTEGER,
    generation_params_json TEXT,
    raw_response TEXT,
    generated_sysml TEXT,
    finish_reason TEXT,
    few_shot_examples_json TEXT,
    retrieved_examples_json TEXT,
    retrieval_config_json TEXT,
    status TEXT NOT NULL CHECK (status IN ('completed','failed')),
    error TEXT,
    attempts INTEGER,
    started_at TEXT,
    finished_at TEXT,
    duration_seconds REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    reasoning_tokens INTEGER,
    cost REAL,
    config_fingerprint TEXT,
    PRIMARY KEY (run_id, workflow_id),
    FOREIGN KEY (run_id, workflow_id) REFERENCES tasks (run_id, workflow_id)
);

CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    task_attempt INTEGER NOT NULL,
    api_try INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('sent','succeeded','failed','unknown')),
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_seconds REAL,
    http_status INTEGER,
    error TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost REAL,
    FOREIGN KEY (run_id, workflow_id) REFERENCES tasks (run_id, workflow_id)
);
CREATE INDEX IF NOT EXISTS idx_attempts_task ON attempts (run_id, workflow_id);
"""

GENERATION_COLUMNS = [
    "dataset_source", "task_category", "description", "original_description", "reference_sysml",
    "input_field", "strategy", "model_key", "model_id", "provider", "actual_provider", "execution",
    "system_prompt", "user_prompt", "temperature", "max_output_tokens", "generation_params_json",
    "raw_response", "generated_sysml", "finish_reason", "few_shot_examples_json",
    "retrieved_examples_json", "retrieval_config_json", "status", "error", "attempts",
    "started_at", "finished_at", "duration_seconds", "input_tokens", "output_tokens",
    "reasoning_tokens", "cost", "config_fingerprint",
]
JSON_COLUMNS = ("generation_params_json", "few_shot_examples_json", "retrieved_examples_json",
                "retrieval_config_json")


def dumps(value):
    return None if value is None else json.dumps(value, ensure_ascii=False)


class RunLockedError(RuntimeError):
    pass


class RunLock:
    """Exclusive per-run lock so two processes can never work on the same run."""

    def __init__(self, run_dir):
        self.path = Path(run_dir) / "run.lock"
        self._handle = None

    def acquire(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = open(self.path, "a+")
        try:
            import fcntl

            fcntl.flock(self._handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:  # non-POSIX fallback: best-effort exclusive create
            pass
        except OSError as exc:
            self._handle.close()
            self._handle = None
            raise RunLockedError(f"Run {self.path.parent} is already in use by another process") from exc
        self._handle.seek(0)
        self._handle.truncate()
        self._handle.write(str(os.getpid()))
        self._handle.flush()
        return self

    def release(self):
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc):
        self.release()


class Store:
    def __init__(self, path, run_id):
        self.path = Path(path)
        self.run_id = run_id
        self._local = threading.local()

    def connect(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("PRAGMA busy_timeout=30000")
            conn.execute("PRAGMA foreign_keys=ON")
            self._local.conn = conn
        return conn

    def close(self):
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            conn.close()
            self._local.conn = None

    @contextmanager
    def transaction(self):
        conn = self.connect()
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        else:
            conn.execute("COMMIT")

    def init_schema(self):
        self.connect().executescript(SCHEMA)

    # ---- meta -----------------------------------------------------------
    def set_meta(self, key, value):
        self.connect().execute(
            "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, str(value)),
        )

    def get_meta(self, key, default=None):
        row = self.connect().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    # ---- tasks ----------------------------------------------------------
    def register_tasks(self, workflow_ids):
        """Idempotent: existing tasks (and their progress) are never altered."""
        with self.transaction() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO tasks(run_id,workflow_id,position,status) VALUES(?,?,?,'pending')",
                [(self.run_id, wid, pos) for pos, wid in enumerate(workflow_ids)],
            )

    def recover_interrupted(self) -> dict:
        """Call only while holding the run lock: any `running` row is a leftover of a dead process.

        Requests still marked `sent` may have reached the provider (and been billed) even
        though no response was stored; they are flagged `unknown`.
        """
        with self.transaction() as conn:
            tasks = conn.execute(
                "UPDATE tasks SET status='interrupted', worker=NULL WHERE run_id=? AND status='running'",
                (self.run_id,),
            ).rowcount
            unknown = conn.execute(
                "UPDATE attempts SET status='unknown', finished_at=? WHERE run_id=? AND status='sent'",
                (utc_now(), self.run_id),
            ).rowcount
        return {"interrupted_tasks": tasks, "unknown_requests": unknown}

    def reset_failed(self) -> int:
        with self.transaction() as conn:
            return conn.execute(
                "UPDATE tasks SET status='pending', attempts=0, last_error=NULL, finished_at=NULL "
                "WHERE run_id=? AND status='failed'",
                (self.run_id,),
            ).rowcount

    def claim_next(self, worker):
        """Atomically claim the next unfinished task; returns (workflow_id, attempt_number) or None."""
        with self.transaction() as conn:
            row = conn.execute(
                "SELECT workflow_id, attempts FROM tasks WHERE run_id=? AND status IN ('pending','interrupted') "
                "ORDER BY position LIMIT 1",
                (self.run_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute(
                "UPDATE tasks SET status='running', worker=?, claimed_at=? WHERE run_id=? AND workflow_id=?",
                (worker, utc_now(), self.run_id, row["workflow_id"]),
            )
            return row["workflow_id"], row["attempts"] + 1

    def release(self, workflow_id):
        """Return a claimed-but-unfinished task to the queue (graceful stop)."""
        self.connect().execute(
            "UPDATE tasks SET status='interrupted', worker=NULL WHERE run_id=? AND workflow_id=? AND status='running'",
            (self.run_id, workflow_id),
        )

    # ---- attempts -------------------------------------------------------
    def attempt_sent(self, workflow_id, task_attempt, api_try) -> int:
        """Record BEFORE contacting the provider, so a crash leaves evidence of a possibly billed call."""
        cur = self.connect().execute(
            "INSERT INTO attempts(run_id,workflow_id,task_attempt,api_try,status,started_at) "
            "VALUES(?,?,?,?, 'sent', ?)",
            (self.run_id, workflow_id, task_attempt, api_try, utc_now()),
        )
        return cur.lastrowid

    def attempt_finished(self, attempt_id, *, ok, duration, error=None, http_status=None,
                         input_tokens=None, output_tokens=None, cost=None):
        self.connect().execute(
            "UPDATE attempts SET status=?, finished_at=?, duration_seconds=?, error=?, http_status=?, "
            "input_tokens=?, output_tokens=?, cost=? WHERE id=?",
            ("succeeded" if ok else "failed", utc_now(), duration, error, http_status,
             input_tokens, output_tokens, cost, attempt_id),
        )

    # ---- results --------------------------------------------------------
    def _upsert_generation(self, conn, workflow_id, record):
        if record.get("_json_workflow_artifact") is not None:
            from json_workflow.artifacts import save_artifact
            save_artifact(conn, self.run_id, workflow_id, record["_json_workflow_artifact"])
        if record.get("_direct_sysml_artifact") is not None:
            from .repair_artifacts import save_artifact
            save_artifact(conn, self.run_id, workflow_id, record["_direct_sysml_artifact"])
        values = {c: record.get(c) for c in GENERATION_COLUMNS}
        for column in JSON_COLUMNS:
            if not isinstance(values[column], (str, type(None))):
                values[column] = dumps(values[column])
        columns = ["run_id", "workflow_id", *GENERATION_COLUMNS]
        placeholders = ",".join("?" for _ in columns)
        updates = ",".join(f"{c}=excluded.{c}" for c in GENERATION_COLUMNS)
        conn.execute(
            f"INSERT INTO generations({','.join(columns)}) VALUES({placeholders}) "
            f"ON CONFLICT(run_id,workflow_id) DO UPDATE SET {updates}",
            [self.run_id, workflow_id, *[values[c] for c in GENERATION_COLUMNS]],
        )

    def complete(self, workflow_id, record):
        """Persist the full record and mark the task completed in ONE transaction."""
        record = {**record, "status": "completed", "error": None}
        with self.transaction() as conn:
            self._upsert_generation(conn, workflow_id, record)
            conn.execute(
                "UPDATE tasks SET status='completed', finished_at=?, last_error=NULL "
                "WHERE run_id=? AND workflow_id=?",
                (utc_now(), self.run_id, workflow_id),
            )

    def fail_attempt(self, workflow_id, error, *, max_task_attempts, record=None) -> bool:
        """Count a failed task attempt. Returns True if the task is now terminally `failed`."""
        with self.transaction() as conn:
            attempts = conn.execute(
                "SELECT attempts FROM tasks WHERE run_id=? AND workflow_id=?", (self.run_id, workflow_id)
            ).fetchone()["attempts"] + 1
            terminal = attempts >= max_task_attempts
            conn.execute(
                "UPDATE tasks SET status=?, attempts=?, last_error=?, worker=NULL, finished_at=? "
                "WHERE run_id=? AND workflow_id=?",
                ("failed" if terminal else "pending", attempts, error,
                 utc_now() if terminal else None, self.run_id, workflow_id),
            )
            if terminal and record is not None:
                self._upsert_generation(
                    conn, workflow_id, {**record, "status": "failed", "error": error, "attempts": attempts}
                )
        return terminal

    # ---- queries --------------------------------------------------------
    def counts(self) -> dict:
        rows = self.connect().execute(
            "SELECT status, COUNT(*) AS n FROM tasks WHERE run_id=? GROUP BY status", (self.run_id,)
        ).fetchall()
        counts = {s: 0 for s in STATUSES}
        counts.update({r["status"]: r["n"] for r in rows})
        counts["total"] = sum(counts[s] for s in STATUSES)
        return counts

    def totals(self) -> dict:
        row = self.connect().execute(
            "SELECT COALESCE(SUM(input_tokens),0) AS input_tokens, COALESCE(SUM(output_tokens),0) AS output_tokens, "
            "COALESCE(SUM(cost),0) AS cost, AVG(duration_seconds) AS avg_duration "
            "FROM generations WHERE run_id=? AND status='completed'",
            (self.run_id,),
        ).fetchone()
        unknown = self.connect().execute(
            "SELECT COUNT(*) AS n FROM attempts WHERE run_id=? AND status='unknown'", (self.run_id,)
        ).fetchone()["n"]
        return {**dict(row), "unknown_requests": unknown}

    def generation_rows(self):
        return self.connect().execute(
            "SELECT g.* FROM generations g JOIN tasks t USING (run_id, workflow_id) "
            "WHERE g.run_id=? ORDER BY t.position",
            (self.run_id,),
        ).fetchall()

    def task_rows(self):
        return self.connect().execute(
            "SELECT * FROM tasks WHERE run_id=? ORDER BY position", (self.run_id,)
        ).fetchall()


def open_readonly(path) -> sqlite3.Connection:
    """Read-only handle used by evaluation and summaries; cannot modify generation records."""
    conn = sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn
