"""Independent simplified JSON prompt, shared by all JSON experimental conditions."""
import json

from .schema import JSON_SCHEMA
from .examples import complete_example


def build_system_prompt():
    return """Interpret the workflow description faithfully. Output ONLY one valid JSON object,
without markdown, explanations, or SysML. Follow the schema exactly.

Declare agents in agents as {id,type}. Preserve explicit roles; when none is specified,
declare a generic instance such as {"id":"coordinator","type":"SolutionAgent"}.
Every action requires id, type:"action", name, description, and a declared agent.
Preserve descriptions, agent assignments, and typed outputs (Boolean, String, Integer, Real).
Omit outputs when absent. Never invent specialized agents, actions, or conditions.
Use distinct IDs for distinct action occurrences; reuse an ID for the same occurrence
reached by several paths. IDs, not human-readable names, are used in every reference.

Generate only start, end, action, and decision nodes. Start/end/decision nodes require
id, type, name and must not have description, agent, or outputs.
NEVER generate explicit fork, join, or merge nodes.
For concurrent outgoing branches annotate the source action/start with split:"parallel".
For parallel synchronization annotate the target with merge:"synchronize".
For conditional convergence annotate the target with merge:"alternative".
Do not infer synchronization merely from multiple incoming edges. Multiple incoming
edges need a merge annotation, except terminal end nodes may collect termination paths.
Multiple outgoing edges need split:"parallel" or an explicit decision. A split must
have at least two outgoing edges; a merge must have at least two incoming edges.
The converter constructs the annotated fork/join/alternative-merge control nodes.

Every decision has at least two outgoing edges. Each has a condition consisting of
an exact declared Boolean action output reference, e.g. "checkCondition.result",
or "else" for at most one final default branch. Never use decision outputs or bare
undeclared variables. Never add a guard to a non-decision edge. Multiway decisions
use distinct Boolean output references and optionally a final else.
Do not invent missing outputs to satisfy a guard: explicitly declare only outputs
supported by the description. Preserve every described edge, loop, and termination.
All nodes must be reachable from a start and have a path to an end. Do not drop
disconnected actions or invent relationships to hide inconsistent input.

Generic format example only; do not copy behavior absent from the requested workflow.
Description: Tester performs action A, then tester performs B concurrently with programmer
performing C. After both finish, programmer evaluates a Boolean condition. On true,
programmer performs D; otherwise tester performs E. Either path terminates.
JSON:
""" + json.dumps(complete_example(), ensure_ascii=False, indent=2) + """

Full JSON schema:
""" + json.dumps(JSON_SCHEMA, ensure_ascii=False, sort_keys=True)


def build_user_prompt(description, examples=(), example_format="json"):
    parts = []
    if examples and example_format == "sysml":
        parts.append(
            "Retrieved examples below pair descriptions with SysML models. Use them only "
            "as workflow-understanding references, not as the output format. "
            "Return JSON following the system schema, never SysML."
        )
    for index, example in enumerate(examples, 1):
        target = (example["target"] if example_format == "sysml"
                  else json.dumps(example["target"], ensure_ascii=False))
        label = "SysML reference" if example_format == "sysml" else "JSON"
        parts.append(f"Example {index}\nDescription:\n{example['input']}\n{label}:\n" + target)
    parts.append("Generate the JSON workflow for this description:\n\n" + description)
    return "\n\n".join(parts)
