import csv
import json

import pytest

from scripts.regenerate_descriptions import (
    build_prompt, export_csv, load_selected, validate_description,
)


def test_quotes_backslashes_newlines_and_braces_round_trip(tmp_path):
    sysml = 'package P { action a { description = "Click \\"Edit\\" on user\'s page."; } }\n'
    row = {"workflow_id": "worfbench::a", "sysml_model": sysml}
    path = tmp_path / "input.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=row)
        writer.writeheader()
        writer.writerow(row)
    assert load_selected(path) == [row]
    assert sysml in build_prompt(sysml)
    assert build_prompt(sysml, cover_all=True).endswith(sysml + "\n")
    assert "disconnected" in build_prompt(sysml, cover_all=True)
    assert json.loads(json.dumps(build_prompt(sysml))) == build_prompt(sysml)
    description = 'The user clicks "Edit", then opens the user\'s page.\nThe process ends.'
    export_csv(tmp_path / "output.csv", [row], {"worfbench::a": {"description": description}})
    with (tmp_path / "output.csv").open(newline="") as handle:
        assert list(csv.DictReader(handle)) == [{**row, "detailed_description": description}]


@pytest.mark.parametrize("reason", ["length", "error", None, "content_filter"])
def test_rejects_non_stop_even_with_nonempty_text(reason):
    with pytest.raises(ValueError, match="Incomplete"):
        validate_description({"finish_reason": reason, "text": "The process begins."}, 1)


def test_rejects_short_or_unfinished_descriptions():
    with pytest.raises(ValueError, match="short"):
        validate_description({"finish_reason": "stop", "text": "The process begins with opening"}, 15)
    with pytest.raises(ValueError, match="punctuation"):
        validate_description({"finish_reason": "stop", "text": "The user starts the process by opening the page"}, 1)
    assert validate_description({
        "finish_reason": "stop",
        "text": "The user opens the requested page and then closes it.",
    }, 2)


def test_empty_workflows_do_not_require_invented_actions():
    assert validate_description({
        "finish_reason": "stop",
        "text": "The workflow is empty and contains no defined behavior.",
    }, 0)
