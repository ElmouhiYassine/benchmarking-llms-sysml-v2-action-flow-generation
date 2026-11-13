import re

import numpy as np
from sentence_transformers import SentenceTransformer
from eval.matching import (
    SCORING_MODES,
    WeightedActionMapping,
    compare_semantic_similarity_matrix,
    raw_one_to_one_matches,
    similarity_scores,
    thresholded_similarity_scores,
)
from eval.structural_metrics import fork_similarity, join_similarity
SEMANTIC_THRESHOLD = 0.7

model = SentenceTransformer("all-MiniLM-L6-v2")


def normalized_action_name(action):
    name = action.get("name", "").strip()
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).lower()


def action_to_text(action):
    return normalized_action_name(action)


def is_regular_action(action):
    return action.get("type", "").lower() != "decisionstep"


def action_similarity(
    gold_workflow,
    generated_workflow,
    semantic_threshold=SEMANTIC_THRESHOLD,
    debug=False,
    scoring="continuous",
):
    if scoring not in SCORING_MODES:
        raise ValueError(f"scoring must be one of {SCORING_MODES}, got {scoring!r}")
    gold_actions = [
        action
        for action in gold_workflow["actions"].values()
        if is_regular_action(action)
    ]
    generated_actions = [
        action
        for action in generated_workflow["actions"].values()
        if is_regular_action(action)
    ]

    gold_names = [action["name"] for action in gold_actions]
    generated_names = [action["name"] for action in generated_actions]
    if not gold_actions and not generated_actions:
        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": [],
            "mapping": {},
        }
    if not gold_actions or not generated_actions:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "matches": [],
            "mapping": {},
        }

    gold_texts = [action_to_text(action) for action in gold_actions]
    generated_texts = [
        action_to_text(action) for action in generated_actions
    ]
    gold_embeddings = model.encode(
        gold_texts, normalize_embeddings=True
    )
    generated_embeddings = model.encode(
        generated_texts, normalize_embeddings=True
    )
    similarity_matrix = gold_embeddings @ generated_embeddings.T
    for i, gold_text in enumerate(gold_texts):
        for j, generated_text in enumerate(generated_texts):
            if gold_text.strip().casefold() == generated_text.strip().casefold():
                similarity_matrix[i, j] = 1.0
    similarity_matrix = np.clip(similarity_matrix, 0.0, 1.0)

    raw_matches = raw_one_to_one_matches(similarity_matrix)
    if scoring == "binary":
        precision, recall, f1, accepted = thresholded_similarity_scores(
            raw_matches, len(gold_actions), len(generated_actions),
            semantic_threshold,
        )
    else:
        # Continuous: the optimal one-to-one pairs keep their similarity; a zero-similarity
        # pair carries no correspondence and is not mapped.
        precision, recall, f1 = similarity_scores(
            raw_matches, len(gold_actions), len(generated_actions),
        )
        accepted = [match for match in raw_matches if match[2] > 0.0]
    accepted_keys = {(i, j) for i, j, _ in accepted}
    matches = [
        {
            "gold": gold_names[i],
            "generated": generated_names[j],
            "similarity": score,
        }
        for i, j, score in accepted
    ]
    mapping = {match["gold"]: match["generated"] for match in matches}
    if scoring == "continuous":
        mapping = WeightedActionMapping(
            mapping, {match["generated"]: match["similarity"] for match in matches},
        )
    result = {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "matches": matches,
        "mapping": mapping,
        "scoring": scoring,
    }

    if debug:
        print("\nGOLD REGULAR ACTIONS")
        for name, text in zip(gold_names, gold_texts):
            print(f"  {name}: {text}")
        print("\nGENERATED REGULAR ACTIONS")
        for name, text in zip(generated_names, generated_texts):
            print(f"  {name}: {text}")
        print("\nONE-TO-ONE SIMILARITY MATRIX")
        print("gold\\generated | " + " | ".join(generated_names))
        for name, row in zip(gold_names, similarity_matrix):
            print(f"{name} | " + " | ".join(f"{value:.4f}" for value in row))
        print("\nRAW HUNGARIAN MATCHES")
        for i, j, score in raw_matches:
            print(f"  {gold_names[i]} <-> {generated_names[j]}\n    {score:.4f}")
        print(f"\nSEMANTIC THRESHOLD: {semantic_threshold:.4f}")
        print("\nACCEPTED MATCHES")
        for i, j, score in accepted:
            print(f"  {gold_names[i]} <-> {generated_names[j]}\n    {score:.4f}")
        print("\nREJECTED HUNGARIAN MATCHES")
        for i, j, score in raw_matches:
            if (i, j) not in accepted_keys:
                print(f"  {gold_names[i]} <-> {generated_names[j]}\n    {score:.4f}")
        print(f"\nprecision={precision:.4f} recall={recall:.4f} f1={f1:.4f}")
        print(f"Final action mapping: {result['mapping']}")
    return result


def condition_to_text(
    condition,
    workflow
):

    if condition is None:
        return "otherwise"

    if isinstance(condition, str):
        return condition

    producer = condition.get(
        "producer"
    )

    output = condition.get(
        "output"
    )

    operator = condition.get(
        "operator"
    )

    value = condition.get(
        "value"
    )

    if producer:

        actions = workflow.get(
            "actions",
            {}
        )

        if producer in actions:

            producer_text = action_to_text(
                actions[producer]
            )

        else:
            producer_text = producer

    else:
        producer_text = ""

    if operator == "truthy":

        return (
            f"{producer_text}.{output} is true"
        )

    if operator:

        return (
            f"{producer_text}.{output} "
            f"{operator} {value}"
        )

    return condition.get(
        "raw",
        ""
    )


