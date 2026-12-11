import csv
import json
import subprocess
import sys

import pytest

pytest.importorskip("langdetect")

from dataset_generation.sapsam.run_transformation import run_bpmn_batch_transform_folder
from dataset_generation.sapsam.select_bpmns import select


def test_enrichment_dry_run_does_not_create_outputs(tmp_path):
    source = tmp_path / "source.csv"
    with source.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["origin", "sysml_model"])
        writer.writeheader()
        writer.writerow({"origin": "test::1", "sysml_model": "package P { action def A {} }"})
    output, state, log = (tmp_path / name for name in ("output.csv", "state.sqlite", "run.log"))
    result = subprocess.run(
        [
            sys.executable, "-m", "dataset_generation.enrich_openrouter",
            "--input", str(source), "--output", str(output), "--state", str(state),
            "--log", str(log), "--dataset", "SAP-SAM", "--model", "test-model", "--dry-run",
        ],
        capture_output=True, text=True, check=True,
    )
    assert "Total workflows: 1" in result.stdout
    assert not any(path.exists() for path in (output, state, log))


def test_select_and_convert_synthetic_bpmn(tmp_path):
    models = tmp_path / "models"
    models.mkdir()
    model = {
        "resourceId": "diagram",
        "stencil": {"id": "BPMNDiagram"},
        "childShapes": [{
            "resourceId": "pool",
            "stencil": {"id": "Pool"},
            "properties": {"name": "Order process"},
            "childShapes": [{
                "resourceId": "task",
                "stencil": {"id": "Task"},
                "properties": {
                    "name": "Review the customer order",
                    "documentation": "The employee checks the customer order and confirms the details.",
                },
            }],
        }],
    }
    with (models / "0.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["Model JSON"])
        writer.writeheader()
        writer.writerow({"Model JSON": json.dumps(model)})
        writer.writerow({"Model JSON": json.dumps({"stencil": {"id": "Other"}})})
        writer.writerow({"Model JSON": "invalid"})

    index = tmp_path / "bpmns.csv"
    select(models, index)
    with index.open(newline="", encoding="utf-8") as handle:
        assert list(csv.DictReader(handle)) == [{"csv_name": "0.csv", "row_index": "0"}]

    output = tmp_path / "converted"
    run_bpmn_batch_transform_folder(str(models), bpmns_index_csv=str(index), output_dir=output)
    with (output / "sapsam_sysmlv2.csv").open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["origin"] == "sapsam::0::0"
    assert "Reviewthecustomerorder" in rows[0]["sysml_model"]
    with pytest.raises(FileExistsError):
        run_bpmn_batch_transform_folder(str(models), bpmns_index_csv=str(index), output_dir=output)
    with pytest.raises(FileExistsError):
        select(models, index)


def test_converter_rejects_missing_indexed_file(tmp_path):
    models = tmp_path / "models"
    models.mkdir()
    (models / "present.csv").write_text("Model JSON\n", encoding="utf-8")
    index = tmp_path / "index.csv"
    index.write_text("csv_name,row_index\nmissing.csv,0\n", encoding="utf-8")
    output = tmp_path / "converted"
    with pytest.raises(ValueError, match="missing source CSV"):
        run_bpmn_batch_transform_folder(str(models), bpmns_index_csv=str(index), output_dir=output)
    assert not (output / "sapsam_sysmlv2.csv").exists()
