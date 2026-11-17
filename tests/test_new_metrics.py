import pytest

from eval.new_metrics import COMPONENTS, evaluate_new_similarity


def workflow(body):
    return f"""
package P {{
    action def W {{
        attribute isValid : Boolean;
{body}
    }}
}}
"""


REFERENCE = workflow("""
        action receiveRequest;
        action validateRequest;
        action rejectRequest;
        action processPayment;
        action arrangeShipment;
        action notifyCustomer;

        first start then receiveRequest;
        first receiveRequest then validateRequest;

        decide validityDecision;
        first validateRequest then validityDecision;
        first validityDecision;
            if isValid then parallelFork;
            else rejectRequest;

        first rejectRequest then done;

        fork parallelFork;
        first parallelFork then processPayment;
        first parallelFork then arrangeShipment;

        join parallelJoin;
        first processPayment then parallelJoin;
        first arrangeShipment then parallelJoin;

        first parallelJoin then notifyCustomer;
        first notifyCustomer then done;
""")

EXTRA_INTERMEDIATE = REFERENCE.replace(
    "action validateRequest;",
    "action validateRequest;\n        action saveDocuments;",
).replace(
    "first receiveRequest then validateRequest;",
    "first receiveRequest then saveDocuments;\n"
    "        first saveDocuments then validateRequest;",
)

INVERTED = REFERENCE.replace(
    "if isValid then parallelFork;\n            else rejectRequest;",
    "if isValid then rejectRequest;\n            else parallelFork;",
)

LINEAR = workflow("""
        action receiveRequest;
        action shipOrder;
        first start then receiveRequest;
        first receiveRequest then shipOrder;
        first shipOrder then done;
""")


def components(result):
    return {
        name: result["workflow_components"][name]["f1"]
        for name in COMPONENTS
    }


def test_identical_workflow_scores_one_in_every_component():
    result = evaluate_new_similarity(REFERENCE, REFERENCE)

    assert result["action_similarity"] == pytest.approx(1.0)
    assert result["workflow_similarity"] == pytest.approx(1.0)
    assert all(
        score == pytest.approx(1.0)
        for score in components(result).values()
    )


def test_objects_are_matched_one_to_one_within_their_type():
    result = evaluate_new_similarity(REFERENCE, REFERENCE)
    matches = {
        object_type: [
            (m["gold"], m["generated"])
            for m in result["object_matches"][object_type]["matches"]
        ]
        for object_type in ("decision", "fork", "join")
    }

    assert matches == {
        "decision": [("validityDecision", "validityDecision")],
        "fork": [("parallelFork", "parallelFork")],
        "join": [("parallelJoin", "parallelJoin")],
    }


def test_extra_intermediate_action_is_penalized_by_direct_edges():
    result = evaluate_new_similarity(REFERENCE, EXTRA_INTERMEDIATE)
    scores = components(result)

    assert scores["action_to_action"] == pytest.approx(0.0)
    assert result["workflow_components"]["action_to_action"][
        "generated_edges"
    ] == 2
    for name in COMPONENTS:
        if name != "action_to_action":
            assert scores[name] == pytest.approx(1.0)
    assert result["workflow_similarity"] == pytest.approx(8 / 9)


def test_inverted_decision_branches_are_detected_by_edge_components():
    result = evaluate_new_similarity(REFERENCE, INVERTED)
    scores = components(result)

    assert scores["decision"] == pytest.approx(0.0)
    assert scores["object_to_object"] == pytest.approx(0.0)
    assert scores["object_to_action"] == pytest.approx(0.75)
    assert scores["action_to_object"] == pytest.approx(1.0)
    assert result["workflow_similarity"] == pytest.approx(6.75 / 9)


def test_object_components_are_excluded_when_neither_workflow_has_objects():
    result = evaluate_new_similarity(LINEAR, LINEAR)
    scores = components(result)

    for name in (
        "decision", "fork", "join",
        "action_to_object", "object_to_action", "object_to_object",
    ):
        assert scores[name] is None
    assert result["workflow_similarity"] == pytest.approx(1.0)


def test_object_component_scores_zero_when_only_the_reference_has_objects():
    result = evaluate_new_similarity(REFERENCE, LINEAR)
    scores = components(result)

    for name in ("decision", "fork", "join"):
        assert scores[name] == pytest.approx(0.0)
    assert result["workflow_similarity"] < 1.0
