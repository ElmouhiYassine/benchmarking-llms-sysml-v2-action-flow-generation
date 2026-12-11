# Benchmarking LLMs for SysML v2 Action Flow Generation

This repository contains research code for comparing
zero-shot, fixed few-shot, and retrieval-augmented generation of SysML v2
action flows from natural-language workflow descriptions. The reported models
are Ministral 3 14B, Gemma 4 31B, and DeepSeek V4.1 Flash.

**Release status:** redistribution rights, environment capture, and the original
workflow-to-SysML conversion remain unresolved. Frozen input
datasets and raw experimental records are not included or hosted here. They
are required to rerun the benchmark or independently reconstruct its tables.
Several benchmark code files are currently untracked and must be reviewed
before publication.

## Repository

| Path | Purpose |
|---|---|
| `dataset/` | Split specifications and provenance; input CSVs are external. |
| `eval/` | SysML parser and benchmark similarity metrics. |
| `prompts/` | System prompt and fixed examples. |
| `rag_experiments/` | Generation, evaluation and historical model configurations. |
| `experiments/rag_retrieval/`, `retrieval/` | RAG prompt and retrieval implementation. |
| `experiment_runner/`, `utils/` | Model clients, validation and evaluation helpers. |
| `scripts/` | Dataset preparation, rechecks and paper aggregation. |
| `case_study/` | Controlled workflows and metric results. |
| `results/` | Compact benchmark aggregates. |
| `tests/` | Benchmark regression tests. |

The packages retain their original names and relative paths to preserve the
evaluation fingerprint and experimental behavior. See
[`rag_experiments/README.md`](rag_experiments/README.md)
and [`results/README.md`](results/README.md) for details.

## Installation

From the repository root, with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export PYTHONPATH=.
```

Dependencies are **not version-locked**. Syntactic validation separately requires
a SysML v2 Jupyter kernel. `utils/sysml.py` currently hard-codes the original
machine's kernel directory and must be adapted for another installation.
Semantic evaluation requires `sentence-transformers/all-MiniLM-L6-v2`; it may
download model files unless already cached. Kernel and model versions are not
fully captured, so an identical clean-environment reproduction is not assured.

## Data and methods

The externally supplied frozen data combines workflows derived from SAP-SAM, SOPBench, and
WorFBench. The paper split contains **536 retrieval examples and 64,971 test
workflows**. Full comparable results use **64,970** tests after excluding one
failed DeepSeek few-shot generation. The preliminary cohort has 1,000 fixed
IDs. [`dataset/README.md`](dataset/README.md) describes the versions, hashes,
and gaps in the construction provenance.
The test and retrieval CSVs are reference inputs, not LLM-generated outputs;
place them at the paths documented there to run the experiment. No public
download location has been established.

RAG retrieves three examples: two from the sequential stratum and one from the
complex stratum, using local MiniLM embeddings. Few-shot uses three fixed
examples. Historical configs, the exact prompts and saved task snapshots are
important: provider routing changed during some DeepSeek runs. Generation
requires external paid services and cannot be expected to reproduce identical
responses.

For syntactically valid outputs, the benchmark computes action-name similarity,
six workflow-flow components, and graph-structural similarity. The full results
report overall means with invalid outputs contributing zero. The benchmark uses
`eval.metrics.evaluate_sysml_similarity`, **not** the separate Fauzan-style or
experimental metric implementations. See
[`eval/README.md`](eval/README.md).

## Running and reproducing

Examples for zero-shot, few-shot, RAG, evaluation, and ScalarValues rechecks
are in [`rag_experiments/README.md`](rag_experiments/README.md). Generation
commands require an API key and `--allow-paid`; do not commit credentials.

The compact results in `results/paper_metrics.csv` are reconstructed from saved
raw and rechecked evaluations. Those generated outputs are not published in
this repository. Given access to the original run directories, rebuild the
exact aggregates without invoking an LLM:

```bash
python scripts/paper_results.py --runs-root /path/to/archived/rag_experiments/results \
  --output /tmp/paper_metrics.csv
```

Reconstructing the published aggregates requires the original run directories;
fresh LLM runs may produce different results. See `results/README.md` for the
available results and controlled case study.

## Tests

From the repository root:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  python -m pytest -q tests
```

These are offline regression checks, not a clean-environment reproduction of
the full benchmark.

## License

The code is licensed under the [MIT License](LICENSE). Third-party datasets
and models may have separate licenses and redistribution restrictions.
