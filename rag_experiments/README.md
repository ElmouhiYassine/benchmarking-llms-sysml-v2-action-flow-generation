# Benchmark experiments

Run from the repository root with `PYTHONPATH=.`. Historical settings are in:

| Model and use | Configuration |
|---|---|
| Ministral | `rag_experiments/config_ministral3_historical_minimal.json` |
| Gemma | `rag_experiments/config_gemma4_historical_minimal.json` |
| DeepSeek few-shot | `rag_experiments/config_deepseek_historical_minimal.json` |
| DeepSeek RAG and zero-shot | `rag_experiments/config_deepseek_baidu_historical_minimal.json` |

These use temperature 0, maximum 16,384 output tokens, the frozen test and
retrieval files, and minimal-format prompts. The saved DeepSeek runs used
multiple providers; a config's initial route does not describe every response.
Original configurations, frozen tasks, prompts, result rows and provider
switches are retained in the local archive, not distributed here.
Obtain the two external input CSVs and put them at the paths in
[`dataset/README.md`](../dataset/README.md) before running these commands.

## Generation

These commands incur API charges and require `OPENROUTER_API_KEY` in the
environment. Choose the appropriate config above.

```bash
CONFIG=rag_experiments/config_ministral3_historical_minimal.json

# Preliminary zero-shot: exactly the fixed 1,000-workflow cohort.
python rag_experiments/run_replication.py --config "$CONFIG" --method zero_shot \
  --limit 1000 --workflow-ids rag_experiments/set_for_zero_shots.txt --allow-paid

# Full fixed few-shot.
python rag_experiments/run_replication.py --config "$CONFIG" --method few_shot \
  --limit 64971 --allow-paid

# Full stratified dense RAG.
python rag_experiments/run_experiment.py --config "$CONFIG" --method dense \
  --limit 64971 --allow-paid
```

`--prepare-only` on `run_replication.py` prepares and writes frozen tasks
without paid generation. It still creates output files. A RAG run may download
the embedding model. See each script's `--help` for resume and concurrency
options. New calls are not guaranteed to reproduce historical outputs.

The prompt module was renamed to `prompts/prompt.py` without changing its
contents; minimal-format examples are derived by `prompts/minimal_workflow.py`.
The renamed module/path and dataset path may prevent resuming runs whose
snapshots include the old paths.

## Evaluation

Install and configure the SysML kernel first. The historical benchmark skipped
the MOSAICO library and used eight persistent validator kernels:

```bash
RUN=rag_experiments/results/ministral3_historical_minimal/dense_64971
python rag_experiments/run_experiment.py --config "$CONFIG" --evaluate \
  --output-dir "$RUN" --workers 8 --skip-mosaico-library

# For a complete raw evaluation, recheck only initially invalid rows after
# inserting the ScalarValues import. Replace the raw directory with the one
# produced above; the fingerprint must match the current code.
python scripts/evaluate_scalar_import.py --run-dir "$RUN" \
  --baseline-dir "$RUN/evaluations/RAW_DIRECTORY" --workers 8
```

Few-shot evaluation can instead use `run_replication.py --evaluate` with the
same config, method and limit used for generation. The recheck creates a new
evaluation directory: it does not overwrite generations. Baseline-valid rows
are reused, while invalid rows are checked in fresh persistent kernels; the
recheck therefore does not isolate the effect of the import alone. Kernel state
and worker scheduling can affect validity. A timed-out output is not evidence
of syntactic invalidity.

The DeepSeek few-shot benchmark has one failed generation. Its historical
64,970-row exclusion snapshot and `scripts/evaluate_excluding_failed.py` must
be considered when reproducing the common full-scale comparison.
