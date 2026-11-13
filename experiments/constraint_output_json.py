from pathlib import Path
import pandas as pd
from tqdm import tqdm

from models.ollama_client import LLMClient
from utils.io import load_data, save_json
from utils.json_utils import extract_json, validate_workflow_json
from prompts.json_prompt import build_json_prompt
from schemas.workflow_schema import WORKFLOW_JSON_SCHEMA
from converters.json_to_sysml import json_to_sysml


def run_json_constrained_experiment(
    dataset_path,model_name,output_dir, temperature = 0.0):

    samples = load_data(dataset_path)

    #ollama
    client = LLMClient(
        model_name=model_name,
        temperature=temperature,
    )

    results = []

    for sample_index, sample in enumerate(
        tqdm(samples, desc=f"Running JSON constrained experiment with {model_name}")
    ):
        sample_id = sample.get("id", f"sample_{sample_index}")
        origin = sample.get("origin", "")
        user_input = sample.get("input", "")
        target = sample.get("target", "")

        prompt = build_json_prompt(user_input)

        raw_output = ""
        parsed_json = None
        sysml_output = ""
        error = ""

        try:
            raw_output = client.generate(prompt)
            parsed_json = extract_json(raw_output)
            validate_workflow_json(parsed_json, WORKFLOW_JSON_SCHEMA)
            sysml_output = json_to_sysml(parsed_json)

        except Exception as e:
            error = str(e)

        results.append({
            "id": sample_id,
            "origin": origin,
            "model": model_name,
            "input": user_input,
            "target": target,
            "prompt": prompt,
            "json_output_raw": raw_output,
            "json_output_parsed": parsed_json,
            "sysml_output": sysml_output,
            "error": error,
        })

    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    safe_model_name = model_name.replace("/", "_").replace(":", "_")

    json_path = output_path / f"json_constrained_results_{safe_model_name}.json"
    csv_path = output_path / f"json_constrained_results_{safe_model_name}.csv"

    save_json(results, str(json_path))
    pd.DataFrame(results).to_csv(csv_path, index=False)

    print(f"Saved JSON results to: {json_path}")
    print(f"Saved CSV results to: {csv_path}")


if __name__ == "__main__":
    run_json_constrained_experiment(
        dataset_path="samples.json",
        model_name="gemma3:27b",
        output_dir="results/json_constrained_gemma",
        temperature=0.0,
    )