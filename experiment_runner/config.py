"""Model/experiment configuration, run configuration snapshots and compatibility checks."""
from __future__ import annotations

import json
import os

from .postprocess import POSTPROCESS_VERSION
from .strategies import STRATEGIES
from .util import ROOT, fingerprint, git_info, utc_now

DEFAULT_MODELS_PATH = ROOT / "configs" / "models.json"
DEFAULT_EXPERIMENT_PATH = ROOT / "configs" / "experiment.json"
SCHEMA_VERSION = 1

MODEL_DEFAULTS = {
    "temperature": 0.0,
    "max_output_tokens": None,
    "concurrency": 1,
    "timeout_seconds": 600,
    "max_api_retries": 5,
    "max_task_attempts": 3,
    "backoff_base_seconds": 2.0,
    "backoff_max_seconds": 60.0,
    "params": {},
}
# Identity of the generation: changing any of these requires a new run.
MODEL_IDENTITY_KEYS = ("model_id", "provider", "routing_provider", "client", "base_url", "execution")
GENERATION_KEYS = ("temperature", "max_output_tokens", "params", "system_prompt")
OPERATIONAL_KEYS = (
    "concurrency",
    "timeout_seconds",
    "max_api_retries",
    "max_task_attempts",
    "backoff_base_seconds",
    "backoff_max_seconds",
)


class ConfigError(RuntimeError):
    pass


class ConfigMismatchError(ConfigError):
    pass


def load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_models(path=DEFAULT_MODELS_PATH) -> dict:
    raw = load_json(path)
    return {k: v for k, v in raw.items() if not k.startswith("_")}


def load_experiment_config(path=DEFAULT_EXPERIMENT_PATH) -> dict:
    return load_json(path)


def get_model(models: dict, key: str) -> dict:
    if key not in models:
        raise ConfigError(f"Unknown model '{key}'. Configured models: {sorted(models)}")
    cfg = {**MODEL_DEFAULTS, **models[key]}
    for required in ("model_id", "client", "execution"):
        if required not in cfg:
            raise ConfigError(f"Model '{key}' is missing required field '{required}'")
    if cfg["execution"] not in ("local", "remote"):
        raise ConfigError(f"Model '{key}': execution must be 'local' or 'remote'")
    cfg["model_key"] = key
    cfg.setdefault("provider", None)
    cfg.setdefault("system_prompt", "")
    for secret_like in ("api_key", "token", "password"):
        if secret_like in cfg:
            raise ConfigError(f"Model '{key}' must not contain '{secret_like}'; use api_key_env instead")
    return cfg


def build_run_config(*, run_id, model_cfg, strategy_name, strategy, manifest, test_rows, dataset_cfg,
                     experiment_cfg, rows_fp) -> dict:
    """Assemble the complete, fingerprinted description of a run."""
    if strategy_name not in STRATEGIES:
        raise ConfigError(f"Unknown strategy {strategy_name!r}")
    snapshot = strategy.snapshot()
    sections = {
        "model": {k: model_cfg.get(k) for k in MODEL_IDENTITY_KEYS},
        "strategy": strategy_name,
        "generation": {k: model_cfg.get(k) for k in GENERATION_KEYS},
        "dataset": {
            "rows_fingerprint": rows_fp,
            "input_field": dataset_cfg.get("input_field", "detailed_description"),
        },
        "test_set": {"manifest": manifest["name"], "workflow_ids": manifest["workflow_ids"]},
        "prompt": snapshot["prompt"],
        "few_shot": snapshot.get("few_shot"),
        "rag": snapshot.get("rag"),
        "leakage_policy": experiment_cfg.get("leakage_policy", "error"),
        "postprocess": POSTPROCESS_VERSION,
    }
    section_fingerprints = {name: fingerprint(value) for name, value in sections.items()}
    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": run_id,
        "created_at": utc_now(),
        "model_key": model_cfg["model_key"],
        "strategy": strategy_name,
        **sections,
        "dataset": {
            **sections["dataset"],
            "path": dataset_cfg["path"],
            "count": len(test_rows),
            "manifest_rows_fingerprint": manifest["rows_fingerprint"],
        },
        "api_key_env": model_cfg.get("api_key_env"),
        "operational": {k: model_cfg.get(k) for k in OPERATIONAL_KEYS},
        "code_version": git_info(),
        "section_fingerprints": section_fingerprints,
        "config_fingerprint": fingerprint(section_fingerprints),
    }


def check_compatible(saved: dict, current: dict) -> None:
    """Raise if a resumed run would mix results produced under different settings."""
    if saved.get("config_fingerprint") == current.get("config_fingerprint"):
        return
    saved_sections = saved.get("section_fingerprints", {})
    changed = sorted(
        name
        for name in set(saved_sections) | set(current["section_fingerprints"])
        if saved_sections.get(name) != current["section_fingerprints"].get(name)
    )
    raise ConfigMismatchError(
        f"Run {saved.get('run_id')} was created with a different configuration "
        f"(changed sections: {', '.join(changed)}). Results must not be mixed; start a separate run "
        f"with --new-run."
    )


def apply_overrides(model_cfg: dict, *, concurrency=None) -> dict:
    cfg = dict(model_cfg)
    if concurrency is not None:
        cfg["concurrency"] = int(concurrency)
    return cfg


def env_status(model_cfg: dict) -> str:
    var = model_cfg.get("api_key_env")
    if not var:
        return "n/a"
    return "set" if os.environ.get(var) else "NOT SET"
