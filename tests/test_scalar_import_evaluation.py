import json

import pytest

from experiments.rag_retrieval.runner import canonical_hash, latest_rows
from scripts import evaluate_scalar_import as scalar


@pytest.mark.parametrize(
    ("text", "added"),
    [
        ("package P {}", True),
        ("private import ScalarValues::*;\npackage P {}", False),
        ("// import ScalarValues::*;\npackage P {}", True),
        ("package P { private import ScalarValues::*; }", True),
        ("private import ScalarValues::Boolean;\npackage P {}", True),
        ("", False),
    ],
)
def test_add_scalar_import(text, added):
    result, was_added = scalar.add_scalar_import(text)
    assert was_added is added
    assert result == ("private import ScalarValues::*;\n" + text if added else text)


def test_recheck_only_invalid_and_resume(tmp_path, monkeypatch):
    monkeypatch.setattr(scalar, "inside", lambda path: path)
    run = tmp_path / "run"
    baseline = run / "evaluations" / "raw_example"
    baseline.mkdir(parents=True)
    source = [
        {"workflow_id": str(i), "generated_sysml_raw": f"package P{i} {{}}",
         "reference_sysml": f"package P{i} {{}}"}
        for i in range(3)
    ]
    base = [
        {**r, "generation_sha256": canonical_hash(r), "valid": i == 0,
         "validation": {"raw_status": "ok"},
         "similarity": {"action_similarity": 0.8 if i == 0 else 0,
                        "workflow_similarity": 0.7 if i == 0 else 0,
                        "structural_similarity": 0.9 if i == 0 else 0}}
        for i, r in enumerate(source)
    ]
    (run / "configuration.json").write_text(json.dumps({"test_ids": ["0", "1", "2"]}))
    (run / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in source))
    (baseline / "configuration.json").write_text(json.dumps({
        "post_repair": False, "code_fingerprint": scalar.code_fingerprint(),
        "load_mosaico_library": False, "validation_timeout": 60, "scoring": "continuous",
    }))
    (baseline / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in base))
    original = (baseline / "results.jsonl").read_text()
    seen = []

    class Syntax:
        def __init__(self, **kwargs):
            assert kwargs["load_mosaico_library"] is False

        def evaluate(self, record, context):
            text = record["generated_sysml"]
            seen.append(text)
            return {"valid": "P1" in text, "raw_status": "ok"}, "ok"

        def close(self):
            pass

    class Semantic:
        def __init__(self, **kwargs):
            pass

        def evaluate(self, record, context):
            assert record["generated_sysml"].startswith("private import ScalarValues::*;")
            return {"action_similarity": 0.6, "workflow_similarity": 0.5,
                    "structural_similarity": 0.3}, "ok"

    monkeypatch.setattr(scalar, "SyntacticValidity", Syntax)
    monkeypatch.setattr(scalar, "SemanticSimilarity", Semantic)
    output = scalar.evaluate(run, baseline, workers=2)
    summary = json.loads((output / "summary.json").read_text())
    assert len(seen) == 2 and all("P0" not in text for text in seen)
    assert summary["reused_baseline_valid"] == 1
    assert summary["rechecked_baseline_invalid"] == 2
    assert summary["newly_valid"] == 1
    assert summary["after_scalar_import"]["valid_count"] == 2
    assert summary["after_scalar_import"]["object_similarity_overall"] == pytest.approx(1.4 / 3)
    assert summary["after_scalar_import"]["structural_similarity_valid_only"] == pytest.approx(0.6)
    assert len(latest_rows(output / "results.jsonl")) == 2
    assert (baseline / "results.jsonl").read_text() == original
    seen.clear()
    assert scalar.evaluate(run, baseline, workers=2) == output
    assert not seen

    source[0]["generated_sysml_raw"] = "changed"
    (run / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in source))
    with pytest.raises(ValueError, match="fingerprint"):
        scalar.evaluate(run, baseline, workers=2)
