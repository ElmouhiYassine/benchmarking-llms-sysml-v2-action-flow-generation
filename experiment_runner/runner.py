"""Orchestration of one start/resume of a (model, strategy) run. Used by run_experiments.py."""
from __future__ import annotations

import logging
import threading

from .clients import create_client
from .config import (ConfigError, apply_overrides, build_run_config, check_compatible, get_model)
from .dataset import load_dataset_rows, load_manifest, rows_fingerprint, select_manifest_rows
from .engine import Engine
from .exports import export_all
from .progress import banner
from .runs import init_run_dir, load_run_config, resolve_run, run_dir as run_dir_path, EXPERIMENTS_DIR
from .store import RunLock, Store
from .strategies import build_strategy

logger = logging.getLogger("experiment")


def prepare(model_key, strategy_name, models, experiment_cfg, *, dataset_rows=None, strategy_factory=build_strategy,
            concurrency=None, run_id="run_000", generation_format="sysml"):
    """Validate everything that does not require contacting a model; returns the building blocks."""
    model_cfg = apply_overrides(get_model(models, model_key), concurrency=concurrency)
    dataset_cfg = experiment_cfg["dataset"]
    rows = dataset_rows if dataset_rows is not None else load_dataset_rows(dataset_cfg)
    manifest = load_manifest(experiment_cfg["manifest"])
    test_rows = select_manifest_rows(manifest, rows)
    if generation_format == "json":
        from json_workflow.strategy import JSONStrategy
        strategy = JSONStrategy(strategy_name, test_rows, experiment_cfg)
    elif generation_format == "sysml":
        strategy = strategy_factory(strategy_name, experiment_cfg, test_rows)
    else:
        raise ConfigError(f"Unknown generation format: {generation_format!r}")
    config = build_run_config(
        run_id=run_id, model_cfg=model_cfg, strategy_name=strategy_name, strategy=strategy, manifest=manifest,
        test_rows=test_rows, dataset_cfg=dataset_cfg, experiment_cfg=experiment_cfg,
        rows_fp=rows_fingerprint(test_rows))
    if generation_format == "json":
        from json_workflow.schema import VERSION
        from .util import fingerprint, sha256_file
        from pathlib import Path
        package = Path(__file__).resolve().parent.parent / "json_workflow"
        format_config = {
            "format": "json", "version": VERSION,
            "sources": {p.name: sha256_file(p) for p in sorted(package.glob("*.py"))},
        }
        config["generation_format"] = "json"
        config["section_fingerprints"]["generation_format"] = fingerprint(format_config)
        config["json_pipeline"] = format_config
        config["config_fingerprint"] = fingerprint(config["section_fingerprints"])
    return model_cfg, test_rows, strategy, config


def _attach_log(path):
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s"))
    logger.addHandler(handler)
    if logger.level == logging.NOTSET or logger.level > logging.INFO:
        logger.setLevel(logging.INFO)
    return handler


def execute_run(*, model_key, strategy_name, models, experiment_cfg, resume=None, new_run=False,
                retry_failed=False, limit=None, concurrency=None, root=EXPERIMENTS_DIR,
                client_factory=create_client, strategy_factory=build_strategy, dataset_rows=None,
                stop_event=None, sleep=None, log=print, generation_format="sysml") -> dict:
    stop_event = stop_event or threading.Event()
    model_cfg, test_rows, strategy, config = prepare(
        model_key, strategy_name, models, experiment_cfg, dataset_rows=dataset_rows,
        strategy_factory=strategy_factory, concurrency=concurrency, generation_format=generation_format)

    run_id, mode = resolve_run(model_key, strategy_name, resume=resume, new_run=new_run, root=root)
    path = run_dir_path(model_key, strategy_name, run_id, root)
    saved = load_run_config(path) if mode != "new" else None
    if saved is not None:
        try:
            check_compatible(saved, config)
        except ConfigError:
            if mode == "resume":
                raise
            # Latest run used a different configuration: never mix, open a fresh run instead.
            log(f"Latest run {run_id} has a different configuration; creating a new run.")
            run_id, mode, saved = resolve_run(model_key, strategy_name, new_run=True, root=root)[0], "new", None
            path = run_dir_path(model_key, strategy_name, run_id, root)
    config["run_id"] = run_id
    if saved is not None:
        # Keep the original creation record; only operational fields may be refreshed.
        config = {**saved, "operational": config["operational"]}

    with RunLock(path):
        if saved is None:
            init_run_dir(path, config)
        handler = _attach_log(path / "experiment.log")
        store = Store(path / "state.sqlite", run_id)
        try:
            store.init_schema()
            if generation_format == "json":
                from json_workflow.artifacts import SCHEMA as JSON_ARTIFACT_SCHEMA
                store.connect().executescript(JSON_ARTIFACT_SCHEMA)
            store.set_meta("config_fingerprint", config["config_fingerprint"])
            recovered = store.recover_interrupted()
            if recovered["interrupted_tasks"] or recovered["unknown_requests"]:
                log(f"Recovered from an earlier stop: {recovered['interrupted_tasks']} task(s) re-queued; "
                    f"{recovered['unknown_requests']} request(s) may have been billed without a saved response.")
            store.register_tasks([r["workflow_id"] for r in test_rows])
            if retry_failed:
                log(f"Re-queued {store.reset_failed()} failed task(s).")
            counts = store.counts()
            log(banner(config, store))
            if counts["pending"] + counts["interrupted"] == 0:
                log("Nothing to do: every workflow is already completed or failed "
                    "(use --retry-failed to retry failures).")
                export_all(store, path, config)
                return {"run_id": run_id, "run_dir": str(path), "completed": 0, "failed": 0, "nothing_to_do": True}

            client = client_factory(model_cfg)
            if hasattr(client, "preflight"):
                client.preflight()
            strategy.setup()
            engine = Engine(
                store=store, config=config, model_cfg=model_cfg, rows={r["workflow_id"]: r for r in test_rows},
                strategy=strategy, client=client, run_dir=path, stop_event=stop_event, limit=limit,
                sleep=sleep, export_every=int(experiment_cfg.get("export_every", 10)), log=log)
            result = engine.run()
            return {"run_id": run_id, "run_dir": str(path), "completed": result.completed, "failed": result.failed,
                    "aborted_reason": result.aborted_reason, "stopped": result.stopped, "nothing_to_do": False}
        finally:
            logger.removeHandler(handler)
            handler.close()
            store.close()
