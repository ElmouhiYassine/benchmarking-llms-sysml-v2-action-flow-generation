"""Generation engine: claim -> build prompt -> call model (with retries) -> persist -> repeat.

The engine never evaluates anything and never installs signal handlers; the CLI sets
`stop_event` on SIGINT/SIGTERM and in-flight calls are allowed to finish and be saved.
"""
from __future__ import annotations

import logging
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .clients import ClientError, GenerationRequest
from .exports import export_all
from .extract import extract_sysml
from .postprocess import repair_identifiers
from .repair_artifacts import build_artifact
from .progress import ProgressReporter
from .store import Store
from .util import utc_now

logger = logging.getLogger("experiment")


@dataclass
class EngineResult:
    completed: int = 0
    failed: int = 0
    aborted_reason: Optional[str] = None
    stopped: bool = False
    claimed: int = 0


@dataclass
class _Shared:
    lock: threading.Lock = field(default_factory=threading.Lock)
    claimed: int = 0
    completed: int = 0
    failed: int = 0
    consecutive_failures: int = 0
    aborted_reason: Optional[str] = None


def backoff_delay(model_cfg: dict, try_number: int, retry_after=None, rng=random.random) -> float:
    delay = min(model_cfg["backoff_max_seconds"], model_cfg["backoff_base_seconds"] * (2 ** (try_number - 1)))
    delay += delay * 0.25 * rng()
    if retry_after:
        delay = max(delay, min(float(retry_after), model_cfg["backoff_max_seconds"] * 4))
    return delay


def _base_record(config, model_cfg, row, bundle, attempts) -> dict:
    return {
        "dataset_source": row.get("dataset_source"),
        "task_category": row.get("task_category"),
        "description": row["description"],
        "original_description": row.get("original_description"),
        "reference_sysml": row["reference_sysml"],
        "input_field": config["dataset"].get("input_field"),
        "strategy": config["strategy"],
        "model_key": config["model_key"],
        "model_id": model_cfg["model_id"],
        "provider": model_cfg.get("provider"),
        "execution": model_cfg["execution"],
        "system_prompt": bundle.system_prompt,
        "user_prompt": bundle.user_prompt,
        "temperature": model_cfg["temperature"],
        "max_output_tokens": model_cfg["max_output_tokens"],
        "generation_params_json": model_cfg.get("params") or {},
        "few_shot_examples_json": bundle.few_shot_examples,
        "retrieved_examples_json": bundle.retrieved_examples,
        "retrieval_config_json": bundle.retrieval_config,
        "attempts": attempts,
        "config_fingerprint": config["config_fingerprint"],
    }


