"""Hand-authored simplified JSON examples; no SysML-to-JSON heuristics."""
from prompts.few_shot_detailed_description import FIXED_EXAMPLES


def complete_example():
    return {
        "package": "ExampleWorkflow",
        "agents": [{"id": "tester", "type": "TesterAgent"},
                   {"id": "programmer", "type": "ProgrammerAgent"}],
        "nodes": [
            {"id": "start", "type": "start", "name": "Start"},
            {"id": "actionA", "type": "action", "name": "Initial Action",
             "description": "Perform the initial action.", "agent": "tester", "split": "parallel"},
            {"id": "actionB", "type": "action", "name": "Task B",
             "description": "Perform task B.", "agent": "tester"},
            {"id": "actionC", "type": "action", "name": "Task C",
             "description": "Perform task C.", "agent": "programmer"},
            {"id": "checkCondition", "type": "action", "name": "Check Condition",
             "description": "Evaluate the condition.", "agent": "programmer",
             "merge": "synchronize", "outputs": [{"name": "result", "type": "Boolean"}]},
            {"id": "decision1", "type": "decision", "name": "Condition Decision"},
            {"id": "actionD", "type": "action", "name": "Task D",
             "description": "Perform task D when the condition is true.", "agent": "programmer"},
            {"id": "actionE", "type": "action", "name": "Task E",
             "description": "Perform task E when the condition is false.", "agent": "tester"},
            {"id": "end", "type": "end", "name": "End"},
        ],
        "edges": [
            {"from": "start", "to": "actionA"},
            {"from": "actionA", "to": "actionB"}, {"from": "actionA", "to": "actionC"},
            {"from": "actionB", "to": "checkCondition"}, {"from": "actionC", "to": "checkCondition"},
            {"from": "checkCondition", "to": "decision1"},
            {"from": "decision1", "to": "actionD", "condition": "checkCondition.result"},
            {"from": "decision1", "to": "actionE", "condition": "else"},
            {"from": "actionD", "to": "end"}, {"from": "actionE", "to": "end"},
        ],
    }


def fixed_examples():
    def workflow(name, steps):
        return {
            "package": name,
            "agents": [{"id": "coordinator", "type": "SolutionAgent"}],
            "nodes": [{"id": "start", "type": "start", "name": "Start"}] + [
                {"id": ident, "type": "action", "name": ident, "description": description,
                 "agent": "coordinator"} for ident, description in steps
            ] + [{"id": "end", "type": "end", "name": "End"}],
            "edges": [],
        }
    first = workflow("featureImplementationWorkflow", [
        ("analyzeFeatureRequest", "Analyze the feature request and identify its requirements."),
        ("designImplementation", "Design integration into the software architecture."),
        ("implementFeature", "Implement the requested feature according to the design."),
        ("writeUnitTests", "Create unit tests for the implemented feature."),
        ("executeUnitTests", "Execute the unit tests and record their results."),
        ("prepareCodeReview", "Prepare implementation and test results for code review."),
    ])
    chain = [node["id"] for node in first["nodes"]]
    first["edges"] = [{"from": a, "to": b} for a, b in zip(chain, chain[1:])]
    second = workflow("releaseVerificationWorkflow", [
        ("receiveReleaseCandidate", "Receive the software release candidate for verification."),
        ("runAutomatedTests", "Execute automated tests to verify the release candidate."),
        ("performSecurityScan", "Scan the release candidate for security vulnerabilities."),
        ("evaluateReleaseReadiness", "Evaluate verification results and determine deployment approval."),
        ("deployRelease", "Deploy the approved release candidate to production."),
        ("notifyDeployment", "Notify stakeholders that the release has been deployed."),
        ("prepareRemediationReport", "Document issues that prevent deployment."),
        ("notifyMaintainers", "Inform maintainers about required corrections."),
    ])
    second["nodes"][1]["split"] = "parallel"
    second["nodes"][4].update(
        merge="synchronize", outputs=[{"name": "ready", "type": "Boolean"}],
    )
    second["nodes"].insert(-1, {"id": "releaseDecision", "type": "decision", "name": "Release Decision"})
    second["edges"] = [{"from": a, "to": b} for a, b in [
        ("start", "receiveReleaseCandidate"),
        ("receiveReleaseCandidate", "runAutomatedTests"), ("receiveReleaseCandidate", "performSecurityScan"),
        ("runAutomatedTests", "evaluateReleaseReadiness"), ("performSecurityScan", "evaluateReleaseReadiness"),
        ("evaluateReleaseReadiness", "releaseDecision"),
        ("deployRelease", "notifyDeployment"), ("notifyDeployment", "end"),
        ("prepareRemediationReport", "notifyMaintainers"), ("notifyMaintainers", "end"),
    ]] + [
        {"from": "releaseDecision", "to": "deployRelease", "condition": "evaluateReleaseReadiness.ready"},
        {"from": "releaseDecision", "to": "prepareRemediationReport", "condition": "else"},
    ]
    return [{"input": source["input"], "target": target, "reference_sysml": source["target"]}
            for source, target in zip(FIXED_EXAMPLES, (first, second))]
