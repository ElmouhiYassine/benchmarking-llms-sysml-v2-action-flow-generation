from eval.graph_utils import incoming_nodes, outgoing_nodes
from eval.semantic_metrics import condition_to_text, is_regular_action


def print_workflow_debug(
    workflow,
    title="WORKFLOW"
):

    print()
    print("=" * 80)
    print(title)
    print("=" * 80)

    # ========================================================
    # Actions
    # ========================================================

    print("\nACTIONS:")

    for name, action in workflow["actions"].items():

        action_type = action.get(
            "type",
            "action"
        )

        print(
            f"   {name} "
            f"[{action_type}]"
        )

    # ========================================================
    # Decisions
    # ========================================================

    print("\nDECISIONS:")

    for name, decision in workflow[
        "decisions"
    ].items():

        print("  ", name)

        for branch in decision.get(
            "branches",
            []
        ):

            print(
                "      ",
                branch
            )

    # ========================================================
    # Forks / joins
    # ========================================================

    print(
        "\nFORKS:",
        workflow["forks"]
    )

    print(
        "\nJOINS:",
        workflow["joins"]
    )

    # ========================================================
    # All extracted edges
    # ========================================================

    print("\nEDGES:")

    for edge in workflow["edges"]:

        print(
            "  ",
            edge
        )

    # ========================================================
    # Start flow
    # ========================================================

    print("\nSTART FLOW:")

    start_edges = [
        edge
        for edge in workflow["edges"]
        if edge["source"] == "start"
    ]

    for edge in start_edges:

        print(
            f"   START -> "
            f"{edge['target']}"
        )

    # ========================================================
    # End flow
    # ========================================================

    print("\nEND FLOW:")

    end_edges = [
        edge
        for edge in workflow["edges"]
        if edge["target"] == "done"
    ]

    for edge in end_edges:

        print(
            f"   {edge['source']} -> END"
        )

    # ========================================================
    # Direct action -> action edges
    # ========================================================

    print("\nDIRECT ACTION FLOWS:")

    actions = workflow[
        "actions"
    ]

    for edge in workflow["edges"]:

        source = edge["source"]
        target = edge["target"]

        if (
            source in actions
            and target in actions
            and is_regular_action(
                actions[source]
            )
            and is_regular_action(
                actions[target]
            )
        ):

            print(
                f"   {source} -> {target}"
            )

    # ========================================================
    # Decision flows
    # ========================================================

    print("\nDECISION FLOWS:")

    for decision_name, decision in workflow[
        "decisions"
    ].items():

        for branch in decision.get(
            "branches",
            []
        ):

            condition = branch.get(
                "condition"
            )

            target = branch[
                "target"
            ]

            condition_text = (
                condition_to_text(
                    condition,
                    workflow
                )
            )

            print(
                f"   {decision_name}: "
                f"{condition_text} "
                f"-> {target}"
            )

    # ========================================================
    # Fork flows
    # ========================================================

    print("\nFORK FLOWS:")

    for fork in workflow[
        "forks"
    ]:

        incoming = incoming_nodes(
            fork,
            workflow
        )

        outgoing = outgoing_nodes(
            fork,
            workflow
        )

        print(
            f"   {fork}"
        )

        print(
            f"      incoming: "
            f"{incoming}"
        )

        print(
            f"      outgoing: "
            f"{outgoing}"
        )

    # ========================================================
    # Join flows
    # ========================================================

    print("\nJOIN FLOWS:")

    for join in workflow[
        "joins"
    ]:

        incoming = incoming_nodes(
            join,
            workflow
        )

        outgoing = outgoing_nodes(
            join,
            workflow
        )

        print(
            f"   {join}"
        )

        print(
            f"      incoming: "
            f"{incoming}"
        )

        print(
            f"      outgoing: "
            f"{outgoing}"
        )
