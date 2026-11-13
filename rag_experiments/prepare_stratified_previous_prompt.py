"""Snapshot an explicitly commented system prompt for an isolated prompting run."""
import ast
from pathlib import Path

from experiments.rag_retrieval.runner import load_json, write_json


def main():
    source = Path("prompts/few_shot_detailed_description.py")
    lines = source.read_text(encoding="utf-8").splitlines()
    starts = [i for i, line in enumerate(lines)
              if line.startswith('# SYSML_SYSTEM_PROMPT = """')]
    if len(starts) != 1:
        raise ValueError("Expected exactly one commented system prompt")
    block = []
    for line in lines[starts[0]:]:
        if not line.startswith("#"):
            break
        block.append(line[2:] if line.startswith("# ") else line[1:])
    tree = ast.parse("\n".join(block))
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.Assign):
        raise ValueError("Expected a single commented prompt assignment")
    prompt = ast.literal_eval(tree.body[0].value)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Previous prompt must be nonempty text")
    destination = Path("rag_experiments/config_rag_stratified_previous_prompt.json")
    if destination.exists():
        raise FileExistsError(destination)
    cfg = load_json(Path("rag_experiments/config_rag_stratified.json"))
    cfg["system_prompt"] = prompt
    cfg["results_dir"] = (
        "rag_experiments/results/rag_stratified_previous_prompt/gemma4_31b_deepinfra")
    write_json(destination, cfg)
    print(destination)


if __name__ == "__main__":
    main()
