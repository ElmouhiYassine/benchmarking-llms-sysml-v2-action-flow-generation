import json

import pytest

from experiment_runner import clients
from experiments.rag_retrieval.runner import read_jsonl
from rag_experiments import run_replication


def test_provider_switch_is_audited_and_explicit(tmp_path, monkeypatch):
    cfg = {
        "evaluation_size": 3, "fresh_cohort": True, "prompt_variant": "minimal",
        "results_dir": str(tmp_path), "dataset": "unused.csv",
    }
    model = {
        "model_id": "deepseek/example", "routing_provider": "relace",
        "provider": "openrouter", "api_key_env": "TEST_API_KEY",
    }
    rows = [{"workflow_id": str(i), "description": "A workflow",
             "reference_sysml": "package A {}"} for i in range(3)]
    monkeypatch.setenv("TEST_API_KEY", "test")
    monkeypatch.setattr(run_replication, "load_json", lambda path: (
        cfg if str(path).endswith("config.json") else json.loads(path.read_text())))
    monkeypatch.setattr(run_replication, "inside", lambda path: path)
    monkeypatch.setattr(run_replication, "inputs", lambda config: ([], rows, {"sha256": "corpus"}))
    monkeypatch.setattr(run_replication, "baseline_model", lambda config, tests: model)
    monkeypatch.setattr(run_replication, "sha256_file", lambda path: "dataset")
    monkeypatch.setattr(run_replication, "export_results", lambda directory: None)

    class Client:
        class Session:
            def close(self):
                pass

        session = Session()

        def preflight(self):
            pass

    monkeypatch.setattr(clients, "create_client", lambda model: Client())
    calls = []

    def generate(tasks, generation_model, directory, **kwargs):
        calls.append((list(tasks), generation_model))

    monkeypatch.setattr(run_replication, "generate_tasks", generate)
    args = ["--config", "config.json", "--method", "few_shot",
            "--limit", "3", "--allow-paid"]
    run_replication.main(args)
    directory = tmp_path / "few_shot_3"
    original_config = (directory / "configuration.json").read_text()
    (directory / "results.jsonl").write_text(json.dumps({
        "workflow_id": "0", "generation_error": None, "actual_provider": "Relace"}) + "\n")

    run_replication.main(args + ["--resume", "--retry-failed", "--resume-provider", "baidu"])
    assert (directory / "configuration.json").read_text() == original_config
    events = read_jsonl(directory / "provider_switches.jsonl")
    assert len(events) == 1
    assert (events[0]["previous_routing_provider"], events[0]["new_routing_provider"]) == (
        "relace", "baidu")
    assert events[0]["saved_successful_generations"] == 1
    assert calls[-1][1]["routing_provider"] == "baidu"
    assert all(task["routing_provider"] == "baidu" for task in calls[-1][0])
    assert read_jsonl(directory / "results.jsonl")[0]["actual_provider"] == "Relace"

    with pytest.raises(ValueError, match="specify --resume-provider"):
        run_replication.main(args + ["--resume"])
    run_replication.main(args + ["--resume", "--resume-provider", "baidu"])
    assert len(read_jsonl(directory / "provider_switches.jsonl")) == 1
    run_replication.main(args + ["--resume", "--resume-provider", "relace"])
    assert len(read_jsonl(directory / "provider_switches.jsonl")) == 2


def test_provider_switch_requires_resume():
    with pytest.raises(SystemExit):
        run_replication.main(["--method", "few_shot", "--resume-provider", "baidu"])
