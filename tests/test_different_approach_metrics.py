import pytest

from eval.different_approach_metrics import (
    activity_diagram_similarity,
    build_activity_diagram,
    evaluate_different_approach_similarity,
)
from eval.workflow_parser import parse_sysml_workflow


def exact_similarity(a, b):
    return 1.0 if a == b else 0.0


def workflow(body):
    return f"""
package P {{
    action def W {{
{body}
    }}
}}
"""


LINEAR = workflow("""
        action receiveOrder : Step;
        action shipOrder : Step;
        first start then receiveOrder;
        first receiveOrder then shipOrder;
        first shipOrder then done;
""")

DECISION = workflow("""
        action checkOrder : Step { out ok : Boolean; }
        action acceptOrder : Step;
        action rejectOrder : Step;
        decide d;
        first start then checkOrder;
        first checkOrder then d;
        first d;
            if checkOrder.ok then acceptOrder;
            else rejectOrder;
        first acceptOrder then done;
        first rejectOrder then done;
""")

FORK = workflow("""
        action receiveOrder : Step;
        action packOrder : Step;
        action billOrder : Step;
        fork f;
        join j;
        first start then receiveOrder;
        first receiveOrder then f;
        first f then packOrder;
        first f then billOrder;
        first packOrder then j;
        first billOrder then j;
        first j then done;
""")


def evaluate(gold, generated, **kwargs):
    return evaluate_different_approach_similarity(
        gold, generated, text_similarity=exact_similarity, **kwargs
    )


@pytest.mark.parametrize("code", [LINEAR, DECISION, FORK])
def test_identical_workflows_score_one(code):
    result = evaluate(code, code)
    assert result["activity_similarity"] == pytest.approx(1.0)
    assert result["property_similarity"] == pytest.approx(1.0)
    assert result["flow_similarity"] == pytest.approx(1.0)


def test_decision_and_fork_categories_are_detected():
    decision = evaluate(DECISION, DECISION)
    fork = evaluate(FORK, FORK)
    assert {"init", "fin", "des"} <= set(decision["category_weights"])
    assert {"init", "fin", "frk", "join"} <= set(fork["category_weights"])
    assert "aa" not in fork["category_weights"]
    assert sum(decision["category_weights"].values()) == pytest.approx(1.0)


def test_decision_flow_names_come_from_branch_conditions():
    _, flows = build_activity_diagram(parse_sysml_workflow(DECISION))
    names = {name for source, name, _ in flows if source == "d"}
    assert names == {"check order ok", "else"}


def test_partially_different_action_names_lower_similarity():
    other = LINEAR.replace("receiveOrder", "pickItem")
    result = evaluate(LINEAR, other)
    assert result["property_similarity"] == pytest.approx(0.5)
    assert 0.0 < result["activity_similarity"] < 1.0


def test_fully_disjoint_action_names_score_zero():
    other = LINEAR.replace("receiveOrder", "pickItem").replace("shipOrder", "wrapItem")
    assert evaluate(LINEAR, other)["activity_similarity"] == 0.0


def test_similarity_is_symmetric():
    forward = evaluate(LINEAR, FORK)["activity_similarity"]
    backward = evaluate(FORK, LINEAR)["activity_similarity"]
    assert forward == pytest.approx(backward)


def test_missing_decision_category_is_not_penalized_by_flow_similarity():
    # Paper's adaptive weights only use categories present in both diagrams.
    result = evaluate(LINEAR, DECISION)
    assert "des" not in result["category_weights"]


def test_weights_are_validated_and_combined():
    gold = parse_sysml_workflow(LINEAR)
    other = parse_sysml_workflow(
        LINEAR.replace("receiveOrder", "pickItem")
    )
    only_property = activity_diagram_similarity(
        gold, other, w_prop=1, w_fl=0, text_similarity=exact_similarity
    )
    assert only_property["activity_similarity"] == pytest.approx(
        only_property["property_similarity"]
    )
    with pytest.raises(ValueError):
        activity_diagram_similarity(gold, gold, w_prop=0, w_fl=0)


def test_empty_workflows_score_one():
    empty = {"actions": {}, "decisions": {}, "forks": [], "joins": [], "edges": []}
    result = activity_diagram_similarity(
        empty, empty, text_similarity=exact_similarity
    )
    assert result["activity_similarity"] == 1.0


def prefix_similarity(a, b):
    return 1.0 if a.split()[0] == b.split()[0] else 0.0


SHIP_TWICE = workflow("""
        action shipFast : Step;
        action shipSlow : Step;
        first start then shipFast;
        first shipFast then shipSlow;
        first shipSlow then done;
""")

