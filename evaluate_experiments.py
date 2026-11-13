"""Evaluate SAVED generations of a run. Never calls an LLM; never modifies generation records.

    python evaluate_experiments.py --model gemma4_31b --strategy rag --run run_001 \
        --version-id v1 --evaluators syntactic_validity semantic_similarity
"""
from __future__ import annotations

import argparse
import sys

from experiment_runner.evaluation import evaluate_run, export_evaluation_csv
from experiment_runner.evaluators import REGISTRY, create_evaluators
from experiment_runner.runs import run_dir
from experiment_runner.strategies import STRATEGIES


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", required=True)
    p.add_argument("--strategy", required=True, choices=STRATEGIES)
    p.add_argument("--run", required=True, help="e.g. run_001")
    p.add_argument("--version-id", required=True, help="label for this metric implementation, e.g. v1")
    p.add_argument("--evaluators", nargs="+", default=["syntactic_validity", "semantic_similarity"],
                   choices=sorted(REGISTRY))
    p.add_argument("--semantic-threshold", type=float, default=0.8,
                   help="Match label threshold; with --scoring binary it also gates matches")
    p.add_argument("--scoring", choices=["continuous", "binary"], default="continuous",
                   help="continuous: matched similarities are used directly; binary: legacy thresholded 0/1")
    p.add_argument("--force", action="store_true", help="re-evaluate records already evaluated under this version")
    p.add_argument("--validation-timeout", type=float, default=60,
                   help="total seconds per SysML parser request; timeouts are unresolved, not invalid")
    p.add_argument("--include-failed", action="store_true", help="also visit generations whose status is failed")
    args = p.parse_args(argv)
    try:
        options = {"semantic_similarity": {"semantic_threshold": args.semantic_threshold, "scoring": args.scoring},
                   "syntactic_validity": {"validation_timeout": args.validation_timeout}}
        evaluators = create_evaluators(args.evaluators, options)
        path = run_dir(args.model, args.strategy, args.run)
        if not (path / "state.sqlite").exists():
            raise FileNotFoundError(f"No saved generations at {path / 'state.sqlite'}")
        stats = evaluate_run(path, evaluators, version=args.version_id, options=options, force=args.force,
                             only_completed=not args.include_failed)
        for ev in evaluators:
            print(ev.name, stats[ev.name], "->", export_evaluation_csv(path, ev.name, args.version_id))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
