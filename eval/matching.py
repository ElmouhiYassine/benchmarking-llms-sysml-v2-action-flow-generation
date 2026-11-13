import numpy as np
from scipy.optimize import linear_sum_assignment


def raw_one_to_one_matches(
    similarity_matrix
):
    """
    Find the globally optimal one-to-one matching
    using the original similarity values.

    No semantic threshold is applied here.
    """

    n_gold, n_generated = (
        similarity_matrix.shape
    )

    if n_gold == 0 or n_generated == 0:
        return []

    row_ind, col_ind = (
        linear_sum_assignment(
            -similarity_matrix
        )
    )

    return [
        (
            i,
            j,
            float(
                similarity_matrix[i, j]
            )
        )
        for i, j in zip(
            row_ind,
            col_ind
        )
    ]

def best_one_to_one_matches(
    similarity_matrix,
    threshold=0.5
):
    """
    Global one-to-one matching.

    An object can stay unmatched when every possible
    similarity is below the threshold.
    """

    n_gold, n_generated = similarity_matrix.shape

    if n_gold == 0 or n_generated == 0:
        return []

    # Add dummy rows/columns so objects can remain unmatched
    size = n_gold + n_generated

    matrix = np.zeros((size, size))

    matrix[:n_gold, :n_generated] = np.where(
        similarity_matrix >= threshold,
        similarity_matrix,
        -1.0
    )

    row_ind, col_ind = linear_sum_assignment(
        -matrix
    )

    matches = []

    for i, j in zip(row_ind, col_ind):

        if (
            i < n_gold
            and j < n_generated
            and similarity_matrix[i, j] >= threshold
        ):
            matches.append(
                (
                    i,
                    j,
                    float(similarity_matrix[i, j])
                )
            )

    return matches

def thresholded_similarity_scores(
    matches,
    n_gold,
    n_generated,
    threshold
):
    """
    Convert already-matched semantic pairs
    into binary correct/incorrect matches.

    similarity >= threshold -> 1
    similarity < threshold  -> 0
    """

    if n_gold == 0 and n_generated == 0:
        return None, None, None, []

    if n_gold == 0 or n_generated == 0:
        return 0.0, 0.0, 0.0, []

    accepted_matches = [
        (
            i,
            j,
            score
        )
        for i, j, score in matches
        if score >= threshold
    ]

    matched_count = len(
        accepted_matches
    )

    precision = (
        matched_count
        / n_generated
    )

    recall = (
        matched_count
        / n_gold
    )

    if precision + recall == 0:
        f1 = 0.0

    else:
        f1 = (
            2
            * precision
            * recall
            / (precision + recall)
        )

    return (
        precision,
        recall,
        f1,
        accepted_matches,
    )

def similarity_scores(
    matches,
    n_gold,
    n_generated
):
    """
    Precision / Recall / F1 using the sum of
    matched semantic similarities.
    """

    if n_gold == 0 and n_generated == 0:
        return None, None, None

    if n_gold == 0 or n_generated == 0:
        return 0.0, 0.0, 0.0

    matched_score = sum(
        score
        for _, _, score in matches
    )

    precision = (
        matched_score
        / n_generated
    )

    recall = (
        matched_score
        / n_gold
    )

    if precision + recall == 0:
        f1 = 0.0

    else:
        f1 = (
            2
            * precision
            * recall
            / (precision + recall)
        )

    return precision, recall, f1

SCORING_MODES = ("continuous", "binary")


class WeightedActionMapping(dict):
    """gold action -> generated action, carrying generated action -> semantic similarity."""

    def __init__(self, mapping=(), weights=None):
        super().__init__(mapping)
        self.weights = dict(weights or {})


def compare_semantic_similarity_matrix(
    gold_names,
    generated_names,
    similarity_matrix,
    threshold=0.8,
    scoring="continuous"
):
    if scoring not in SCORING_MODES:
        raise ValueError(f"scoring must be one of {SCORING_MODES}, got {scoring!r}")
    # --------------------------------------------------------
    # Step 1: matching using raw similarity values
    # --------------------------------------------------------

    raw_matches = (
        raw_one_to_one_matches(
            similarity_matrix
        )
    )

    # --------------------------------------------------------
    # Step 2: threshold AFTER matching
    # --------------------------------------------------------

    if scoring == "binary":
        (
            precision,
            recall,
            f1,
            accepted_matches,
        ) = thresholded_similarity_scores(
            raw_matches,
            len(gold_names),
            len(generated_names),
            threshold
        )
    else:
        # Continuous: every optimal pair contributes its own similarity; the threshold only
        # labels pairs in the match details.
        precision, recall, f1 = similarity_scores(
            raw_matches,
            len(gold_names),
            len(generated_names)
        )
        accepted_matches = raw_matches

    # --------------------------------------------------------
    # Keep all matches for analysis
    # --------------------------------------------------------

    raw_match_details = [
        {
            "gold":
                gold_names[i],

            "generated":
                generated_names[j],

            "similarity":
                score,

            "accepted":
                score >= threshold,
        }
        for i, j, score
        in raw_matches
    ]

    # --------------------------------------------------------
    # Only accepted matches are semantic correspondences
    # --------------------------------------------------------

    accepted_match_details = [
        {
            "gold":
                gold_names[i],

            "generated":
                generated_names[j],

            "similarity":
                score,
        }
        for i, j, score
        in accepted_matches
    ]

    return {
        "precision":
            precision,

        "recall":
            recall,

        "f1":
            f1,

        "threshold":
            threshold,

        "scoring":
            scoring,

        "matches":
            accepted_match_details,

        "raw_matches":
            raw_match_details,
    }

def compare_similarity_matrix(
    gold_names,
    generated_names,
    similarity_matrix,
    threshold=0.5
):

    matches = best_one_to_one_matches(
        similarity_matrix,
        threshold
    )

    precision, recall, f1 = similarity_scores(
        matches,
        len(gold_names),
        len(generated_names)
    )

    match_details = [
        {
            "gold": gold_names[i],
            "generated": generated_names[j],
            "similarity": score
        }
        for i, j, score in matches
    ]

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "matches": match_details
    }
