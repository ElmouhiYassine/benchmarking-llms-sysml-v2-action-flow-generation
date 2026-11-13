"""Run directory layout and resolution: experiments/<model_key>/<strategy>/run_NNN/."""
from __future__ import annotations

import re
from pathlib import Path

from .config import ConfigError, load_json
from .util import ROOT, atomic_write_json

EXPERIMENTS_DIR = ROOT / "experiments"
RUN_RE = re.compile(r"^run_(\d{3,})$")


def strategy_dir(model_key, strategy, root=EXPERIMENTS_DIR) -> Path:
    return Path(root) / model_key / strategy


def list_runs(model_key, strategy, root=EXPERIMENTS_DIR) -> list[str]:
    base = strategy_dir(model_key, strategy, root)
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir() and RUN_RE.match(p.name))


def next_run_id(model_key, strategy, root=EXPERIMENTS_DIR) -> str:
    runs = list_runs(model_key, strategy, root)
    number = max((int(RUN_RE.match(r).group(1)) for r in runs), default=0) + 1
    return f"run_{number:03d}"


def run_dir(model_key, strategy, run_id, root=EXPERIMENTS_DIR) -> Path:
    return strategy_dir(model_key, strategy, root) / run_id


def init_run_dir(path: Path, config: dict) -> None:
    (path / "evaluations").mkdir(parents=True, exist_ok=True)
    atomic_write_json(path / "config.json", config)


def load_run_config(path: Path) -> dict | None:
    cfg = path / "config.json"
    return load_json(cfg) if cfg.exists() else None


def latest_run(model_key, strategy, root=EXPERIMENTS_DIR) -> str | None:
    runs = list_runs(model_key, strategy, root)
    return runs[-1] if runs else None


def resolve_run(model_key, strategy, *, resume=None, new_run=False, root=EXPERIMENTS_DIR):
    """Return (run_id, mode) where mode is 'new', 'resume' or 'auto'.

    --resume run_X must exist. Without it, the latest run is a *candidate* for automatic
    resumption (caller verifies its fingerprint); --new-run always creates a fresh one.
    """
    if resume and new_run:
        raise ConfigError("--resume and --new-run are mutually exclusive")
    if resume:
        if resume not in list_runs(model_key, strategy, root):
            raise ConfigError(f"Run {resume} does not exist for {model_key}/{strategy}")
        return resume, "resume"
    if new_run:
        return next_run_id(model_key, strategy, root), "new"
    latest = latest_run(model_key, strategy, root)
    if latest is None:
        return next_run_id(model_key, strategy, root), "new"
    return latest, "auto"
