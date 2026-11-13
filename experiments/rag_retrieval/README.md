# SysML v2 workflow RAG experiment

The shared evaluator now bounds each SysML parser request to 60 seconds
(`evaluate_experiments.py --validation-timeout SECONDS`). On timeout, it shuts
down that kernel, records status `timeout` with validity `null`, skips semantic
scoring, and starts a fresh kernel for the next workflow. Timeouts are reported
separately from parser-confirmed invalid outputs. Use a new evaluation version
after evaluator changes; prior versioned results remain untouched.

This package is an isolated retrieval-augmented generation experiment. It embeds
natural-language descriptions only, retrieves a configurable number of eligible
NL/SysML examples, adds them to the existing SysML generation prompt, and uses
the project's configured model client and evaluators.

## Corpus

The requested `dataset/rag/rag_corpus_200.csv` is not present in this checkout.
The user approved using the available `dataset/rag/rag_corpus_2000.csv`; this is
the configured default. Its detected columns are `id`, `category`,
`description`, and `sysml`. The loader discovers ID, description, and target
columns rather than relying on the filename or row count, and retains remaining
columns as metadata.

The current corpus has no separate origin/source column, so the corpus `id` is
used as its source identity. The runner excludes the full test set before
retrieval using exact IDs, exact descriptions, exact reference SysML, and
TF-IDF near-duplicate descriptions. It logs excluded IDs and reasons to
`configuration.json`. If a future corpus provides an `origin` field, that value
is used as the source identity and compared against test workflow IDs.

## Separate non-overlapping test set

The original `dataset/test/test_random_500.csv` intersects the corpus: 14 test
workflows have identical IDs, descriptions, and SysML; another test workflow
is a lexical near-duplicate at the configured TF-IDF cosine threshold of 0.8.
The RAG experiment now defaults to
`experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv`.
This separate copy retains 485 original rows unchanged and replaces the 15
overlapping rows at their original positions with workflows from
`dataset/full/all_workflows.csv`, preserving dataset/source family.
The original test CSV, RAG corpus, references, and prior results are unchanged.

The adjacent `.audit.json` records every removed/replacement ID, source file
hashes, the random seed, overlap reasons, and the final check. No exact ID,
normalized description, normalized SysML, or TF-IDF near-duplicate overlap was
detected against the 2,000-example corpus in the resulting 500 workflows.
This is not proof against all paraphrases or unrecorded shared provenance.
Existing baseline measurements on the original 500 workflows are **not**
directly comparable with this revised set; use paired baseline runs.
The original set's internal duplicates are preserved: both sets contain 500
unique workflow IDs but 498 distinct normalized descriptions and SysML texts.
No additional internal duplicates were introduced.

To reproduce the selection without overwriting the saved data/audit:

```bash
python -m experiments.rag_retrieval.prepare_test_set \
  --output experiments/rag_retrieval/data/reproduced_test500.csv
```

## Setup and commands

Run from the repository root with the project's Python environment:

```bash
# Unit tests; no API call
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover \
  -s experiments/rag_retrieval/tests -v

# Build/reuse the local SentenceTransformer index and display two eligible hits.
# This does not call a generation API.
python -m experiments.rag_retrieval.runner \
  --corpus dataset/rag/rag_corpus_2000.csv \
  --top-k 2 --limit 3 --show-retrieval --show-only

# Generate three offline mock outputs. No parser or evaluation runs here.
# This copies a retrieved example and is NOT model-quality evidence.
python -m experiments.rag_retrieval.runner \
  --corpus dataset/rag/rag_corpus_2000.csv \
  --top-k 2 --limit 3 --mock-generation \
  --run-dir experiments/rag_retrieval/results/offline_smoke_v2

# Evaluate the saved mock outputs separately, without an API key.
python -m experiments.rag_retrieval.runner --evaluate-only \
  --run-dir experiments/rag_retrieval/results/offline_smoke_v2

# Run generation (requires the configured provider API key, e.g.
# OPENROUTER_API_KEY for the default model).
python -m experiments.rag_retrieval.runner \
  --corpus dataset/rag/rag_corpus_2000.csv --top-k 2 --limit 20 \
  --concurrency 20

# Optional paired no-RAG generation on the same selected workflows/settings.
python -m experiments.rag_retrieval.runner \
  --corpus dataset/rag/rag_corpus_2000.csv --top-k 2 --limit 20 \
  --compare-baseline --concurrency 20

# Full DeepSeek top-2 generation, with 20 concurrent requests.
python -m experiments.rag_retrieval.runner \
  --model deepseek_relace --top-k 2 --concurrency 20 \
  --run-dir experiments/rag_retrieval/results/deepseek_k2_parallel_v2

# Evaluate ONLY after generation completes; never calls an LLM.
python -m experiments.rag_retrieval.runner --evaluate-only \
  --run-dir experiments/rag_retrieval/results/deepseek_k2_parallel_v2
```

Generation and evaluation are separate phases. Generation never starts a SysML
kernel, computes semantic metrics, or repairs output. `--concurrency` controls
the number of in-flight API calls (default 1). Retrieval runs on the coordinator
thread; workers have separate HTTP clients, and only the coordinator writes logs.
Ctrl+C stops new submissions and drains/saves in-flight responses.
Resume by repeating the generation command with the same `--run-dir`; concurrency
can change. Saved successes are skipped; `--retry-failed` retries saved API failures.
Do not run two processes on the same directory.

The default model key is `gemma4_31b_deepinfra`; select another configured
OpenRouter model with `--model KEY`. `--top-k` accepts `1`, `2`, `3`, or `5`.
Use `--rebuild-index` to force re-embedding. To map an alternate CSV schema,
pass `--id-field`, `--description-field`, and `--sysml-field`.

The index is cached under `experiments/rag_retrieval/index/`, keyed by corpus
content hash and embedding model. It uses FAISS when installed and otherwise a
NumPy cosine search. The cache stores normalized embeddings and index metadata;
index reuse is independent of test-set limits. Retrieval is deterministic,
including ties, and excludes duplicate descriptions/targets and ineligible
corpus rows.

## Results and reproducibility

Each invocation creates a distinct timestamped directory under
`experiments/rag_retrieval/results/` unless `--run-dir` is supplied. It records:

- `configuration.json` and `run_info.json`: data, prompt, model configuration
  fingerprint, corpus exclusions, and index/cache information.
- `retrieval_log.jsonl`: query IDs/descriptions, selected examples and metadata,
  similarity/leakage audit data, and retrieval time.
- `results.jsonl` and `results.csv`: full prompts, raw model output, tokens,
  cost, timings, errors, and retries. Evaluation status is `not_run`.
- `baseline_results.jsonl` and `.csv`: paired no-RAG outputs when requested.
- `generation_summary.json`: generation-only token, timing, and cost statistics.
  Validity and similarity are null, not zero, until evaluation.
- `evaluations/raw_continuous_<fingerprint>/`: separate evaluated JSONL/CSV and
  `summary.json`, including raw validity and continuous semantic metrics.
  Invalid outputs contribute zero overall; valid-only scores are null when
  no outputs are valid. Evaluation resumes without repeating completed rows
  and verifies that the source generation records have not changed.

`--evaluate-only` also accepts old inline-evaluated RAG directories. It evaluates
their raw outputs into the new evaluation subdirectory, leaving old results and
summaries untouched. Pre-v2 generation directories cannot be resumed with the
new generation pipeline because their configuration fingerprints differ.

Generation runs can resume in the same directory only when its saved configuration
fingerprint matches. Never reuse a result directory for changed data or model
settings. `--mock-generation` is strictly limited to three workflows and must
not be used to draw conclusions about generation quality.
