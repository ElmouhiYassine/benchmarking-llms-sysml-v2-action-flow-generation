import numpy as np
import pytest

from eval import semantic_metrics
from eval.graph_utils import exact_set_similarity
from eval.matching import (WeightedActionMapping, compare_semantic_similarity_matrix,
                           raw_one_to_one_matches)
from eval.semantic_flow_metrics import action_flow_similarity, start_flow_similarity
from eval.semantic_metrics import action_similarity


class FakeModel:
    """Maps texts to unit vectors with prescribed cosine similarity to the reference."""
    vectors = {}

    def encode(self, texts, normalize_embeddings=True):
        return np.array([self.vectors[t] for t in texts])


def unit(cosine):
    return [cosine, float(np.sqrt(1 - cosine ** 2))]


def workflow(names, edges):
    actions = {n: {"name": n, "description": n, "agent": None} for n in names}
    return {"actions": actions, "decisions": {}, "forks": {}, "joins": {}, "edges": edges,
            "terminations": []}


@pytest.fixture
def fake(monkeypatch):
    fm = FakeModel()
    monkeypatch.setattr(semantic_metrics, "model", fm)
    monkeypatch.setattr(semantic_metrics, "action_to_text", lambda a: a["name"])
    monkeypatch.setattr(semantic_metrics, "is_regular_action", lambda a: True)
    return fm


def test_matrix_scores_use_raw_similarities_not_thresholded():
    matrix = np.array([[0.95, 0.1], [0.2, 0.69]])
    cont = compare_semantic_similarity_matrix(["a", "b"], ["x", "y"], matrix, threshold=0.7)
    binary = compare_semantic_similarity_matrix(["a", "b"], ["x", "y"], matrix, threshold=0.7,
                                                scoring="binary")
    assert cont["f1"] == pytest.approx((0.95 + 0.69) / 2)
    assert binary["f1"] == pytest.approx(0.5)
    assert len(cont["matches"]) == 2 and len(binary["matches"]) == 1


def test_matching_is_still_raw_hungarian_one_to_one():
    matrix = np.array([[0.9, 0.85], [0.88, 0.1]])
    pairs = {(i, j) for i, j, _ in raw_one_to_one_matches(matrix)}
    assert pairs == {(0, 1), (1, 0)}


@pytest.mark.parametrize("cos", [0.95, 0.80, 0.71, 0.69, 0.40, 0.10])
def test_action_similarity_equals_cosine(fake, cos):
    fake.vectors = {"gold": [1.0, 0.0], "gen": unit(cos)}
    gold, gen = workflow(["gold"], []), workflow(["gen"], [])
    result = action_similarity(gold, gen, semantic_threshold=0.7)
    assert result["f1"] == pytest.approx(cos)
    assert result["precision"] == pytest.approx(cos) and result["recall"] == pytest.approx(cos)
    assert result["mapping"] == {"gold": "gen"}
    assert result["mapping"].weights == {"gen": pytest.approx(cos)}


def test_binary_mode_reproduces_legacy_threshold(fake):
    fake.vectors = {"g1": [1.0, 0.0], "g2": [0.0, 1.0], "x1": unit(0.95), "x2": [0.8, 0.6]}
    gold, gen = workflow(["g1", "g2"], []), workflow(["x1", "x2"], [])
    result = action_similarity(gold, gen, semantic_threshold=0.7, scoring="binary")
    assert result["f1"] == pytest.approx(0.5)
    assert type(result["mapping"]) is dict and result["mapping"] == {"g1": "x1"}


def test_threshold_not_applied_before_matching(fake):
    fake.vectors = {"g1": [1.0, 0.0], "g2": [0.0, 1.0], "x1": [0.6, 0.8], "x2": [0.8, 0.6]}
    gold, gen = workflow(["g1", "g2"], []), workflow(["x1", "x2"], [])
    result = action_similarity(gold, gen, semantic_threshold=0.99)
    assert result["mapping"] == {"g1": "x2", "g2": "x1"}
    assert result["f1"] == pytest.approx(0.8)


def test_unknown_scoring_mode_rejected(fake):
    with pytest.raises(ValueError):
        action_similarity(workflow(["a"], []), workflow(["a"], []), scoring="soft")


def test_weighted_set_similarity_and_plain_mapping_unchanged():
    expected, generated = {("a", "b"), ("b", "c")}, {("a", "b"), ("c", "d")}
    plain = exact_set_similarity(expected, generated)
    assert plain["f1"] == pytest.approx(0.5)
    weighted = exact_set_similarity(expected, generated, weights={"a": 0.8, "b": 0.5})
    assert weighted["precision"] == pytest.approx(0.2)
    assert weighted["recall"] == pytest.approx(0.2)


def test_flow_edges_are_weighted_by_product_of_endpoint_similarities():
    gold = workflow(["A", "B"], [{"source": "start", "target": "A"}, {"source": "A", "target": "B"},
                                 {"source": "B", "target": "done"}])
    gen = workflow(["X", "Y"], [{"source": "start", "target": "X"}, {"source": "X", "target": "Y"},
                                {"source": "Y", "target": "done"}])
    mapping = WeightedActionMapping({"A": "X", "B": "Y"}, {"X": 0.9, "Y": 0.8})
    edge = action_flow_similarity(gold, gen, mapping)
    assert edge["f1"] == pytest.approx(0.72)
    assert start_flow_similarity(gold, gen, mapping)["f1"] == pytest.approx(0.9)
    assert action_flow_similarity(gold, gen, {"A": "X", "B": "Y"})["f1"] == 1.0


def test_perfect_match_scores_one_in_both_modes(fake):
    fake.vectors = {"same": [1.0, 0.0]}
    wf = workflow(["same"], [])
    assert action_similarity(wf, wf)["f1"] == pytest.approx(1.0)
    assert action_similarity(wf, wf, scoring="binary")["f1"] == pytest.approx(1.0)