SHIP_ONCE = workflow("""
        action shipOrder : Step;
        first start then shipOrder;
        first shipOrder then done;
""")

FORK_ONE_BRANCH = workflow("""
        action receiveOrder : Step;
        action packOrder : Step;
        fork f;
        join j;
        first start then receiveOrder;
        first receiveOrder then f;
        first f then packOrder;
        first packOrder then j;
        first j then done;
""")


@pytest.mark.parametrize("code", [LINEAR, DECISION, FORK])
def test_one_to_one_identical_workflows_score_one(code):
    result = evaluate(code, code, matching="one_to_one")
    assert result["matching"] == "one_to_one"
    assert result["activity_similarity"] == pytest.approx(1.0)


def test_unknown_matching_mode_is_rejected():
    with pytest.raises(ValueError):
        evaluate(LINEAR, LINEAR, matching="greedy")


def test_best_match_reuses_an_element_but_one_to_one_does_not():
    kwargs = {"text_similarity": prefix_similarity}
    best = evaluate_different_approach_similarity(SHIP_TWICE, SHIP_ONCE, **kwargs)
    one = evaluate_different_approach_similarity(
        SHIP_TWICE, SHIP_ONCE, matching="one_to_one", **kwargs
    )
    assert best["property_similarity"] == pytest.approx(1.0)
    assert one["property_similarity"] == pytest.approx(0.5)


def test_one_to_one_applies_to_control_node_collections():
    best = evaluate(FORK, FORK_ONE_BRANCH)
    one = evaluate(FORK, FORK_ONE_BRANCH, matching="one_to_one")
    for category in ("frk", "join"):
        assert one["category_similarities"][category] < best["category_similarities"][category]


def test_one_to_one_is_symmetric_and_never_above_best_match():
    for a, b in ((LINEAR, FORK), (FORK, DECISION), (SHIP_TWICE, SHIP_ONCE)):
        forward = evaluate(a, b, matching="one_to_one")["activity_similarity"]
        backward = evaluate(b, a, matching="one_to_one")["activity_similarity"]
        assert forward == pytest.approx(backward)
        assert forward <= evaluate(a, b)["activity_similarity"] + 1e-9


def test_action_f1_uses_the_project_formula_for_unequal_sizes():
    kwargs = {"text_similarity": prefix_similarity}
    paper = evaluate_different_approach_similarity(
        SHIP_TWICE, SHIP_ONCE, matching="one_to_one", **kwargs
    )
    f1 = evaluate_different_approach_similarity(
        SHIP_TWICE, SHIP_ONCE, property_aggregation="action_f1", **kwargs
    )
    assert paper["property_similarity"] == pytest.approx(1 / 2)
    assert f1["property_similarity"] == pytest.approx(2 * 1 / (2 + 1))
    assert f1["flow_similarity"] == pytest.approx(
        evaluate_different_approach_similarity(SHIP_TWICE, SHIP_ONCE, **kwargs)[
            "flow_similarity"
        ]
    )


def test_action_f1_equals_one_to_one_paper_value_for_equal_sizes():
    renamed = workflow("""
        action receiveOrder : Step;
        action cancelOrder : Step;
        first start then receiveOrder;
        first receiveOrder then cancelOrder;
        first cancelOrder then done;
""")
    paper = evaluate(LINEAR, renamed, matching="one_to_one")
    f1 = evaluate(LINEAR, renamed, property_aggregation="action_f1")
    assert paper["property_similarity"] == pytest.approx(0.5)
    assert f1["property_similarity"] == pytest.approx(paper["property_similarity"])


def test_action_f1_identical_workflows_score_one_and_option_is_validated():
    assert evaluate(FORK, FORK, property_aggregation="action_f1")[
        "activity_similarity"
    ] == pytest.approx(1.0)
    with pytest.raises(ValueError):
        evaluate(LINEAR, LINEAR, property_aggregation="mean")


def test_action_text_matches_the_project_action_name_normalization():
    from eval.different_approach_metrics import _action_text
    from eval.semantic_metrics import normalized_action_name

    for name in ("receiveOrder", "checkHTTPRequest", "step_1.verify", "A2B", " shipOrder "):
        assert _action_text(name) == normalized_action_name({"name": name})


def test_action_f1_counts_actions_from_the_workflow_not_the_diagram_nodes():
    gold = parse_sysml_workflow(LINEAR, preserve_explicit_done=True)
    generated = parse_sysml_workflow(LINEAR, preserve_explicit_done=True)
    generated["decisions"] = {"shipOrder": {}}
    result = activity_diagram_similarity(
        gold, generated, text_similarity=exact_similarity,
        matching="one_to_one", property_aggregation="action_f1",
    )
    assert result["property_similarity"] == pytest.approx(1.0)
