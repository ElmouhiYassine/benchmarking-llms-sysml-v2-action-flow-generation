from experiment_runner.postprocess import repair_identifiers

SRC = '''private import MOSAICO::*;
package library {
  action def Flow {
    part def workflowCoordinator specializes SolutionAgent {}
    workflowCoordinator : workflowCoordinator;
    action send : Step { description = "send the end of the library"; agent = workflowCoordinator; out result : Boolean; }
    action check : Step { agent = workflowCoordinator; }
    decide join;
    fork end;
    first start then send;
    first send then join;
    first join;
    if send.result == true then check;
    else end;
    first check then done;
  }
}
'''


def test_repair_renames_names_not_keywords():
    out = repair_identifiers(SRC)
    t = out.text
    assert "package library_ {" in t
    assert "action send_ : Step" in t and "first start then send_;" in t and "send_.result" in t
    assert "decide join_;" in t and "fork end_;" in t and "else end_;" in t
    assert 'description = "send the end of the library";' in t
    assert "part def workflowCoordinatorType specializes" in t
    assert "workflowCoordinator : workflowCoordinatorType;" in t
    assert t.count("agent = workflowCoordinator;") == 2


def test_agent_type_conflicts_with_action_name():
    t = repair_identifiers("package p { action def A { part def worker specializes SolutionAgent {} w : worker; "
                           "action worker : Step { agent = w; } first start then worker; } }").text
    assert "part def workerType" in t and "w : workerType;" in t and "action worker :" in t


def test_clean_input_unchanged_and_idempotent():
    clean = repair_identifiers(SRC).text
    again = repair_identifiers(clean)
    assert again.text == clean and not again.changes


def test_missing_imports_added_before_package():
    t = repair_identifiers("package p { action def A { } }").text
    assert t.startswith("private import MOSAICO::*;\nprivate import ScalarValues::*;\npackage p")
    t2 = repair_identifiers("private import ScalarValues::*;\npackage p { }").text
    assert t2.count("ScalarValues") == 1 and "private import MOSAICO::*;\npackage p" in t2


def test_missing_guard_outputs_are_declared_with_inferred_types():
    source = """package p {
  action def A {
    action inspect : Step {
      ::> description = "Inspect";
    }
    action classify : Step {
      ::> description = "Classify";
    }
    decide inspectDecision;
    decide classifyDecision;
    first inspect then inspectDecision;
    first inspectDecision;
      if inspect.result then classify;
    first classify then classifyDecision;
    first classifyDecision;
      if classify.category == "urgent" then done;
  }
}"""
    out = repair_identifiers(source)
    assert "out result : Boolean;" in out.text
    assert "out category : String;" in out.text
    assert out.text.count("out result : Boolean;") == 1
    assert ("output", "inspect.result", "result : Boolean", "missing output used in decision guard") in out.changes
    assert ("output", "classify.category", "category : String", "missing output used in decision guard") in out.changes


def test_declared_guard_outputs_are_not_duplicated():
    source = """package p {
  action def A {
    action inspect : Step {
      out result : Boolean;
    }
    decide d;
    first inspect then d;
    first d;
      if inspect.result == true then done;
  }
}"""
    out = repair_identifiers(source)
    assert out.text.count("out result : Boolean;") == 1
    assert not any(change[0] == "output" for change in out.changes)


def test_instance_named_agent_is_renamed_without_changing_agent_feature():
    source = """package p {
  action def A {
    part def WorkflowAgent specializes SolutionAgent {}
    agent : WorkflowAgent;
    action inspect : Step { agent = agent; }
    first start then inspect;
    first inspect then done;
  }
}"""
    out = repair_identifiers(source)
    assert "agent_ : WorkflowAgent;" in out.text
    assert "action inspect : Step { agent = agent_; }" in out.text
    assert any(change[:3] == ("agent instance", "agent", "agent_") for change in out.changes)
