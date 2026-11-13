import pytest

from experiment_runner.dataset import LeakageError, ManifestError, check_leakage, load_manifest, select_manifest_rows, \
    load_dataset_rows, create_manifest

from helpers import make_env


def rows(n=2):
    return [{"workflow_id": f"id{i}", "description": f"d{i}", "reference_sysml": f"s{i}"} for i in range(n)]


def test_leakage_by_id_text_and_reference():
    pool = [{"id": "id0", "input": "x", "target": "y"}, {"id": "a", "input": "d1", "target": "y"},
            {"id": "b", "input": "x", "target": "s1"}, {"id": "ok", "input": "x", "target": "y"}]
    with pytest.raises(LeakageError):
        check_leakage(rows(), pool, "error", "examples")
    kept, excluded = check_leakage(rows(), pool, "exclude", "examples")
    assert [k["id"] for k in kept] == ["ok"] and excluded == ["a", "b", "id0"]


def test_manifest_is_immutable_and_detects_dataset_change(tmp_path):
    models, cfg, root = make_env(tmp_path, n=3)
    with pytest.raises(ManifestError):
        create_manifest("m1", cfg["dataset"], load_dataset_rows(cfg["dataset"]), manifests_dir=tmp_path)
    manifest = load_manifest(cfg["manifest"])
    data = load_dataset_rows(cfg["dataset"])
    assert [r["workflow_id"] for r in select_manifest_rows(manifest, data)] == manifest["workflow_ids"]
    data[0]["reference_sysml"] = "changed"
    with pytest.raises(ManifestError):
        select_manifest_rows(manifest, data)
