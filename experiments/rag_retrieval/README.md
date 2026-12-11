# Retrieval utilities

This package provides corpus loading and leakage checks (`corpus.py`),
prompt construction (`prompt.py`), the retrieval index (`index.py`), and
generation/evaluation helpers (`runner.py`).

The paper benchmark uses the historical configurations and entry points in
[`../../rag_experiments/README.md`](../../rag_experiments/README.md). Those
configurations select three examples from the external 536-workflow corpus:
two sequential and one complex. This package also contains utilities for
earlier experiments; their default settings should not be substituted for the
paper configurations.
