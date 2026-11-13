from pathlib import Path
import pandas as pd
from tqdm import tqdm

from prompts.zero_shot import PROMPT_BUILDERS
from models.openai_client import LLMClient
from utils.io import load_data, save_json


def run_experiment(
    dataset_path: str,
    model_name: str,
    output_dir: str,
    prompt_types: list[str],
    temperature: float = 0.0,
) -> None:
    samples = load_data(dataset_path)

    client = LLMClient(
        model_name=model_name,
        temperature=temperature,
    )

    results = []

    for sample_index, sample in enumerate(tqdm(samples, desc="Running zero-shot experiment")):
        sample_id = sample.get("id", f"sample_{sample_index}")
        origin = sample.get("origin", "")
        user_input = sample["input"]
        target = sample.get("target", "")

        for prompt_type in prompt_types:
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

    Path(output_dir).mkdir(parents=True, exist_ok=True)

    json_path = str(Path(output_dir) / "zero_shot_results.json")
    csv_path = str(Path(output_dir) / "zero_shot_results.csv")

    save_json(results, json_path)
    pd.DataFrame(results).to_csv(csv_path, index=False)

    print(f"Saved JSON results to: {json_path}")
    print(f"Saved CSV results to: {csv_path}")


if __name__ == "__main__":
    run_experiment(
        dataset_path="samples.json",
        model_name="gpt-4.1-mini",
        output_dir="results/zero_shot_openai",
        prompt_types=["standard", "multistep"],
        temperature=0.0,
    )