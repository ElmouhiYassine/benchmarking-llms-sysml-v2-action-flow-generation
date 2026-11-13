"""Opt-in pipeline integration; mocked model calls, no network or embeddings."""
import json
import sqlite3
from pathlib import Path

import pytest

from experiment_runner import runner
from experiment_runner.config import build_run_config, check_compatible, ConfigMismatchError
from experiment_runner.exports import export_all
from experiment_runner.runs import load_run_config
from experiment_runner.store import Store
from helpers import MockClient, StubStrategy, make_env
from run_experiments import parse_args


def simple_workflow():
    return {
        "package": "requestWorkflow",
        "agents": [{"id": "worker", "type": "Worker"}],
        "nodes": [{"id": "start", "type": "start", "name": "Start"},
                  {"id": "receiveRequest", "type": "action", "name": "Receive request",
                   "description": "Receive a request.", "agent": "worker", "outputs": []},
                  {"id": "end", "type": "end", "name": "End"}],
        "edges": [{"from": "start", "to": "receiveRequest"},
                  {"from": "receiveRequest", "to": "end"}],
    }


def execute(tmp_path, text, generation_format="json", **kwargs):
    models, cfg, root = make_env(tmp_path, n=1)
    client = MockClient(default=text)
    result = runner.execute_run(
        model_key="mock", strategy_name="zero_shot", models=models, experiment_cfg=cfg,
        root=root, client_factory=lambda _: client,
        strategy_factory=lambda *args: StubStrategy(),
        generation_format=generation_format, log=lambda *args: None, **kwargs,
    )
    return result, client


def test_json_generation_and_artifacts_are_atomic_and_exportable(tmp_path):
    raw = json.dumps(simple_workflow())
    result, client = execute(tmp_path, raw)
    assert result["completed"] == 1 and result["failed"] == 0
    path = Path(result["run_dir"])
    with sqlite3.connect(path / "state.sqlite") as conn:
        row = conn.execute("SELECT raw_response, generated_sysml, status FROM generations").fetchone()
        artifact = json.loads(conn.execute("SELECT artifact_json FROM json_workflow_artifacts").fetchone()[0])
    assert row[0] == raw
    assert "action receiveRequest : Step" in row[1]
    assert row[2] == "completed"
    assert artifact["validated_workflow"] == simple_workflow()
    assert artifact["json_validation_status"] == "valid"
    assert artifact["generated_sysml"] == row[1]
    assert "SysML" not in client.calls[0]  # current task contains description, not SysML examples
    exported = json.loads((path / "json_workflows.jsonl").read_text())
    assert exported["conversion_status"] == "converted"
    store = Store(path / "state.sqlite", result["run_id"])
    try:
        export_all(store, path, load_run_config(path))
    finally:
        store.close()
    assert json.loads((path / "json_workflows.jsonl").read_text()) == exported


@pytest.mark.parametrize("raw,stage", [
    ("{bad json", "json_parsing"),
    (json.dumps({"package": "incomplete"}), "json_validation"),
])
def test_invalid_json_is_failed_not_completed(tmp_path, raw, stage):
    result, _ = execute(tmp_path, raw)
    assert result["failed"] == 1 and result["completed"] == 0
    path = Path(result["run_dir"])
    record = json.loads((path / "generations.jsonl").read_text())
    artifact = json.loads((path / "json_workflows.jsonl").read_text())
    assert record["raw_response"] == raw
    assert record["generated_sysml"] is None
    assert record["status"] == "failed"
    assert record["cost"] == 0.001
    assert artifact["errors"][0]["stage"] == stage


def test_json_format_has_separate_fingerprint_default_matches_original(tmp_path):
    models, cfg, _ = make_env(tmp_path, n=1)
    factory = lambda *args: StubStrategy()
    args = ("mock", "zero_shot", models, cfg)
    model, rows, strategy, default = runner.prepare(*args, strategy_factory=factory)
    explicit = runner.prepare(*args, strategy_factory=factory, generation_format="sysml")[3]
    from experiment_runner.dataset import load_manifest, rows_fingerprint
    original = build_run_config(
        run_id="run_000", model_cfg=model, strategy_name="zero_shot", strategy=strategy,
        manifest=load_manifest(cfg["manifest"]), test_rows=rows, dataset_cfg=cfg["dataset"],
        experiment_cfg=cfg, rows_fp=rows_fingerprint(rows),
    )
    assert default["config_fingerprint"] == explicit["config_fingerprint"] == original["config_fingerprint"]
    json_config = runner.prepare(*args, generation_format="json")[3]
    with pytest.raises(ConfigMismatchError):
        check_compatible(default, json_config)
    assert parse_args([]).generation_format == "sysml"


