# Resumable SysML v2 generation experiments

Generation (LLM calls) and evaluation (metrics) are **separate phases**. Generation stores
everything in SQLite; evaluation later reads those records and never calls an LLM.

## Evaluation cohorts

### Selected description recovery

With `OPENROUTER_API_KEY` set, run
`.venv/bin/python -m scripts.regenerate_descriptions --allow-paid`.
This regenerates only IDs in `dataset/incomplete_descriptions_sysml.csv`, using
Nemotron 3.5 Super VL through Together and the original SAP-SAM description prompt.
SysML is preserved exactly; no text-improvement call is made and existing datasets
and benchmark results are not updated.

The default `dataset/description_recovery/run001/` contains configuration fingerprints,
append-only raw response history, `corrected_descriptions.csv`, and `summary.json`.
Rerunning preserves accepted rows and retries failures. Changed input, prompt, or model
requires a new `--output-dir`. Only `finish_reason=stop` responses are eligible.
Plain-text, sentence-ending, and minimum-length checks (`max(8, 3 * parsed actions)`
words) screen obvious truncation but do not prove semantic completeness.
CSV exports are round-trip checked for exact ID, SysML, and description preservation.
Use `--cover-all` with a separate output directory to explicitly request coverage of
disconnected and repeated activities without inventing missing connections.
The CSV can be partial: require `complete=true` in the summary before treating it as
the complete replacement set. Semantic review is still required.

### Separate `rag50percent` experiment

`dataset/rag/rag10percent_categories/corpus.csv` is a separate bounded variant:
at most floor(10% of each full-dataset category), seed 42, excluding the old 500 IDs
and detected exact/TF-IDF leakage. Eligibility uses `workflow_assignments.csv`:
`num_actions <= 6`, `num_decisions <= 4`, `num_forks <= 4` (regex-based counts).
Categories may contribute fewer examples when eligible candidates are exhausted.
Its audit records category counts, structural distributions and source fingerprints.
Create it with `python scripts/prepare_rag10percent_categories.py`; this does not
generate embeddings or run any model, and refuses to overwrite existing outputs.

The category-stratified variant is `dataset/rag/rag50percent_categories/corpus.csv`,
using `dataset/workflow_assignments.csv` and seed 42. Each category contributes
floor(50% of its full-dataset count); leakage replacements stay in that category.
It contains 37,295 workflows across 13 categories (rounding down odd counts).
`rag_experiments/config_gemma4_rag50percent_minilm.json` uses local
`all-MiniLM-L6-v2` embeddings with the existing normalized cosine Dense RAG approach
and unchanged prompts/metrics. Embeddings and results are isolated under
`rag_experiments/cache/rag50percent_categories_minilm/` and
`rag_experiments/results/rag50percent_categories_minilm/`.
Only embeddings are local; Gemma generation still uses the paid DeepInfra route.
This variant explicitly records user-confirmed prior corpus validation, bound to the
corpus SHA-256; corpus parsing is skipped rather than represented as a new parser audit.
Generated test outputs are still parsed and scored normally.
The previous unstratified `rag50percent` remains untouched.

`dataset/rag/rag50percent/corpus.csv` contains 37,298 workflows (50% of the 74,596-row
full dataset), sampled with seed 42 from workflows eligible after original-500 ID and
existing exact/TF-IDF leakage exclusions. Rejected draws are replaced to retain the
50% size. No complexity, action-count or category constraints are applied.
The adjacent audit records source hashes and selection policy.
`rag_experiments/config_gemma4_rag50percent.json` retains the original 500 evaluation
inputs and existing Dense RAG OpenAI prompts/scoring. Corpus/query embeddings are
created separately under `rag_experiments/cache/rag50percent/` when generation is
explicitly run; corpus validation must complete first. Results go to
`rag_experiments/results/rag50percent/gemma4_31b_deepinfra/`.

