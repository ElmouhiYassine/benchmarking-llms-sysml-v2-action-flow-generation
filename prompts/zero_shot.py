from typing import Callable, Dict


def build_prompt_standard(user_input: str) -> str:
    return f"""
You are an expert in SysML v2.

Generate valid SysML v2 workflow code from the workflow description below.

Requirements:
- Output only SysML v2 code
- Include actions and control flow
- Use decisions only when necessary
- Use forks and joins for parallelism
- Keep the syntax clean and consistent
- Do not add explanations
- Do not use markdown fences

Workflow description:
{user_input}
""".strip()


def build_prompt_multistep(user_input: str) -> str:
    return f"""
You are an expert in SysML v2.

Before generating the final SysML v2 code, internally:
- identify workflow actions
- identify dependencies
- identify decisions if any
- identify parallel branches if any

Generate a coherent workflow structure before writing the final SysML v2 code.

Output only SysML v2 code.
Do not add explanations.
Do not use markdown fences.

Workflow description:
Workflow description:
{user_input}
""".strip()


PROMPT_BUILDERS = {
    "standard": build_prompt_standard,
    "multistep": build_prompt_multistep,
}