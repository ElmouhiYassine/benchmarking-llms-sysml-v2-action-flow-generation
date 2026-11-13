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

from prompts.few_shot_user_prompt import (
    build_few_shot_prompt,
)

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
    semantic_threshold=0.5,
    top_k=2,
):

    # ========================================================
    # Load evaluation samples
    # ========================================================

    eval_samples = load_quality_instances(
        eval_dataset_path,
        input_field="user_prompt"
    )
    quality_samples = load_quality_instances(
        quality_dataset_path,
        input_field="user_prompt"
    )
    retriever = SemanticRetriever()
    retriever.build_index(quality_samples)

    print(
        f"Loaded {len(eval_samples)} "
        f"evaluation samples"
    )

    # ========================================================
    # LLM
    # ========================================================

    client = LocalLLMClient(
        model_name=model_name,
        temperature=temperature,
    )

    # ========================================================
    # Start SysML kernel
    # ========================================================

    km, kc = start_sysml_kernel()

    results = []

    try:

        # ====================================================
        # Load MOSAICO
        # ====================================================

        load_mosaico_library(
            kc,
            mosaico_path
        )

        # ====================================================
        # Run experiment
        # ====================================================

        for sample in tqdm(
            eval_samples,
            desc="Running few-shot user-prompt experiment"
        ):

            sample_id = sample["id"]
            user_input = sample["input"]
            target = sample["target"]

            # =================================================
            # Build few-shot prompt
            # =================================================

            retrieved = retriever.retrieve_with_scores(
                query=user_input,
                top_k=top_k,
                exclude_id=sample.get("id"),
                exclude_origin=sample.get("origin"),
                exclude_text=user_input,
            )
            print(f"\nQuery: {user_input[:160]}")
            for rank, example in enumerate(retrieved, start=1):
                print(
                    f"Retrieved {rank}: {example.get('origin', example.get('id'))} "
                    f"| similarity={example['similarity']:.4f}"
                )
            prompt = build_few_shot_prompt(
                user_input=user_input,
                examples=retrieved,
            )

            # =================================================
            # Generate SysML
            # =================================================

            try:

                output = client.generate(
                    prompt
                )

                output = clean_sysml_output(
                    output
                )

                print(
                    f"\nGenerated output for sample "
                    f"{sample_id}:\n"
                    f"{output}\n"
                )

            except Exception as e:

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
                        "",

                    # Validation
                    "sysml_valid":
                        False,

                    "sysml_errors":
                        [],

                    "sysml_warnings":
                        [],

                    "sysml_parser_output":
                        "",

                    # Similarity
                    **empty_similarity_metrics(),

                    # Errors
                    "similarity_error":
                        None,

                    "generation_error":
                        str(e),
                })

                continue

            # =================================================
            # Validate generated SysML
            # =================================================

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

            # =================================================
            # Similarity evaluation
            # =================================================

            metrics = empty_similarity_metrics()

            similarity_error = None

            if validation["valid"]:

                try:

                    similarity_result = (
                        evaluate_sysml_similarity(
                            gold_sysml=target,
                            generated_sysml=output,
                            semantic_threshold=semantic_threshold,
                        )
                    )

                    metrics = (
                        extract_similarity_metrics(
                            similarity_result
                        )
                    )

                except Exception as e:

                    similarity_error = str(e)

            # =================================================
            # Print sample results
            # =================================================

            if validation["valid"]:

                print(
                    f"Sample {sample_id} similarity:"
                )

                if (
                    metrics["action_similarity"]
                    is not None
                ):

                    print(
                        f"  Action F1:           "
                        f"{metrics['action_similarity'] * 100:.2f}%"
                    )

                if (
                    metrics["workflow_similarity"]
                    is not None
                ):

                    print(
                        f"  Workflow similarity: "
                        f"{metrics['workflow_similarity'] * 100:.2f}%"
                    )

                print()

            else:

                print(
                    f"Sample {sample_id}: "
                    f"invalid SysML"
                )

            # =================================================
            # Save sample result
            # =================================================

            results.append({
                "id":
                    sample_id,

                "origin":
                    sample["origin"],

                "file":
                    sample["file"],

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

        km.shutdown_kernel(
            now=True
        )

    # ========================================================
    # Save detailed per-sample results
    # ========================================================

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    results_path = (
        output_dir
        / "rag_user_prompt_results.json"
    )

    save_json(
        results,
        str(results_path)
    )

    # ========================================================
    # Build experiment summary
    # ========================================================

    summary = build_experiment_summary(
        results=results,
        model_name=model_name,
        experiment_type="rag",
        input_type="user_prompt",
        temperature=temperature,
        extra_config={
            "semantic_threshold": semantic_threshold,
            "retrieval": "semantic",
            "retrieval_top_k": top_k,
            "retrieval_input": "user_prompt",
            "quality_dataset_path": str(quality_dataset_path),
        },
    )

    print(
        f"Object metrics: action_f1={summary['action_f1']}, "
        f"decision_f1={summary['decision_f1']}, "
        f"fork_f1={summary['fork_f1']}, join_f1={summary['join_f1']}"
    )
    print(
        f"Flow metrics: action_f1={summary['action_flow_f1']}, "
        f"decision_f1={summary['decision_flow_f1']}, "
        f"fork_f1={summary['fork_flow_f1']}, "
        f"join_f1={summary['join_flow_f1']}, "
        f"workflow={summary['workflow_similarity']}"
    )
    print(
        f"Structural metrics: similarity={summary['structural_similarity']}, "
        f"node_f1={summary['structural_node_f1']}, "
        f"edge_f1={summary['structural_edge_f1']}, "
        f"local_topology_f1={summary['structural_local_topology_f1']}"
    )

    # ========================================================
    # Save summary + global comparison CSV
    # ========================================================

    summary_path, comparison_csv_path = (
        save_experiment_summary(
            summary=summary,
            output_dir=output_dir,
        )
    )

    print(
        f"Saved detailed results to: "
        f"{results_path}"
    )

    print(
        f"Saved experiment summary to: "
        f"{summary_path}"
    )

    print(
        f"Updated comparison CSV: "
        f"{comparison_csv_path}"
    )


if __name__ == "__main__":

    run_rag_experiment(
        eval_dataset_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "quality instances"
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
            "rag_gemma4_31b_user_prompt"
        ),

        mosaico_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "library/MOSAICO.sysml"
        ),

        temperature=0.0,
    )