The 500-workflow evidence is preserved in `eval_500/`, including generation/evaluation
artifacts, configs, prompt snapshots and report-support files. Original directories are
also retained so saved configurations and report links continue to resolve.
`eval_500/archive_manifest.json` records the SHA-256 of each copied file.
The report for this cohort is `benchmark_report_500.md`; its existing builder still
targets the 500-workflow evidence, not the new cohort.

The independent 1,000-workflow cohort is
`eval_1000/data/test_random_1000_no_rag_overlap.csv`. It excludes the old 500 IDs and
detected RAG-corpus overlap (identity, exact description/SysML and TF-IDF threshold 0.8).
Sampling uses seed 43 without source stratification; the adjacent audit records source
counts and fingerprints. These checks do not rule out all semantic paraphrases.
Use `eval_1000/results/` for new runs and keep the RAG corpus unchanged.
Saved 1,000-workflow run artifacts are retained under `eval_1000/results/`;
inspect the individual run summaries for completion and validation status.

Legacy `run_replication.py` configs still rely on 500 frozen source prompts. The new
`eval_1000/config_gemma4.json` explicitly enables `fresh_cohort` with `evaluation_size: 1000`:
zero-shot/few-shot build current prompts for the new inputs, and `run_experiment.py`
retrieves fresh OpenAI dense examples with `--method dense`. Do not point old configs at
the new dataset. All three methods use a 32,768-token output limit. Resume with unchanged
configs/prompts and `--resume`; evaluate raw outputs separately.
The sampling command is `python scripts/prepare_eval_set.py`; it refuses to overwrite
an existing CSV or audit.

## Layout

```
configs/models.json        model registry (no secrets; API keys come from env vars)
configs/experiment.json    dataset, test-set manifest, strategy settings, leakage policy
experiments/manifests/     fixed, immutable test-set manifests (ordered workflow ids)
experiments/<model_key>/<zero_shot|few_shot|rag>/run_NNN/
    config.json  state.sqlite  generations.jsonl  results.csv  progress.json
    experiment.log  run.lock  evaluations/
experiments/_template/     documentation of the run layout
experiment_runner/         implementation;  run_experiments.py / evaluate_experiments.py are the CLIs
```

Run files are created on the first manual execution. `generations.jsonl`, `results.csv` and
`progress.json` are exports regenerated atomically from `state.sqlite` (the authority).

## One-time setup

1. `python -m pip install -r requirements-dev.txt`; see [README.md](README.md)
   for the separate training environments and SysML kernel prerequisite.