class Engine:
    def __init__(self, *, store: Store, config: dict, model_cfg: dict, rows: dict, strategy, client,
                 run_dir, stop_event: threading.Event, limit: Optional[int] = None,
                 sleep: Optional[Callable[[float, threading.Event], None]] = None,
                 export_every: int = 10, max_consecutive_failures: int = 5, log=print):
        self.store, self.config, self.model_cfg = store, config, model_cfg
        self.rows, self.strategy, self.client = rows, strategy, client
        self.run_dir, self.stop_event, self.limit = run_dir, stop_event, limit
        self.sleep = sleep or (lambda seconds, event: event.wait(seconds))
        self.export_every, self.max_consecutive_failures = export_every, max_consecutive_failures
        self.shared = _Shared()
        self.reporter = ProgressReporter(config, store, log=log)

    def run(self) -> EngineResult:
        workers = max(1, int(self.model_cfg["concurrency"]))
        threads = [threading.Thread(target=self._worker, args=(f"worker-{i + 1}",), name=f"worker-{i + 1}")
                   for i in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        export_all(self.store, self.run_dir, self.config)
        s = self.shared
        return EngineResult(s.completed, s.failed, s.aborted_reason, self.stop_event.is_set(), s.claimed)

    def _abort(self, reason):
        with self.shared.lock:
            if self.shared.aborted_reason is None:
                self.shared.aborted_reason = reason
        logger.error("Aborting run: %s", reason)
        self.stop_event.set()

    def _worker(self, name):
        while not self.stop_event.is_set():
            with self.shared.lock:
                if self.limit is not None and self.shared.claimed >= self.limit:
                    return
                claim = self.store.claim_next(name)
                if claim is None:
                    return
                self.shared.claimed += 1
            workflow_id, task_attempt = claim
            try:
                self._process(workflow_id, task_attempt)
            except Exception as exc:  # never let a worker die with a task stuck in `running`
                logger.exception("Unexpected error on %s", workflow_id)
                self.store.release(workflow_id)
                self._abort(f"unexpected error: {exc!r}")
                return

    def _process(self, workflow_id, task_attempt):
        row = self.rows[workflow_id]
        started_at = utc_now()
        t0 = time.monotonic()
        try:
            bundle = self.strategy.build(row)
        except Exception as exc:
            self._task_failed(workflow_id, f"prompt construction failed: {exc!r}", None)
            return

        request = GenerationRequest(
            system_prompt=bundle.system_prompt, user_prompt=bundle.user_prompt,
            model_id=self.model_cfg["model_id"], provider=self.model_cfg.get("routing_provider"),
            temperature=self.model_cfg["temperature"], max_output_tokens=self.model_cfg["max_output_tokens"],
            timeout=self.model_cfg["timeout_seconds"], params=dict(self.model_cfg.get("params") or {}),
        )
        record = _base_record(self.config, self.model_cfg, row, bundle, task_attempt)
        record["started_at"] = started_at
        max_tries = int(self.model_cfg["max_api_retries"]) + 1
        last_error = "unknown error"

        for api_try in range(1, max_tries + 1):
            attempt_id = self.store.attempt_sent(workflow_id, task_attempt, api_try)
            call_start = time.monotonic()
            try:
                response = self.client.generate(request)
            except ClientError as exc:
                self.store.attempt_finished(attempt_id, ok=False, duration=time.monotonic() - call_start,
                                            error=str(exc), http_status=exc.http_status)
                last_error = str(exc)
                if exc.fatal:
                    self.store.release(workflow_id)
                    self._abort(f"fatal client error: {exc}")
                    return
                if not exc.retryable:
                    break
                if api_try < max_tries:
                    delay = backoff_delay(self.model_cfg, api_try, exc.retry_after)
                    logger.warning("%s: transient error (%s); retry %d/%d in %.1fs",
                                   workflow_id, exc, api_try, max_tries - 1, delay)
                    self.sleep(delay, self.stop_event)
                    if self.stop_event.is_set():
                        self.store.release(workflow_id)
                        return
                continue
            except Exception as exc:
                self.store.attempt_finished(attempt_id, ok=False, duration=time.monotonic() - call_start,
                                            error=repr(exc))
                last_error = repr(exc)
                break

            self.store.attempt_finished(
                attempt_id, ok=True, duration=time.monotonic() - call_start,
                input_tokens=response.input_tokens, output_tokens=response.output_tokens, cost=response.cost)
            if self.config.get("generation_format") == "json":
                from json_workflow.pipeline import process_response
                generated_sysml, artifact = process_response(response.text)
                record["_json_workflow_artifact"] = artifact
            else:
                raw_sysml = extract_sysml(response.text)
                generated_sysml = raw_sysml
                repair = repair_identifiers(raw_sysml)
                if repair.changes:
                    logger.info("%s: identifier repair %s", workflow_id,
                                "; ".join(f"{k} {o}->{n} ({r})" for k, o, n, r in repair.changes))
                    generated_sysml = repair.text
                if getattr(repair, "issues", None):
                    logger.warning("%s: unresolved repair diagnostics: %s", workflow_id, repair.issues)
                record["_direct_sysml_artifact"] = build_artifact(raw_sysml, generated_sysml, repair)
            record.update(
                raw_response=response.text,
                generated_sysml=generated_sysml,
                finish_reason=response.finish_reason,
                actual_provider=response.actual_provider,
                input_tokens=response.input_tokens,
                output_tokens=response.output_tokens,
                reasoning_tokens=response.reasoning_tokens,
                cost=response.cost,
                finished_at=utc_now(),
                duration_seconds=time.monotonic() - t0,
            )
            if self.config.get("generation_format") == "json" and generated_sysml is None:
                error = "; ".join(f"{e['stage']}: {e['message']}" for e in artifact["errors"])
                self.store.fail_attempt(workflow_id, error, max_task_attempts=1, record=record)
                logger.warning("%s: JSON pipeline failed: %s", workflow_id, error)
                with self.shared.lock:
                    self.shared.failed += 1
                self.reporter.update(workflow_id)
                return
            self.store.complete(workflow_id, record)
            self._task_succeeded(workflow_id)
            return

        record.update(finished_at=utc_now(), duration_seconds=time.monotonic() - t0)
        self._task_failed(workflow_id, last_error, record)

    def _task_succeeded(self, workflow_id):
        with self.shared.lock:
            self.shared.completed += 1
            self.shared.consecutive_failures = 0
            done = self.shared.completed
        self.reporter.update(workflow_id)
        if self.export_every and done % self.export_every == 0:
            export_all(self.store, self.run_dir, self.config)

    def _task_failed(self, workflow_id, error, record):
        terminal = self.store.fail_attempt(
            workflow_id, error, max_task_attempts=int(self.model_cfg["max_task_attempts"]), record=record)
        logger.warning("%s: task attempt failed (%s)%s", workflow_id, error, " - giving up" if terminal else "")
        if terminal:
            with self.shared.lock:
                self.shared.failed += 1
                self.shared.consecutive_failures += 1
                streak = self.shared.consecutive_failures
            if streak >= self.max_consecutive_failures:
                self._abort(f"{streak} consecutive task failures; check the model/provider configuration")
