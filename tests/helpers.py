"""Shared fixtures for experiment-runner tests. No network, no models, no embeddings."""
from __future__ import annotations

import csv
import threading

from experiment_runner.clients import GenerationResponse, TransientError
from experiment_runner.dataset import create_manifest, load_dataset_rows
from experiment_runner.strategies import PromptBundle

VALID = "package P { action def A { first start; then done; } }"


def make_dataset(tmp_path, n=5):
    path = tmp_path / "dataset.csv"
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["origin", "user_prompt", "sysml_model", "detailed_description"])
        writer.writeheader()
        for i in range(n):
            writer.writerow({
                "origin": f"worfbench::cat::test::{i}", "user_prompt": f"original {i}",
                "sysml_model": f"package Ref{i} {{ }}", "detailed_description": f"description {i}",
            })
    return path


def make_env(tmp_path, n=5, **model_overrides):
    dataset_path = make_dataset(tmp_path, n)
    dataset_cfg = {"path": str(dataset_path), "category_origin_part": 1}
    rows = load_dataset_rows(dataset_cfg)
    manifest = create_manifest("m1", dataset_cfg, rows, manifests_dir=tmp_path)
    model = {"model_id": "mock-model", "execution": "remote", "provider": "mock", "client": "openai_compatible",
             "temperature": 0.0, "max_output_tokens": 100, "concurrency": 1, "max_api_retries": 2,
             "max_task_attempts": 2, "backoff_base_seconds": 0.0, "backoff_max_seconds": 0.0, **model_overrides}
    experiment_cfg = {"dataset": dataset_cfg, "manifest": str(manifest), "leakage_policy": "error",
                      "export_every": 1, "strategies": {}}
    return {"mock": model}, experiment_cfg, tmp_path / "experiments"


class StubStrategy:
    name = "zero_shot"
    template = "PROMPT: <<D>>"

    def snapshot(self):
        return {"prompt": {"user_template": self.template, "system_prompt": ""}}

    def setup(self):
        pass

    def build(self, row):
        return PromptBundle("", f"PROMPT: {row['description']}",
                            retrieved_examples=[{"order": 1, "id": "ex1", "description": "d", "sysml": "s",
                                                 "similarity": 0.9}])


class MockClient:
    """Scripted client. `script[workflow_description]` is a list of items consumed per call:
    an Exception instance is raised, anything else is returned as response text."""

    def __init__(self, script=None, default=VALID):
        self.script = script or {}
        self.default = default
        self.calls = []
        self.lock = threading.Lock()

    def preflight(self):
        pass

    def generate(self, request):
        key = request.user_prompt.split("PROMPT: ", 1)[-1]
        with self.lock:
            self.calls.append(key)
            queue = self.script.get(key)
            item = queue.pop(0) if queue else self.default
        if isinstance(item, Exception):
            raise item
        return GenerationResponse(text=item, input_tokens=10, output_tokens=5, cost=0.001, finish_reason="stop")


def no_sleep(seconds, event):
    pass


def transient(msg="HTTP 429"):
    return TransientError(msg, http_status=429)
