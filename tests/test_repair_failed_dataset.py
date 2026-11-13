import json
from argparse import Namespace

import pytest

from scripts.repair_failed_dataset import (
    digest, fix_description_strings, merge, prepare, read_csv, repair, repair_remaining,
    validate, write_csv,
)


def test_start_end_references_preserve_initial_control_start():
    source = """package P { action def W {
action start : Step;
action end : Step;
first start then start;
first start then end;
first end then done;
} }"""
    fixed, _ = repair(source)
    assert "action startAction : Step;" in fixed
    assert "action endAction : Step;" in fixed
    assert "first start then startAction;" in fixed
    assert "first startAction then endAction;" in fixed
    assert "first endAction then done;" in fixed


def test_builtin_start_without_explicit_start_target_is_not_renamed():
    fixed, _ = repair("package P { action def W { action start : Step; first start then done; } }")
    assert "action startAction : Step;" in fixed
    assert "first start then done;" in fixed


def test_control_words_comments_and_string_content_unchanged():
    source = """package P { action def W {
// action end : Step; first end then done;
action analysis : Step { description = "analysis end start doctor"; }
decide d; fork f; join j;
first start then analysis;
first analysis then d;
if analysis.result then j;
else done;
} }"""
    fixed, _ = repair(source)
    assert '// action end : Step; first end then done;' in fixed
    assert 'description = "analysis end start doctor";' in fixed
    assert "decide d; fork f; join j;" in fixed
    assert "if analysisAction.result then j;" in fixed
    assert "else done;" in fixed


def test_agent_type_collision_changes_type_not_instance():
    source = """package P { action def W {
part def doctor specializes SolutionAgent {}
doctor : doctor;
action check : Step { agent = doctor; }
} }"""
    fixed, changes = repair(source)
    assert "part def Doctor specializes SolutionAgent" in fixed
    assert "doctor : Doctor;" in fixed
    assert "agent = doctor;" in fixed
    assert any(c["kind"] == "agent_type_collision" for c in changes)


def test_name_allocation_and_nested_scope_resolution():
    source = """package library {
action def W {
action endAction : Step;
action end : Step;
first start then end;
}
action def V { action x : Step; first start then x; first x then done; }
}"""
    fixed, _ = repair(source)
    assert "package libraryAction" in fixed
    assert "action endAction2 : Step;" in fixed
    assert "first start then endAction2;" in fixed
    assert "first x then done;" in fixed
    assert repair(fixed)[0] == fixed


@pytest.mark.parametrize("line,expected", [
    (r'    description = "Select \"Books\" from dropdown list."Books\" from dropdown list";',
     r'    description = "Select \"Books\" from dropdown list.";'),
    (r'    description = "Receive a credit application."arrivalRateDistribution\":{\"mean\":1800}";',
     r'    description = "Receive a credit application.";'),
    (r'    :>> description = "Return true."Not OK\", return false.";',
     r'    :>> description = "Return true.";'),
])
def test_remove_only_stray_suffix(line, expected):
    fixed, changes = fix_description_strings(line)
    assert fixed == expected
    assert len(changes) == 1
    assert changes[0]["before"] == line
    assert fix_description_strings(fixed)[0] == fixed


def test_escape_paths_once_and_ignore_comments():
    source = 'description = "Save to %USERPROFILE%\\Documents";\n'
    fixed, _ = repair(source)
    assert fixed == 'description = "Save to %USERPROFILE%\\\\Documents";\n'
    assert repair(fixed)[0] == fixed
    comment = '/*\ndescription = "Save to \\Documents";\n*/'
    assert repair(comment)[0] == comment
    inline = 'description = "Valid."; // quoted comment";'
    assert repair(inline)[0] == inline


def test_isolation_and_merge_preserve_every_other_row_and_original_bytes(tmp_path):
    dataset = tmp_path / "all.csv"
    fields = ["origin", "sysml_model", "detailed_description"]
    rows = [
        {"origin": "valid", "sysml_model": "package Good {}", "detailed_description": "leave alone"},
        {"origin": "bad", "sysml_model": "package library {}", "detailed_description": "also leave alone"},
        {"origin": "timeout", "sysml_model": "package Pending {}", "detailed_description": "leave alone"},
    ]
    write_csv(dataset, fields, rows)
    raw = dataset.read_bytes()
    results = tmp_path / f"parser_check_{digest(dataset)}.jsonl"
    validations = [
        {"origin": "valid", "status": "ok", "valid": True},
        {"origin": "bad", "status": "ok", "valid": False},
        {"origin": "timeout", "status": "timeout", "valid": None},
    ]
    results.write_text("".join(json.dumps(row) + "\n" for row in validations))
    directory = tmp_path / "repairs"
    args = Namespace(dataset=dataset, results=results, directory=directory)
    prepare(args)
    assert dataset.read_bytes() == raw
    assert read_csv(directory / "failed_original.csv")[1] == [rows[1]]
    merge(args)
    merged = read_csv(dataset)[1]
    assert merged[0] == rows[0] and merged[2] == rows[2]
    assert merged[1]["sysml_model"] == "package libraryAction {}"
    assert merged[1]["detailed_description"] == rows[1]["detailed_description"]
    assert (directory / "all_workflows.before_failed_repairs.csv").read_bytes() == raw
    with pytest.raises(ValueError, match="Already merged"):
        merge(args)


def test_shared_validation_loads_once_and_keeps_kernel(monkeypatch, tmp_path):
    events = []

    class Validator:
        def __init__(self, validation_timeout):
            pass

        def _start(self, variant):
            events.append("load")

        def _check(self, text, variant):
            events.append("check")
            return "ok", {"valid": True, "errors": [], "warnings": []}

        def close(self):
            events.append("close")

    monkeypatch.setattr("experiment_runner.evaluators.SyntacticValidity", Validator)
    dataset = tmp_path / "subset.csv"
    write_csv(dataset, ["origin", "sysml_model"], [
        {"origin": "one", "sysml_model": "package One {}"},
        {"origin": "two", "sysml_model": "package Two {}"},
    ])
    args = Namespace(dataset=dataset, output=tmp_path / "validation.jsonl",
                     limit=None, persistent_kernel=True, timeout=60)
    validate(args)
    assert events == ["load", "check", "check", "close"]
    events.clear()
    validate(args)
    assert events == ["close"]


def test_package_action_does_not_reclassify_then():
    fixed, _ = repair("package P { action def W { action package : Step; "
                      "first start then package; first package then done; } }")
    assert "first packageAction then done;" in fixed
    assert "thenAction" not in fixed


def test_remaining_repairs_preserve_agent_and_description():
    source = """package P { action def W {
part def Doctor specializes SolutionAgent {}
doctor : Doctor;
action doctor : Step { agent = doctor; }
action café : Step { description = "café"; }
first start then doctor;
first doctor then café;
} }"""
    fixed, _ = repair_remaining(source, "example")
    assert "action doctorAction : Step { agent = doctor; }" in fixed
    assert "action 'café'" in fixed
    assert "first doctorAction then 'café';" in fixed
    assert 'description = "café";' in fixed
    assert repair_remaining(fixed, "example")[0] == fixed
