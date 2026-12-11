from eval.workflow_parser import parse_sysml_workflow


def edges(workflow):
    return {(e["source"], e["target"]) for e in workflow["edges"]}


AFTER_START = """
package Anxiety {
    action def Reduce {
        first start;

        then fork; then support; then stimulants; then alcohol;
        action support {
            description = "Develop support.";
        }
        then joinAll;
        action stimulants {
            description = "Eliminate stimulants.";
        }
        then joinAll;
        action alcohol {
            description = "Limit alcohol.";
        }
        then joinAll;
        join  joinAll;

        then done;
    }
}
"""


def test_anonymous_fork_after_start_is_parsed():
    workflow = parse_sysml_workflow(AFTER_START)
    assert workflow["forks"] == ["__FORK_0__"]
    assert workflow["joins"] == ["joinAll"]
    assert edges(workflow) == {
        ("start", "__FORK_0__"),
        ("__FORK_0__", "support"),
        ("__FORK_0__", "stimulants"),
        ("__FORK_0__", "alcohol"),
        ("support", "joinAll"),
        ("stimulants", "joinAll"),
        ("alcohol", "joinAll"),
        ("joinAll", "done"),
    }


def test_anonymous_fork_after_action_body_is_unchanged():
    workflow = parse_sysml_workflow("""
    action def Work {
        first start;
        then action prepare {
        }
        then fork; then left; then right;
        action left {
        }
        then merge;
        action right {
        }
        then merge;
        join merge;
        then done;
    }
    """)
    assert workflow["forks"] == ["__FORK_0__"]
    assert edges(workflow) == {
        ("start", "prepare"),
        ("prepare", "__FORK_0__"),
        ("__FORK_0__", "left"),
        ("__FORK_0__", "right"),
        ("left", "merge"),
        ("right", "merge"),
        ("merge", "done"),
    }


def test_both_anonymous_fork_forms_get_distinct_names():
    workflow = parse_sysml_workflow("""
    action def Work {
        first start;
        then fork; then a; then b;
        action a {
        }
        then mid;
        action b {
        }
        then mid;
        join mid;
        then action c {
        }
        then fork; then d; then e;
        action d {
        }
        then done;
        action e {
        }
        then done;
    }
    """)
    assert len(workflow["forks"]) == 2
    assert len(set(workflow["forks"])) == 2
    start_fork = next(e["target"] for e in workflow["edges"] if e["source"] == "start")
    assert start_fork in workflow["forks"]
    assert {t for s, t in edges(workflow) if s == start_fork} == {"a", "b"}
    after_c = next(t for s, t in edges(workflow) if s == "c")
    assert after_c in workflow["forks"] and after_c != start_fork
    assert {t for s, t in edges(workflow) if s == after_c} == {"d", "e"}


def test_first_without_following_fork_is_not_a_fork():
    workflow = parse_sysml_workflow("""
    action def Work {
        first start;
        then action a {
        }
        then done;
    }
    """)
    assert workflow["forks"] == []
    assert edges(workflow) == {("start", "a"), ("a", "done")}
