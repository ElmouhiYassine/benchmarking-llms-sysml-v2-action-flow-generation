"""Start/resume SysML v2 generation experiments (generation only; evaluation is separate).

Examples:
    python run_experiments.py --list-models
    python run_experiments.py --make-manifest worfbench_test_v1
    python run_experiments.py --model gemma4_31b --strategy zero_shot --check
    python run_experiments.py --model gemma4_31b --strategy rag
    python run_experiments.py --model gemma4_31b --strategy rag --resume run_001
    python run_experiments.py --summary
"""
from __future__ import annotations

import argparse
import signal
import sys
import threading
from pathlib import Path

from experiment_runner.config import (ConfigError, DEFAULT_EXPERIMENT_PATH, DEFAULT_MODELS_PATH, env_status,
                                      load_experiment_config, load_models)
from experiment_runner.dataset import create_manifest, load_dataset_rows
from experiment_runner.progress import summarize_all
from experiment_runner.runs import EXPERIMENTS_DIR
from experiment_runner.strategies import STRATEGIES


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", help="model key from configs/models.json")
    p.add_argument("--strategy", choices=STRATEGIES)
    p.add_argument("--generation-format", choices=("sysml", "json"), default="sysml",
                   help="direct SysML (default) or validated JSON followed by deterministic conversion")
    p.add_argument("--resume", metavar="RUN_ID", help="resume this run (configuration must match exactly)")
    p.add_argument("--new-run", action="store_true", help="force a new run_NNN instead of resuming the latest")
    p.add_argument("--retry-failed", action="store_true", help="re-queue tasks that ended as failed")
    p.add_argument("--limit", type=int, help="process at most N workflows in this invocation")
    p.add_argument("--concurrency", type=int, help="override the model's configured concurrency")
    p.add_argument("--check", action="store_true",
                   help="validate configs, dataset, manifest and leakage; contacts no model, creates no run")
    p.add_argument("--summary", action="store_true", help="show progress of all runs from saved state")
    p.add_argument("--export", metavar="RUN_ID", help="regenerate jsonl/csv/progress for a run from SQLite")
    p.add_argument("--list-models", action="store_true")
    p.add_argument("--make-manifest", metavar="NAME", help="create the fixed test-set manifest")
    p.add_argument("--manifest-size", type=int, help="random subset size (default: all rows, file order)")
    p.add_argument("--manifest-seed", type=int, default=0)
    p.add_argument("--models-config", default=str(DEFAULT_MODELS_PATH))
    p.add_argument("--experiment-config", default=str(DEFAULT_EXPERIMENT_PATH))
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        models = load_models(args.models_config)
        experiment_cfg = load_experiment_config(args.experiment_config)

        if args.summary:
            print(summarize_all(EXPERIMENTS_DIR))
            return 0
        if args.list_models:
            for key, cfg in models.items():
                print(f"{key:24} {cfg['execution']:7} {cfg.get('provider') or '-':12} {cfg['model_id']}  "
                      f"[api key env: {env_status(cfg)}]")
            return 0
        if args.make_manifest:
            rows = load_dataset_rows(experiment_cfg["dataset"])
            path = create_manifest(args.make_manifest, experiment_cfg["dataset"], rows, size=args.manifest_size,
                                   seed=args.manifest_seed, manifests_dir=Path(experiment_cfg["manifest"]).parent)
            print(f"Created manifest {path}. Set \"manifest\" in {args.experiment_config} to this path.")
            return 0
        if args.export:
            from experiment_runner.exports import export_all
            from experiment_runner.runs import list_runs, load_run_config, run_dir
            from experiment_runner.store import Store
            if not (args.model and args.strategy):
                raise ConfigError("--export requires --model and --strategy")
            path = run_dir(args.model, args.strategy, args.export)
            store = Store(path / "state.sqlite", args.export)
            print(export_all(store, path, load_run_config(path))["progress"]["tasks"])
            return 0

        if not (args.model and args.strategy):
            print("--model and --strategy are required", file=sys.stderr)
            return 2

        from experiment_runner import runner

        if args.check:
            model_cfg, rows, strategy, config = runner.prepare(
                args.model, args.strategy, models, experiment_cfg, concurrency=args.concurrency,
                generation_format=args.generation_format)
            print(f"OK: {len(rows)} workflows, strategy={args.strategy}, model={model_cfg['model_id']}, "
                  f"api key env: {env_status(model_cfg)}\nconfig fingerprint: {config['config_fingerprint']}")
            return 0

        stop_event = threading.Event()

        def handler(signum, frame):
            if stop_event.is_set():
                print("\nSecond interrupt: exiting now (unfinished tasks will be re-queued on resume).")
                raise SystemExit(130)
            print("\nInterrupt received: finishing in-flight requests and saving them. Press again to force exit.")
            stop_event.set()

        signal.signal(signal.SIGINT, handler)
        signal.signal(signal.SIGTERM, handler)
        result = runner.execute_run(
            model_key=args.model, strategy_name=args.strategy, models=models, experiment_cfg=experiment_cfg,
            resume=args.resume, new_run=args.new_run, retry_failed=args.retry_failed, limit=args.limit,
            concurrency=args.concurrency, stop_event=stop_event, generation_format=args.generation_format)
        print(f"Run {result['run_id']}: completed {result['completed']}, failed {result['failed']} "
              f"in this invocation. Directory: {result['run_dir']}")
        if result.get("aborted_reason"):
            print(f"ABORTED: {result['aborted_reason']}")
            return 1
        return 130 if result.get("stopped") else 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
