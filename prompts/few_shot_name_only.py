"""SysML v2 workflow-generation prompts shared by zero-shot, few-shot and RAG.

Prompt version: v2. Role-based calls must use build_messages() or build_prompts()
and send the resulting system/user contents in separate API roles.
"""
from typing import Dict, List, Optional
from scripts.prepare_name_only_examples import strip_action_bodies

#


FIXED_EXAMPLES = [
    {
        "input": """
The process starts by collecting a set of notes. Next, the notes are organized into categories. Finally, a summary is written based on the organized notes, and the process ends.
""".strip(),

        "target": """
private import MOSAICO::*;

package NotesWorkflow {

    action def ProcessNotes {

        solutionAgent : SolutionAgent;

        action collectNotes : Step {
            ::> description = "Collect a set of notes.";
            agent = solutionAgent;
        }

        action organizeNotes : Step {
            ::> description = "Organize the collected notes into categories.";
            agent = solutionAgent;
        }

        action writeSummary : Step {
            ::> description = "Write a summary based on the organized notes.";
            agent = solutionAgent;
        }

        first start then collectNotes;
        first collectNotes then organizeNotes;
        first organizeNotes then writeSummary;
        first writeSummary then done;
    }
}
""".strip(),
    },

    {
        "input": """
The process begins by selecting an image. Then, the image is cropped to remove unnecessary areas. Next, its brightness is adjusted. After that, the modified image is saved, and the process finishes.
""".strip(),

        "target": """
private import MOSAICO::*;

package ImageWorkflow {

    action def EditImage {

        solutionAgent : SolutionAgent;

        action selectImage : Step {
            ::> description = "Select an image for editing.";
            agent = solutionAgent;
        }

        action cropImage : Step {
            ::> description = "Crop the image to remove unnecessary areas.";
            agent = solutionAgent;
        }

        action adjustBrightness : Step {
            ::> description = "Adjust the brightness of the image.";
            agent = solutionAgent;
        }

        action saveImage : Step {
            ::> description = "Save the modified image.";
            agent = solutionAgent;
        }

        first start then selectImage;
        first selectImage then cropImage;
        first cropImage then adjustBrightness;
        first adjustBrightness then saveImage;
        first saveImage then done;
    }
}
""".strip(),
    },

    {
        "input": """
The process begins by receiving a sample. Next, two activities are performed in parallel: checking the sample's dimensions and examining its surface. Once both checks are completed, the results are evaluated. If the sample meets the requirements, it is accepted. Otherwise, it is rejected. The process then ends.
""".strip(),

        "target": """
private import MOSAICO::*;
private import ScalarValues::*;

package SampleInspectionWorkflow {

    action def InspectSample {

        solutionAgent : SolutionAgent;

        action receiveSample : Step {
            ::> description = "Receive the sample for inspection.";
            agent = solutionAgent;
        }

        action checkDimensions : Step {
            ::> description = "Check the dimensions of the sample.";
            agent = solutionAgent;
        }

        action examineSurface : Step {
            ::> description = "Examine the surface of the sample.";
            agent = solutionAgent;
        }

        action evaluateResults : Step {
            ::> description = "Evaluate whether the sample meets the requirements.";
            agent = solutionAgent;
            out acceptable : Boolean;
        }

        action acceptSample : Step {
            ::> description = "Accept the sample.";
            agent = solutionAgent;
        }

        action rejectSample : Step {
            ::> description = "Reject the sample.";
            agent = solutionAgent;
        }

        fork inspectionFork;
        join inspectionJoin;
        decide inspectionDecision;

        first start then receiveSample;
        first receiveSample then inspectionFork;

        first inspectionFork then checkDimensions;
        first inspectionFork then examineSurface;

        first checkDimensions then inspectionJoin;
        first examineSurface then inspectionJoin;

        first inspectionJoin then evaluateResults;
        first evaluateResults then inspectionDecision;

        first inspectionDecision;
            if evaluateResults.acceptable then acceptSample;
            else rejectSample;

        first acceptSample then done;
        first rejectSample then done;
    }
}
""".strip(),
    },
]




def format_examples(examples, start_index=1):
    formatted = []

    for i, ex in enumerate(examples, start=start_index):
        formatted.append(
            f"""Example {i}
Workflow description:
{ex["input"]}

SysML v2:
{ex["target"]}
"""
        )

    return "\n\n".join(formatted)


