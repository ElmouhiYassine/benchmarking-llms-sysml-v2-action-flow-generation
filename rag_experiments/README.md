# Controlled advanced RAG benchmark

All new code, caches, data manifests and results are confined to this directory.
Existing prompts, examples, datasets, model clients, metrics, and outputs are
imported read-only, not modified. Generation and evaluation are separate; no
post-repair or fine-tuning is performed.

## Reused components

| Responsibility | Existing import |
|---|---|
| Corpus CSV/schema/fingerprints/leakage checks | `experiments.rag_retrieval.corpus` |
| Fixed test loading | `experiment_runner.dataset.load_dataset_rows` |
| Identical RAG prompt | `experiments.rag_retrieval.prompt.build_rag_prompts` |
| Exact model settings | saved C configuration + `experiment_runner.config.get_model` |
| OpenRouter generation/client/errors | `experiment_runner.clients` |
| Concurrent resumable generation/logs | `experiments.rag_retrieval.runner.generate_tasks` |
| Existing keyword tokenization | `retrieval.keyword.tokenize` |
| SysML validity + continuous metrics | `experiment_runner.evaluators` |
| Reference-only graph extraction | `eval.workflow_parser.parse_sysml_workflow` |

New modules: `retrieval.py` implements the missing embedding endpoint/cache,
BM25 via `rank-bm25`, deterministic RRF, and local cross-encoder selection;
`run_experiment.py` orchestrates independent phases; `analysis.py` performs
statistics/reference classification; `report.py` imports compatible baselines
and creates reports; `smoke.py` verifies offline plumbing.

## Methods and invariants

### rag_stratified

`config_gemma4_new_split_500.json` uses the user-supplied
`rag_sequential_500.csv` (500 rows) and `rag_complex_500.csv` (82 rows).
`scripts/prepare_rag_new_split.py` preserves these sources and the original
test set, creates a combined corpus and a separate 500-case test set under
`dataset/rag/rag_new_split`, and records replacements in `audit.json`.
Replacement candidates use seed 42 and retain the original source family.
Duplicate test IDs, normalized descriptions/targets, and corpus leakage are
checked; lexical near-duplicates use the existing 0.8 TF-IDF threshold.
Retrieval uses one local dense example from each supplied stratum. All three
methods must use the new test set; it differs from historical benchmarks.
Zero/few-shot use `run_replication.py`, and RAG uses `run_experiment.py`.

`config_ministral3_new_split_500.json` runs the same three-method comparison
with Ministral 3 14B (`mistralai/ministral-14b-2512`) using OpenRouter auto
routing and the active short prompt. It uses the same cleaned test set and
split corpus as Gemma 4, reuses its local embedding cache, and saves results
separately under `ministral3_new_split_500`.

`config_ministral3_new_split_2simple_1complex_500.json` changes only the
retrieval quota to two distinct sequential examples followed by one complex
example (`top_k=3`). It uses the same model, active prompt, tests, corpus and
local cache, with separate results. Optional `stratum_counts` must sum to
`top_k`; existing stratified configurations default to one example per stratum.

`config_ministral3_few_shot_3examples_500.json` isolates a few-shot rerun using
the current three `FIXED_EXAMPLES` on the same cleaned 500 tests. Run it with
`run_replication.py --method few_shot`; retrieval `top_k` does not control the
number of fixed demonstrations. Original two-example results are preserved.

`config_gemma4_new_3examples_500.json` compares Gemma 4 31B few-shot with
the current three fixed examples against local RAG with two sequential and
one complex example. Both use the cleaned 500 tests and active short prompt,
with outputs isolated under `gemma4_new_3examples_500`.

`config_deepseek_new_3examples_500.json` runs zero-shot, current three-example
few-shot, and local RAG (two sequential plus one complex) with DeepSeek V4.1
Flash via Relace. It uses the same cleaned 500 tests, active short prompt,
and shared local corpus cache, with separate `deepseek_new_3examples_500` results.

