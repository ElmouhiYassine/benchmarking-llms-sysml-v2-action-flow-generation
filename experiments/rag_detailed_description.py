from pathlib import Path

from tqdm import tqdm

from data.loaders import load_quality_instances
from eval.metrics import evaluate_sysml_similarity
from eval.evaluation_utils import (
    empty_similarity_metrics,
    extract_similarity_metrics,
)
from models.ollama_client import LocalLLMClient
from retrieval.semantic import SemanticRetriever
from prompts.few_shot_detailed_description import build_few_shot_prompt
from utils.io import save_json
from utils.sysml import (
    clean_sysml_output,
    start_sysml_kernel,
    load_mosaico_library,
    check_sysml,
)
from utils.experiment import (
    build_experiment_summary,
    save_experiment_summary,
)


def run_rag_experiment(
    eval_dataset_path,
    quality_dataset_path,
    model_name,
    output_dir,
    mosaico_path,
    temperature=0.0,
    semantic_threshold=0.8,
    top_k=2,
):

    eval_samples = load_quality_instances(
        eval_dataset_path,
        input_field="detailed_description"
    )
    quality_samples = load_quality_instances(
        quality_dataset_path,
        input_field="detailed_description"
    )
    retriever = SemanticRetriever()
    retriever.build_index(quality_samples)

    client = LocalLLMClient(
        model_name=model_name,
        temperature=temperature,
    )

    km, kc = start_sysml_kernel()

    results = []

    try:

        load_mosaico_library(
            kc,
            mosaico_path
        )

        for sample in tqdm(
                eval_samples,
                desc="Running RAG detailed-description experiment"
        ):
            sample_id = sample["id"]
            user_input = sample["input"]
            target = sample["target"]

            retrieved = retriever.retrieve_with_scores(
                query=user_input,
                top_k=top_k,
                exclude_id=sample.get("id"),
                exclude_origin=sample.get("origin"),
                exclude_text=user_input,
            )
            prompt = build_few_shot_prompt(
                user_input=user_input,
                examples=retrieved,
            )
            # ========================================================
            # Generate SysML
            # ========================================================

            try:

                output = client.generate(
                    prompt
                )

                output = clean_sysml_output(
                    output
                )

            except Exception as e:

                results.append({
                    "id": sample_id,
                    "origin": sample["origin"],
                    "file": sample["file"],
                    "experiment_type": "rag",
                    "model": model_name,
                    "input": user_input,
                    "target": target,
                    "prompt": prompt,
                    "retrieved_examples": [
                        {
                            "id": example.get("id"),
                            "origin": example.get("origin"),
                            "similarity": example["similarity"],
                        }
                        for example in retrieved
                    ],
                    "output": "",

                    # Validation
                    "sysml_valid": False,
                    "sysml_errors": [],
                    "sysml_warnings": [],
                    "sysml_parser_output": "",

                    # Similarity
                    **empty_similarity_metrics(),

                    # Errors
                    "similarity_error": None,
                    "generation_error": str(e),
                })

                continue

            # ========================================================
            # Validate generated SysML
            # ========================================================

            try:

                validation = check_sysml(
                    kc,
                    output
                )

            except Exception as e:

                validation = {
                    "valid": False,
                    "errors": [
                        (
                            "Validator exception: "
                            f"{str(e)}"
                        )
                    ],
                    "warnings": [],
                    "output": "",
                }

            # ========================================================
            # Similarity evaluation
            # ========================================================

            metrics = empty_similarity_metrics()

            similarity_error = None

            if validation["valid"]:

                try:

                    similarity_result = (
                        evaluate_sysml_similarity(
                            gold_sysml=target,
                            generated_sysml=output,
                            semantic_threshold=semantic_threshold,
                            debug=False,
                        )
                    )

                    metrics = (
                        extract_similarity_metrics(
                            similarity_result
                        )
                    )

                except Exception as e:

                    similarity_error = str(e)

            # ========================================================
            # Print sample results
            # ========================================================

            if validation["valid"]:

                print(
                    f"{sample_id} | "
                    f"action={metrics['action_similarity']} | "
                    f"decision={metrics['decision_similarity']} | "
                    f"fork={metrics['fork_similarity']} | "
                    f"join={metrics['join_similarity']} | "
                    f"workflow={metrics['workflow_similarity']}"
                )

            # ========================================================
            # Save sample result
            # ========================================================

            results.append({
                "id": sample_id,
                "origin": sample["origin"],
                "file": sample["file"],

                "experiment_type":
                    "rag",

                "model":
                    model_name,

                "input":
                    user_input,

                "target":
                    target,

                "prompt":
                    prompt,

                "retrieved_examples": [
                    {
                        "id": example.get("id"),
                        "origin": example.get("origin"),
                        "similarity": example["similarity"],
                    }
                    for example in retrieved
                ],

                "output":
                    output,

                # Validation
                "sysml_valid":
                    validation["valid"],

                "sysml_errors":
                    validation["errors"],

                "sysml_warnings":
                    validation["warnings"],

                "sysml_parser_output":
                    validation["output"],

                # Similarity
                **metrics,

                # Errors
                "similarity_error":
                    similarity_error,

                "generation_error":
                    None,
            })

    finally:

        kc.stop_channels()
        km.shutdown_kernel(now=True)

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    results_path = (
        output_dir
        / "rag_detailed_description_results.json"
    )

    save_json(
        results,
        str(results_path)
    )

    summary = build_experiment_summary(
        results=results,
        model_name=model_name,
        experiment_type="rag",
        input_type="detailed_description",
        temperature=temperature,
        extra_config={
            "semantic_threshold": semantic_threshold,
            "retrieval": "semantic",
            "retrieval_top_k": top_k,
            "retrieval_input": "detailed_description",
            "quality_dataset_path": str(quality_dataset_path),
        },
    )

    summary_path, comparison_csv_path = (
        save_experiment_summary(
            summary=summary,
            output_dir=output_dir,
        )
    )

if __name__ == "__main__":

    run_rag_experiment(
        eval_dataset_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "dataset preparation/"
            "worfbench_sysmlv2_described.csv"
        ),
        quality_dataset_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "quality instances"
        ),

        model_name="gemma4:31b",

        output_dir=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "results/"
            "rag_gemma4_31b_detailed_description"
        ),

        mosaico_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "library/MOSAICO.sysml"
        ),

        temperature=0.0,
    )