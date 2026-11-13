import json
from pathlib import Path

import pandas as pd
from tqdm import tqdm

from data.loaders import load_quality_instances
from eval.metrics import evaluate_sysml_similarity
from eval.evaluation_utils import (
    average_metric,
    empty_similarity_metrics,
    extract_similarity_metrics,
    print_prf,
)
from models.ollama_client import LocalLLMClient
from prompts.rag_prompt import build_rag_prompt
from prompts.generate_description import generate_description
from utils.io import save_json
from utils.sysml import (
    check_sysml,
    clean_sysml_output,
    load_mosaico_library,
    start_sysml_kernel,
)


def run_generated_description_experiment(
    eval_dataset_path,
    model_name,
    output_dir,
    mosaico_path,
    temperature=0.0,
    semantic_threshold=0.8,
):

    # ========================================================
    # Load quality instances
    #
    # Important:
    # input = USER PROMPT
    # target = GOLD SYSML
    # ========================================================

    eval_samples = (
        load_quality_instances(
            eval_dataset_path,
            input_field="user_prompt"
        )
    )

    print(
        f"Loaded {len(eval_samples)} "
        f"evaluation samples"
    )


    # ========================================================
    # LLM
    #
    # Same model is used for:
    #
    # 1. user prompt -> detailed description
    # 2. detailed description -> SysML
    # ========================================================

    client = LocalLLMClient(
        model_name=model_name,
        temperature=temperature,
    )


    # ========================================================
    # Start official SysML kernel
    # ========================================================

    km, kc = start_sysml_kernel()

    results = []


    try:

        # ====================================================
        # Load MOSAICO once
        # ====================================================

        load_mosaico_library(
            kc,
            mosaico_path
        )


        # ====================================================
        # Experiment
        # ====================================================

        for sample in tqdm(
            eval_samples,
            desc=(
                "User prompt -> description "
                "-> SysML"
            )
        ):

            sample_id = sample["id"]

            # Original user prompt
            user_prompt = sample["input"]

            # Gold SysML
            target = sample["target"]
            # ================================================
            # STEP 1
            #
            # USER PROMPT -> GENERATED DESCRIPTION
            #
            # DESCRIPTION IS GENERATED ONLY ONCE
            # ================================================

            try:

                generated_description = generate_description(
                    user_prompt=user_prompt,
                    client=client
                )

                description_generation_error = None

                print()
                print(
                    f"Generated description "
                    f"for sample {sample_id}:"
                )
                print()
                print(generated_description)
                print()

            except Exception as e:

                description_generation_error = str(e)

                results.append({
                    "id": sample_id,
                    "origin": sample["origin"],
                    "file": sample["file"],
                    "model": model_name,

                    "input_type":
                        "generated_description",

                    "user_prompt":
                        user_prompt,

                    "generated_description":
                        "",

                    "target":
                        target,

                    "sysml_prompt":
                        "",

                    "output":
                        "",

                    "generation_attempts":
                        0,

                    "successful_attempt":
                        None,

                    "sysml_valid":
                        False,

                    "sysml_errors":
                        [],

                    "sysml_warnings":
                        [],

                    "sysml_parser_output":
                        "",

                    **empty_similarity_metrics(),

                    "description_generation_error":
                        description_generation_error,

                    "generation_error":
                        None,

                    "similarity_error":
                        None,
                })

                continue

            # ================================================
            # STEP 2
            #
            # DESCRIPTION -> SYSML
            #
            # One generation attempt:
            #   Generate SysML from the description
            # ================================================

            sysml_prompt = build_rag_prompt(
                user_input=generated_description,
                retrieved_examples=[]
            )

            output = ""
            validation = None

            generation_error = None
            successful_attempt = None
            attempts_made = 1

            print()
            print("=" * 80)
            print(f"Sample {sample_id} — SysML generation")
            print("=" * 80)
            print("Generating SysML from the generated description...")

            try:
                output = client.generate(sysml_prompt)
                output = clean_sysml_output(output)

                print()
                print(f"Generated SysML for sample {sample_id}:")
                print()
                print(output)
                print()

            except Exception as e:
                generation_error = str(e)
                print(f"❌ SysML generation failed: {generation_error}")

                validation = {
                    "valid": False,
                    "errors": [],
                    "warnings": [],
                    "output": "",
                }

            if validation is None:
                try:
                    validation = check_sysml(kc, output)
                except Exception as e:
                    validation = {
                        "valid": False,
                        "errors": [f"Validator exception: {e}"],
                        "warnings": [],
                        "output": "",
                    }

            if validation["valid"]:
                successful_attempt = 1
                print(f"✅ Sample {sample_id} is valid")
            else:
                print(f"❌ Sample {sample_id} is invalid")

                for error in validation["errors"]:
                    print(f"  - {error}")
            # ================================================
            # STEP 4
            #
            # SIMILARITY AGAINST GOLD SYSML
            # ================================================

            metrics = (
                empty_similarity_metrics()
            )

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


            # ================================================
            # Print sample result
            # ================================================

            print(
                f"Sample {sample_id}:"
            )

            print(
                f"  SysML valid: "
                f"{validation['valid']}"
            )

            if successful_attempt is not None:

                print(
                    f"  Successful attempt: "
                    f"{successful_attempt}/1"
                )

            else:

                print(
                    f"  Successful attempt: "
                    "None (single attempt failed)"
                )

            if (
                    metrics[
                        "action_similarity"
                    ]
                    is not None
            ):
                print(
                    f"  Action F1:           "
                    f"{metrics['action_similarity'] * 100:.2f}%"
                )

            if (
                    metrics[
                        "workflow_similarity"
                    ]
                    is not None
            ):
                print(
                    f"  Workflow similarity: "
                    f"{metrics['workflow_similarity'] * 100:.2f}%"
                )

            print()


            # ================================================
            # Save sample
            # ================================================

            results.append({
                "id":
                    sample_id,

                "origin":
                    sample["origin"],

                "file":
                    sample["file"],

                "model":
                    model_name,

                "input_type":
                    "generated_description",


                # --------------------------------------------
                # Original input
                # --------------------------------------------

                "user_prompt":
                    user_prompt,


                # --------------------------------------------
                # Intermediate representation
                # --------------------------------------------

                "generated_description":
                    generated_description,


                # --------------------------------------------
                # Gold SysML
                # --------------------------------------------

                "target":
                    target,


                # --------------------------------------------
                # Prompt received by SysML generator
                # --------------------------------------------

                "sysml_prompt":
                    sysml_prompt,


                # --------------------------------------------
                # Generated SysML
                # --------------------------------------------

                "output":
                    output,
                "generation_attempts":
                    attempts_made,

                "successful_attempt":
                    successful_attempt,


                # --------------------------------------------
                # Validation
                # --------------------------------------------

                "sysml_valid":
                    validation["valid"],

                "sysml_errors":
                    validation["errors"],

                "sysml_warnings":
                    validation["warnings"],

                "sysml_parser_output":
                    validation["output"],


                # --------------------------------------------
                # Object + flow metrics
                # --------------------------------------------

                **metrics,


                # --------------------------------------------
                # Errors
                # --------------------------------------------

                "description_generation_error":
                    None,

                "generation_error":
                    generation_error,

                "similarity_error":
                    similarity_error,
            })


    finally:

        kc.stop_channels()

        km.shutdown_kernel(
            now=True
        )


    # ========================================================
    # Save results
    # ========================================================

    output_dir = Path(
        output_dir
    )

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )


    json_path = (
        output_dir
        / "generated_description_results.json"
    )

    csv_path = (
        output_dir
        / "generated_description_results.csv"
    )


    save_json(
        results,
        str(json_path)
    )


    # ========================================================
    # CSV
    # ========================================================

    csv_results = []

    for result in results:

        row = result.copy()

        for field in [
            "sysml_errors",
            "sysml_warnings",
        ]:

            if field in row:

                row[field] = json.dumps(
                    row[field],
                    ensure_ascii=False
                )

        csv_results.append(
            row
        )


    pd.DataFrame(
        csv_results
    ).to_csv(
        csv_path,
        index=False,
        encoding="utf-8",
    )


    # ========================================================
    # Summary
    # ========================================================

    total = len(
        results
    )

    valid_results = [
        result
        for result in results
        if result.get(
            "sysml_valid"
        ) is True
    ]

    valid_count = len(
        valid_results
    )

    invalid_count = (
        total
        - valid_count
    )

    validity_rate = (
        valid_count / total
        if total > 0
        else 0.0
    )


    # ========================================================
    # Object averages
    # ========================================================

    avg_action_precision = average_metric(
        valid_results,
        "action_precision"
    )

    avg_action_recall = average_metric(
        valid_results,
        "action_recall"
    )

    avg_action_f1 = average_metric(
        valid_results,
        "action_similarity"
    )


    avg_decision_precision = average_metric(
        valid_results,
        "decision_precision"
    )

    avg_decision_recall = average_metric(
        valid_results,
        "decision_recall"
    )

    avg_decision_f1 = average_metric(
        valid_results,
        "decision_similarity"
    )


    avg_fork_precision = average_metric(
        valid_results,
        "fork_precision"
    )

    avg_fork_recall = average_metric(
        valid_results,
        "fork_recall"
    )

    avg_fork_f1 = average_metric(
        valid_results,
        "fork_similarity"
    )


    avg_join_precision = average_metric(
        valid_results,
        "join_precision"
    )

    avg_join_recall = average_metric(
        valid_results,
        "join_recall"
    )

    avg_join_f1 = average_metric(
        valid_results,
        "join_similarity"
    )


    # ========================================================
    # Flow averages
    # ========================================================

    avg_start_precision = average_metric(
        valid_results,
        "start_flow_precision"
    )

    avg_start_recall = average_metric(
        valid_results,
        "start_flow_recall"
    )

    avg_start_f1 = average_metric(
        valid_results,
        "start_flow_similarity"
    )


    avg_end_precision = average_metric(
        valid_results,
        "end_flow_precision"
    )

    avg_end_recall = average_metric(
        valid_results,
        "end_flow_recall"
    )

    avg_end_f1 = average_metric(
        valid_results,
        "end_flow_similarity"
    )


    avg_action_flow_precision = (
        average_metric(
            valid_results,
            "action_flow_precision"
        )
    )

    avg_action_flow_recall = (
        average_metric(
            valid_results,
            "action_flow_recall"
        )
    )

    avg_action_flow_f1 = (
        average_metric(
            valid_results,
            "action_to_action_flow_similarity"
        )
    )


    avg_decision_flow_precision = (
        average_metric(
            valid_results,
            "decision_flow_precision"
        )
    )

    avg_decision_flow_recall = (
        average_metric(
            valid_results,
            "decision_flow_recall"
        )
    )

    avg_decision_flow_f1 = (
        average_metric(
            valid_results,
            "decision_flow_similarity"
        )
    )


    avg_fork_flow_precision = (
        average_metric(
            valid_results,
            "fork_flow_precision"
        )
    )

    avg_fork_flow_recall = (
        average_metric(
            valid_results,
            "fork_flow_recall"
        )
    )

    avg_fork_flow_f1 = (
        average_metric(
            valid_results,
            "fork_flow_similarity"
        )
    )


    avg_join_flow_precision = (
        average_metric(
            valid_results,
            "join_flow_precision"
        )
    )

    avg_join_flow_recall = (
        average_metric(
            valid_results,
            "join_flow_recall"
        )
    )

    avg_join_flow_f1 = (
        average_metric(
            valid_results,
            "join_flow_similarity"
        )
    )


    avg_workflow_similarity = (
        average_metric(
            valid_results,
            "workflow_similarity"
        )
    )

    avg_structural_similarity = average_metric(
        valid_results,
        "structural_similarity"
    )

    avg_structural_node_f1 = average_metric(
        valid_results,
        "structural_node_f1"
    )

    avg_structural_edge_f1 = average_metric(
        valid_results,
        "structural_edge_f1"
    )

    avg_structural_local_topology_f1 = average_metric(
        valid_results,
        "structural_local_topology_f1"
    )

    # ========================================================
    # Effective scores
    #
    # Invalid SysML = 0
    # ========================================================

    if total > 0:

        effective_action_f1 = (
            sum(
                result.get(
                    "action_similarity"
                ) or 0.0

                for result in results
            )
            / total
        )

        effective_workflow_similarity = (
            sum(
                result.get(
                    "workflow_similarity"
                ) or 0.0

                for result in results
            )
            / total
        )

    else:

        effective_action_f1 = 0.0

        effective_workflow_similarity = 0.0


    # ========================================================
    # Print summary
    # ========================================================

    print()
    print("=" * 80)
    print(
        "EXPERIMENT SUMMARY — "
        "USER PROMPT -> GENERATED DESCRIPTION -> SYSML"
    )
    print("=" * 80)

    print(
        f"{'Total samples:':35}"
        f"{total}"
    )

    print(
        f"{'Valid SysML:':35}"
        f"{valid_count}"
    )

    print(
        f"{'Invalid SysML:':35}"
        f"{invalid_count}"
    )

    print(
        f"{'Validity rate:':35}"
        f"{validity_rate * 100:.2f}%"
    )


    # ========================================================
    # Object metrics
    # ========================================================

    print()
    print("-" * 80)
    print("OBJECT METRICS — VALID OUTPUTS")
    print("-" * 80)

    print_prf(
        "Actions",
        avg_action_precision,
        avg_action_recall,
        avg_action_f1
    )

    print_prf(
        "Decisions",
        avg_decision_precision,
        avg_decision_recall,
        avg_decision_f1
    )

    print_prf(
        "Forks",
        avg_fork_precision,
        avg_fork_recall,
        avg_fork_f1
    )

    print_prf(
        "Joins",
        avg_join_precision,
        avg_join_recall,
        avg_join_f1
    )


    # ========================================================
    # Flow metrics
    # ========================================================

    print()
    print("-" * 80)
    print("FLOW METRICS — VALID OUTPUTS")
    print("-" * 80)

    print_prf(
        "Start",
        avg_start_precision,
        avg_start_recall,
        avg_start_f1
    )

    print_prf(
        "End",
        avg_end_precision,
        avg_end_recall,
        avg_end_f1
    )

    print_prf(
        "Actions",
        avg_action_flow_precision,
        avg_action_flow_recall,
        avg_action_flow_f1
    )

    print_prf(
        "Decisions",
        avg_decision_flow_precision,
        avg_decision_flow_recall,
        avg_decision_flow_f1
    )

    print_prf(
        "Forks",
        avg_fork_flow_precision,
        avg_fork_flow_recall,
        avg_fork_flow_f1
    )

    print_prf(
        "Joins",
        avg_join_flow_precision,
        avg_join_flow_recall,
        avg_join_flow_f1
    )


    # ========================================================
    # Overall
    # ========================================================

    print()
    print("-" * 80)
    print("OVERALL")
    print("-" * 80)

    if avg_workflow_similarity is not None:

        print(
            f"{'Workflow similarity:':35}"
            f"{avg_workflow_similarity * 100:.2f}%"
        )

    else:

        print(
            f"{'Workflow similarity:':35}"
            f"N/A"
        )


    print(
        f"{'Effective action F1:':35}"
        f"{effective_action_f1 * 100:.2f}%"
    )

    print(
        f"{'Effective workflow similarity:':35}"
        f"{effective_workflow_similarity * 100:.2f}%"
    )

    print()
    print("-" * 80)
    print("STRUCTURAL METRICS — VALID OUTPUTS")
    print("-" * 80)
    print(
        f"{'Structural similarity:':35}"
        f"{avg_structural_similarity * 100:.2f}%"
        if avg_structural_similarity is not None
        else f"{'Structural similarity:':35}N/A"
    )
    print(
        f"{'Node F1:':35}"
        f"{avg_structural_node_f1 * 100:.2f}%"
        if avg_structural_node_f1 is not None
        else f"{'Node F1:':35}N/A"
    )
    print(
        f"{'Edge F1:':35}"
        f"{avg_structural_edge_f1 * 100:.2f}%"
        if avg_structural_edge_f1 is not None
        else f"{'Edge F1:':35}N/A"
    )
    print(
        f"{'Local topology F1:':35}"
        f"{avg_structural_local_topology_f1 * 100:.2f}%"
        if avg_structural_local_topology_f1 is not None
        else f"{'Local topology F1:':35}N/A"
    )

    print()
    print(
        f"Object metrics: action_f1={avg_action_f1}, "
        f"decision_f1={avg_decision_f1}, "
        f"fork_f1={avg_fork_f1}, join_f1={avg_join_f1}"
    )
    print(
        f"Flow metrics: action_f1={avg_action_flow_f1}, "
        f"decision_f1={avg_decision_flow_f1}, "
        f"fork_f1={avg_fork_flow_f1}, "
        f"join_f1={avg_join_flow_f1}, "
        f"workflow={avg_workflow_similarity}"
    )
    print(
        f"Structural metrics: similarity={avg_structural_similarity}, "
        f"node_f1={avg_structural_node_f1}, "
        f"edge_f1={avg_structural_edge_f1}, "
        f"local_topology_f1={avg_structural_local_topology_f1}"
    )


    # ========================================================
    # Files
    # ========================================================

    print()

    print(
        f"Saved JSON results to: "
        f"{json_path}"
    )

    print(
        f"Saved CSV results to:  "
        f"{csv_path}"
    )

    print("=" * 80)

if __name__ == "__main__":

    run_generated_description_experiment(

        eval_dataset_path=(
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
            "generated_description_gemma4_31b"
        ),

        mosaico_path=(
            "/Users/y25elmou/Documents/"
            "PycharmProjects/"
            "Specialized_sysml_generator/"
            "library/MOSAICO.sysml"
        ),

        temperature=0.0,
    )