"""Activity-diagram similarity after Fauzan et al. (2018).

Independent implementation of "Activity Diagram Similarity Measurement:
A Different Approach". It reuses only the SysML parser and does not depend on
(or change) the Action / Workflow / Structural similarity metrics.

Mapping of the paper's model onto parsed SysML workflows:
  * action nodes  -> regular (non-decisionStep) actions; SysML has no object nodes,
                     so w_act = 1 and w_obj = 0 (paper, Eq. 2)
  * initial/final -> ``start`` / ``done``
  * decision, fork, join -> the parsed control nodes (no merge node is parsed,
                     so the merge category is always empty)
  * flow          -> (source node, flow name, target node); the flow name is the
                     decision-branch condition, "-" otherwise
Node values are compared with a pluggable text similarity (default MiniLM cosine,
as in the rest of the project; the paper uses Wu-Palmer / Levenshtein).
Node types must match exactly, otherwise the node similarity is 0.

Choices the paper leaves open:
  * w_prop / w_fl are "arbitrary": default 0.5 / 0.5.
  * Eq. 3-15 sum, over the larger collection, each element's best match in the
    other collection (not one-to-one) and divide by the larger size. With equal
    sizes both directions are averaged so the score is symmetric.
  * Adaptive weights (Eq. 2, 5, 16) are proportional to element counts, taken
    only over categories present in both diagrams. Hence a control-flow category
    present in just one diagram is not penalized by flow similarity.
  * Eq. 16 weights src / name / tgt equally; the name is included only if at
    least one of the two flows has one.
  * Eq. 17 weights pre-flow and post-flow equally (0.5 / 0.5).

Matching of collection elements (``matching`` argument):
  * ``"best_match"`` (default, the paper's Eq. 3-15 as written): every element takes
    its best counterpart, so one element may be reused several times.
  * ``"one_to_one"``: the elements of the two collections are paired one-to-one
    (Hungarian, maximizing the summed similarity) in *every* collection: actions,
    initial/final flows, action-to-action flows and the (pre-flow, post-flow) pairs
    of decisions, forks and joins. The sum of the paired similarities is divided
    by the larger collection size, exactly as in the paper; unpaired elements
    contribute 0. Only the pairing changes: weights, element similarities
    (Eq. 16-17) and the adaptive category weights are the same in both modes.

Property similarity (``property_aggregation`` argument):
  * ``"paper"`` (default): Eq. 3 as above, controlled by ``matching``.
  * ``"action_f1"``: the project's Action Similarity. Hungarian one-to-one pairing
    of the actions on the same cosine matrix, then F1 = 2 * sum(paired similarity)
    / (|gold actions| + |generated actions|), regardless of ``matching``. It equals
    the paper value when both diagrams have the same number of actions and is
    higher otherwise (the paper divides by the larger collection instead).

SysML Similarity = 1/2 Action Similarity + 1/2 Flow Similarity is the SysML counterpart
of the paper's activity similarity (Eq. 1); the result key ``sysml_similarity`` is
identical to ``activity_similarity``. With ``property_aggregation="action_f1"`` the
Action Similarity term is the project's own.
"""

import re

import numpy as np

from eval.workflow_parser import parse_sysml_workflow

MATCHING_MODES = ("best_match", "one_to_one")
PROPERTY_AGGREGATIONS = ("paper", "action_f1")

INITIAL = "initial"
FINAL = "final"
ACTION = "action"
DECISION = "decision"
FORK = "fork"
JOIN = "join"
NO_NAME = "-"

SIMPLE_FLOW_CATEGORIES = ("init", "fin", "aa")
PAIR_FLOW_CATEGORIES = ("des", "frk", "join")
FLOW_CATEGORIES = ("init", "fin", "des", "frk", "join", "aa")

_MODEL = None
_EMBEDDINGS = {}


def _embedding(text):
    global _MODEL
    if text not in _EMBEDDINGS:
        if _MODEL is None:
            from sentence_transformers import SentenceTransformer

            _MODEL = SentenceTransformer("all-MiniLM-L6-v2")
        _EMBEDDINGS[text] = _MODEL.encode(text, normalize_embeddings=True)
    return _EMBEDDINGS[text]


def _default_text_similarity(a, b):
    """Cosine similarity of MiniLM embeddings, clipped to [0, 1]."""
    return max(0.0, min(1.0, float(_embedding(a) @ _embedding(b))))


