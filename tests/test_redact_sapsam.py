import csv

import pytest

from scripts.redact_sapsam import redact


def test_redacts_only_sapsam_fields_and_preserves_rows(tmp_path):
    source = tmp_path / "source.csv"
    output = tmp_path / "output.csv"
    fields = ["origin", "user_prompt", "sysml_model", "detailed_description", "rag_stratum"]
    rows = [
        dict(zip(fields, ["sapsam::0::1", "prompt", "model", "description", "complex"])),
        dict(zip(fields, ["worfbench::1", "other", "workflow", "text", "sequential"])),
    ]
    with source.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    assert redact(source, output) == (2, 1)
    with output.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == fields
        result = list(reader)
    assert result[0] == dict(zip(fields, ["sapsam::0::1", "", "", "", ""]))
    assert result[1] == rows[1]
    with pytest.raises(FileExistsError):
        redact(source, output)
