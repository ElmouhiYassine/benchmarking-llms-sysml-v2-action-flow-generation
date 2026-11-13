"""Prompt augmentation using the project's canonical SysML v2 prompt."""
from __future__ import annotations

from prompts.few_shot_detailed_description import build_prompts


def build_rag_prompts(description, examples, *, system_prompt=None):
    if not examples:
        raise ValueError("RAG prompt requires retrieved examples")
    if len({example["id"] for example in examples}) != len(examples):
        raise ValueError("Retrieved example IDs must be unique")
    # Existing prompt explicitly says demonstrations are syntax/format examples,
    # not behavior to copy into the target workflow.
    system, user = build_prompts(
        user_input=description,
        examples=[{"input": row["input"], "target": row["target"]} for row in examples],
        include_examples=True,
    )
    if system_prompt is not None:
        if not isinstance(system_prompt, str) or not system_prompt.strip():
            raise ValueError("System prompt override must be nonempty text")
        system = system_prompt
    return system, user


def build_baseline_prompts(description):
    return build_prompts(user_input=description, include_examples=False)
