import json
from schemas.workflow_schema import WORKFLOW_JSON_SCHEMA


def build_json_prompt(workflow_description: str) -> str:
    schema_text = json.dumps(WORKFLOW_JSON_SCHEMA, indent=2)

    return f"""
You are a workflow extraction system.

Convert the workflow description into JSON.

You must follow this JSON schema exactly:

{schema_text}

Rules:
- Output only valid JSON.
- Do not output Markdown.
- Do not add explanations.
- Node ids must be simple identifiers using lowercase letters, numbers, and underscores.
- Use type "start" for the initial node.
- Use type "end" for the final node.
- Use type "action" for normal tasks.

Decision rules:
- Use type "decision" ONLY for explicit conditional tests such as "if", "whether", "valid?", "approved?", "matches?", "safe?", "late?".
- If the workflow contains "if", "otherwise", "else", or conditional branching, you MUST create a separate node of type "decision".
- Do NOT put conditions on edges from action nodes.
- ONLY edges starting from a "decision" node may contain a "condition" field.
- Every outgoing edge from a "decision" node MUST contain a "condition" field.
- Edges from non-decision nodes MUST NOT contain a "condition" field.

Parallel execution rules:
- Use type "fork" for parallel splitting.
- Use type "join" for synchronization.
- If two or more activities execute simultaneously, such as with "while", "in parallel", "concurrently", or "at the same time", you MUST create a separate node of type "fork".
- A fork node must have one incoming edge and two or more outgoing edges.
- If two or more parallel branches synchronize before continuing, such as with "once both are completed", "after all are done", or "when both finish", you MUST create a separate node of type "join".
- A join node must have two or more incoming edges and one outgoing edge.
- Do NOT represent parallelism by connecting one action directly to multiple action nodes.
- Always use explicit fork and join nodes for parallel workflows.

General edge rules:
- Every edge must connect existing node ids.

Decision example:
If the workflow says:
"The system validates payment. If the payment is valid, the order is shipped. Otherwise, it is cancelled."

Then create:
- action node: validate_payment
- decision node: payment_valid
- edge validate_payment -> payment_valid without condition
- edge payment_valid -> ship_order with condition "valid"
- edge payment_valid -> cancel_order with condition "invalid"

Parallel example:
If the workflow says:
"The kitchen prepares the meal while the cashier processes the payment. Once both are completed, the meal is delivered."

Then create:
- fork node: parallel_split
- action node: prepare_meal
- action node: process_payment
- join node: parallel_join
- edge before parallel work -> parallel_split
- edge parallel_split -> prepare_meal
- edge parallel_split -> process_payment
- edge prepare_meal -> parallel_join
- edge process_payment -> parallel_join
- edge parallel_join -> deliver_meal

Workflow description:
{workflow_description}
""".strip()