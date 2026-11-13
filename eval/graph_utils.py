START = "__START__"
END = "__END__"
DECISION = "__DECISION__"
FORK = "__FORK__"
JOIN = "__JOIN__"


def incoming_nodes(
    node,
    workflow
):

    return [
        edge["source"]

        for edge in workflow.get(
            "edges",
            []
        )

        if edge["target"] == node
    ]


def outgoing_nodes(
    node,
    workflow
):

    return [
        edge["target"]

        for edge in workflow.get(
            "edges",
            []
        )

        if edge["source"] == node
    ]


def build_adjacency(workflow):

    adjacency = {}

    for edge in workflow.get("edges", []):

        adjacency.setdefault(
            edge["source"],
            []
        ).append(
            edge["target"]
        )

    return adjacency


def build_reverse_adjacency(workflow):

    reverse = {}

    for edge in workflow.get("edges", []):

        reverse.setdefault(
            edge["target"],
            []
        ).append(
            edge["source"]
        )

    return reverse


def item_weight(item, weights):
    """Product of the similarity weights of the (generated-space) actions in an item."""
    if not weights:
        return 1.0
    names = item if isinstance(item, tuple) else (item,)
    weight = 1.0
    for name in names:
        weight *= weights.get(name, 1.0)
    return weight


def exact_set_similarity(gold_items, generated_items, both_empty=None, weights=None):
    """Set F1. With `weights` (generated action -> similarity) every correct item counts its
    weight instead of 1, so continuous action similarity flows through the comparison."""
    gold_items = set(gold_items)
    generated_items = set(generated_items)

    if not gold_items and not generated_items:
        return {"precision": both_empty, "recall": both_empty, "f1": both_empty}

    if not gold_items or not generated_items:
        return {"precision": 0.0, "recall": 0.0, "f1": 0.0}

    correct = sum(item_weight(item, weights) for item in gold_items & generated_items)
    precision = correct / len(generated_items)
    recall = correct / len(gold_items)
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return {"precision": precision, "recall": recall, "f1": f1}
