import pytest
import sys
import types

from experiments.rag_retrieval.corpus import exclude_test_leakage
from experiment_runner.evaluators import SyntacticValidity
from experiments.rag_retrieval.prompt import build_rag_prompts
from prompts import minimal_workflow
from prompts.few_shot_detailed_description import build_system_prompt
from rag_experiments import run_experiment, run_replication


def test_deepseek_baidu_config_pins_separate_provider():
    from experiments.rag_retrieval.runner import load_json
    cfg = load_json(run_experiment.HERE / "config_deepseek_baidu_historical_minimal.json")
    original = load_json(run_experiment.HERE / "config_deepseek_historical_minimal.json")
    model = run_experiment.baseline_model(cfg, [])
    assert (model["model_id"], model["routing_provider"]) == (
        "deepseek/deepseek-v4.1-flash", "baidu")
    assert cfg["results_dir"] != original["results_dir"]
    for key in ("dataset", "corpus", "evaluation_size", "prompt_variant", "retrieval_policy"):
        assert cfg[key] == original[key]


def test_syntactic_validator_can_skip_mosaico_library(monkeypatch):
    calls = []

    class Kernel:
        def shutdown_kernel(self, now=True):
            pass

    class Client:
        def stop_channels(self):
            pass

    client = Client()
    module = types.ModuleType("utils.sysml")
    module.start_sysml_kernel = lambda: (Kernel(), client)
    module.load_mosaico_library = lambda *args: calls.append(args)
    monkeypatch.setitem(sys.modules, "utils.sysml", module)

    evaluator = SyntacticValidity(load_mosaico_library=False)
    assert evaluator._start("raw") is client
    assert calls == []
    evaluator.close()


def test_syntactic_validator_loads_mosaico_by_default(monkeypatch):
    calls = []

    class Kernel:
        def shutdown_kernel(self, now=True):
            pass

    module = types.ModuleType("utils.sysml")
    class Client:
        def stop_channels(self):
            pass

    module.start_sysml_kernel = lambda: (Kernel(), Client())
    module.load_mosaico_library = lambda *args: calls.append(args)
    monkeypatch.setitem(sys.modules, "utils.sysml", module)

    evaluator = SyntacticValidity()
    evaluator._start("raw")
    assert len(calls) == 1
    evaluator.close()


def test_select_cohort_offset_and_bounds():
    rows = list(range(50))
    assert run_experiment.select_cohort(rows, {"evaluation_offset": 10}, 30) == list(range(10, 40))
    assert run_experiment.select_cohort(rows, {}, 10) == list(range(10))
    for offset, limit in [(-1, 10), (40, 30), (True, 1), (10, 0)]:
        with pytest.raises(ValueError):
            run_experiment.select_cohort(rows, {"evaluation_offset": offset}, limit)


def test_replication_accepts_configured_full_size(monkeypatch):
    class InputsReached(Exception):
        pass

    monkeypatch.setattr(run_replication, "load_json", lambda path: {
        "evaluation_size": 64977, "results_dir": "rag_experiments/results/test-unused"})
    def stop_at_inputs(cfg):
        raise InputsReached
    monkeypatch.setattr(run_replication, "inputs", stop_at_inputs)
    with pytest.raises(InputsReached):
        run_replication.main(["--method", "few_shot", "--limit", "64977", "--prepare-only"])
    with pytest.raises(SystemExit):
        run_replication.main(["--method", "few_shot", "--limit", "64976", "--prepare-only"])


def test_corpus_validation_skip_requires_matching_fingerprint():
    cfg = {"corpus_validation_attestation": {
        "policy": "skip_parser_validation", "corpus_sha256": "expected"}}
    result = run_experiment.corpus_validation_attestation(cfg, {"sha256": "expected"})
    assert result["parser_validation_performed_by_this_run"] is False
    assert result["policy"] == "skip_parser_validation"
    with pytest.raises(ValueError, match="fingerprint"):
        run_experiment.corpus_validation_attestation(cfg, {"sha256": "changed"})
    cfg["corpus_validation_attestation"]["policy"] = "unknown"
    with pytest.raises(ValueError, match="Unknown"):
        run_experiment.corpus_validation_attestation(cfg, {"sha256": "expected"})