# ============================================================
# DECISION OBJECT SIMILARITY
# ============================================================

def decision_conditions(
    decision_name,
    workflow
):
    """
    Decision object = its branch conditions.

    Targets are NOT included here.
    Targets belong to flow similarity.
    """

    decision = workflow[
        "decisions"
    ][
        decision_name
    ]

    return [
        condition_to_text(
            branch.get("condition"),
            workflow
        )
        for branch in decision.get(
            "branches",
            []
        )
    ]


def decision_pair_similarity(
    gold_decision,
    generated_decision,
    gold_workflow,
    generated_workflow
):

    gold_conditions = decision_conditions(
        gold_decision,
        gold_workflow
    )

    generated_conditions = decision_conditions(
        generated_decision,
        generated_workflow
    )

    if (
        not gold_conditions
        and not generated_conditions
    ):
        return 1.0

    if (
        not gold_conditions
        or not generated_conditions
    ):
        return 0.0

    gold_embeddings = model.encode(
        gold_conditions,
        normalize_embeddings=True
    )

    generated_embeddings = model.encode(
        generated_conditions,
        normalize_embeddings=True
    )

    matrix = (
        gold_embeddings
        @ generated_embeddings.T
    )

    for i, gold_condition in enumerate(gold_conditions):
        for j, generated_condition in enumerate(generated_conditions):

            if (
                    gold_condition.strip().casefold()
                    == generated_condition.strip().casefold()
            ):
                matrix[i, j] = 1.0

    matrix = np.clip(
        matrix,
        0.0,
        1.0
    )

    matches = raw_one_to_one_matches(
        matrix
    )

    _, _, f1 = similarity_scores(
        matches,
        len(gold_conditions),
        len(generated_conditions)
    )

    return f1


def decision_similarity(
    gold_workflow,
    generated_workflow,
    semantic_threshold=SEMANTIC_THRESHOLD,
    scoring="continuous"
):

    gold_decisions = list(
        gold_workflow[
            "decisions"
        ].keys()
    )

    generated_decisions = list(
        generated_workflow[
            "decisions"
        ].keys()
    )

    if not gold_decisions and not generated_decisions:
        return {
            "precision": None,
            "recall": None,
            "f1": None,
            "matches": []
        }

    if not gold_decisions or not generated_decisions:
        return {
            "precision": 0.0,
            "recall": 0.0,
            "f1": 0.0,
            "matches": []
        }

    matrix = np.zeros(
        (
            len(gold_decisions),
            len(generated_decisions)
        )
    )

    for i, gold_decision in enumerate(
        gold_decisions
    ):

        for j, generated_decision in enumerate(
            generated_decisions
        ):

            matrix[i, j] = (
                decision_pair_similarity(
                    gold_decision,
                    generated_decision,
                    gold_workflow,
                    generated_workflow
                )
            )

    return (
        compare_semantic_similarity_matrix(
            gold_decisions,
            generated_decisions,
            matrix,
            threshold=semantic_threshold,
            scoring=scoring
        )
    )


# ============================================================
# GRAPH HELPERS
# ============================================================



def workflow_object_similarity(
    gold_workflow,
    generated_workflow,
    semantic_threshold=SEMANTIC_THRESHOLD,
    debug=False,
    scoring="continuous",
):
    actions = action_similarity(
        gold_workflow,
        generated_workflow,
        semantic_threshold=
        semantic_threshold,
        debug=debug,
        scoring=scoring,
    )

    decisions = decision_similarity(
        gold_workflow,
        generated_workflow,
        semantic_threshold=
        semantic_threshold,
        scoring=scoring
    )

    forks = fork_similarity(
        gold_workflow,
        generated_workflow
    )

    joins = join_similarity(
        gold_workflow,
        generated_workflow
    )

    return {
        "action_similarity":
            actions["f1"],

        "action_precision":
            actions["precision"],

        "action_recall":
            actions["recall"],

        "action_mapping":
            actions["mapping"],

        "action_matches":
            actions["matches"],

        "decision_similarity":
            decisions["f1"],

        "decision_precision":
            decisions["precision"],

        "decision_recall":
            decisions["recall"],

        "decision_matches":
            decisions["matches"],


        "fork_similarity":
            forks["f1"],

        "fork_precision":
            forks["precision"],

        "fork_recall":
            forks["recall"],

        "fork_matches":
            forks["matches"],


        "join_similarity":
            joins["f1"],

        "join_precision":
            joins["precision"],

        "join_recall":
            joins["recall"],

        "join_matches":
            joins["matches"]
    }

# ============================================================
# FLOW SIMILARITY HELPERS
# ============================================================

START = "__START__"
END = "__END__"
DECISION = "__DECISION__"
FORK = "__FORK__"
JOIN = "__JOIN__"



# ============================================================
# Exact structural set comparison
# ============================================================




def evaluate_sysml_similarity(*args, **kwargs):
    """Compatibility wrapper for callers of the former public location."""
    from eval.metrics import evaluate_sysml_similarity as evaluator
    return evaluator(*args, **kwargs)