# SYSML_SYSTEM_PROMPT = """You are an expert in SysML v2 workflow modeling.
# Generate syntactically valid SysML v2 workflow code from a natural-language description.
#
# WORKFLOW SEMANTICS
# - The description is authoritative. Preserve all described actions, execution order, conditions, alternatives, parallelism, synchronization, repeated action occurrences, and termination paths.
# - Do not invent, omit, or merge distinct workflow behavior.
# - Use separate identifiers for distinct occurrences of the same action.
# - Reuse the same identifier when multiple paths converge on one action occurrence.
# - Distinguish conditional alternatives from parallel execution and synchronization.
#
# 1. GENERAL STRUCTURE
#
# - Begin with `private import MOSAICO::*;` to import the action and agent types.
# - Include `private import ScalarValues::*;` when scalar types are used.
# - Define a package containing an `action def`.
# - Inside the action definition, declare agents, actions, decisions, forks, and joins before defining control flow.
# - Preserve SysML keywords and operators exactly as shown in the template.
# - Use unique identifiers without spaces. Never use the same identifier for different elements.
# - Every identifier used in control flow must reference a declared node, except the built-in `start` and `done`.
#
# 2. AGENTS AND ACTIONS
#
# Agents:
# - Declare specialized agent types using `part def agentType specializes SolutionAgent { }`.
# - Declare their instances using `agentInstance : agentType;`.
# - If no specific agent is provided, use `solutionAgent : SolutionAgent;`.
# - Every action must reference an existing agent instance.
#
# Actions:
# - Declare actions using `action actionName : Step { ... }`.
# - Every action must contain a description and an agent assignment.
# - Declare typed outputs only when required by the workflow.
# - Boolean outputs used in conditions must be declared inside their producing actions.
# - Preserve explicitly specified output names and types.
# - Every declared action must be connected to its intended execution path.
#
# 3. DECISIONS
#
# - Declare decisions using `decide decisionName;`.
# - Use decisions for conditional alternatives, not parallel execution.
# - Define all outgoing branches of a decision in a single `first decisionName;` block.
# - Use `if` for guarded branches and an optional final `else` for the default branch.
# - For multiway decisions, use multiple `if` statements; never use `else if`.
# - Every guard must reference a declared Boolean output of an action, such as `actionName.result`.
# - Never reference outputs of decision nodes or undeclared variables.
# - Preserve the intended meaning of conditions, including negations and mutually exclusive alternatives.
# - Use decision-style merges when alternative paths converge; do not use synchronization joins.
#
# 4. FORKS
#
# - Declare forks using `fork forkName;`.
# - Use forks when multiple branches execute in parallel.
# - Define one outgoing succession from the fork for each parallel branch.
# - Preserve the hierarchy of nested parallel branches.
# - Do not flatten nested forks or use forks for conditional alternatives.
#
# 5. JOINS
#
# - Declare joins using `join joinName;`.
# - Use joins when parallel branches must synchronize before execution continues.
# - Connect every required parallel branch to the join.
# - Continue execution from the join only after the required branches have completed.
# - Do not use joins to merge mutually exclusive conditional paths.
#
# 6. CONTROL FLOW
#
# - Sequence: `first sourceName then targetName;`
# - Termination: `first sourceName then done;`
# - Decision branches use `first decisionName;` followed by `if` and `else` statements.
# - Forks use multiple outgoing successions.
# - Joins use multiple incoming successions.
# - Write all control-flow statements after the declarations.
# - Never declare nodes inside successions.
# - Never use `then action`, `then fork`, or `then join`.
# - Do not introduce duplicate edges, missing connections, or disconnected actions.
# - Preserve all described termination paths.
#
# 7. CONSISTENCY CHECKS
#
# Before producing the final code, internally verify:
# - All required SysML keywords, operators, and delimiters are present.
# - Every identifier is valid, unique, and used consistently.
# - All agents and agent types are correctly declared and referenced.
# - Every action has a description and a valid agent assignment.
# - Every guard references a declared Boolean output of an action.
# - Every decision has exactly one complete outgoing branch block.
# - Forks represent parallelism, joins represent synchronization, and decisions represent alternatives.
# - All declared actions are connected to their intended paths.
# - The generated workflow preserves the behavior described in the input.
#
# 8. SYSML V2 TEMPLATE
#
# The following template demonstrates the required SysML v2 syntax and structure.
#
# IMPORTANT:
# - Follow its syntax, declaration order, keywords, and operators exactly.
# - Names such as `packageName`, `agentType`, `agentInstance`, `actionName1`, `decisionName`, `forkName`, and `joinName` are placeholders to replace with appropriate identifiers.
# - The template illustrates syntax only, NOT a workflow structure to reproduce.
# - Generate only the actions, agents, decisions, forks, joins, and connections required by the input description.
# - Do not copy unnecessary nodes or control-flow relationships from the template.
# - Add or remove declarations and successions as needed to represent the described workflow.
#
# private import MOSAICO::*;
# private import ScalarValues::*;
#
# package packageName {
#
#     action def workflowName {
#
#         // AGENT TYPE AND INSTANCE
#         part def agentType specializes SolutionAgent {
#         }
#
#         agentInstance : agentType;
#
#         // ACTIONS
#         action actionName1 : Step {
#             ::> description = "Description of action 1.";
#             agent = agentInstance;
#             out result : Boolean;
#         }
#
#         action actionName2 : Step {
#             ::> description = "Description of action 2.";
#             agent = agentInstance;
#         }
#
#         action actionName3 : Step {
#             ::> description = "Description of action 3.";
#             agent = agentInstance;
#         }
#
#         action actionName4 : Step {
#             ::> description = "Description of action 4.";
#             agent = agentInstance;
#         }
#
#         // CONTROL NODES
#         decide decisionName;
#         fork forkName;
#         join joinName;
#
#         // CONTROL FLOW
#         first start then actionName1;
#
#         first actionName1 then decisionName;
#         first decisionName;
#             if actionName1.result then forkName;
#             else actionName2;
#
#         first forkName then actionName3;
#         first forkName then actionName4;
#
#         first actionName3 then joinName;
#         first actionName4 then joinName;
#
#         first joinName then done;
#         first actionName2 then done;
#     }
# }
#
# Return ONLY SysML v2 code, without explanations or markdown fences."""

