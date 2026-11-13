# Benchmarking LLMs for SysML v2 Action Flow Generation

Research tooling for generating SysML v2 workflows with LLMs and evaluating them
against reference workflows. The project supports zero-shot, few-shot, and RAG
experiments, separate validity/semantic/structural evaluation, dataset preparation,
and two optional fine-tuning stacks.

**Generation can contact paid APIs. Evaluation of saved generations does not call
an LLM**, although semantic evaluation can download its embedding model if it is
not already cached. Preserve configurations, prompt snapshots, datasets, run
databases, and result artifacts when reproducing published experiments.

Current evaluation embeds split, lowercase action names only (no descriptions),
uses unweighted semantic-mapped flow, and compares direct start/end neighbors
with set F1. Explicit edges to `done` are preserved. Both-empty boundary
components are excluded; one-sided empty scores zero. Historical saved scores
are not rewritten. See [README_EXPERIMENTS.md](README_EXPERIMENTS.md#current-evaluation-defaults)
for compatibility switches and remaining projection/parser limitations.

## Project structure

| Path | Purpose |
|---|---|
| `run_experiments.py`, `evaluate_experiments.py` | Current generation/evaluation CLIs |
| `experiment_runner/` | Resumable orchestration, API clients, storage, strategies, repair |
| `configs/`, `prompts/`, `library/` | Experiment settings, prompt templates, MOSAICO SysML library |
| `eval/` | Workflow parser, matching, semantic/mapped-flow and pure structural metrics |
| `json_workflow/`, `converters/`, `schemas/` | JSON workflow validation and SysML conversion |
| `retrieval/`, `experiments/rag_retrieval/`, `rag_experiments/` | Retrieval implementations and standalone RAG experiments |
| `models/`, `data/`, `utils/` | Model wrappers, loaders, shared utilities |
| `scripts/`, `dataset preparation/` | Standalone preparation, enrichment, repair, and benchmark tools |
| `dataset/`, `quality instances/` | Full datasets, frozen cohorts, examples, and provenance audits |
| `eval_500/`, `eval_1000/`, `experiments/` | Historical/cohort-specific code, configurations, and evidence |
| `results/`, `benchmark_results/`, `embedding_benchmark_results/`, `report_support/` | Saved results and report generation |
| `finetune/` | Transformers/TRL/PEFT training stack |
| `finetuning/` | Separate Apple Silicon MLX training stack |
| `tests/` and nested `tests/` directories | Regression tests |

Existing directories are retained because saved configurations and historical
reports reference them. An unimported script is not necessarily unused.
`main.py`, `inspect_qi.py`, and `inspect/` contain standalone kernel/inspection
utilities, not the primary experiment interface.

## Installation

Use a virtual environment with Python 3.11 or newer (some repair utilities use
`hashlib.file_digest`). Run commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

`requirements.txt` covers generation, dataset utilities, retrieval, and evaluation.
The manifests describe direct dependencies, not a fully locked environment;
library-version differences may affect reproducibility. Optional FAISS retrieval
needs `faiss-cpu`; otherwise the existing NumPy fallback is used. Plotting paths
need `matplotlib`. Training dependencies remain separate:

```bash
python -m pip install -r finetune/requirements-finetune.txt
```

For MLX, use the separate environment and instructions in
[`finetuning/README.md`](finetuning/README.md). GPU/Apple Silicon and model
compatibility requirements differ between the two stacks.

### SysML validation

Syntactic validation requires an installed Jupyter SysML kernel and
`library/MOSAICO.sysml`. The current kernel lookup in `utils/sysml.py` still
contains a machine-specific kernel directory; adjust that integration for your
installation before running validation. Python dependencies alone do not install
the SysML kernel.

### Credentials

Supply credentials through environment variables such as `OPENROUTER_API_KEY`
or `OPENAI_API_KEY`, according to the selected model configuration.
`.env.example` contains empty/safe placeholders; never commit populated `.env`,
`key.txt`, or local credential files. Some clients load `.env`, while others
expect variables already exported in the shell. Do not assume a template model
or the active default configuration is the paper's benchmark configuration.

## Running experiments

Inspect the current model registry and configuration before any generation:

```bash
python run_experiments.py --list-models
python run_experiments.py --summary
python run_experiments.py --model MODEL_KEY --strategy rag --check
```

The check command validates setup without generating model responses. Once the
appropriate fixed manifest and datasets exist:

```bash
python run_experiments.py --model MODEL_KEY --strategy few_shot --limit 3
python run_experiments.py --model MODEL_KEY --strategy rag --resume run_001
python evaluate_experiments.py --model MODEL_KEY --strategy rag --run run_001 \
  --version-id NEW_VERSION --evaluators syntactic_validity semantic_similarity
```

Generation commands may incur API charges. Use new evaluation version IDs when
code fingerprints change; do not overwrite existing experimental evidence.
See [`README_EXPERIMENTS.md`](README_EXPERIMENTS.md) for manifests, strategies,
provider configuration, RAG variants, repair, resume, and evaluation details.

### Current full dataset

`dataset/full/all_workflows.csv` contains 74,596 workflows. The separate
`dataset/full/all_workflows_at_least_2_actions.csv` contains 73,012 workflows,
counting action usages including bodyless declarations, not the enclosing
`action def`. Original datasets, repair backups, and audits are preserved.
The full dataset's validation status was assembled from the original run and
targeted repair/timeout rechecks, not a fresh isolated-kernel run of every row.
Frozen benchmark cohorts must not be silently replaced with the filtered dataset.

## Tests

The standard regression command is:

```bash
python -m pytest -q tests rag_experiments/tests experiments/rag_retrieval/tests
python -m unittest discover -s finetuning -p test_base_rag.py
```

Kernel integration tests are opt-in:

```bash
RUN_SYSML_KERNEL_TESTS=1 python -m pytest tests/test_postprocess_rules.py tests/test_json_kernel.py
```

The cleanup baseline had 245 passes, 12 failures, and 6 skips. Existing failures
concern validator test doubles, frozen prompt/dataset expectations, and embedding
cache assumptions. These are not hidden or resolved by changing research
algorithms, prompts, or saved results.

## Publishing and reproducibility checklist

- `.gitignore` excludes credentials, virtual environments, Python caches, IDE
  metadata, local downloaded models, logs, and temporary sidecars. Ignoring a file
  does not remove it from an existing Git index.
- `.gitattributes` prepares CSV/JSONL/SQLite/NumPy/checkpoint artifacts for Git LFS.
  Install Git LFS and run `git lfs install` before staging those artifacts; inspect
  `git lfs status` and storage quotas. No LFS migration, commit, or push has been
  performed by the cleanup.
  Git LFS is not installed in the current workspace, so these rules are
  preparation only; large assets must not be staged until it is installed.
- The existing ignore policy for `eval_500/`, SQLite files, and
  `dataset/full/all_workflows.csv` is retained. Those assets are still on disk,
  but a normal `git add` will not publish them. Decide which reproducibility
  assets to explicitly include with LFS or distribute through a research archive.
  Log files are ignored but retained locally as run provenance.
- Downloaded GGUF/MLX models are local only. Document their source/revision rather
  than uploading multi-gigabyte downloads indiscriminately.
- Review dataset/model redistribution rights and choose an appropriate project
  license before publishing. No license is inferred from third-party data.
- Most source files are currently untracked and the repository has no initial
  commit. Review the staging list explicitly, especially credentials and large
  assets. IDE files were removed from the index but retained on disk.
- Resolve the known test failures, replace machine-specific kernel/path setup as
  appropriate, and capture the environment versions used for each benchmark
  before claiming a fully reproducible clean-checkout installation.

Ambiguous historical experiments, scratch inspection scripts, figures, and
research backups have deliberately not been deleted. No benchmark results,
metrics, prompts, model configurations, or dataset transformations were changed.