def _split_identifier(text):
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", text.strip())
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return re.sub(r"[\s._]+", " ", text).strip().lower()


def _action_text(name):
    """Same text as eval.semantic_metrics.normalized_action_name (kept in sync by a
    test; not imported because that module loads a MiniLM model at import time)."""
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", name.strip())
    return re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).lower()


class _TextSimilarity:
    """Cached, symmetric text similarity where equal texts score 1."""

    def __init__(self, similarity_fn=None):
        self._fn = similarity_fn or _default_text_similarity
        self._cache = {}

    def __call__(self, a, b):
        if a == b:
            return 1.0
        key = (a, b) if a <= b else (b, a)
        if key not in self._cache:
            self._cache[key] = max(0.0, min(1.0, float(self._fn(*key))))
        return self._cache[key]


# --------------------------------------------------------------------------
# Workflow -> activity diagram (nodes + flows)
# --------------------------------------------------------------------------

def _diagram_nodes(workflow):
    nodes = {"start": (INITIAL, ""), "done": (FINAL, "")}
    for name, action in workflow.get("actions", {}).items():
        if action.get("type", "").lower() != "decisionstep":
            nodes[name] = (ACTION, _action_text(name))
    for name in workflow.get("decisions", {}):
        nodes[name] = (DECISION, "")
    for name in workflow.get("forks", []):
        nodes[name] = (FORK, "")
    for name in workflow.get("joins", []):
        nodes[name] = (JOIN, "")
    return nodes


def _flow_name(edge):
    condition = edge.get("condition")
    if edge.get("type") != "decision" or not condition:
        return NO_NAME
    return _split_identifier(str(condition))


def build_activity_diagram(workflow):
    """Return ``(nodes, flows)``.

    ``nodes`` maps a node id to ``(type, value)``. ``flows`` is a deduplicated
    list of ``(source_id, name, target_id)``; parser nodes that are not
    diagram nodes (e.g. decisionStep actions) are collapsed.
    """
    nodes = _diagram_nodes(workflow)
    adjacency = {}
    for edge in workflow.get("edges", []):
        adjacency.setdefault(edge["source"], []).append(edge)

    flows = []
    seen = set()
    for source in nodes:
        for first in adjacency.get(source, []):
            name = _flow_name(first)
            queue = [first["target"]]
            visited = set()
            while queue:
                current = queue.pop(0)
                if current in visited:
                    continue
                visited.add(current)
                if current in nodes:
                    flow = (source, name, current)
                    if flow not in seen:
                        seen.add(flow)
                        flows.append(flow)
                    continue
                queue.extend(
                    edge["target"] for edge in adjacency.get(current, [])
                )
    return nodes, flows


# --------------------------------------------------------------------------
# Elementary similarities
# --------------------------------------------------------------------------

def _node_similarity(node1, node2, text_sim):
    """Types must match; actions additionally compare their lexical value."""
    if node1[0] != node2[0]:
        return 0.0
    if node1[0] == ACTION:
        return text_sim(node1[1], node2[1])
    return 1.0


def _flow_content_similarity(flow1, flow2, nodes1, nodes2, text_sim):
    """cfSim (Eq. 16): source with source, name with name, target with target."""
    parts = [
        _node_similarity(nodes1[flow1[0]], nodes2[flow2[0]], text_sim),
        _node_similarity(nodes1[flow1[2]], nodes2[flow2[2]], text_sim),
    ]
    if flow1[1] != NO_NAME or flow2[1] != NO_NAME:
        if flow1[1] == NO_NAME or flow2[1] == NO_NAME:
            parts.append(0.0)
        else:
            parts.append(text_sim(flow1[1], flow2[1]))
    return sum(parts) / len(parts)


def _pair_flow_similarity(pair1, pair2, nodes1, nodes2, text_sim, w_pre=0.5, w_post=0.5):
    """pairFlowSim (Eq. 17): pre-flow with pre-flow, post-flow with post-flow."""
    pre = _flow_content_similarity(pair1[0], pair2[0], nodes1, nodes2, text_sim)
    post = _flow_content_similarity(pair1[1], pair2[1], nodes1, nodes2, text_sim)
    return w_pre * pre + w_post * post