2. Check `configs/experiment.json` (`dataset.path` currently points at
   `dataset/test/test_no_decision_200.csv`: 200 workflows (100 SAP-SAM and 100 WorFBench),
   with no reference decision nodes or conditional branches. It retains all 138 rows from
   `test_no_decision.csv` and adds 62 SAP-SAM workflows sampled with seed 42, excluding
   RAG corpus overlaps. The previous test sets are preserved; no SOPBench workflows are included.
   Switch to `dataset/full/all_workflows.csv` for the full benchmark.
3. Create the fixed test set once (all rows in file order, or a seeded subset):
   `python run_experiments.py --make-manifest test_no_decision_200_v1 [--manifest-size N --manifest-seed 0]`
   (the name must match `manifest` in `configs/experiment.json`). Manifests are never overwritten.
4. Add/adjust a model in `configs/models.json` (copy a `_template_*` entry). Export `OPENROUTER_API_KEY` /
   `OPENAI_API_KEY` for remote models; `ollama pull <tag>` for local ones.
5. Optional dry validation (no model contacted, no run created):
   `python run_experiments.py --model gemma4_31b --strategy rag --check`

## Run / resume

```bash
python run_experiments.py --list-models
python run_experiments.py --model MODEL_KEY --strategy zero_shot
python run_experiments.py --model MODEL_KEY --strategy few_shot
python run_experiments.py --model MODEL_KEY --strategy rag
python run_experiments.py --model MODEL_KEY --strategy rag --resume run_001
python run_experiments.py --model MODEL_KEY --strategy rag --limit 3        # small smoke run
python run_experiments.py --model MODEL_KEY --strategy rag --retry-failed   # re-queue failed tasks
python run_experiments.py --model MODEL_KEY --strategy rag --new-run        # separate run
python run_experiments.py --summary                                         # all runs, from saved state
python run_experiments.py --model MODEL_KEY --strategy rag --export run_001 # rebuild exports
```

Without `--resume`, re-running the same command continues the latest run if its configuration
is identical, otherwise a new `run_NNN` is created. `--resume run_X` with a changed model, prompt,
dataset, manifest, generation parameters or retrieval settings is **refused**. Concurrency,
timeouts and retry limits may change freely.

## Deterministic repair of direct SysML

Direct generation runs a token-based postprocessor (`deterministic_repair_v5`) after fence
extraction, with no extra LLM calls. Prompts, RAG retrieval and Object/Flow Similarity are
unchanged. The repair version is part of the run fingerprint: old runs are preserved, and
new repair rules cannot silently resume an old run.

The postprocessor conservatively:

- Adds the existing required imports and renames reserved identifiers in their declaration/reference roles.
- Renames a colliding agent **type**, preserving its instance name; renames an agent instance
  that collides with an action/control node or built-in endpoint, preserving flow-node names.
- Inserts an omitted `specializes` only before `SolutionAgent`, an omitted action-typing `:`
  only before `Step`, and semicolons only at recognizable complete statement boundaries.
- Repairs an action declaration containing spaces only when a unique existing flow reference
  identifies its intended spelling. Corrects unresolved flow/guard-producer references only
  by unique case/underscore normalization to a declared action; numeric occurrence suffixes
  remain significant. No edit-distance/fuzzy matching is used.
- Declares missing Boolean action outputs used as Boolean guards. Existing scalar-literal
  comparison inference is retained, applied separately to each reference. Conflicting types,
  comparisons without enough type evidence, and non-action guard producers are reported,
  not changed. Output additions are explicitly logged as inferred declarations.
- Restores a missing description assignment operator without rewriting description strings,
  comments, valid escaping, or literal newlines.

For example, `part def tester specializes SolutionAgent {} tester : tester;` becomes
`part def testerType specializes SolutionAgent {} tester : testerType;`.
An agent instance `supplier` colliding with `action supplier` becomes `supplierAgent`;
`agent = supplierAgent;` is updated but `first start then supplier;` still targets the action.
Generated suffixes receive deterministic numeric suffixes if already taken.

Each pass checks node multiplicity, ordered control-flow endpoints and decision guards,
allowing only logged identifier changes. The existing workflow IR extractor also runs;
new reference/structural diagnostics cause rollback to the original text. The extractor is
**not** the authoritative syntax parser. No actions, control nodes, guards or execution paths
are invented/deleted. Duplicate declarations, ambiguous quoting/spelling and missing
relationships remain uncorrected. Multiple `action def` scopes are left untouched with a
diagnostic rather than risking cross-scope renaming.

### Raw versus post-repair validity

`raw_response` remains byte-for-byte unchanged. `generated_sysml` contains the accepted repair
candidate. The companion `direct_sysml_artifacts` SQLite table and
`direct_sysml_artifacts.jsonl` retain extracted `raw_sysml`, `repaired_sysml`, typed repair logs,
repair counts, inferred output types, reference-change flags and remaining diagnostics.
Parser fields are `not_run` during generation; versioned authoritative results are recorded
separately during evaluation, never written back over generation records.

```bash
# Direct generation; use the run number printed by this command.
python run_experiments.py --model gemma4_31b_deepinfra_turbo --strategy zero_shot \
    --generation-format sysml --concurrency 100

python evaluate_experiments.py --model gemma4_31b_deepinfra_turbo --strategy zero_shot \
    --run run_NNN --version-id repair_v4 --include-failed
```

Evaluation checks raw and repaired text in separate clean SysML kernels loaded with MOSAICO.
Identical text is checked once; isolation costs extra kernel startups but prevents repaired
declarations contaminating raw validity. The existing `valid/errors/warnings` metrics still
describe the repaired output. Additional `raw_valid/raw_errors/raw_warnings`, repair metadata
and `broken_by_repair` fields expose the comparison. A raw-valid/repaired-invalid regression
is explicitly flagged and logged; both texts remain available for audit.
Kernel acceptance is not a semantic proof: the installed pilot kernel accepts a String output
used as a bare Boolean guard, so the independent repair type-conflict diagnostic is retained
even when the parser reports validity.

Read `evaluations/syntactic_validity__repair_v4.csv` for per-workflow results and
`evaluations/syntactic_validity_summary__repair_v4.json` for raw/post-repair passing percentages,
repaired-from-invalid counts and regressions. Saved legacy direct runs can also be evaluated:
their raw SysML is extracted from `raw_response`, but their saved repaired text is **not**
retroactively regenerated with new rules. JSON runs never treat raw JSON as raw SysML.

```bash
python -m pytest tests -q
RUN_SYSML_KERNEL_TESTS=1 python -m pytest tests/test_postprocess_rules.py \
    tests/test_direct_repair_artifacts.py tests/test_json_kernel.py -q
```

## Optional JSON intermediate generation

Direct SysML generation is still the default. `--generation-format json` uses a separate
system prompt, validates the response, then builds SysML using deterministic templates.
It does **not** apply the direct pipeline's syntax-repair postprocessor or invent missing
nodes, outputs, guards, or edges. No existing datasets, retrieval settings, direct prompts,
generation export columns, or evaluation formulas are changed.

```bash
# JSON intermediate representation (current configured test set)
python run_experiments.py --model deepseek_relace --strategy zero_shot \
    --generation-format json --concurrency 100
python run_experiments.py --model deepseek_relace --strategy few_shot \
    --generation-format json --concurrency 100

# Original direct SysML generation (flag is optional)
python run_experiments.py --model deepseek_relace --strategy zero_shot \
    --generation-format sysml --concurrency 100

# Both formats use the same evaluators; use the run number printed by generation.
# --include-failed also records invalid JSON/conversions as empty/invalid SysML.
python evaluate_experiments.py --model deepseek_relace --strategy zero_shot \
    --run run_NNN --version-id v1 --include-failed
```

JSON runs share the existing run numbering/layout but have a distinct fingerprint. All
JSON module source hashes are fingerprinted. The default direct format preserves the
original fingerprint construction. Switching formats can never resume an incompatible run.

**Supported conditions:** zero-shot, few-shot, and RAG. Few-shot uses hand-authored JSON
counterparts of the two fixed workflow descriptions. JSON + RAG reuses the existing
retriever unchanged and presents retrieved descriptions and verbatim SysML models as
workflow references. It explicitly instructs the model to return JSON, not SysML.
No automatic SysML-to-JSON conversion is performed on examples.

### Workflow JSON contract

The machine-readable JSON Schema is `json_workflow.schema.JSON_SCHEMA`; schema and
reference/graph validation are implemented without additional dependencies. All top-level
fields below are required. Unknown fields, duplicate JSON keys, non-finite numbers, fences,
and extra prose are rejected.

| Field | Contents |
|---|---|
| `package` | Non-empty package name |
| `agents` | Objects with unique `id` and `type`; use type `SolutionAgent` for an unspecified generic role |
| `nodes` | Objects with unique `id`, short human-readable `name`, and `type`: `start`, `end`, `action`, `decision` |
| Action properties | Required `description` and declared `agent`; optional `outputs` defaults to `[]` |
| `outputs` | Objects with scoped unique `name` and scalar `type`: `Boolean`, `String`, `Integer`, `Real` |
| `split` | Optional `"parallel"` annotation on a branching action/start |
| `merge` | Optional `"synchronize"` or `"alternative"` annotation on the convergence target |
| `edges` | Objects with `from`, `to`, and optional `condition` |
| `condition` | Exact declared Boolean output reference such as `"check.result"`, or `"else"` |

Start/end/decision nodes cannot have action descriptions, agent assignments, or outputs.
Only decision edges carry conditions; a decision has at least two branches, no duplicate
conditions, and at most one final `else`. Multiple outgoing action edges require an
explicit parallel split. Multiple incoming nonterminal edges require an explicit merge;
an end node can collect multiple termination paths without an annotation.

The converter inserts forks after parallel-split sources, joins before synchronization
targets, and `decide` nodes with one `else` branch before alternative-convergence targets.
It redirects existing edges rather than inventing execution relationships. Generated
control-node names are collision-safe. Nested parallel annotations are supported.
Every node must be reachable from a start and have a path to an end. This permits loops
with exits; it is not proof that every execution terminates.

Identifiers are normalized and collisions are resolved deterministically, preserving all
references and distinct occurrences. Duplicate original IDs, unknown references, and
invalid typed guards are errors, never silently repaired. Descriptions are escaped.
Guards only support Boolean action-output references, not literal comparisons, arbitrary
expressions, compound Boolean expressions, nested action definitions, or custom data types.
The earlier explicit-control-node JSON contract is no longer accepted for new generations;
its saved experiment artifacts remain unchanged. Schema/source fingerprints separate runs.

### Saved artifacts and failure stages

Existing `generations.jsonl`, `results.csv`, and `state.sqlite` fields remain unchanged:
`raw_response` stores the original JSON response; `generated_sysml` stores converted SysML.
Model/provider settings, token usage, costs, prompts, and execution time use existing fields.
JSON-only companion artifacts are transactionally stored in SQLite's
`json_workflow_artifacts` table and exported to `json_workflows.jsonl`. They include parsed
and validated JSON, generation format, stage statuses/errors, and generated SysML.
`--export` regenerates this companion file as well.

JSON parsing, schema/reference validation, and conversion errors have separate stage
labels and mark generation **failed**, with no success-shaped SysML fallback. These
content failures do not trigger automatic extra paid calls; use `--retry-failed` explicitly.
API errors retain the existing retry behavior.

The SysML kernel runs in the **existing separate evaluation phase**, not in generation
workers. Its validity/status/errors remain in `evaluations/evaluations.sqlite` and
`syntactic_validity__<version-id>.csv`. Successful conversion means only that a model was
constructed, not that the kernel accepted it or that it is semantically correct.
Object and flow similarities use the existing evaluator and validity gate.

Minimal JSON example:

```json
{
  "package": "requestWorkflow",
  "agents": [{"id": "worker", "type": "Worker"}],
  "nodes": [
    {"id": "start", "type": "start", "name": "Start"},
    {"id": "receiveRequest", "type": "action", "name": "Receive request",
     "description": "Receive a request.", "agent": "worker"},
    {"id": "end", "type": "end", "name": "End"}
  ],
  "edges": [{"from": "start", "to": "receiveRequest"},
            {"from": "receiveRequest", "to": "end"}]
}
```

Standalone conversion: `json_workflow.converter.workflow_to_sysml(data)`.
The example above produces:

```sysml
private import MOSAICO::*;
private import ScalarValues::*;

package requestWorkflow {
    action def requestWorkflowWorkflow {
        part def Worker specializes SolutionAgent {
        }
        worker : Worker;
        action receiveRequest : Step {
            ::> description = "Receive a request.";
            agent = worker;
        }
        first start then receiveRequest;
        first receiveRequest then done;
    }
}
```

Validation checks guard output existence/type, but does not prove the producing action
executes before every use; neither validation nor kernel acceptance proves semantic fidelity.

Focused tests: `python -m pytest tests/test_json_workflow.py tests/test_json_generation.py`.
Real parser check (starts the project's configured SysML kernel, no LLM calls):
`RUN_SYSML_KERNEL_TESTS=1 python -m pytest tests/test_json_kernel.py`.
The converter sanity-checks generated syntax with the existing workflow IR parser.
Full kernel validity/errors remain in the existing evaluation phase; metrics are unchanged.

## How resumption works

- Tasks are `(run_id, workflow_id)` rows with status `pending/running/completed/failed/interrupted`.
- Workers claim tasks atomically (`BEGIN IMMEDIATE`); a per-run file lock stops two processes sharing a run.
- A result is stored and the task marked `completed` in a single transaction. Invalid SysML is
  kept and still counts as a completed generation.
- Before each HTTP call an `attempts` row is committed as `sent`. If the process dies, the next start
  marks it `unknown` (the provider may have billed it) and re-queues the task; `--summary` reports these.
- Transient errors (timeouts, 408/409/425/429/5xx) use exponential backoff with jitter and `Retry-After`.
  Auth/missing-model errors abort the run without consuming tasks; 5 consecutive terminal failures also abort.
- Ctrl-C/SIGTERM: in-flight requests finish and are saved; a second Ctrl-C exits immediately.

## What is stored (table `generations`)

Per workflow: id, dataset source, category, enriched description, original description, full reference SysML;
raw response, extracted SysML, full system/user prompts, model/provider, temperature and parameters,
timestamps, duration, input/output/reasoning tokens, cost, status/error; few-shot examples (order, text, SysML);
retrieved examples (rank, score, text, SysML) and retrieval settings (embedding model, `top_k`, corpus id and fingerprint).

Few-shot/RAG examples are checked against the test set (id, description, reference SysML); `leakage_policy`
`error` aborts, `exclude` (RAG only) drops overlapping corpus items and records their ids.

## Evaluate saved generations (no LLM)

```bash
python evaluate_experiments.py --model MODEL_KEY --strategy rag --run run_001 --version-id v1 \
    --evaluators syntactic_validity semantic_similarity
```

Results go to `run_NNN/evaluations/evaluations.sqlite` (+ per-evaluator CSVs), keyed by
`(evaluator, version-id, workflow)`; generation records are opened read-only. If the `eval/` code changes,
reusing a version id is refused: pick a new one. Syntactic validity needs the Jupyter SysML kernel and
`library/MOSAICO.sysml`; semantic similarity runs only on syntactically valid output (as in the original scripts).
The similarity parser recognizes bodyless action usages such as `action search;` and
`action search : Step;`; without a description, semantic matching uses the action name.
This changes similarity results for affected workflows, so compare evaluations using
the same parser version and reevaluate saved generations when needed.
New metrics: add an `Evaluator` in `experiment_runner/evaluators.py`.

### Repair only invalid full-dataset workflows

`scripts/repair_failed_dataset.py prepare` requires the original validation JSONL
filename to contain the current dataset SHA-256 and selects only `status=ok`,
`valid=false` rows. It creates a full backup, `failed_original.csv`,
`failed_repaired.csv`, a per-workflow `repairs.jsonl`, and `summary.json` in a new
directory. Repairs are limited to reserved-name suffixes (`nameAction`), declared
`start` actions, agent definition/usage collisions, and description strings.
Names and references are resolved by scope; strings and comments are not renamed.
With a declared `start` and `first start then start;`, the initial source remains
the built-in start, its target becomes `startAction`, and later sources in that
scope become `startAction`. Without this explicit initial edge, `first start`
remains unchanged. Agent definitions are capitalized (or given a unique `Type`
suffix), retaining instance names. Description cleanup retains the first complete
quoted string, removes malformed trailing fragments, and escapes invalid
backslash sequences; all original text remains in the backup and repair audit.
Decision syntax, non-ASCII identifiers, and missing joins are not repaired.

```bash
python scripts/repair_failed_dataset.py prepare \
  --dataset dataset/full/all_workflows.csv \
  --results dataset/full/validation/parser_check_DATASET_SHA256.jsonl \
  --directory dataset/full/failed_repairs_run001
python scripts/repair_failed_dataset.py merge \
  --dataset dataset/full/all_workflows.csv \
  --directory dataset/full/failed_repairs_run001
python scripts/repair_failed_dataset.py validate \
  --dataset dataset/full/failed_repairs_run001/failed_repaired.csv \
  --output dataset/full/failed_repairs_run001/validation.jsonl
```

Merge refuses a changed source dataset, verifies every replacement, and preserves
the original CSV bytes for untouched rows. Validation targets the failed subset
only, shows a progress bar with valid/invalid/infrastructure-error counts, and
resumes from its own hash-bound JSONL without modifying previous results. It uses
one shared SysML kernel by default, loading MOSAICO once before starting the
progress bar. Workflows are checked individually in that kernel; definitions
accumulate, so this does not provide workflow-level kernel isolation.
The kernel is restarted and MOSAICO reloaded after a validator exception or timeout.
`--fresh-kernel` isolates every workflow but is slower. Resume output must use
the same kernel mode; use a different output file when switching modes.
`--limit N` can be used for a separate smoke run
with a different output file. Validation requires the existing SysML Jupyter
kernel and MOSAICO library; it makes no LLM calls.

The follow-up `prepare-remaining` command targets the 14 failures from
`failed_repairs_run001/validation_shared_kernel.jsonl`, checking each current
SysML hash before extraction. In a new repair directory it corrects the accidental
`first packageAction thenAction ...` keyword replacement, separates colliding
action/agent usage names, quotes non-ASCII identifiers without changing description
text, and declares the user-approved missing `analysisCompleteJoin`. Validate this
new subset and use `merge` with its directory to replace only those 14 rows.
Previous subsets, validation results, and full-dataset backups remain unchanged.

## Tests

### Isolated DeepSeek name-only demonstrations

`prompts/few_shot_name_only.py` is a copy of the current few-shot prompt with
action bodies stripped from demonstrations at construction time. The system
prompt, natural-language inputs, action names/types, flow statements, and
non-action declarations are preserved. Explicit action output declarations are
retained in minimal bodies so decision guards still have their outputs.
`dataset/rag/rag_new_split_name_only/corpus.csv` is a separate transformed copy
of the 582-example corpus, with source/output hashes in its audit. The test
dataset and original corpus remain unchanged.

The copied runners and `config_deepseek_name_only_500.json` use separate results
and embedding-cache paths with the original DeepSeek/Relace model parameters.
No generation is initiated during preparation. Run from the repository root:

```bash
python -m rag_experiments.run_name_only_replication \
  --config rag_experiments/config_deepseek_name_only_500.json \
  --method few_shot --limit 500 --prepare-only
python -m rag_experiments.run_name_only_replication \
  --config rag_experiments/config_deepseek_name_only_500.json \
  --method few_shot --limit 500 --allow-paid
python -m rag_experiments.run_name_only_experiment \
  --config rag_experiments/config_deepseek_name_only_500.json --validate-corpus
python -m rag_experiments.run_name_only_experiment \
  --config rag_experiments/config_deepseek_name_only_500.json \
  --method dense --limit 500 --allow-paid
```

The paid commands require `OPENROUTER_API_KEY`. Validate the copied corpus before
RAG generation; its new hash cannot reuse the original validation attestation.
This changes demonstrations only, not evaluation metrics: copied runners retain
the existing evaluator, and name-only rescoring is still a separate analysis.
The unchanged system prompt does not explicitly prohibit generated descriptions.

### Current evaluation defaults

The public `evaluate_sysml_similarity` now embeds split, lowercase action names
only, excludes descriptions, preserves explicit terminal edges, and uses
unweighted mapped flow with direct-boundary F1. Boundary comparisons retain
unmatched neighbors and compare control nodes by type with multiplicity.
Both-empty boundaries are excluded; one-sided empty boundaries score zero.
Action scoring remains continuous, with raw Hungarian assignment unchanged.
Structural metrics also see the preserved terminal edges.

Existing saved results are historical and are not rewritten. Non-boundary flow
projection still bypasses unmatched intermediate actions; other parser
limitations remain. The API accepts `preserve_explicit_done=False`,
`direct_boundaries=False`, and `semantic_flow_weights=True` for legacy graph/flow
behavior; these switches do not restore historical action-text preprocessing.

For reproducible historical action-weight ablations on both DeepSeek
demonstration versions (the script explicitly selects preprocessing and flow
options rather than relying on current defaults):

```bash
python scripts/compare_unweighted_flow.py
python scripts/compare_unweighted_flow.py --all-models \
  --output-dir rag_experiments/results/unweighted_name_only_three_models_500
python scripts/compare_unweighted_flow.py --all-models --normalize-action-names \
  --output-dir rag_experiments/results/unweighted_normalized_name_only_three_models_500
python scripts/compare_unweighted_flow.py --all-models --normalize-action-names \
  --direct-boundaries \
  --output-dir rag_experiments/results/unweighted_normalized_direct_boundaries_three_models_500
```

The optional normalized-name analysis splits camelCase and acronym boundaries
and lowercases action names before embedding (for example, `arrangeShipment`
becomes `arrange shipment`). It still excludes descriptions and recomputes
Hungarian assignments from the new embeddings. This is isolated preprocessing:
prior result artifacts remain unchanged. This preprocessing is now also the
production default.

The opt-in `--direct-boundaries` analysis preserves explicit `first X then done;`
edges and compares direct successors of start and direct predecessors of done.
Boundary scores use unit-credit F1, `2 * matches / (reference_count + generated_count)`,
without bypassing unmatched actions. Control neighbors correspond by type, with
multiplicity preserved. Both-empty boundaries are excluded; one-sided empty scores
zero. The other flow components retain their existing algorithms on the repaired
IR. These graph/boundary options are now also production defaults.

This reuses saved validity and evaluates action names only on both sides. It
computes the existing weighted flow and then passes an ordinary copy of the same
Hungarian action mapping to the flow comparator, removing action-similarity
weights without changing correspondences. Results, per-component scores,
unmatched-action lists, and source hashes are saved in a new
`rag_experiments/results/deepseek_name_only_500/unweighted_flow_comparison/`
directory; reruns require a different `--output-dir`. Original saved results
remain unchanged. This is not a new strict all-node edge metric: the existing
projection still bypasses unmatched intermediate actions and decision-condition
semantic scores remain. Explicit `first A then done;` edges are retained only
when the historical analysis selects `--direct-boundaries`.
Do not attribute the remaining score gap solely to topology.
`--all-models` applies the same ablation to all nine original Ministral/Gemma/
DeepSeek zero-shot, few-shot, and RAG runs on the shared 500-workflow cohort.
It does not substitute the new description-free DeepSeek generation experiment.

`python -m pytest tests` — uses mock clients; no models or network needed.
For the broader regression suite, include `rag_experiments/tests` and
`experiments/rag_retrieval/tests`. The cleanup baseline and publication caveats
are recorded in [README.md](README.md).

## Continuous semantic scoring

Semantic evaluation now keeps the embedding cosine similarities instead of converting them to 0/1.

- Hungarian one-to-one matching runs on the raw similarities (no threshold pre-filtering).
- Object Similarity: precision/recall/F1 use the sum of matched similarities (negatives clipped to 0) divided by the number of generated/gold objects.
- Flow Similarity: each mapped action carries its similarity as a weight; a correct edge counts `w(a)*w(b)`, a start/end action counts `w(a)`.
- `--scoring binary` restores the legacy behaviour (threshold applied after matching) and reproduces old results exactly.
- Evaluator code changed, so re-evaluation needs a new `--version-id`, e.g.:

```bash
python evaluate_experiments.py --model gemma4_31b_deepinfra_turbo --strategy zero_shot \
  --run run_005 --version-id continuous_v1 --include-failed
```
