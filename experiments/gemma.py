from pathlib import Path
from typing import List

import pandas as pd
from tqdm import tqdm

from prompts.zero_shot import PROMPT_BUILDERS
from models.ollama_client import LLMClient
from utils.io import load_data, save_json


def run_experiment(
    dataset_path: str,
    model_name: str,
    output_dir: str,
    prompt_types: List[str],
    temperature: float = 0.0,
) -> None:
    samples = load_data(dataset_path)

    client = LLMClient(
        model_name=model_name,
        temperature=temperature,
    )

    results = []

    for sample_index, sample in enumerate(
        tqdm(samples, desc=f"Running prompt experiment with {model_name}")
    ):
        sample_id = sample.get("id", f"sample_{sample_index}")
        origin = sample.get("origin", "")
        user_input = sample.get("input", "")
        target = sample.get("target", "")

        if not user_input:
            results.append({
                "id": sample_id,
                "origin": origin,
                "prompt_type": None,
                "model": model_name,
                "input": user_input,
                "target": target,
                "prompt": "",
                "output": "",
                "error": "Missing input field",
            })
            continue

        for prompt_type in prompt_types:
            if prompt_type not in PROMPT_BUILDERS:
                results.append({
                    "id": sample_id,
                    "origin": origin,
                    "prompt_type": prompt_type,
                    "model": model_name,
                    "input": user_input,
                    "target": target,
                    "prompt": "",
                    "output": "",
                    "error": f"Unknown prompt type: {prompt_type}",
                })
                continue

            prompt_builder = PROMPT_BUILDERS[prompt_type]
            prompt = prompt_builder(user_input)

            try:
                output = client.generate(prompt)
                error = ""
            except Exception as e:
                output = ""
                error = str(e)

            results.append({
                "id": sample_id,
                "origin": origin,
                "prompt_type": prompt_type,
                "model": model_name,
                "input": user_input,
                "target": target,
                "prompt": prompt,
                "output": output,
                "error": error,
            })

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    safe_model_name = model_name.replace("/", "_").replace(":", "_")

    json_path = output_path / f"prompt_results_{safe_model_name}.json"
    csv_path = output_path / f"prompt_results_{safe_model_name}.csv"

    save_json(results, str(json_path))
    pd.DataFrame(results).to_csv(csv_path, index=False)

    print(f"Saved JSON results to: {json_path}")
    print(f"Saved CSV results to: {csv_path}")


if __name__ == "__main__":
    run_experiment(
        dataset_path="samples.json",
        model_name="gemma3:27b",
        output_dir="results/prompt_refining_gemma",
        prompt_types=[
            "standard",
            "multistep"
        ],
        temperature=0.0,
    )