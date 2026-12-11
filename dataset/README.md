# Dataset

The benchmark uses two frozen minimal-format CSV files. These are inputs
(descriptions and reference workflows), not LLM-generated outputs. They are
excluded from Git to keep the repository lightweight. Obtain them separately
and place them at these paths before running the benchmark:

| File | Rows | SHA-256 |
|---|---:|---|
| `test/test_historical_64977_minimal.csv` | 64,971 | `241996f787f54e5d0ca17b7ae4b4509873231d7e68f56cfe4a71c951802e3f45` |
| `rag/rag_historical_536_minimal.csv` | 536 | `db0f67c47617cc997cfa6bb8502b1cc4d473ca3f45690a0b67f8d2b409ea0d00` |

Despite the historical test filename, the file has 64,971 rows. Its
`test_historical_64977_minimal.exclusions.json` records six exclusions for
normalized exact description or SysML overlap with the RAG corpus. The split
IDs are disjoint. The 1,000-workflow preliminary cohort is in
`rag_experiments/set_for_zero_shots.txt`; the 64,970-case full comparison
additionally excludes `sapsam::510000::3956`, a failed DeepSeek generation.

The dataset derives from SAP-SAM, SOPBench and WorFBench. The original source
workflow conversion code was not located. `scripts/enrich_openrouter.py` and
the dataset-specific enrichment modules preserve the identifier and
description prompts; saved records support Nemotron/Together for most, but
not all, final descriptions. `scripts/build_dataset.py` combines enriched
files; `scripts/strip_workflows_minimal.py` transforms the SysML format.
These scripts alone have **not** been shown to reconstruct this exact frozen
split from upstream data. Earlier variants and enrichment evidence were moved
to the local archive, not deleted.

No public download location has been established. The exact frozen split
cannot currently be reconstructed from the available code alone, and
redistribution permissions remain unresolved. Neither the source data nor the
frozen benchmark has been assigned a license by this repository.
