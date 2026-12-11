# Dataset

The benchmark uses two frozen minimal-format CSV files. These are inputs
(descriptions and reference workflows), not LLM-generated outputs. They are
excluded from Git to keep the repository lightweight. Obtain them separately
and place them at these paths before running the benchmark:

| File | Rows | SHA-256 |
|---|---:|---|
| `test/test.csv` | 64,971 | `241996f787f54e5d0ca17b7ae4b4509873231d7e68f56cfe4a71c951802e3f45` |
| `rag/rag_historical_536_minimal.csv` | 536 | `db0f67c47617cc997cfa6bb8502b1cc4d473ca3f45690a0b67f8d2b409ea0d00` |

`test.exclusions.json` records six exclusions for
normalized exact description or SysML overlap with the RAG corpus. The split
IDs are disjoint. The 1,000-workflow preliminary cohort is in
`rag_experiments/set_for_zero_shots.txt`; the 64,970-case full comparison
additionally excludes `sapsam::510000::3956`, a failed DeepSeek generation.

The dataset derives from SAP-SAM, SOPBench and WorFBench. The
[`dataset_generation/`](../dataset_generation/README.md) guide describes
SAP-SAM conversion and enrichment for all three sources. Saved records support
Nemotron/Together for most, but not all, final descriptions. The available
construction scripts have **not** been shown to reconstruct this exact frozen
split from upstream data.

No public download location has been established. The exact frozen split
cannot currently be reconstructed from the available code alone, and
redistribution permissions remain unresolved. Neither the source data nor the
frozen benchmark has been assigned a license by this repository.
