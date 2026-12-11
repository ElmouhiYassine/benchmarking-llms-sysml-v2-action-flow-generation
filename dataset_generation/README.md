# Dataset generation

This folder contains the source-specific enrichment prompts and the SAP-SAM
BPMN-to-SysML converter. The other dataset sources are SOPBench and WorFBench.
Use separately provided versions of those datasets; no Zenodo deposit URL is
specified here. Check the source licenses before downloading or redistributing
any data. Code licensing does not grant rights to the datasets.

| File | Purpose |
|---|---|
| `sapsam/select_bpmns.py` | Select BPMN models from the source CSVs. |
| `sapsam/bpmn_parser.py`, `sapsam/bpmn_into_sysml.py` | Parse BPMN and generate SysML v2. |
| `sapsam/run_transformation.py` | Convert indexed source rows to a CSV. |
| `enrich_openrouter.py` | Resumable, two-stage enrichment for all three sources. |
| `enrich_sapsam.py`, `enrich_sopbench.py`, `enrich_worfbench.py` | Source-specific prompts; local Ollama alternatives. |
| `enrich_detailed_description.py` | Shared local enrichment helper. |

The SAP-SAM parser and converter originate from
[ParseDatasets](https://github.com/ElmouhiYassine/ParseDatasets), commit
`4ef54f09a3ba8fa7d6ecd89254a9dcf51af135cd`, and are distributed under their
[MIT license](sapsam/LICENSE). The batch converter was adapted to reject missing
source files and existing outputs.

## Generate SAP-SAM workflows

Run all commands from the repository root. Install the project's main
dependencies and the additional language detection dependency:

```bash
python -m pip install -r requirements.txt -r dataset_generation/requirements.txt
export PYTHONHASHSEED=0
```

### 1. Obtain the source

Download [SAP Signavio Academic Models, Zenodo record 7012043](https://zenodo.org/records/7012043)
according to its terms. Extract `sap_sam_2022.zip` locally and put the numbered
model CSVs directly in `dataset_generation/data/models/`. This is a large
download and extraction; allow ample disk space. The CSVs must retain their
original filenames and row order, and include the `Model JSON` column.
Do not commit the source data. The example `data/` directory is Git-ignored.

### 2. Select BPMN models

```bash
python -m dataset_generation.sapsam.select_bpmns \
  --csv-dir dataset_generation/data/models \
  --output dataset_generation/data/bpmns.csv --seed 0
```

This scans all source files, selects BPMN diagrams with English task names and
documentation (language-detection confidence greater than 0.8), retains
supported BPMN stencil types, and checks that SysML conversion succeeds.
It reports selection counts and examples of model errors. The index contains
only `csv_name,row_index`, where `row_index` is zero-based excluding the CSV
header. The selector will not overwrite an existing index; if interrupted,
use a new output path or remove the incomplete index after inspection.

The hash seed is set before launching Python to reduce ordering differences in
the converter. The original conversion used a precomputed index. If that index is available,
it can be used instead of the newly generated one. The selector implements the
documented filters, but its fixed language-detection seed and dependency
versions have not been shown to reproduce the original selection exactly.

### 3. Convert to SysML

```bash
python -m dataset_generation.sapsam.run_transformation \
  --csv_dir dataset_generation/data/models \
  --bpmns_index_csv dataset_generation/data/bpmns.csv \
  --output-dir dataset_generation/data/converted
```

The output is `dataset_generation/data/converted/sapsam_sysmlv2.csv`, with
columns `origin`, `user_prompt`, and `sysml_model`. Origins identify the source
file and zero-based row, such as `sapsam::0::2`. The command prints successful
and failed conversion counts, requires every indexed source file, and refuses
to overwrite an existing output. Review the counts before continuing.
The converted models reference MOSAICO types; validating them before the
minimal-format conversion requires a separately obtained MOSAICO library.

### 4. Enrich identifiers and descriptions

The OpenRouter script makes two model calls per workflow: identifier/text
improvement followed by a natural-language detailed description. For most
saved benchmark enrichment records, the model was
`nvidia/nemotron-3.5-super-vl` through provider `together`; the script uses
temperature 0 and token limits of 8192 and 4096 for the two calls. Check
provider availability and pricing before running: **enrichment incurs API
charges**. The first command is an offline dry run; it does not call the API.

```bash
python -m dataset_generation.enrich_openrouter \
  --input dataset_generation/data/converted/sapsam_sysmlv2.csv \
  --output dataset_generation/data/sapsam_enriched.csv \
  --state dataset_generation/data/sapsam.sqlite \
  --log dataset_generation/data/sapsam.log \
  --dataset SAP-SAM --model nvidia/nemotron-3.5-super-vl \
  --provider together --dry-run
```

Set `OPENROUTER_API_KEY` in your environment without committing it, then repeat
the command **without** `--dry-run` to start the paid run. Add `--limit 1` for
a one-workflow paid trial; omit it for the full input. Completed rows are
exported with the additional `detailed_description` column. Resume with the
same input, model, provider, prompts, and state path; `--retry-failed` retries
failed workflows. The output CSV is rewritten from completed state on export,
so use a new output and state for a separate experiment.

For SOPBench or WorFBench, pass their converted CSV using `--input`, choose
`--dataset SOPBench` or `--dataset WorFBench`, and use separate output, state,
and log paths. The source-specific scripts also provide local Ollama paths;
these use different models and are not the Nemotron/OpenRouter procedure.

### 5. Prepare benchmark-format inputs

`scripts/build_dataset.py` combines source-specific enriched files named
`sapsam_nemotron_together.csv`, `sopbench_nemotron_together.csv`, and
`worfbench_nemotron_together.csv` in the directory supplied by `--src`.
It creates a combined file and a small random test sample under `--out`.
`python -m scripts.strip_workflows_minimal transform --help` describes the
optional minimal-format conversion; `validate --help` describes kernel
validation.

These utilities do **not** reconstruct the historical RAG/test split. New
language detection and LLM enrichment can also produce different records.
See [`dataset/README.md`](../dataset/README.md) for the frozen inputs used by
the benchmark.
