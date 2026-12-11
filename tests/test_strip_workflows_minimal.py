import csv

import pytest

from scripts import strip_workflows_minimal as minimal

SAPSAM = """private import ScalarValues::*;
private import MOSAICO::*;

package Commute {

    action def Commute {

        part def Student specializes SolutionAgent {
        }

        coordinator : Student;
        license : Student;

        action begin : Step {
            description = "Begin } the commute; really.";
            agent = coordinator;
        }

        action check : Step {
            :>> description = "Return true if satisfied.";
            :>> agent = coordinator;
            licenseAgent = license;
            out result : Boolean;
        }

        action drive : Step {
            description = "Drive.";
            agent = coordinator;
        }

        decide choice;

        first start then begin;
        first begin then check;
        first check then choice;
        first choice;
            if check.result then drive;
            else done;
        first drive then done;
    }
}
"""

SOPBENCH = """private import MOSAICO::*;
private import ScalarValues::*;

package bank {

    action def run {

        part def WorkflowAgent specializes SolutionAgent {
        }

        workflowAgent : WorkflowAgent;

        action lookup {
            description = "Looks up.";
            agent = workflowAgent;
            out success;
        }

        action pay {
            description = "Pays.";
            agent = workflowAgent;
            out success;
        }

        decide found;

        first start then lookup;
        first lookup then found;
        first found;
            if lookup.success then pay;
            else done;
        first pay then done;
    }
}
"""

WORFBENCH = """package Shop {

    action def Buy {

        first start;

        then action search {
            description = "Search { for } items.";
        }
        then action pay {
            description = "Pay.";
        }

        then done;
    }
}
"""


def stripped(text):
    return minimal.strip_sysml(text)


def test_sapsam_agents_steps_and_descriptions_are_removed():
    result = stripped(SAPSAM)
    for token in ("MOSAICO", "Step", "SolutionAgent", "agent", "description", "part def"):
        assert token not in result
    assert "action begin;" in result
    assert "action drive;" in result


def test_boolean_output_is_kept_with_scalar_import_and_agent_reassignment_dropped():
    result = stripped(SAPSAM)
    assert "private import ScalarValues::*;" in result
    assert "licenseAgent" not in result
    assert "action check {\n            out result : Boolean;\n        }" in result


def test_scalar_import_dropped_when_unused():
    result = stripped(SOPBENCH)
    assert "import" not in result
    assert "out success;" in result
    assert "agent" not in result.replace("workflowAgent", "")


def test_inline_then_actions_and_braces_inside_strings():
    result = stripped(WORFBENCH)
    assert "then action search;" in result
    assert "then action pay;" in result
    assert '"' not in result


@pytest.mark.parametrize("text", [SAPSAM, SOPBENCH, WORFBENCH])
def test_parse_is_unchanged_and_idempotent(text):
    result = stripped(text)
    assert minimal.first_difference(
        minimal.parse_signature(text), minimal.parse_signature(result)
    ) is None
    assert stripped(result) == result


def test_already_minimal_text_is_unchanged():
    text = "package P {\n    action def W {\n        action a;\n        first start then a;\n        first a then done;\n    }\n}\n"
    assert stripped(text) == text


def test_direct_solution_agent_instance_is_removed():
    text = ("package P {\n"
            "    action def W {\n"
            "        solutionAgent : SolutionAgent;\n"
            "        action a : Step { agent = solutionAgent; }\n"
            "    }\n}\n")
    result = stripped(text)
    assert "SolutionAgent" not in result
    assert "solutionAgent" not in result
    assert "action a;" in result


def test_transform_writes_new_csv_and_refuses_to_overwrite(tmp_path):
    source = tmp_path / "all.csv"
    with source.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream, fieldnames=["origin", "user_prompt", "sysml_model", "detailed_description"]
        )
        writer.writeheader()
        writer.writerow({"origin": "a", "user_prompt": "p", "sysml_model": SAPSAM,
                         "detailed_description": "d"})
    before = source.read_bytes()
    target = tmp_path / "minimal.csv"

    minimal.main(["transform", "--input", str(source), "--output", str(target)])

    assert source.read_bytes() == before
    rows = list(csv.DictReader(target.open(newline="", encoding="utf-8")))
    assert rows[0]["user_prompt"] == "p" and rows[0]["detailed_description"] == "d"
    assert "MOSAICO" not in rows[0]["sysml_model"]
    audit = (tmp_path / "minimal.audit.json").read_text()
    assert '"parse_mismatches": 0' in audit
    with pytest.raises(SystemExit):
        minimal.main(["transform", "--input", str(source), "--output", str(target)])


def test_quoted_action_names_are_stripped():
    text = (
        "package P {\n    action def W {\n        first start;\n\n"
        "        then action 'findFr\u00e4nzi' {\n            description = \"Find.\";\n        }\n"
        "        then done;\n    }\n}\n"
    )
    result = stripped(text)
    assert "then action 'findFr\u00e4nzi';" in result
    assert "description" not in result
