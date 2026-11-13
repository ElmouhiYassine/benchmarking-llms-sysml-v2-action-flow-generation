# Qwen3.5-4B LoRA pilot: natural language → SysML v2 (Apple Silicon, MLX)

Self-contained experiment. Nothing outside `finetuning/` is modified; the project's parser/evaluators are imported read-only.

- **Framework:** `mlx-lm` 0.32.2 (`mlx_lm.lora`). Verified: it ships `models/qwen3_5.py` and trains LoRA on this architecture.
- **Model:** `mlx-community/Qwen3.5-4B-MLX-4bit` (4-bit conversion of `Qwen/Qwen3.5-4B`), so training is QLoRA-style.
- **Data:** 200 train + 200 valid workflows from `dataset/full/all_workflows.csv`, held-out benchmark = `dataset/test/test_random_500.csv`.
- All settings (paths, model, hyper-parameters, decoding) are in `config.yaml`.

Two interpreters are used: the **finetuning venv** (Python 3.12: training, inference) and the **project's existing Python** (dataset preparation and evaluation need pandas, sklearn, sentence-transformers and the SysML Jupyter kernel).

All commands run from the project root.

## 1–2. Environment
```bash
uv venv --python 3.12 finetuning/.venv          # or: python3.12 -m venv finetuning/.venv
uv pip install --python finetuning/.venv/bin/python -r finetuning/requirements.txt
```
(optional, for a PNG loss curve: `uv pip install --python finetuning/.venv/bin/python matplotlib`)

## 3. Prepare data (project Python)
```bash
python finetuning/prepare_dataset.py
```
Writes `data/train.jsonl`, `data/valid.jsonl`, `data/selection_manifest.json` (IDs, origins, groups, categories, hashes, leakage checks). It fails loudly if fewer than 400 suitable workflows exist.

Selection: SAP-SAM only; canonical dialect; SysML-kernel-valid; no reference diagnostics; 3–12 actions; ≤ 3000 chars; 50 sequence / 50 decision / 50 fork-join / 50 decision+fork per split; near-duplicate groups (TF-IDF cosine ≥ 0.80) never straddle splits; no benchmark/RAG origin and nothing ≥ 0.80 similar to a benchmark description; seed 42.

## 4. Check integrity (finetuning venv)
```bash
finetuning/.venv/bin/python finetuning/check_dataset.py
```
Validates JSONL/chat format, identical system prompt, 400 distinct IDs, no overlap/leakage, token lengths vs `max_seq_length` (no truncation), and that the loss mask prefix matches the chat template. Writes `results/dataset_check.json`.

## 5. Base-model inference (before training)
```bash
finetuning/.venv/bin/python finetuning/inference.py --adapter none --tag base            # add --limit 100 for a quick subset
```
Greedy decoding, `enable_thinking=false`, same system prompt as training, no post-repair. Resumable (re-run to continue). Output: `results/generations_base.jsonl`.

## 6. Train LoRA (not started automatically)
```bash
finetuning/.venv/bin/python finetuning/train.py
```
2 epochs × 200 examples, batch 1 = 400 iterations, LR 1e-4, rank 8, alpha 16 (mlx scale 2.0), all layers, loss on the assistant response only, validation on all 200 validation examples every 50 iterations, checkpoint every 50.
Gradient checkpointing is **on**: without it the Gated-DeltaNet backward pass exceeded Metal memory at the first step. Measured peak ≈ 20 GB, ≈ 20 s/iteration → expect roughly 2.5–3 h in total.

## 7. Monitor / resume
- Live: `tail -f finetuning/results/training_metrics.jsonl` (train and validation loss per iteration).
- After/during: `results/loss_curve.csv` (+ `loss_curve.png` if matplotlib is installed), `results/training_summary.json` (duration, trained tokens, best val loss, peak memory, checkpoints), `results/training_sessions.jsonl`.
- Checkpoints: `adapters/qwen3.5-4b-lora/{iteration}_adapters.safetensors`; `adapters.safetensors` is the latest.
- Resume after an interruption: `finetuning/.venv/bin/python finetuning/train.py --resume` (continues from the newest checkpoint to the same total iteration count). The optimizer state is not restored (Adam moments restart; constant LR, so the effect is small).
- The final adapter is the last iteration. To use a different checkpoint pass it explicitly, e.g. copy `0000250_adapters.safetensors` to a new dir together with `adapter_config.json` as `adapters.safetensors`.