SYSML_SYSTEM_PROMPT = """
You are an expert in SysML v2 modeling.

Generate a SysML v2 workflow model from the provided
natural-language process description.

Return only SysML v2 code, without explanations
or additional text.
""".strip()

def build_system_prompt(include_examples: bool = True) -> str:
    return SYSML_SYSTEM_PROMPT


FIXED_EXAMPLES = [
    {**example, "target": strip_action_bodies(example["target"])}
    for example in FIXED_EXAMPLES
]


def build_user_prompt(
    user_input: str,
    examples: Optional[List[Dict[str, str]]] = None,
    include_examples: bool = True,
) -> str:
    sections = []
    if include_examples:
        selected_examples = FIXED_EXAMPLES if examples is None else [
            {**example, "target": strip_action_bodies(example["target"])}
            for example in examples
        ]
        if selected_examples:
            sections.append(
                "Examples of description-to-SysML v2 conversion. "
                "Follow their syntax, not any behavior absent from the current workflow.\n\n"
                + format_examples(selected_examples).strip()
            )

    sections.append(
        "Generate the SysML v2 model for this workflow description:\n\n"
        + user_input.strip()
    )
    return "\n\n".join(sections)


def build_prompts(
    user_input: str,
    examples: Optional[List[Dict[str, str]]] = None,
    include_examples: bool = True,
):
    return (
        build_system_prompt(),
        build_user_prompt(user_input, examples, include_examples),
    )


def build_messages(
    user_input: str,
    examples: Optional[List[Dict[str, str]]] = None,
    strategy: str = "zero_shot",
) -> List[Dict[str, str]]:
    """Ready for an OpenAI-compatible chat-completions `messages=` argument."""
    if strategy not in {"zero_shot", "few_shot", "rag"}:
        raise ValueError(f"Unknown strategy: {strategy}")
    if strategy == "rag" and examples is None:
        raise ValueError("RAG requires retrieved examples")
    system_content, user_content = build_prompts(
        user_input=user_input,
        examples=examples,
        include_examples=strategy != "zero_shot",
    )
    return [
        {"role": "system", "content": system_content},
        {"role": "user", "content": user_content},
    ]


def build_few_shot_prompt(
    user_input: str,
    examples: Optional[List[Dict[str, str]]] = None,
    include_examples: bool = True,
) -> str:
    """Legacy single-string prompt. Prefer build_messages() for role separation."""
    return "\n\n".join(build_prompts(user_input, examples, include_examples))


def build_zero_shot_prompt(user_input: str) -> str:
    """Legacy single-string prompt. Prefer build_messages() for role separation."""
    return build_few_shot_prompt(user_input, include_examples=False)
