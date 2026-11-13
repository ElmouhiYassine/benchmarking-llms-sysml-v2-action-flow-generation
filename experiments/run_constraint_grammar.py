import json
import time
from pathlib import Path
from typing import Any

import requests


PROJECT_ROOT = Path(__file__).resolve().parent.parent

GRAMMAR_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "grammars"
    / "sysml_workflow.gbnf"
)

SAMPLES_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "samples.json"
)

RESULTS_PATH = (
    PROJECT_ROOT
    / "experiments"
    / "results"
    / "grammar_constraint_two_shot_results.json"
)

SERVER_URL = "http://127.0.0.1:8080/completion"

REQUEST_TIMEOUT_SECONDS = 300
MAX_PREDICTED_TOKENS = 1500

EXAMPLE_1_WORKFLOW = """
A restaurant receives an online food order. The kitchen prepares the meal
while the cashier processes the payment. Once both activities are completed,
the meal is delivered.
""".strip()

EXAMPLE_1_SYSML = """
package food_order {
    action receive_order {
        desc = "Receive the online food order.";
    }
    fork prepare_order;
    action prepare_meal {
        desc = "Prepare the customer's meal.";
    }
    action process_payment {
        desc = "Process the payment for the order.";
    }
    join order_ready;
    action deliver_meal {
        desc = "Deliver the meal to the customer.";
    }

    first start then receive_order;
    first receive_order then prepare_order;
    first prepare_order then prepare_meal;
    first prepare_order then process_payment;
    first prepare_meal then order_ready;
    first process_payment then order_ready;
    first order_ready then deliver_meal;
    first deliver_meal then done;
}
""".strip()


EXAMPLE_2_WORKFLOW = """
A company receives a job application. HR reviews the resume.
If the profile matches the requirements, an interview is scheduled.
Otherwise, a rejection email is sent.
""".strip()

EXAMPLE_2_SYSML = """
package job_application {
    action receive_job_application {
        desc = "Receive the candidate's job application.";
    }
    action review_resume {
        desc = "Review the candidate's resume.";
    }
    decision profile_matches_requirements;
    action schedule_interview {
        desc = "Schedule an interview with the candidate.";
    }
    action send_rejection_email {
        desc = "Send a rejection email to the candidate.";
    }

    first start then receive_job_application;
    first receive_job_application then review_resume;
    first review_resume then profile_matches_requirements;

    first profile_matches_requirements;
    if profile_matches_requirements.success then schedule_interview;
    else send_rejection_email;

    first schedule_interview then done;
    first send_rejection_email then done;
}
""".strip()


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_results(results):
    RESULTS_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with RESULTS_PATH.open("w", encoding="utf-8") as file:
        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False,
        )


def build_prompt(workflow):
    return f"""
Convert natural-language workflows into minimal SysML v2 action flows.

Infer from the workflow:
- the package name;
- the actions;
- a concise natural-language description for every action;
- the decisions;
- the execution order;
- the conditional branches;
- the parallel branches when explicitly described.

Identifier requirements:
- Use lowercase snake_case identifiers.
- Use short identifiers that clearly represent the workflow elements.
- Do not invent activities that are not mentioned in the workflow.

Action declaration requirements:
- Every action must include a description.
- Use exactly this structure:

  action action_name {{
      desc = "Concise description of the action.";
  }}

- Write descriptions in English.
- Use one concise sentence for each description.
- End each description with a period.
- Derive every description from the input workflow.
- Do not include double quotation marks inside a description.
- Do not add information that is absent from the workflow.

Modeling requirements:
- Declare every inferred action exactly once.
- Declare a decision only when the workflow contains conditional branching.
- Declare a fork and join only when parallel execution is explicitly described.
- Forks, joins, and decisions do not require descriptions.
- Do not declare start or done as actions.
- Use start as the initial endpoint.
- Use done as the final endpoint.

Parallelism requirements:
- When two or more activities occur concurrently, declare one fork before them.
- Connect the preceding node to the fork.
- Connect the fork to every parallel action.
- Declare one join after the parallel actions when execution continues only
  after all parallel activities are completed.
- Connect every parallel action to the join.
- Do not represent parallel actions as multiple direct outgoing flows from
  an ordinary action.

Decision syntax:
- Connect the previous action to the decision using:
  first previous_node then decision_name;
- Start the decision using:
  first decision_name;
- Express the positive branch using:
  if decision_name.success then target_node;
- Express the alternative branch using:
  else alternative_node;

Output requirements:
- Output only SysML v2 code.
- Do not output explanations.
- Do not output Markdown code fences.
- Stop immediately after the package closing brace.

Example 1

Workflow:
{EXAMPLE_1_WORKFLOW}

SysML v2:
{EXAMPLE_1_SYSML}

Example 2

Workflow:
{EXAMPLE_2_WORKFLOW}

SysML v2:
{EXAMPLE_2_SYSML}

Now convert the following workflow.

Workflow:
{workflow.strip()}

SysML v2:
""".strip()