def test_exact_only_rejects_normalized_duplicates_but_keeps_similar():
    tests = [{"workflow_id": "test::1", "description": "Review the order and approve it",
              "reference_sysml": "package Test {}"}]
    corpus = [
        {"id": "copy", "origin": "copy", "input": "  REVIEW the order and approve it ",
         "target": "package Other {}"},
        {"id": "code", "origin": "code", "input": "Different process",
         "target": "PACKAGE test {}"},
        {"id": "test::1", "origin": "test::1", "input": "Unique process",
         "target": "package Unique {}"},
        {"id": "similar", "origin": "similar", "input": "Review the order and approve it now",
         "target": "package Similar {}"},
    ]
    kept, excluded = exclude_test_leakage(corpus, tests, exact_only=True)
    assert [row["id"] for row in kept] == ["similar"]
    assert {row["id"] for row in excluded} == {"copy", "code", "test::1"}
    assert all(row["max_test_description_tfidf"] is None for row in excluded)


def test_default_policy_still_excludes_lexical_near_duplicates():
    tests = [{"workflow_id": "test", "description": "Review the order and approve it",
              "reference_sysml": "package Test {}"}]
    corpus = [{"id": "similar", "origin": "similar",
               "input": "Review the order and approve it now", "target": "package Other {}"}]
    kept, excluded = exclude_test_leakage(corpus, tests, threshold=0.1)
    assert not kept
    assert "tfidf_near_duplicate" in excluded[0]["reasons"]


@pytest.mark.parametrize("policy,exact", [("exact_only", True), ("lexical_threshold", False)])
def test_inputs_selects_leakage_policy(monkeypatch, policy, exact):
    import experiment_runner.dataset

    monkeypatch.setattr(run_experiment, "load_corpus",
                        lambda path: ([{"id": "corpus"}], {"sha256": "hash"}))
    monkeypatch.setattr(experiment_runner.dataset, "load_dataset_rows",
                        lambda config: [{"workflow_id": "test"}])
    seen = []
    monkeypatch.setattr(run_experiment, "exclude_test_leakage",
                        lambda corpus, tests, **kwargs: (seen.append(kwargs) or corpus, []))
    cfg = {"corpus": "corpus.csv", "dataset": "test.csv", "evaluation_size": 1,
           "near_duplicate_threshold": 0.8, "top_k": 2, "candidate_k": 20,
           "leakage_policy": policy}
    run_experiment.inputs(cfg)
    assert seen[0]["exact_only"] is exact
    cfg["leakage_policy"] = "invalid"
    with pytest.raises(ValueError, match="Unknown leakage policy"):
        run_experiment.inputs(cfg)


def test_minimal_prompts_and_examples():
    assert minimal_workflow.SYSTEM_PROMPT == build_system_prompt()
    assert len(minimal_workflow.FIXED_EXAMPLES) == 3
    for example in minimal_workflow.FIXED_EXAMPLES:
        for forbidden in ("MOSAICO", "SolutionAgent", ": Step", "description =", "agent ="):
            assert forbidden not in example["target"]
    examples = [{"id": "one", "input": "example", "target": "package A {}"}]
    system, user = build_rag_prompts("test query", examples, prompt_variant="minimal")
    assert system == minimal_workflow.SYSTEM_PROMPT
    assert "test query" in user and "package A {}" in user
    with pytest.raises(ValueError, match="Unknown prompt variant"):
        build_rag_prompts("test", examples, prompt_variant="invalid")


@pytest.mark.parametrize("method", ["zero_shot", "few_shot"])
def test_replication_prepares_ten_minimal_examples(tmp_path, monkeypatch, method):
    cfg = {"fresh_cohort": True, "evaluation_size": 10, "prompt_variant": "minimal",
           "dataset": "dataset.csv", "corpus": "corpus.csv", "results_dir": str(tmp_path)}
    tests = [{"workflow_id": str(i), "description": f"case {i}",
              "reference_sysml": "package Reference {}"} for i in range(10)]
    monkeypatch.setattr(run_replication, "load_json", lambda path: cfg)
    monkeypatch.setattr(run_replication, "inputs", lambda config: ([], tests, {"sha256": "corpus"}))
    monkeypatch.setattr(run_replication, "baseline_model",
                        lambda config, rows: {"model_id": "test", "routing_provider": "test"})
    monkeypatch.setattr(run_replication, "inside", lambda path: path)
    monkeypatch.setattr(run_replication, "sha256_file", lambda path: "hash")
    run_replication.main(["--method", method, "--limit", "10", "--prepare-only"])
    import json
    tasks = json.loads((tmp_path / f"{method}_10" / "frozen_tasks.json").read_text())
    assert len(tasks) == 10
    assert [task["workflow_id"] for task in tasks] == [str(i) for i in range(10)]
    assert tasks[0]["system_prompt"] == minimal_workflow.SYSTEM_PROMPT
    assert len(tasks[0]["retrieved_examples"]) == (3 if method == "few_shot" else 0)
    assert all("MOSAICO" not in e["sysml"] for e in tasks[0]["retrieved_examples"])
