import json

import pytest

from experiments.rag_retrieval.runner import canonical_hash, read_jsonl
from scripts import retry_one_auto


def test_retry_one_automatic_preserves_configuration_and_audits(tmp_path, monkeypatch):
    task = {"workflow_id": "failed", "system_prompt": "s", "user_prompt": "u"}
    tasks = [task, {"workflow_id": "other"}]
    config = {"model": {"provider": "openrouter", "routing_provider": "relace",
                        "api_key_env": "TEST_KEY"}, "tasks_sha256": canonical_hash(tasks)}
    (tmp_path / "configuration.json").write_text(json.dumps(config))
    (tmp_path / "frozen_tasks.json").write_text(json.dumps(tasks))
    (tmp_path / "results.jsonl").write_text(
        json.dumps({"workflow_id": "failed", "generation_error": {"type": "TransientError"}}) + "\n"
        + json.dumps({"workflow_id": "other", "generation_error": None}) + "\n")
    monkeypatch.setattr(retry_one_auto, "inside", lambda p: p)
    monkeypatch.setenv("TEST_KEY", "fake")

    class Client:
        class Session:
            def close(self):
                pass
        session = Session()

        def preflight(self):
            pass

    monkeypatch.setattr(retry_one_auto, "create_client", lambda model: Client())
    monkeypatch.setattr(retry_one_auto, "export_results", lambda path: None)

    def generate(tasks, model, directory, **kwargs):
        assert model["routing_provider"] is None
        assert kwargs == {"concurrency": 1, "retry_failed": True}
        selected = list(tasks)
        assert len(selected) == 1 and selected[0]["workflow_id"] == "failed"
        assert selected[0]["routing_mode"] == "automatic"
        with (directory / "results.jsonl").open("a") as f:
            f.write(json.dumps({"workflow_id": "failed", "generation_error": None,
                                "actual_provider": "Baidu"}) + "\n")

    monkeypatch.setattr(retry_one_auto, "generate_tasks", generate)
    retry_one_auto.retry(tmp_path, "failed", allow_paid=True)
    assert json.loads((tmp_path / "configuration.json").read_text()) == config
    audit = read_jsonl(tmp_path / "provider_switches.jsonl")
    assert audit[-1]["previous_routing_provider"] == "relace"
    assert audit[-1]["new_routing_provider"] is None
    assert audit[-1]["workflow_id"] == "failed"
    with pytest.raises(ValueError, match="latest failed"):
        retry_one_auto.retry(tmp_path, "failed", allow_paid=True)


def test_retry_requires_paid_permission(tmp_path):
    with pytest.raises(ValueError, match="allow-paid"):
        retry_one_auto.retry(tmp_path, "failed")


def test_retry_rag_uses_saved_task_and_pinned_provider(tmp_path, monkeypatch):
    task = {"workflow_id": "failed", "system_prompt": "s", "user_prompt": "u",
            "retrieved_examples": [{"id": "example"}]}
    config = {"model": {"provider": "openrouter", "routing_provider": "baidu",
                        "api_key_env": "TEST_KEY"}, "method": "dense"}
    config["fingerprint"] = canonical_hash(config)
    (tmp_path / "configuration.json").write_text(json.dumps(config))
    (tmp_path / "prepared.jsonl").write_text(json.dumps(task) + "\n")
    (tmp_path / "results.jsonl").write_text(json.dumps(
        {**task, "generation_error": {"type": "TransientError"}}) + "\n")
    monkeypatch.setattr(retry_one_auto, "inside", lambda p: p)
    monkeypatch.setenv("TEST_KEY", "fake")

    class Client:
        class Session:
            def close(self):
                pass
        session = Session()
        def preflight(self):
            pass

    monkeypatch.setattr(retry_one_auto, "create_client", lambda model: Client())
    monkeypatch.setattr(retry_one_auto, "export_results", lambda path: None)

    def generate(tasks, model, directory, **kwargs):
        selected = list(tasks)
        assert model["routing_provider"] == "relace"
        assert kwargs["concurrency"] == 1
        assert selected[0]["retrieved_examples"] == task["retrieved_examples"]
        with (directory / "results.jsonl").open("a") as f:
            f.write(json.dumps({**selected[0], "generation_error": None,
                                "actual_provider": "Relace"}) + "\n")

    monkeypatch.setattr(retry_one_auto, "generate_tasks", generate)
    retry_one_auto.retry(tmp_path, "failed", allow_paid=True, provider="relace")
    assert read_jsonl(tmp_path / "provider_switches.jsonl")[-1]["new_routing_provider"] == "relace"


def test_retry_rag_refuses_changed_prepared_task(tmp_path, monkeypatch):
    config = {"model": {"provider": "openrouter", "routing_provider": "baidu",
                        "api_key_env": "TEST_KEY"}}
    config["fingerprint"] = canonical_hash(config)
    (tmp_path / "configuration.json").write_text(json.dumps(config))
    (tmp_path / "prepared.jsonl").write_text(json.dumps(
        {"workflow_id": "failed", "user_prompt": "changed"}) + "\n")
    (tmp_path / "results.jsonl").write_text(json.dumps(
        {"workflow_id": "failed", "user_prompt": "original", "generation_error": {"type": "error"}}) + "\n")
    monkeypatch.setattr(retry_one_auto, "inside", lambda p: p)
    monkeypatch.setenv("TEST_KEY", "fake")
    with pytest.raises(ValueError, match="Prepared task differs"):
        retry_one_auto.retry(tmp_path, "failed", allow_paid=True)
