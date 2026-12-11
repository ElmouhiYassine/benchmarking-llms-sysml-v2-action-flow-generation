"""Generate workflow-oriented descriptions for enriched SOPBench CSV rows."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataset_generation.enrich_detailed_description import enrich_csv
from dataset_generation.enrich_sapsam import DESCRIPTION_PROMPT as SAPSAM_DESCRIPTION_PROMPT


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = PROJECT_ROOT / "dataset preparation/sopbench_sysmlv2_enriched.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "dataset preparation/sopbench_sysmlv2_described.csv"
DEFAULT_CHECKPOINT = PROJECT_ROOT / "dataset preparation/sopbench_sysmlv2_description.checkpoint.jsonl"

SOPBENCH_DESCRIPTION_PROMPT = SAPSAM_DESCRIPTION_PROMPT
SOPBENCH_TEXT_IMPROVEMENT_PROMPT = """Review this SysML v2 workflow before its natural-language description is generated.

Return JSON only:
{{"package": null, "agents": [], "actions": [], "forks": [], "joins": [], "decisions": []}}

Rename actions, forks, joins, or decisions whose names are unnamed, opaque,
generic, or difficult to understand. Use concise valid SysML identifiers
grounded in the existing action names, descriptions, and workflow context.
Also provide an improved description for actions whose current description is
missing, vague, or unclear.

Workflows normally provide explicit package, action-definition, and agent/lane
identifiers. Rename those structural identifiers only when they are
generic or opaque and the workflow context supports a meaningful replacement.
Do not invent actors, roles, actions, conditions, or structure. Preserve the
existing number of agents and all workflow behavior. Every original_name must
match an explicitly declared existing identifier exactly, including
capitalization. Apply any proposed rename consistently to all references.

The package field is either null or one object with original_name and new_name.
The agents field contains objects with original_name and new_name.

Example action item:
{{"original_name": "action1", "new_name": "fetchRecords",
  "description": "Fetch the records required by the workflow."}}

SysML workflow:
{sysml}
"""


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
