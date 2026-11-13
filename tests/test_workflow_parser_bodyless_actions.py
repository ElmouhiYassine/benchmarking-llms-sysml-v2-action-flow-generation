import numpy as np
import pytest

from eval import semantic_metrics
from eval.workflow_parser import parse_sysml_workflow


def test_bodyless_actions_and_succession_edges():
    code = """
    package LaundryBagPurchase {
        action def PurchaseMeshLaundryBag {
            action searchForMeshLaundryBag;
            action selectMeshLaundryBagUnder40 : Step;
            action clickBuyNowButton;
            succession first searchForMeshLaundryBag then selectMeshLaundryBagUnder40;
            succession first selectMeshLaundryBagUnder40 then clickBuyNowButton;
        }
    }
    """
    workflow = parse_sysml_workflow(code)
    assert workflow["action_def"] == "PurchaseMeshLaundryBag"
    assert workflow["actions"] == {
        "searchForMeshLaundryBag": {
            "name": "searchForMeshLaundryBag", "type": "action",
            "description": "", "agent": None, "outputs": [],
        },
        "selectMeshLaundryBagUnder40": {
            "name": "selectMeshLaundryBagUnder40", "type": "Step",
            "description": "", "agent": None, "outputs": [],
        },
        "clickBuyNowButton": {
            "name": "clickBuyNowButton", "type": "action",
            "description": "", "agent": None, "outputs": [],
        },
    }
    assert {(e["source"], e["target"]) for e in workflow["edges"]} == {
        ("searchForMeshLaundryBag", "selectMeshLaundryBagUnder40"),
        ("selectMeshLaundryBagUnder40", "clickBuyNowButton"),
    }


def test_bodyless_actions_use_their_names_for_semantic_matching(monkeypatch):
    class Model:
        def encode(self, texts, normalize_embeddings=True):
            assert texts == ["search"]
            return np.array([[1.0, 0.0]])

    monkeypatch.setattr(semantic_metrics, "model", Model())
    gold = parse_sysml_workflow("action def Work { action search {} }")
    generated = parse_sysml_workflow("action def Work { action search; }")
    result = semantic_metrics.action_similarity(gold, generated)
    assert result["f1"] == pytest.approx(1.0)
    assert result["mapping"] == {"search": "search"}


def test_preserves_braced_nested_actions_and_decisionstep_outputs():
    code = """
    action def Work {
        action parent : Step {
            description = "Parent description";
            agent = worker;
            out value : Boolean;
            action nested;
        }
        action decide : DecisionStep;
    }
    """
    actions = parse_sysml_workflow(code)["actions"]
    assert actions["parent"]["description"] == "Parent description"
    assert actions["parent"]["agent"] == "worker"
    assert actions["parent"]["outputs"] == [{"name": "value", "type": "Boolean"}]
    assert actions["nested"]["description"] == ""
    assert actions["decide"]["outputs"] == [
        {"name": "result", "type": "Boolean", "inherited": True}
    ]


def test_ignores_action_definitions_comments_and_string_contents():
    code = """
    package P {
        action def Other;
        action def Work {
            // action commentOnly;
            /* action blockComment; */
            action actual {
                description = "An action fake; and action fakeBody {}.";
            }
        }
    }
    """
    actions = parse_sysml_workflow(code)["actions"]
    assert set(actions) == {"actual"}
    assert actions["actual"]["description"] == "An action fake; and action fakeBody {}."


def test_bodyless_legacy_chain_and_anonymous_fork():
    code = """
    action def Work {
        first start;
        then action one;
        then action two;
        then fork; then three; then four;
    }
    """
    workflow = parse_sysml_workflow(code)
    assert set(workflow["actions"]) == {"one", "two"}
    assert {(e["source"], e["target"]) for e in workflow["edges"]} == {
        ("start", "one"), ("one", "two"), ("two", "__FORK_0__"),
        ("__FORK_0__", "three"), ("__FORK_0__", "four"),
    }
