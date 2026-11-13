import pytest

from eval.graph_utils import exact_set_similarity
from eval.matching import WeightedActionMapping
from scripts.compare_unweighted_flow import normalized_action_name, unit_weight_mapping


@pytest.mark.parametrize(("name", "expected"), [
    ("arrangeShipment", "arrange shipment"),
    ("validateHTTPRequest", "validate http request"),
    ("Step2Review", "step2 review"),
    ("  Receive Request  ", "receive request"),
    ("", ""),
])
def test_normalized_action_name(name, expected):
    assert normalized_action_name({"name": name, "description": "ignored"}) == expected


def test_mapping_keeps_pairs_but_correct_edge_gets_full_credit():
    original = WeightedActionMapping({"A": "X", "B": "Y"}, {"X": 0.8, "Y": 0.8})
    unit = unit_weight_mapping(original)
    assert unit == original
    assert not hasattr(unit, "weights")
    edges = {("X", "Y")}
    assert exact_set_similarity(edges, edges, weights=original.weights)["f1"] == pytest.approx(0.64)
    assert exact_set_similarity(edges, edges)["f1"] == 1.0
    assert original.weights == {"X": 0.8, "Y": 0.8}


def test_extra_missing_and_reversed_edges_still_reduce_credit():
    gold = {("X", "Y"), ("Y", "Z")}
    generated = {("X", "Y"), ("Z", "Y")}
    assert exact_set_similarity(gold, generated)["f1"] == 0.5


def test_direct_end_keeps_extra_action_and_explicit_done_edges():
    from eval.workflow_parser import parse_sysml_workflow
    from eval.semantic_flow_metrics import direct_boundary_similarity

    gold_source = """action def W {
        action reject; action notify;
        first reject then done; first notify then done;
    }"""
    generated_source = """action def W {
        action decline; action inform; action save;
        first decline then done; first inform then save; first save then done;
    }"""
    gold = parse_sysml_workflow(gold_source, preserve_explicit_done=True)
    generated = parse_sysml_workflow(generated_source, preserve_explicit_done=True)
    score = direct_boundary_similarity(
        gold, generated, {"reject": "decline", "notify": "inform"}, "done")
    assert score["precision"] == score["recall"] == score["f1"] == 0.5
    assert not parse_sysml_workflow(gold_source, preserve_explicit_done=False)["edges"]


def test_direct_boundary_denominators_and_controls():
    from eval.semantic_flow_metrics import direct_boundary_similarity

    def workflow(targets, forks=()):
        return {"actions": {n: {} for n in targets if n not in forks},
                "forks": list(forks),
                "edges": [{"source": "start", "target": n} for n in targets]}

    gold = workflow(["A", "B"])
    generated = workflow(["X"])
    score = direct_boundary_similarity(gold, generated, {"A": "X"}, "start")
    assert score["precision"] == 1
    assert score["recall"] == 0.5
    assert score["f1"] == pytest.approx(2 / 3)
    assert direct_boundary_similarity(workflow([]), generated, {}, "start")["f1"] == 0
    assert direct_boundary_similarity(workflow([]), workflow([]), {}, "start")["f1"] is None
    assert direct_boundary_similarity(
        workflow(["F"], ["F"]), workflow(["G"], ["G"]), {}, "start")["f1"] == 1
    assert direct_boundary_similarity(
        workflow(["F", "H"], ["F", "H"]), workflow(["G"], ["G"]), {}, "start"
    )["f1"] == pytest.approx(2 / 3)


def test_public_evaluator_defaults_match_direct_boundary_analysis():
    from eval.metrics import evaluate_sysml_similarity

    gold = """action def W {
        action rejectRequest; action notifyCustomer;
        first start then notifyCustomer;
        first rejectRequest then done; first notifyCustomer then done;
    }"""
    generated = """action def W {
        action rejectRequest; action notifyCustomer; action saveDocuments;
        first start then notifyCustomer;
        first rejectRequest then done; first notifyCustomer then saveDocuments;
        first saveDocuments then done;
    }"""
    result = evaluate_sysml_similarity(gold, generated)
    assert result["flow_metrics"]["start_flow_similarity"] == 1
    assert result["flow_metrics"]["end_flow_similarity"] == 0.5
    assert any(edge["target"] == "done" for edge in result["generated_workflow"]["edges"])
