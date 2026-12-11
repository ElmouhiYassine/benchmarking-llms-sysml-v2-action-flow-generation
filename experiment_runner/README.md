# Experiment runner helpers

The benchmark entry points are `rag_experiments/run_replication.py` for
zero-shot and few-shot, and `rag_experiments/run_experiment.py` for RAG. These
use helpers in this folder:

| File | Role |
|---|---|
| `clients.py` | Remote model requests, retries and response handling. |
| `config.py`, `strategies.py` | Model configuration and prompt-strategy definitions. |
| `dataset.py` | Dataset loading, manifests and leakage checks. |
| `extract.py` | Extracts SysML from a model response before validation. |
| `evaluators.py`, `evaluation.py` | Kernel validity, benchmark similarity and evaluation provenance. |
| `store.py`, `repair_artifacts.py`, `util.py` | Persistent evaluation support, stored repair artifacts and shared file utilities. |
| `postprocess.py`, `postprocess_rules.py` | Legacy identifier-repair utilities; the benchmark does **not** apply this repair. The ScalarValues recheck uses the tokenizer in `postprocess.py`. |

The historical workflow first evaluates the extracted raw response. A
separate recheck adds a `ScalarValues` import to initially invalid outputs;
it does not replace the raw generation. See the evaluation commands and
limitations in [`rag_experiments/README.md`](../rag_experiments/README.md).
The benchmark skips MOSAICO when validating minimal workflows. Other callers
that enable MOSAICO must provide the library separately; it is not included.
