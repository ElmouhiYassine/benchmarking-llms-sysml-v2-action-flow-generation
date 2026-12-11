"""Generate workflow-oriented descriptions for enriched WorFBench CSV rows."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataset_generation.enrich_detailed_description import enrich_csv
from dataset_generation.enrich_sapsam import DESCRIPTION_PROMPT


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "dataset preparation/worfbench_sysmlv2_enriched.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "dataset preparation/worfbench_sysmlv2_described.csv"
DEFAULT_CHECKPOINT = PROJECT_ROOT / "dataset preparation/worfbench_sysmlv2_description.checkpoint.jsonl"


WORFBENCH_TEXT_IMPROVEMENT_PROMPT = """Review this SysML v2 workflow before its natural-language description is generated.

Return JSON only:
{{"package": null, "action_def": null, "actions": [], "joins": [], "decisions": []}}

The package is named PackageName and the action definition is named
ProcessName. Both are placeholders. Replace them with concise, valid SysML
identifiers derived from the overall goal of the workflow: package in
lowerCamelCase or UpperCamelCase, action definition in UpperCamelCase.
The package field and the action_def field are each either null or one object
with original_name and new_name.

For context, here is the beginning of the original task prompt (truncated, it
may be a title, an instruction, or the start of a longer text):
{context}

Use this only as background to choose better names and clearer descriptions.
It is incomplete and may not match the workflow exactly, so the SysML workflow
remains the source of truth: do not add steps or details that appear only in
the context.

Forks are written as the keyword "fork" and have no name, so never rename or
list them. Only named joins (for example joinNode5) and decisions can be renamed.

Rename every action, join, or decision whose name is unnamed, opaque,
generic, or difficult to understand, such as action1 or joinNode5. Use concise
valid SysML identifiers that describe the existing operation. Also provide an
improved description for actions whose current description is missing, vague,
or unclear, for example a terse command such as click[Buy Now]. Keep the
original intent; do not add details that are not in the workflow.

Do not add, remove, reorder, or reinterpret workflow elements. Do not change
control flow, conditions, or structure. Do not invent actors or lanes. Every
original_name must refer to an explicitly declared existing element and be
copied exactly, including capitalization. Proposed identifiers must be unique
and must not conflict with existing declarations.

Example action item:
{{"original_name": "action1", "new_name": "findWakeUpTime",
  "description": "Work out what time you need to wake up in the morning."}}

Example node item:
{{"original_name": "joinNode5", "new_name": "preparationJoin"}}

SysML workflow:
{sysml}
"""

WORFBENCH_DESCRIPTION_PROMPT = DESCRIPTION_PROMPT.replace(
    "Do not:\n- mention SysML syntax",
    "The start and done markers are only the beginning and end of the workflow,\n"
    "not actions. Describe the beginning as \"The process begins with <first real\n"
    "activity>\" (or \"The process begins, then <first real activity>\"), and the end\n"
    "as the process finishing after the last activity. Never call them a \"start\n"
    "action\", \"start step\", or \"done action\".\n\n"
    "Do not:\n- mention SysML syntax",
    1,
)
assert WORFBENCH_DESCRIPTION_PROMPT != DESCRIPTION_PROMPT


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=DEFAULT_INPUT)
    parser.add_argument("--output", default=DEFAULT_OUTPUT)
    parser.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT)
    parser.add_argument("--model", default="gemma3:27b")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--resume", action="store_true")
    return parser


if __name__ == "__main__":
    args = build_parser().parse_args()
    enrich_csv(
        args.input,
        args.output,
        args.checkpoint,
        args.model,
        args.temperature,
        args.max_retries,
        args.limit,
        args.resume,
    )
