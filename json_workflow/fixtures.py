"""Valid simplified JSON workflows covering sequence, branches, splits, merges, and cycles."""


def action(ident, description=None, agent="worker", outputs=(), **options):
    node = {
        "id": ident,
        "type": "action",
        "name": f"Descriptive name for {ident}",
        "description": description or f"Perform {ident}.",
    }
    node["agent"] = agent
    if outputs:
        node["outputs"] = [{"name": name, "type": kind} for name, kind in outputs]
    node.update(options)
    return node


def wf(nodes, edges, agents=None, package="testWorkflow"):
    """Build a workflow with already-specified simplified nodes and edges."""
    return {
        "package": package,
        "agents": list(agents) if agents is not None else [{"id": "worker", "type": "Worker"}],
        "nodes": nodes,
        "edges": edges,
    }


def chain(*ids):
    """Build unconditioned edges between consecutive node ids."""
    return [{"from": source, "to": target} for source, target in zip(ids, ids[1:])]


def sequential():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("a"),
            action("b"),
            action("c"),
            {"id": "end", "type": "end", "name": "Exit"},
        ],
        chain("start", "a", "b", "c", "end"),
    )


def binary():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("check", outputs=[("ok", "Boolean")]),
            {"id": "decision", "type": "decision", "name": "Approval decision"},
            action("yes"),
            action("no"),
            {"id": "end", "type": "end", "name": "Exit", "merge": "alternative"},
        ],
        [
            {"from": "start", "to": "check"},
            {"from": "check", "to": "decision"},
            {"from": "decision", "to": "yes", "condition": "check.ok"},
            {"from": "decision", "to": "no", "condition": "else"},
            {"from": "yes", "to": "end"},
            {"from": "no", "to": "end"},
        ],
    )


def multiway():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("rate", outputs=[("low", "Boolean"), ("middle", "Boolean")]),
            {"id": "decision", "type": "decision", "name": "Rate decision"},
            action("lowPath"),
            action("middlePath"),
            action("fallback"),
            {"id": "end", "type": "end", "name": "Exit", "merge": "synchronize"},
        ],
        [
            {"from": "start", "to": "rate"},
            {"from": "rate", "to": "decision"},
            {"from": "decision", "to": "lowPath", "condition": "rate.low"},
            {"from": "decision", "to": "middlePath", "condition": "rate.middle"},
            {"from": "decision", "to": "fallback", "condition": "else"},
            {"from": "lowPath", "to": "end"},
            {"from": "middlePath", "to": "end"},
            {"from": "fallback", "to": "end"},
        ],
    )


def nested_parallel():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("outer", split="parallel"),
            action("a"),
            action("inner", split="parallel"),
            action("c1"),
            action("c2"),
            action("innerJoin", merge="synchronize"),
            action("b"),
            action("outerJoin", merge="synchronize"),
            action("finish"),
            {"id": "end", "type": "end", "name": "Exit"},
        ],
        [
            {"from": "start", "to": "outer"},
            {"from": "outer", "to": "a"},
            {"from": "outer", "to": "inner"},
            {"from": "inner", "to": "c1"},
            {"from": "inner", "to": "c2"},
            {"from": "c1", "to": "innerJoin"},
            {"from": "c2", "to": "innerJoin"},
            {"from": "innerJoin", "to": "b"},
            {"from": "a", "to": "outerJoin"},
            {"from": "b", "to": "outerJoin"},
            {"from": "outerJoin", "to": "finish"},
            {"from": "finish", "to": "end"},
        ],
    )


def with_merge():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("check", outputs=[("ok", "Boolean")]),
            {"id": "decision", "type": "decision", "name": "Decision"},
            action("x"),
            action("y"),
            action("follow", merge="alternative"),
            {"id": "end", "type": "end", "name": "Exit"},
        ],
        [
            {"from": "start", "to": "check"},
            {"from": "check", "to": "decision"},
            {"from": "decision", "to": "x", "condition": "check.ok"},
            {"from": "decision", "to": "y", "condition": "else"},
            {"from": "x", "to": "follow"},
            {"from": "y", "to": "follow"},
            {"from": "follow", "to": "end"},
        ],
    )


def loop():
    return wf(
        [
            {"id": "start", "type": "start", "name": "Entry"},
            action("attempt", outputs=[("success", "Boolean")], merge="synchronize"),
            {"id": "decision", "type": "decision", "name": "Decision"},
            action("retry"),
            action("finish"),
            {"id": "end", "type": "end", "name": "Exit"},
        ],
        [
            {"from": "start", "to": "attempt"},
            {"from": "attempt", "to": "decision"},
            {"from": "decision", "to": "finish", "condition": "attempt.success"},
            {"from": "decision", "to": "retry", "condition": "else"},
            {"from": "retry", "to": "attempt"},
            {"from": "finish", "to": "end"},
        ],
    )


def multi_agent():
    agents = [
        {"id": "alice", "type": "Reviewer"},
        {"id": "bob", "type": "Reviewer"},
        {"id": "carol", "type": "Approver"},
    ]
    nodes = [
        {"id": "start", "type": "start", "name": "Entry"},
        action("a", agent="alice"),
        action("b", agent="bob"),
        action("c", agent="carol"),
        {"id": "end", "type": "end", "name": "Exit"},
    ]
    return wf(
        nodes,
        chain("start", "a", "b", "c", "end"),
        agents=agents,
    )


def multi_start():
    return wf(
        [
            {"id": "startA", "type": "start", "name": "First start"},
            {"id": "startB", "type": "start", "name": "Second start"},
            action("a"),
            action("b"),
            {"id": "endA", "type": "end", "name": "First end"},
            {"id": "endB", "type": "end", "name": "Second end"},
        ],
        [
            {"from": "startA", "to": "a"},
            {"from": "startB", "to": "b"},
            {"from": "a", "to": "endA"},
            {"from": "b", "to": "endB"},
        ],
    )


FIXTURES = {
    "sequential": sequential,
    "binary_decision": binary,
    "multiway_decision": multiway,
    "nested_parallel": nested_parallel,
    "decision_merge": with_merge,
    "repeat_loop": loop,
    "multi_agent": multi_agent,
    "multi_start": multi_start,
}


def fixture_workflows():
    """Return fresh workflows as a mapping in fixture insertion order."""
    return {name: factory() for name, factory in FIXTURES.items()}