`config_gemma3_short_stratified_500.json` runs Gemma 3 12B via DeepInfra
on the same 500 targets with the active short prompt: zero-shot/fixed few-shot
use `run_replication.py`, and stratified local RAG uses
`run_experiment.py --method dense`. Outputs are isolated under
`gemma3_short_stratified_500`; the unchanged stratified embedding cache is reused.
Apply import-only completion to each run before comparing saved evaluations.

`config_rag_stratified.json` uses the original 500 evaluation workflows.
`dataset/rag/rag_stratified/` contains sequential and complex subsets of the
original 2,000-example corpus, plus their combined retrieval corpus and audit.
Classification uses parsed reference SysML: sequential means no decision
(including DecisionStep), fork, or join; complex requires a decision AND a fork.
Other workflows are excluded. Dense local MiniLM retrieval selects the highest
cosine score from each stratum over all eligible candidates, with ID tie-breaking
and existing duplicate exclusions. Example order is sequential then complex.
It refuses to fall back if either stratum has no eligible example.
Prompts, Gemma settings, and evaluation remain unchanged. Validate the new
corpus with `--validate-corpus` before generation; caches/results are isolated.

`prepare_stratified_previous_prompt.py` snapshots the commented system prompt
into `config_rag_stratified_previous_prompt.json`, leaving the active prompt
unchanged. This optional `system_prompt` override affects only the system role;
retrieved examples and user formatting are unchanged. The previous-prompt run
uses separate results and reuses the unchanged stratified local embedding cache.

### Separate naive-prompt Gemma 4 experiment

`config_gemma4_naive_500.json` uses the original 500 test workflows and
2,000-example corpus, with current prompts rather than frozen historical
prompts. Zero-shot and fixed few-shot use `run_replication.py`; local MiniLM
RAG uses `run_experiment.py --method dense`. All three share the current
system prompt, temperature 0, and a 16,384-token output limit. Outputs and
embedding caches are isolated under `gemma4_naive_500`; do not resume a run
after changing its prompts. The `fresh_cohort` flag selects current-prompt
construction here, not a different test cohort. Generation does not change
evaluation policy: saved evaluation still gates similarity on validity,
and the exploratory action-flow fix is not installed.

For import-only evaluation, use
`python -m rag_experiments.prepare_import_completed --source-dir <run-directory>`.
It preserves original generations and prepares a sibling `<run-directory>_imports_only`
with missing MOSAICO/ScalarValues imports added using the existing import repair
helper. Evaluate that sibling using `run_experiment.py --evaluate --output-dir`.
Its evaluation is explicitly marked as import-only postprocessing, not raw validity;
no identifier, guard, or topology repairs are applied.

- D: OpenRouter `openai/text-embedding-3-small`, normalized 1536-dimensional
  description-only vectors and exact NumPy cosine ranking. A 2,000-row corpus
  does not need approximate search.
- E: the same dense top-20 + BM25 top-20, fused using `sum(1/(60+rank))`;
  raw score scales are never added. Select exactly two examples.
- F: top 20 fused candidates reranked by local
  `cross-encoder/ms-marco-MiniLM-L6-v2`, pinned to immutable revision
  `233902d25c440f23af6f7d6e94d2946bac0bee0a`. No API reranking charge.
  Full NL descriptions are covered by explicit windows and max-score pooling;
  long candidates are not silently truncated. This is a declared reranking
  policy, not evidence that the reranker is optimal for workflows.
- Tie ordering is ID-based. Remove self-matches and shared origins/exact
  descriptions before ranking. No target SysML is embedded or reranked.
- Exactly two full NL/SysML examples use the same generator prompt formatting.
  A conservative UTF-8 byte budget protects context without truncating examples.
- Model/provider/temperature/output limit/params and test targets are checked
  against saved DeepSeek MiniLM C. Never use a different model as a fallback.
- All 500 IDs are the revised set. The first 3 are the smoke subset, first 50
  the pilot, fixed across methods. Limits 20 and 500 also use file order.

## Install and offline checks

Use the existing project environment:

```bash
python -m pip install -r rag_experiments/requirements.txt
PYTHONDONTWRITEBYTECODE=1 python -m unittest discover -s rag_experiments/tests -v
python rag_experiments/run_experiment.py --estimate
python rag_experiments/run_experiment.py --check-reranker
python rag_experiments/smoke.py
```

`--estimate` reads public catalogs/prices, not embedding/generation endpoints.
It saves `results/cost_estimate.json`. Estimates use prior C token averages and
are not spending caps. Corpus/query embeddings are shared across D/E/F. API
responses, costs, retries and token counts are logged; failed attempts may incur
charges not returned by the provider. A sudden process crash can lose a billed
in-flight response, as in the existing client; graceful Ctrl+C drains workers.

`smoke.py` uses **synthetic hash vectors and copied demonstration outputs** with
the real retriever, prompt builder, local reranker, concurrent logging, parser,
and evaluator. This tests plumbing only, not OpenRouter embedding compatibility
or DeepSeek quality. A real paid smoke remains required after approval.

## Corpus validity prerequisite (no generation/embedding API charges)

```bash
python rag_experiments/run_experiment.py --validate-corpus
```

Uses the existing parser on every approved corpus target and caches an audit
under `cache/` keyed by corpus, evaluation-code fingerprint, and timeout.
Resumable; never edits corpus entries. Any invalid or unresolved example blocks
paid generation, rather than silently changing the shared corpus or assuming
the word "curated" guarantees validity. Validation follows the project's
persistent-kernel policy; definitions may accumulate.

## Paid execution — only after explicit approval

No paid requests run without `--allow-paid`; exporting an API key alone is not
enough. Keep `OPENROUTER_API_KEY` in the environment, never config/source.

Real three-workflow smoke:

```bash
for method in dense hybrid hybrid_rerank; do
  python rag_experiments/run_experiment.py --method "$method" --limit 3 --allow-paid
  python rag_experiments/run_experiment.py --evaluate \
    --output-dir "rag_experiments/results/${method}_3"
done
```

After inspecting smoke outputs, run the common 50-case pilot:

```bash
for method in dense hybrid hybrid_rerank; do
  python rag_experiments/run_experiment.py --method "$method" --limit 50 --allow-paid
  python rag_experiments/run_experiment.py --evaluate \
    --output-dir "rag_experiments/results/${method}_50"
done
python rag_experiments/report.py --limit 50
```

Only after pilot review, full benchmark:

```bash
for method in dense hybrid hybrid_rerank; do
  python rag_experiments/run_experiment.py --method "$method" --allow-paid --concurrency 20
  python rag_experiments/run_experiment.py --evaluate \
    --output-dir "rag_experiments/results/${method}_500"
done
python rag_experiments/report.py
```

Resume a generation using identical options plus `--resume`. For example:

```bash
python rag_experiments/run_experiment.py \
  --method hybrid --limit 50 --allow-paid --resume
```

Model, prompt, source implementation and data changes reject resume. Concurrency
can change. Evaluation resumes automatically and detects changed generations.
Saved failures are retained; choose a fresh output directory rather than
silently replacing failed outcomes. Do not generate into an existing directory
without `--resume`.

### Resuming the original reranker window-overflow failure

Decoded WordPiece windows can re-tokenize beyond 512 tokens. The fix splits
only those oversized windows, covers both halves, and keeps max pooling.
Previously fitting pairs and completed/prepared generations are unchanged;
no full demonstration is truncated or replaced with hybrid-only retrieval.
The reranking audit records `overflow_splits`.

For the interrupted original reranker run only:

```bash
python rag_experiments/run_experiment.py \
  --method hybrid_rerank --limit 500 --allow-paid --resume \
  --accept-reranker-window-fix
python rag_experiments/run_experiment.py --evaluate \
  --output-dir rag_experiments/results/hybrid_rerank_500
python rag_experiments/report.py
```

The explicit migration accepts only the known original source hashes for the
two fixed modules, with every other configuration/source hash unchanged.
It preserves the original config in `configuration_before_reranker_window_fix.json`
and records the transition in `reranker_window_fix_migration.json`. It is not
a general override for changed experiments. Completed dense/hybrid runs do not
need regeneration.