def test_default_and_explicit_direct_sysml_produce_identical_records(tmp_path):
    from experiment_runner.postprocess import repair_identifiers
    from experiment_runner.extract import extract_sysml
    source = "```sysml\npackage workflow { action def runWorkflow { first start then done; } }\n```"
    for fmt in ("sysml", "json"):
        (tmp_path / fmt).mkdir()
    # Omit the flag for one invocation by directly using the runner's default.
    models, cfg, root = make_env(tmp_path / "json", n=1)
    default = runner.execute_run(
        model_key="mock", strategy_name="zero_shot", models=models, experiment_cfg=cfg,
        root=root, client_factory=lambda _: MockClient(default=source),
        strategy_factory=lambda *args: StubStrategy(), log=lambda *args: None,
    )
    explicit, _ = execute(tmp_path / "sysml", source, generation_format="sysml")
    for result in (default, explicit):
        path = Path(result["run_dir"])
        record = json.loads((path / "generations.jsonl").read_text())
        assert record["raw_response"] == source
        assert record["generated_sysml"] == repair_identifiers(extract_sysml(source)).text
        assert not (path / "json_workflows.jsonl").exists()


def test_json_rag_preserves_retrieval_and_sysml_examples(tmp_path, monkeypatch):
    import csv
    from experiment_runner.strategies import RagStrategy
    models, cfg, _ = make_env(tmp_path, n=1)
    corpus = tmp_path / "corpus.csv"
    reference = "package referenceExample { action def referenceFlow {} }"
    with corpus.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["origin", "detailed_description", "sysml_model"])
        writer.writeheader()
        writer.writerow({"origin": "example1", "detailed_description": "Example description",
                         "sysml_model": reference})
    cfg["strategies"]["rag"] = {
        "retrieval_method": "keyword", "top_k": 3,
        "corpus": {"id": "test", "paths": [str(corpus)]},
    }
    calls = []
    def retrieve(self, row):
        calls.append(row)
        return [{**self.corpus[0], "similarity": 0.9}]
    monkeypatch.setattr(RagStrategy, "retrieve", retrieve)
    _, rows, strategy, config = runner.prepare("mock", "rag", models, cfg, generation_format="json")
    strategy.setup()
    bundle = strategy.build(rows[0])
    assert calls == [rows[0]]
    assert reference in bundle.user_prompt
    assert "SysML reference:" in bundle.user_prompt
    assert "never SysML" in bundle.user_prompt
    assert bundle.retrieved_examples[0]["sysml"] == reference
    assert bundle.retrieval_config["top_k"] == 3
    assert config["rag"] == bundle.retrieval_config
    assert "<<RETRIEVED_SYSML>>" in config["prompt"]["user_template"]


def test_fixed_json_examples_validate():
    from json_workflow.examples import fixed_examples
    from json_workflow.validator import validate_workflow
    for example in fixed_examples():
        validated = validate_workflow(example["target"])
        assert validate_workflow(validated) == validated


def test_system_prompt_contains_valid_generic_json_examples():
    from json_workflow.prompt import build_system_prompt
    from json_workflow.validator import validate_workflow
    prompt = build_system_prompt()
    decoder = json.JSONDecoder()
    examples = []
    for section in prompt.split("\nJSON:\n")[1:]:
        example, _ = decoder.raw_decode(section)
        validate_workflow(example)
        examples.append(example)
    assert len(examples) == 1
    assert examples[0]["nodes"][1]["id"] == "actionA"
    assert examples[0]["nodes"][1]["split"] == "parallel"


def test_conversion_error_is_distinct(monkeypatch):
    from json_workflow import pipeline
    def fail(_):
        raise pipeline.WorkflowConversionError("template failure")
    monkeypatch.setattr(pipeline, "workflow_to_sysml", fail)
    text, artifact = pipeline.process_response(json.dumps(simple_workflow()))
    assert text is None
    assert artifact["json_validation_status"] == "valid"
    assert artifact["errors"][0]["stage"] == "sysml_conversion"


def test_failed_json_uses_existing_evaluation_validity_gate(tmp_path, monkeypatch):
    from experiment_runner.evaluation import evaluate_run
    from experiment_runner.evaluators import SyntacticValidity, SemanticSimilarity
    result, _ = execute(tmp_path, "{invalid")
    syntax = SyntacticValidity()
    # Empty/failed generation requires no live kernel.
    monkeypatch.setattr(syntax, "open", lambda: None)
    stats = evaluate_run(
        result["run_dir"], [syntax, SemanticSimilarity()], version="json-test",
        only_completed=False, log=lambda *args: None,
    )
    assert stats["syntactic_validity"]["ok"] == 1
    assert stats["semantic_similarity"]["skipped"] == 1
    with sqlite3.connect(Path(result["run_dir"]) / "evaluations/evaluations.sqlite") as conn:
        metrics = json.loads(conn.execute(
            "SELECT metrics_json FROM evaluations WHERE evaluator_name='syntactic_validity'"
        ).fetchone()[0])
    assert metrics["valid"] is False