## 8. Fine-tuned inference
```bash
finetuning/.venv/bin/python finetuning/inference.py --adapter adapters/qwen3.5-4b-lora --tag finetuned
```
Output: `results/generations_finetuned.jsonl`. Base and fine-tuned runs use identical prompts, decoding, token limit and workflows (use the same `--limit`). Adapters are applied unfused, so fine-tuned generation is slower than base per token.

## 9. Evaluate (project Python)
```bash
python finetuning/evaluate.py
```
Uses the project's `SyntacticValidity` and `SemanticSimilarity` (threshold 0.8, continuous scoring) on the workflows present in both generation files, after fence stripping only (no repair). Object Similarity = `action_similarity`, Flow Similarity = `workflow_similarity`; invalid outputs score 0 in the "all" rows, and "valid only" rows are reported separately.

## 10. Results
`results/comparison.md|json` (table), `results/per_sample_metrics.csv`, `results/generations_{base,finetuned}.jsonl`, plus training files listed above.

## Independent base + RAG(2) comparison

Run from the project root using the existing project interpreter:

```bash
python -u finetuning/run_base_rag.py
```

This runs read-only corpus eligibility screening, live corpus syntax validation,
500 retrieval queries, a separate five-workflow smoke test, the full 500-workflow
generation/evaluation, and a three-way comparison with the saved base/fine-tuned
results. It loads **no adapters**, performs **no repair**, and does not replace any
original generations, metrics, corpus, datasets, or adapter files. Retrieval and
evaluation run in separate processes from MLX generation to release their GPU
allocations between phases.

Exactly two demonstrations are selected by the existing `SemanticRetriever`
(`all-MiniLM-L6-v2`, normalized cosine) from the approved
`dataset/rag/rag_selected_workflows.csv`, using only the query description.
Candidate eligibility excludes all held-out test and fine-tuning train/validation
origins and exact/near-duplicate descriptions. Conservative eligibility screens
use TF-IDF cosine >= 0.80 or MiniLM cosine >= 0.95. Eligible code is checked with
the existing SysML kernel. These screens cannot prove absence of all semantic
duplicates or undocumented cross-origin derivations; the audit records that
limitation. The corpus is never regenerated or changed.

The original short system prompt is unchanged. Demonstrations are native
user/assistant turns preceding the unchanged target description, with thinking
disabled and the original greedy settings and 3,072-token output limit.

Results are isolated in `finetuning/results/base_rag_k2/`:

- `generations.jsonl`, `evaluation.csv` and full-error `evaluation.jsonl`.
- `retrieval_log.jsonl`: IDs, origins, similarity scores, eligibility checks and
  prompt/example token counts.
- `configuration.json`, `model_provenance.json`, `prompt_plan.jsonl`,
  `leakage_audit.json`, `corpus_validation.jsonl`.
- `summary.json`, `structure_observations.csv`, `comparison_report.md`.
- `smoke/`: separate five-workflow outputs, metrics, parser sanity and gate result.
- `execution_failures.jsonl` if a phase fails.

Re-running the same command resumes saved work and rejects changed protected
inputs. Generation/evaluation save each completed workflow immediately. Individual
phases are available with `--phase prepare|smoke|generate|evaluate|report`. A new
independent run can use `--directory finetuning/results/ANOTHER_NAME`.

To keep a persistent progress log, create the destination directory and redirect:

```bash
mkdir -p finetuning/results/base_rag_k2
python -u finetuning/run_base_rag.py > finetuning/results/base_rag_k2/execution.log 2>&1
```

In another terminal:

```bash
tail -f finetuning/results/base_rag_k2/execution.log
```

Offline helper tests (no models or kernel):

```bash
python -m unittest discover -s finetuning -p test_base_rag.py
```

## Known limitations
- Training pool is SAP-SAM only: WorFBench references use a non-canonical inline dialect and SOPBench references fail the project's reference diagnostics, so they were filtered out. The benchmark contains such workflows, so expect weaker gains there.
- The base model gets only the short system prompt (no schema/examples), so the base baseline is intentionally weak; the gain is not comparable to few-shot/RAG results.
- Train/valid "origin prefix" overlap is informational: folders are numeric partitions, not true source identity; grouping uses description near-duplicates instead.
- 4-bit base model (QLoRA-style); bf16 weights were not tried.
- Validation loss monitors training; it is not a generalization claim. Only the held-out benchmark is used for the final comparison.