## Outputs and interpretation

### Third-model replication: Nemotron / Together

The same frozen-selection runner supports Qwen3-30B-A3B-Instruct-2507 through
`--config rag_experiments/config_qwen.json` on every runner/report command.
This uses exact model `qwen/qwen3-30b-a3b-instruct-2507` and fixed OpenRouter
SiliconFlow route, temperature 0, 16,384 output tokens, no extra reasoning
parameters. Results live separately in
`results/qwen3_30b_a3b_instruct_2507_siliconflow/`.
Public setup prices are $0.09/M input and $0.30/M output: approximately $0.963
for 3,000 generations at 2,500 input/320 output tokens, excluding retries.
At the output cap for all requests, output alone is $14.746. Neither estimate
is a spending cap. Use a 3-case live smoke before the 500-case benchmark;
concurrency 20 and resume behavior are identical to the commands below.

The old Nemotron experiments used the original test set, not revised500, and
cannot be reused as paired baselines. All six methods therefore get new
generations in `results/nemotron_together/`, preserving every older run.

For a separate test of edited fixed examples, pass `--current-few-shot-prompt` with
`--method few_shot`. This records the current prompt and examples instead of the saved
benchmark pair; dataset/reference checks still apply. Use a separate results directory.
When resuming, retain the flag and the same prompt content: the saved task hash rejects
subsequent prompt edits. Other methods continue using their frozen prompts.

`run_replication.py` reproduces the exact 500 saved prompts per method from
the DeepSeek benchmark, including fixed demonstrations and frozen NL-only
retrieved selections. This is equivalent example selection without rerunning
embeddings/reranking; no reference SysML enters the generation prompt.
Retrieval/reranking latency is unmeasured (N/A), not zero-cost computation.
The same fixed system/user prompts, temperature 0, and a 16,384-token budget
apply to all six methods with `nvidia/nemotron-3.5-super-vl` / Together.
Reasoning effort remains `none`, matching its existing model configuration.

Live smoke, 3 workflows per method:

```bash
(
  set -e
  : "${OPENROUTER_API_KEY:?Set OPENROUTER_API_KEY first}"
  for method in zero_shot few_shot minilm dense hybrid hybrid_rerank; do
    .venv/bin/python rag_experiments/run_replication.py \
      --method "$method" --limit 3 --concurrency 20 --allow-paid
    .venv/bin/python rag_experiments/run_replication.py \
      --method "$method" --limit 3 --evaluate
  done
  .venv/bin/python rag_experiments/report.py \
    --config rag_experiments/config_nemotron.json --limit 3
)
```

After smoke review, run the common 50-case pilot by replacing both limits with
50. After pilot review, replace both limits with 500 for the full benchmark.
Use `--resume` for an interrupted generation; evaluation always resumes.
No prior outputs are overwritten. API failures stop evaluation rather than
being mislabeled syntax failures; saved failures are not automatically retried.

Public Together prices at setup: $0.15/M input, $0.50/M output. Six methods
times 500 at 2,500 input and 320 output tokens/request cost approximately
$1.605, excluding retries. At 16,384 output tokens for every request, output
alone costs $24.576; estimates are not caps. No paid compatibility request
is made during setup; a live smoke is required.

### Second-model replication: Gemma

Selective higher-token recovery of the original few-shot failures is a
**separate experiment**, not a replacement for the equal-budget comparison:

```bash
.venv/bin/python rag_experiments/retry_gemma_few_shot.py --allow-paid --concurrency 20
.venv/bin/python rag_experiments/retry_gemma_few_shot.py --evaluate
```

This selects all 30 original `finish_reason=length` cases, reuses their exact
saved prompts/model/provider/decoding, and raises only the output limit from
16,384 to 32,768. Outputs go to `results/gemma4_31b_deepinfra/few_shot_token_recovery_32768/`.
Use `--resume` after interruption. Original generation and evaluation artifacts
are read-only. More tokens may only prolong repetitive generation; recovery is
not guaranteed. At the observed public output price, 30 responses at the new
cap cost about $0.50 output-only, plus input/retries; not a spending cap.