def _best_match_similarity(items1, items2, similarity):
    """Shared form of Eq. 3-15 (None when both collections are empty)."""
    if not items1 and not items2:
        return None
    if not items1 or not items2:
        return 0.0

    # similarity(a, b) always receives (element of diagram 1, element of diagram 2)
    def from_first():
        return sum(
            max(similarity(a, b) for b in items2) for a in items1
        )

    def from_second():
        return sum(
            max(similarity(a, b) for a in items1) for b in items2
        )

    size = max(len(items1), len(items2))
    if len(items1) > len(items2):
        total = from_first()
    elif len(items2) > len(items1):
        total = from_second()
    else:
        total = (from_first() + from_second()) / 2
    return total / size


def _one_to_one_similarity(items1, items2, similarity):
    """Eq. 3-15 with a one-to-one pairing; the sum is divided by the larger size."""
    if not items1 and not items2:
        return None
    if not items1 or not items2:
        return 0.0

    from scipy.optimize import linear_sum_assignment

    matrix = np.array([[similarity(a, b) for b in items2] for a in items1])
    rows, columns = linear_sum_assignment(-matrix)
    return float(matrix[rows, columns].sum()) / max(len(items1), len(items2))


def _collection_similarity(items1, items2, similarity, matching):
    if matching == "one_to_one":
        return _one_to_one_similarity(items1, items2, similarity)
    return _best_match_similarity(items1, items2, similarity)


# --------------------------------------------------------------------------
# Flow categories
# --------------------------------------------------------------------------

def _control_pairs(control_type, nodes, flows):
    """(pre-flow, post-flow) pairs around every node of ``control_type``."""
    pairs = []
    for node, (node_type, _) in nodes.items():
        if node_type != control_type:
            continue
        incoming = [flow for flow in flows if flow[2] == node]
        outgoing = [flow for flow in flows if flow[0] == node]
        pairs.extend((pre, post) for pre in incoming for post in outgoing)
    return pairs


def _flow_categories(nodes, flows):
    """Collect, per category, the elements compared in Eq. 6-15."""
    return {
        "init": [
            nodes[target] for source, _, target in flows
            if nodes[source][0] == INITIAL
        ],
        "fin": [
            nodes[source] for source, _, target in flows
            if nodes[target][0] == FINAL
        ],
        "des": _control_pairs(DECISION, nodes, flows),
        "frk": _control_pairs(FORK, nodes, flows),
        "join": _control_pairs(JOIN, nodes, flows),
        "aa": [
            flow for flow in flows
            if nodes[flow[0]][0] == ACTION and nodes[flow[2]][0] == ACTION
        ],
    }


def _category_similarity(category, items1, items2, nodes1, nodes2, text_sim, matching):
    if category in ("init", "fin"):
        def similarity(a, b):
            return _node_similarity(a, b, text_sim)
    elif category == "aa":
        def similarity(a, b):
            return _flow_content_similarity(a, b, nodes1, nodes2, text_sim)
    else:
        def similarity(a, b):
            return _pair_flow_similarity(a, b, nodes1, nodes2, text_sim)
    return _collection_similarity(items1, items2, similarity, matching)


def flow_information_similarity(
    nodes1, flows1, nodes2, flows2, text_sim, matching="best_match"
):
    """flSim (Eq. 5) with adaptive weights over categories present in both."""
    categories1 = _flow_categories(nodes1, flows1)
    categories2 = _flow_categories(nodes2, flows2)

    if not flows1 and not flows2:
        return None, {}, {}

    similarities = {}
    counts = {}
    for category in FLOW_CATEGORIES:
        items1, items2 = categories1[category], categories2[category]
        if not items1 or not items2:
            continue
        similarities[category] = _category_similarity(
            category, items1, items2, nodes1, nodes2, text_sim, matching
        )
        counts[category] = len(items1) + len(items2)

    total = sum(counts.values())
    if total == 0:
        return 0.0, {}, {}

    weights = {category: count / total for category, count in counts.items()}
    value = sum(weights[c] * similarities[c] for c in weights)
    return value, similarities, weights


def _action_f1_similarity(items1, items2, similarity):
    """Project Action Similarity: Hungarian pairing, similarity-weighted F1."""
    if not items1 and not items2:
        return None
    if not items1 or not items2:
        return 0.0

    from scipy.optimize import linear_sum_assignment

    matrix = np.array([[similarity(a, b) for b in items2] for a in items1])
    rows, columns = linear_sum_assignment(-matrix)
    return 2 * float(matrix[rows, columns].sum()) / (len(items1) + len(items2))