def generate_sysml( session: requests.Session, prompt, grammar):

    payload = {
        "prompt": prompt,
        "grammar": grammar,
        "temperature": 0.0,
        "n_predict": MAX_PREDICTED_TOKENS,
        "stream": False,
    }

    start_time = time.perf_counter()

    try:
        response = session.post(
            SERVER_URL,
            json=payload,
            timeout=(10, REQUEST_TIMEOUT_SECONDS),
        )

        elapsed_seconds = time.perf_counter() - start_time

        if not response.ok:
            error_message = (
                f"HTTP {response.status_code}: "
                f"{response.text[:2000]}"
            )

            return None, error_message, elapsed_seconds

        try:
            data = response.json()
        except ValueError:
            error_message = (
                "The server returned a non-JSON response: "
                f"{response.text[:2000]}"
            )

            return None, error_message, elapsed_seconds

        generated = data.get("content")

        if not isinstance(generated, str):
            error_message = (
                "The server response does not contain "
                "a valid 'content' string."
            )

            return None, error_message, elapsed_seconds

        generated = generated.strip()

        if not generated:
            return (
                None,
                "The generated content is empty.",
                elapsed_seconds,
            )

        return generated, None, elapsed_seconds

    except requests.Timeout:
        elapsed_seconds = time.perf_counter() - start_time

        return (
            None,
            (
                "The request timed out after "
                f"{REQUEST_TIMEOUT_SECONDS} seconds."
            ),
            elapsed_seconds,
        )

    except requests.ConnectionError as error:
        elapsed_seconds = time.perf_counter() - start_time

        return (
            None,
            (
                f"Cannot connect to llama-server at "
                f"{SERVER_URL}: {error}"
            ),
            elapsed_seconds,
        )

    except requests.RequestException as error:
        elapsed_seconds = time.perf_counter() - start_time

        return (
            None,
            f"HTTP request failed: {error}",
            elapsed_seconds,
        )


def main():
    if not GRAMMAR_PATH.exists():
        raise FileNotFoundError(
            f"Grammar file not found: {GRAMMAR_PATH.resolve()}"
        )

    if not SAMPLES_PATH.exists():
        raise FileNotFoundError(
            f"Samples file not found: {SAMPLES_PATH.resolve()}"
        )

    grammar = GRAMMAR_PATH.read_text(
        encoding="utf-8",
    ).strip()

    if not grammar:
        raise ValueError(
            f"The grammar file is empty: {GRAMMAR_PATH.resolve()}"
        )

    samples = load_json(SAMPLES_PATH)

    if not isinstance(samples, list):
        raise ValueError(
            "samples.json must contain a JSON list."
        )

    print("Grammar file:", GRAMMAR_PATH.resolve())
    print("Samples file:", SAMPLES_PATH.resolve())
    print("Results file:", RESULTS_PATH.resolve())
    print("Number of samples:", len(samples))

    results: list[dict[str, Any]] = []

    with requests.Session() as session:
        for index, sample in enumerate(samples, start=1):
            if not isinstance(sample, dict):
                result = {
                    "id": index,
                    "prompt": None,
                    "generated_sysml": None,
                    "elapsed_seconds": None,
                    "error": "The sample is not a JSON object.",
                }

                results.append(result)
                save_results(results)
                continue

            sample_id = sample.get("id", index)
            workflow = sample.get("prompt")

            if not isinstance(workflow, str) or not workflow.strip():
                result = {
                    "id": sample_id,
                    "prompt": workflow,
                    "generated_sysml": None,
                    "elapsed_seconds": None,
                    "error": "Missing or invalid prompt.",
                }

                results.append(result)
                save_results(results)
                continue

            prompt = build_prompt(workflow)

            print(
                f"\n[{index}/{len(samples)}] "
                f"Generating sample {sample_id}..."
            )
            print("Workflow:", workflow)

            generated, error_message, elapsed_seconds = (
                generate_sysml(
                    session=session,
                    prompt=prompt,
                    grammar=grammar,
                )
            )

            if error_message:
                print("Error:", error_message)
            else:
                print(
                    "Generated successfully in "
                    f"{elapsed_seconds:.2f} seconds."
                )
                print(generated)

            result = {
                "id": sample_id,
                "prompt": workflow,
                "generated_sysml": generated,
                "elapsed_seconds": round(
                    elapsed_seconds,
                    2,
                ),
                "error": error_message,
            }

            results.append(result)
            save_results(results)

    print("\nDone.")
    print("Results saved to:", RESULTS_PATH.resolve())


if __name__ == "__main__":
    main()