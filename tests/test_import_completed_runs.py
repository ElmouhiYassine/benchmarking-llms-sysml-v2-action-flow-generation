import json

import pytest

from rag_experiments import prepare_import_completed as imports


def test_prepares_imports_without_overwriting_source(tmp_path, monkeypatch):
    monkeypatch.setattr(imports, "inside", lambda path: path)
    source = tmp_path / "zero_shot_500"
    source.mkdir()
    (source / "configuration.json").write_text('{"post_repair": false}')
    rows = [
        {"workflow_id": "missing", "generated_sysml_raw": "package P {}"},
        {"workflow_id": "present", "generated_sysml_raw":
         "private import MOSAICO::*;\nprivate import ScalarValues::*;\npackage P {}"},
    ]
    original = "".join(json.dumps(row) + "\n" for row in rows)
    (source / "results.jsonl").write_text(original)
    destination = imports.prepare(source, 2)
    completed = imports.latest_rows(destination / "results.jsonl")
    assert (source / "results.jsonl").read_text() == original
    assert completed[0]["import_completion"]["added"] == ["MOSAICO", "ScalarValues"]
    assert completed[1]["generated_sysml_raw"] == rows[1]["generated_sysml_raw"]
    assert completed[1]["import_completion"]["added"] == []
    assert all(r["original_generated_sysml_raw"] == old["generated_sysml_raw"]
               for r, old in zip(completed, rows))
    assert imports.load_json(destination / "configuration.json")["post_repair"] is True
    with pytest.raises(FileExistsError):
        imports.prepare(source, 2)


def test_incomplete_generation_is_not_copied(tmp_path, monkeypatch):
    monkeypatch.setattr(imports, "inside", lambda path: path)
    source = tmp_path / "few_shot_500"
    source.mkdir()
    (source / "results.jsonl").write_text("")
    with pytest.raises(ValueError, match="completed generations"):
        imports.prepare(source, 500)
    assert not source.with_name("few_shot_500_imports_only").exists()