def _workflow_action_texts(workflow):
    """Regular actions exactly as the project's Action Similarity lists them."""
    return [
        _action_text(action["name"])
        for action in workflow.get("actions", {}).values()
        if action.get("type", "").lower() != "decisionstep"
    ]


def property_information_similarity(
    nodes1,
    nodes2,
    text_sim,
    matching="best_match",
    property_aggregation="paper",
    workflows=None,
):
    """propSim (Eq. 2-3). No object nodes exist, so w_act = 1 and w_obj = 0.

    ``"action_f1"`` reads the actions from the parsed ``workflows`` (as the project
    does) rather than from the diagram nodes, where an action sharing its name with
    a decision/fork/join would be overwritten by that control node.
    """
    if property_aggregation == "action_f1":
        return _action_f1_similarity(
            *(_workflow_action_texts(workflow) for workflow in workflows), text_sim
        )
    actions1 = [value for node_type, value in nodes1.values() if node_type == ACTION]
    actions2 = [value for node_type, value in nodes2.values() if node_type == ACTION]
    return _collection_similarity(actions1, actions2, text_sim, matching)


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def activity_diagram_similarity(
    gold_workflow,
    generated_workflow,
    w_prop=0.5,
    w_fl=0.5,
    text_similarity=None,
    matching="best_match",
    property_aggregation="paper",
):
    """activitySim (Eq. 1) between two parsed workflows.

    ``text_similarity(a, b) -> [0, 1]`` overrides the MiniLM default.
    ``matching`` is ``"best_match"`` (paper) or ``"one_to_one"`` (see module doc).
    ``property_aggregation`` is ``"paper"`` or ``"action_f1"`` (see module doc).
    Components that are empty in both diagrams are skipped (their weight is
    redistributed); if both are empty the result is 1.0.
    """
    if w_prop < 0 or w_fl < 0 or (w_prop + w_fl) == 0:
        raise ValueError("w_prop and w_fl must be non-negative and not both 0")
    if matching not in MATCHING_MODES:
        raise ValueError(f"matching must be one of {MATCHING_MODES}, got {matching!r}")
    if property_aggregation not in PROPERTY_AGGREGATIONS:
        raise ValueError(
            f"property_aggregation must be one of {PROPERTY_AGGREGATIONS}, "
            f"got {property_aggregation!r}"
        )

    text_sim = _TextSimilarity(text_similarity)
    nodes1, flows1 = build_activity_diagram(gold_workflow)
    nodes2, flows2 = build_activity_diagram(generated_workflow)

    property_similarity = property_information_similarity(
        nodes1, nodes2, text_sim, matching, property_aggregation,
        (gold_workflow, generated_workflow),
    )
    flow_similarity, category_similarities, category_weights = (
        flow_information_similarity(
            nodes1, flows1, nodes2, flows2, text_sim, matching
        )
    )

    available = [
        (weight, value)
        for weight, value in (
            (w_prop, property_similarity),
            (w_fl, flow_similarity),
        )
        if value is not None and weight > 0
    ]
    if available:
        total_weight = sum(weight for weight, _ in available)
        activity_similarity = sum(w * v for w, v in available) / total_weight
    else:
        activity_similarity = 1.0

    return {
        "activity_similarity": activity_similarity,
        "sysml_similarity": activity_similarity,
        "property_similarity": property_similarity,
        "flow_similarity": flow_similarity,
        "category_similarities": category_similarities,
        "category_weights": category_weights,
        "matching": matching,
        "property_aggregation": property_aggregation,
    }


def evaluate_different_approach_similarity(
    gold_sysml,
    generated_sysml,
    w_prop=0.5,
    w_fl=0.5,
    text_similarity=None,
    preserve_explicit_done=True,
    matching="best_match",
    property_aggregation="paper",
):
    """Parse two SysML v2 sources and return the Fauzan et al. similarity."""
    gold = parse_sysml_workflow(
        gold_sysml, preserve_explicit_done=preserve_explicit_done
    )
    generated = parse_sysml_workflow(
        generated_sysml, preserve_explicit_done=preserve_explicit_done
    )
    return activity_diagram_similarity(
        gold, generated, w_prop, w_fl, text_similarity, matching, property_aggregation
    )
