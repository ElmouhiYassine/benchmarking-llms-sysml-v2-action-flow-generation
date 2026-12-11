# Dataset

The repository includes redacted copies of the benchmark inputs. SAP-SAM rows
retain only their `origin` IDs; all other fields are empty. SOPBench and
WorFBench rows are retained. The rows and their order match the full files.

| Published file | Rows | SAP-SAM rows redacted |
|---|---:|---:|
| `test/test_without-sapsam.csv` | 64,971 | 47,350 |
| `rag/rag_without-sapsam.csv` | 536 | 293 |

These copies cannot run the full benchmark: SAP-SAM descriptions, workflows,
and RAG strata are missing. Due to licensing restrictions, the full dataset
may be requested from the authors, subject to applicable permissions.

The [`dataset_generation/`](../dataset_generation/README.md) guide describes
how to regenerate SAP-SAM-derived workflows and enrich them. This process has
not been shown to reconstruct the exact historical split and descriptions.
To reproduce the published benchmark on the complete frozen inputs, obtain
the full files separately and place them at these paths:

| File | Rows | SHA-256 |
|---|---:|---|
| `test/test.csv` | 64,971 | `241996f787f54e5d0ca17b7ae4b4509873231d7e68f56cfe4a71c951802e3f45` |
| `rag/rag.csv` | 536 | `db0f67c47617cc997cfa6bb8502b1cc4d473ca3f45690a0b67f8d2b409ea0d00` |

`test.exclusions.json` records six exclusions for
normalized exact description or SysML overlap with the RAG corpus. The split
IDs are disjoint. The 1,000-workflow preliminary cohort is in
`rag_experiments/set_for_zero_shots.txt`; the 64,970-case full comparison
additionally excludes `sapsam::510000::3956`, a failed DeepSeek generation.

The full input files are ignored by Git. Neither the source data nor the frozen
benchmark has been assigned a license by this repository.