Use `--config rag_experiments/config_gemma.json` for **every** generation,
evaluation, estimate, and report command. Defaults then write only under
`results/gemma4_31b_deepinfra/`; existing DeepSeek runs/reports are not replaced.
The model is exactly `google/gemma-4-31b-it` on OpenRouter/DeepInfra,
temperature 0, maximum 16,384 output tokens, matching saved Gemma baselines.
Corpus/query embeddings are shared with DeepSeek, but generated outputs are not.

```bash
(
  set -e
  for method in dense hybrid hybrid_rerank; do
    .venv/bin/python rag_experiments/run_experiment.py \
      --config rag_experiments/config_gemma.json \
      --method "$method" --limit 3 --allow-paid --concurrency 4
    .venv/bin/python rag_experiments/run_experiment.py \
      --config rag_experiments/config_gemma.json --evaluate \
      --output-dir "rag_experiments/results/gemma4_31b_deepinfra/${method}_3"
  done
  .venv/bin/python rag_experiments/report.py \
    --config rag_experiments/config_gemma.json --limit 3
)
```

After inspecting live smoke results, substitute `500` for `3` in both the
generation limit, evaluation path, and report limit to run the full replication.
Add `--resume` only to an interrupted generation command; evaluation resumes
automatically. Do not use the old reranker-window migration flag for new runs.
Saved Gemma corrected-few-shot scores include 25 unresolved parser timeouts;
the report discloses this and withholds paired validity tests involving them.
Legacy MiniLM inline evaluation scores are pinned by SHA-256; their original
metadata did not explicitly record scoring policy, a reproducibility limitation.

Each method/sample-size gets its own directory, e.g. `results/hybrid_500/`.
`configuration.json` records exact model/provider/settings, seed, pinned reranker,
dataset/corpus/prompt/code fingerprints and selected IDs. `prepared.jsonl` and
`retrieval_log.jsonl` persist full candidates, rankings, scores, selected NL/code,
timings and reranker windows before generation. `results.jsonl` preserves raw
responses, exact full prompts, token counts, provider, errors and retries.
Evaluation results and parser errors live separately under `evaluations/`.
Embedding texts are content-addressed in `cache/` with usage and estimated or
reported cost. Cached reads require no API.

`results/advanced_rag_comparison.md` starts with **measured A/B/C only**, marking
D–F pending. `report.py` fills in new methods only after complete evaluated runs
on the identical subset. The JSON companion contains paired bootstrap intervals
(10,000 draws, fixed seed) and exact McNemar discordant counts. Tests are
exploratory, unadjusted for multiplicity, and the strongest method is selected
post hoc by Flow score. Do not infer significant gains from aggregate ordering.
Baseline C uses the explicitly pinned saved evaluation directory in config.
For custom generation directories, pass `--dense-dir`, `--hybrid-dir`, and/or
`--rerank-dir` to `report.py`; changed generations or evaluation policies are
rejected rather than mixed silently.
Per-structure categories overlap. Nesting requires an inner decision/fork
dominated by an outer branching node and reachable before its immediate
postdominator; implicit merges are supported. Regions with no reachable exit
are marked in metadata, not assumed to be non-nested. No reference categories
enter retrieval.

Representative cases are selected by largest positive/negative paired Flow
differences. The companion examples JSON contains both raw predictions, selected
demonstrations, parser outcomes, Object/Flow scores and ranking audits when
available. Structural-copying explanations require human inspection; similarity
of names alone is not evidence of copying.

Parser timeouts remain unresolved (`valid=null`), not confirmed invalid.
Overall scores conservatively assign them zero; paired validity tests are
withheld if unresolved outcomes remain. Generation costs are separate from
shared embedding expenditure. End-to-end per-case latency sums warm query
embedding, retrieval, reranking and generation; excludes corpus setup, queue
waiting and evaluation. Provider revisions and cache discounts can vary over time.

Corpus validation and API/catalog compatibility are prerequisites, not proof of
generation benefit. RQ1–RQ5 remain unanswered until approved paid runs complete.
