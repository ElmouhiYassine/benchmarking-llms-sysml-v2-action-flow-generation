"""Minimal SysML prompt for experiments without MOSAICO agents or Step."""
from prompts.few_shot_detailed_description import FIXED_EXAMPLES as DETAILED_EXAMPLES
from prompts.few_shot_detailed_description import build_system_prompt, build_user_prompt
from scripts.strip_workflows_minimal import strip_sysml

SYSTEM_PROMPT = build_system_prompt()

FIXED_EXAMPLES = [
    {"input": example["input"], "target": strip_sysml(example["target"])}
    for example in DETAILED_EXAMPLES
]


def build_prompts(user_input, examples=None, include_examples=True):
    selected = FIXED_EXAMPLES if examples is None else examples
    return SYSTEM_PROMPT, build_user_prompt(
        user_input, examples=selected, include_examples=include_examples)
