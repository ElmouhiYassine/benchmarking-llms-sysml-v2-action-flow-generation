# SysML v2 Generation Benchmark Report — 500-workflow evaluation

**Evidence snapshot:** completed saved experimental runs; generated deterministically from
read-only artifacts by [report_support/build_benchmark_report.py](report_support/build_benchmark_report.py).
**Scope:** six remote LLMs, six generation methods, 500 paired workflow IDs per cell;
36 evaluated configurations / 18,000 primary recorded generations.
Gemma 4 B includes its 30 corrected higher-budget retry outputs; original outcomes are
retained in the recovery audit. Older pilots remain separate.

## Table of contents

1. [Executive summary](#1-executive-summary)
2. [Research context and objectives](#2-research-context-and-objectives)
3. [Dataset and evidence audit](#3-dataset-and-evidence-audit)
4. [Evaluated language models](#4-evaluated-language-models)
5. [Generation and retrieval methods](#5-generation-and-retrieval-methods)
6. [RAG corpus and contamination controls](#6-rag-corpus-and-contamination-controls)
7. [Evaluation methodology](#7-evaluation-methodology)
8. [Six-model matched-method comparison](#8-six-model-matched-method-comparison)
9. [Complete six-method results](#9-complete-six-method-results)
10. [Paired statistical analysis](#10-paired-statistical-analysis)
11. [Performance by reference structure](#11-performance-by-reference-structure)
12. [Error analysis and recovery](#12-error-analysis-and-recovery)
13. [Qualitative retrieval cases](#13-qualitative-retrieval-cases)
14. [Resources and scaling to 74000 workflows](#14-resources-and-scaling-to-74000-workflows)
15. [Comparative interpretation](#15-comparative-interpretation)
16. [Historical fine-tuning context](#16-historical-fine-tuning-context)
17. [Threats to validity](#17-threats-to-validity)
18. [Reproducibility and artifact inventory](#18-reproducibility-and-artifact-inventory)
19. [Conclusions](#19-conclusions)

## 1. Executive summary

This study benchmarks the generation of SysML v2 collaboration workflows from
natural-language descriptions. It examines the reconstruction of actions, agents,
decision guards, sequential ordering, parallel execution and synchronization in SysML v2.

We evaluated **Gemma 4, DeepSeek, NVIDIA Nemotron, Qwen, Gemma 3 12B and Ministral 3 14B**
using six methods:
zero-shot, fixed few-shot with two demonstrations, Dense RAG (MiniLM), Dense RAG (OpenAI),
Hybrid RAG, and Hybrid RAG + reranking.
Each configuration was evaluated on the same 500 workflow identifiers, with matched
per-method prompts and reference workflows.

Evaluation covers syntactic validity, continuous Action Similarity and semantic-aware
Flow Similarity, alongside generation latency, token usage and recorded API expenditure.
The report documents the dataset and retrieval corpus, experimental configurations,
paired statistical analyses, performance by workflow structure, parser errors and
qualitative retrieval cases. It also provides resource extrapolations for approximately
74,000 workflows and presents earlier fine-tuning experiments as separate historical context.
The purpose is to characterize model and retrieval-method behavior and their tradeoffs,
not to select a single model or generation strategy.

## 2. Research context and objectives

Natural-language-to-SysML generation requires consistent, typed declarations and graph
reconstruction, not simply plausible code. An output must distinguish type definitions
from agent instances; name every action occurrence consistently; attach agent assignments
and descriptions; declare scalar outputs used by guards; preserve sequential successions,
mutually exclusive branches, nested parallel branches, joins and termination paths.
Different syntax-valid implementations may realize equivalent behavior, while a missing
guard can silently alter collaboration semantics.

Research questions:

1. To what extent can LLMs generate syntactically valid and semantically faithful SysML v2 workflows from natural-language descriptions?
2. How does the use of in-context examples affect the syntactic validity and semantic fidelity of generated workflows across different LLMs?
3. How do different retrieval strategies influence the quality and efficiency of SysML v2 workflow generation?

This is a single-run comparative study, not a demonstration that any strategy solves
semantic correctness or that statistical associations establish the cause of every gain.

## 3. Dataset and evidence audit

### 3.1 Dataset origins and formats

The consolidated dataset contains `origin`, `user_prompt`, `sysml_model`, and
`detailed_description`. `origin` preserves source lineage; the generation input in this
benchmark is `detailed_description`, not `user_prompt`; `sysml_model` is the gold reference.
The build script combines enriched SAP-SAM, WorFBench and SOPBench rows, retaining nonempty
descriptions and references: [scripts/build_dataset.py](scripts/build_dataset.py). These are enriched/generated
reference artifacts, not necessarily independently certified human gold models.
WorFBench includes tool/task and procedural subdatasets; SAP-SAM provides process-derived
workflows; SOPBench contributes procedure workflows. Origin labels establish membership,
not full external dataset provenance or original license/quality verification.

| Source | Full saved dataset | Revised evaluation | RAG corpus |
|---|---|---|---|
| sapsam | 56070 | 334 | 1000 |
| worfbench | 17628 | 163 | 1000 |
| sopbench | 898 | 3 | 0 |
| Total | 74596 | 500 | 2000 |

The full CSV has **74,596 rows**, not exactly 74,000. Resource projections below
deliberately use the requested 74,000 target; multiply by 74,596/74,000 for all current rows.
Files: [dataset/full/all_workflows.csv](dataset/full/all_workflows.csv), [experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv](experiments/rag_retrieval/data/test_random_500_no_rag_overlap.csv), [dataset/rag/rag_corpus_2000.csv](dataset/rag/rag_corpus_2000.csv).

### 3.2 Structural composition

Reference-only strata are computed by the existing [rag_experiments/analysis.py](rag_experiments/analysis.py);
they are never used to rank query examples. Presence of a join alone is labeled synchronization,
even when it functions as a terminal join rather than substantive parallel synchronization.
Categories overlap; counts must not be summed as mutually exclusive partitions.

| Stratum | Reference workflows | Operational definition |
|---|---|---|
| sequential | 278 | No recognized decision, fork or join |
| decisions | 129 | At least one recognized decide node |
| parallel | 65 | At least one fork |
| synchronization | 98 | At least one join |
| decisions_and_parallelism | 14 | At least one decision and fork |
| nested_control_flow | 11 | Inner branching node dominated by outer branch before its immediate postdominator |

Full dataset source sampling is imbalanced; only three SOPBench cases are in the evaluation
set, so SOPBench-specific conclusions would be especially weak.

## 4. Evaluated language models

All primary comparisons are remote OpenRouter calls with an explicitly selected provider
route and no fallback substitution. The existing client sets provider routing with
`allow_fallbacks=False`. Models use temperature 0, but this does not guarantee deterministic
server inference. The same system/user prompts are sent in separate roles.
Unversioned model endpoints do not certify immutable backend revisions.

| Model | Exact API identifier | Route | Temperature | Output limit | Reasoning parameters | Recorded context budget |
|---|---|---|---|---|---|---|
| Gemma 4 | `google/gemma-4-31b-it` | deepinfra | 0 | 16384 | No extra reasoning parameter | 262,144 |
| DeepSeek | `deepseek/deepseek-v4.1-flash` | relace | 0 | 32768 | effort=none | 1,048,576 |
| Nemotron | `nvidia/nemotron-3.5-super-vl` | together | 0 | 16384 | effort=none | 262,144 |
| Qwen | `qwen/qwen3-30b-a3b-instruct-2507` | siliconflow | 0 | 16384 | No extra reasoning parameter | 262,144 |
| Gemma 3 12B | `google/gemma-3-12b-it` | deepinfra | 0 | 16384 | No extra reasoning parameter | Not recorded |
| Ministral 3 14B | `mistralai/ministral-14b-2512` | None | 0 | 16384 | No extra reasoning parameter | Not recorded |

Context values are recorded experiment budgets, not empirical context-limit tests.
The DeepSeek output limit is 32,768 while the other primary models use 16,384. Each model's
budget is fixed across A-F, but cross-model budget equivalence is not exact. No primary
advanced output reaches those caps. Gemma 4 B's 30 original token-limited outputs were
replaced by corrected 32,768-token retries; no final B output reaches the cap.
Qwen's selected provider catalog tag is `siliconflow/fp8`; the request route is `siliconflow`.
Weight precision/version is not comprehensively recorded for the other providers.
Concurrency 20 was requested for remote benchmarks, but saved default model registry fields
may still say 4. In particular Gemma dense was interrupted and resumed with greater concurrency;
the default registry is not evidence that every historical invocation used the same concurrency.

### 4.1 Gemma 4

`google/gemma-4-31b-it` is the benchmarked variant on `deepinfra` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
495/500 parser-valid, 5 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8789/0.6381;
overall 0.8701/0.6317.
Mean API tokens are 2561.9 input and 320.6 output;
mean generation latency is 7.552 s and recorded charge $0.208965.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [experiments/rag_retrieval/results/20261102T100547Z_gemma4_31b_deepinfra_k2_b22ef6db](experiments/rag_retrieval/results/20261102T100547Z_gemma4_31b_deepinfra_k2_b22ef6db).

### 4.2 DeepSeek

`deepseek/deepseek-v4.1-flash` is the benchmarked variant on `relace` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
488/500 parser-valid, 12 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8841/0.6524;
overall 0.8629/0.6367.
Mean API tokens are 2415.3 input and 308.8 output;
mean generation latency is 2.499 s and recorded charge $0.099037.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [experiments/rag_retrieval/results/deepseek_k2_parallel_v2](experiments/rag_retrieval/results/deepseek_k2_parallel_v2).

### 4.3 Nemotron

`nvidia/nemotron-3.5-super-vl` is the benchmarked variant on `together` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
451/500 parser-valid, 49 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8861/0.7162;
overall 0.7993/0.6460.
Mean API tokens are 2443.0 input and 280.8 output;
mean generation latency is 2.269 s and recorded charge $0.253415.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [rag_experiments/results/nemotron_together/minilm_500](rag_experiments/results/nemotron_together/minilm_500).

### 4.4 Qwen

`qwen/qwen3-30b-a3b-instruct-2507` is the benchmarked variant on `siliconflow` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
458/500 parser-valid, 42 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8740/0.7142;
overall 0.8006/0.6542.
Mean API tokens are 2357.9 input and 269.9 output;
mean generation latency is 14.417 s and recorded charge $0.146590.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/minilm_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/minilm_500).

### 4.5 Gemma 3 12B

`google/gemma-3-12b-it` is the benchmarked variant on `deepinfra` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
410/500 parser-valid, 90 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8599/0.6895;
overall 0.7051/0.5654.
Mean API tokens are 2552.9 input and 299.0 output;
mean generation latency is 13.710 s and recorded charge $0.108803.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [rag_experiments/results/gemma3_12b_deepinfra/minilm_500](rag_experiments/results/gemma3_12b_deepinfra/minilm_500).

### 4.6 Ministral 3 14B

`mistralai/ministral-14b-2512` is the benchmarked variant on `None` through OpenRouter.
For the common MiniLM configuration, all 500 generation records contain responses:
444/500 parser-valid, 56 parser-invalid and 0 unresolved;
Action/Flow valid-only 0.8716/0.6350;
overall 0.7740/0.5639.
Mean API tokens are 2432.0 input and 294.7 output;
mean generation latency is 5.258 s and recorded charge $0.153190.
These are Dense RAG (MiniLM), method C, measurements, not substitutions for other methods.
Source: [rag_experiments/results/ministral3_14b_openrouter_auto/minilm_500](rag_experiments/results/ministral3_14b_openrouter_auto/minilm_500).

## 5. Generation and retrieval methods

All four RAG methods supply **two retrieved examples** to the generator. They differ in
**how those examples are selected**, not in how many examples are provided.
The same names are used for shared stages throughout this report:

- **Dense retrieval:** semantic similarity search using description embeddings.
  Dense RAG (MiniLM) and Dense RAG (OpenAI) use this stage with different embedding models.
- **Hybrid retrieval:** Dense retrieval using OpenAI embeddings + BM25 keyword search +
  Reciprocal Rank Fusion. This is the shared retrieval stage in E and F.
- **Reranking:** cross-encoder rescoring of the Hybrid retrieval shortlist, added only in F.

**Dense RAG (MiniLM)** names method C and **Dense RAG (OpenAI)** names method D.
**Dense retrieval** names their shared operation.

### A. Zero-shot

The model receives the workflow description and instructions for generating SysML v2,
without example workflows. This provides the baseline for comparison with methods that
supply demonstrations.

### B. Fixed few-shot

The model receives two predefined natural-language/SysML example pairs alongside the target
description. These illustrate sequential execution, decisions and parallel control flow.
The same examples are used for every workflow, regardless of its content.

### C. Dense RAG (MiniLM)

This method uses **Dense retrieval with MiniLM embeddings**. MiniLM represents workflow descriptions as semantic vectors: descriptions with similar
meaning should have nearby representations, even when they use different words. The two
examples with the highest cosine similarity to the target description are supplied.
This method uses **semantic similarity only**, with no separate keyword search or reranking.

### D. Dense RAG (OpenAI)

This method uses **Dense retrieval with OpenAI embeddings**. It follows the
**same retrieval procedure as Dense RAG (MiniLM)**, but replaces MiniLM
with OpenAI's text-embedding-3-small to represent descriptions. The two examples with the
highest cosine similarity are supplied. Thus **C versus D isolates the embedding-model
change in example selection**; it does not add keyword search or a second ranking stage.

### E. Hybrid RAG

This method uses **Hybrid retrieval**: D's Dense retrieval with OpenAI embeddings,
BM25 keyword search and Reciprocal Rank Fusion. Dense retrieval
can find paraphrases; BM25 favors shared terms, such as a specific business operation.
Each retrieves 20 candidates, and Reciprocal Rank Fusion combines their ranked lists.
The two best examples in the combined ranking are supplied, without further relevance scoring.
Unlike D, an example can therefore be selected because of its keyword rank as well as its
semantic rank.

### F. Hybrid RAG + reranking

This method starts with **the same Hybrid retrieval stage as E**.
Instead of immediately taking the top two, it passes the best 20 fused candidates to a
cross-encoder, which reads each target/candidate description pair together and assigns a
new relevance score. The top two by this new score become the demonstrations, so they may
differ from E's choices. The reranker assesses general passage relevance, not workflow
structure, and is not guaranteed to improve generation.

| Method | How examples are selected | Change from preceding method | Examples supplied |
|---|---|---|---|
| A: Zero-shot | No examples | Baseline | 0 |
| B: Fixed few-shot | Same predefined pair for every target | Adds fixed demonstrations | 2 |
| C: Dense RAG (MiniLM) | Dense retrieval (MiniLM) -> top two | Replaces fixed pair with target-specific retrieval | 2 |
| D: Dense RAG (OpenAI) | Dense retrieval (OpenAI) -> top two | Changes only the embedding model used for Dense retrieval | 2 |
| E: Hybrid RAG | Hybrid retrieval -> top two | Combines D's Dense retrieval with BM25 and rank fusion | 2 |
| F: Hybrid RAG + reranking | Hybrid retrieval -> Reranking -> top two | Keeps E's Hybrid retrieval and adds Reranking | 2 |

## 6. RAG corpus and contamination controls

The corpus has **2,000** rows: **1,000 SAP-SAM + 1,000 WorFBench**, and no SOPBench rows.
Fields are `id`, `category`, `description`, `sysml`. No separate source-origin field exists,
so IDs are the available provenance. The corpus remains unchanged across C-F and all models.

The additional corpus audit finds 2000 unique IDs,
2000 distinct whitespace-normalized,
case-folded descriptions and 2000 distinct SysML texts.
This documents current exact/normalized duplication, not proof that all semantically
near-identical examples were removed by the original corpus selection. No separate
standalone manifest was found; saved run corpus metadata and the corpus CSV provide
the reproducible corpus identity.

The parser audit validates all 2,000 examples under the persistent-kernel policy and
configured workflow-library environment, not an isolated semantic verification per example.

Three sizes must not be confused: 2,000 knowledge-base examples; up to 40 distinct candidates
from dense20/BM2520; **exactly two full examples in each generation prompt**.

| Corpus domain/category | Examples |
|---|---|
| API & Tool-Based Information Retrieval | 433 |
| Calculation & Everyday Procedural Tasks | 371 |
| Web Shopping & Product Selection | 186 |
| Generic Process Flows (Domain-Agnostic) | 162 |
| Administrative Requests, Applications & Approvals | 121 |
| Healthcare, Pharmacy & Care Services | 101 |
| Food Preparation & Restaurant Service | 99 |
| Retail Payment & Checkout | 98 |
| Data Lookup, Verification & Validation Checks | 96 |
| Order Processing & Purchasing | 95 |
| Financial Services: Claims, Loans & Credit | 93 |
| Question Answering & Fact Identification | 92 |
| Airport & Travel Operations | 53 |

| Corpus structure (overlapping) | Examples |
|---|---|
| decisions | 477 |
| decisions_and_parallelism | 108 |
| nested_control_flow | 210 |
| parallel | 453 |
| sequential | 960 |
| synchronization | 671 |

Recognized action-count distribution: min 1, median 5.0,
90th percentile 16.0, max 56. NL descriptions have median
518 characters and max
3855. These are IR/length measurements, not proof
of behavioral complexity. Domain labels are corpus metadata, distinct from reference
structural strata. Corpus audit: [rag_experiments/cache/corpus_validation_edb6a04a0f1f56af.jsonl](rag_experiments/cache/corpus_validation_edb6a04a0f1f56af.jsonl).
The overlap tests are conservative string/lexical tests; undocumented derived workflows
and semantic paraphrases may remain. The corpus is not claimed universally leakage-free.

## 7. Evaluation methodology

### 7.1 Syntactic validity

We use a SysML v2 parser to check the syntactic validity of each generated workflow.

### 7.2 Action Similarity

Action Similarity measures semantic correspondence between generated and reference actions,
using embedding similarity and one-to-one matching. Scores range from 0 to 1.

### 7.3 Flow Similarity

Flow Similarity measures agreement in workflow connections and control flow after semantic
action matching, including sequences, decisions, forks and joins. Scores range from 0 to 1.

### 7.4 Overall versus valid-only aggregation

Overall similarity averages all evaluated workflows, assigning zero to invalid or unresolved
outputs. Valid-only similarity averages only parser-valid workflows. Both retain continuous scores.

### 7.5 Latency, tokens and charges

We report generation, retrieval and reranking times where available, input/output token
usage, and recorded API charges. Generation and embedding costs are reported separately.

## 8. Six-model matched-method comparison

### 8.1 Primary common configuration: Dense RAG (MiniLM) (C)

Dense RAG (MiniLM), method C, is the neutral common retrieval baseline, **not** one model's best method
compared against another model's weakest method. All entries are 500 matched workflows.

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | **99.0** | 97.6 | 90.2 | 91.6 | 82.0 | 88.8 |
| Valid / 500 | **495** | 488 | 451 | 458 | 410 | 444 |
| Action Similarity - valid only | 0.8789 | 0.8841 | **0.8861** | 0.8740 | 0.8599 | 0.8716 |
| Flow Similarity - valid only | 0.6381 | 0.6524 | **0.7162** | 0.7142 | 0.6895 | 0.6350 |
| Action Similarity - overall | **0.8701** | 0.8629 | 0.7993 | 0.8006 | 0.7051 | 0.7740 |
| Flow Similarity - overall | 0.6317 | 0.6367 | 0.6460 | **0.6542** | 0.5654 | 0.5639 |
| Average input tokens | 2,561.9 | 2,415.3 | 2,443.0 | 2,357.9 | 2,552.9 | 2,432.0 |
| Average output tokens | 320.6 | 308.8 | 280.8 | 269.9 | 299.0 | 294.7 |
| Generation latency (s) | 7.552 | 2.499 | 2.269 | 14.417 | 13.710 | 5.258 |
| Generation API cost, 500 ($) | 0.208965 | 0.099037 | 0.253415 | 0.146590 | 0.108803 | 0.153190 |
| Cost/workflow ($) | 0.0004179 | 0.0001981 | 0.0005068 | 0.0002932 | 0.0002176 | 0.0003064 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

On C, Gemma 4 has the highest parser yield (99.0%) and overall Action (0.8701).
Valid-only scores are shown before overall scores because invalid workflows have no meaningful
similarity score and contribute zero only in the overall aggregation.

![MiniLM overall quality](report_support/assets/minilm_quality.svg)

*Figure 1. Overall Action/Flow under Dense RAG (MiniLM); invalid outcomes are zero.*

### 8.2 Matched Zero-shot (A)

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | **98.0** | 97.2 | 77.0 | 91.6 | 82.8 | 87.0 |
| Valid / 500 | **490** | 486 | 385 | 458 | 414 | 435 |
| Action Similarity - valid only | 0.8411 | **0.8517** | 0.8375 | 0.8282 | 0.8145 | 0.8289 |
| Flow Similarity - valid only | 0.6002 | **0.6101** | 0.6022 | 0.5214 | 0.5557 | 0.5787 |
| Action Similarity - overall | 0.8242 | **0.8279** | 0.6448 | 0.7586 | 0.6744 | 0.7212 |
| Flow Similarity - overall | 0.5882 | **0.5930** | 0.4637 | 0.4776 | 0.4601 | 0.5034 |
| Average input tokens | 1,588.5 | 1,499.7 | 1,521.6 | 1,469.8 | 1,579.5 | 1,510.6 |
| Average output tokens | 304.7 | 319.6 | 288.1 | 312.4 | 321.9 | 300.8 |
| Generation latency (s) | 8.508 | 2.054 | 2.352 | 14.320 | 13.064 | 4.915 |
| Generation API cost, 500 ($) | 0.142200 | 0.087359 | 0.186153 | 0.113006 | 0.074767 | 0.061371 |
| Cost/workflow ($) | 0.0002844 | 0.0001747 | 0.0003723 | 0.0002260 | 0.0001495 | 0.0001227 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

Within A, overall Action leads numerically for **DeepSeek**, while overall Flow leads for **DeepSeek**. Cross-model differences have not been subjected to a new confirmatory hypothesis test; these are matched descriptive comparisons.

### 8.3 Matched Fixed few-shot (B)

The Gemma 4 column uses the corrected 500-case set after **selective higher-budget
retries of all 30 token-limited outputs**, using a 32,768-token limit instead of 16,384.
These same final outputs are used in every result, statistical and structural table.
Total spending includes original and retry charges. Token and latency averages describe
final outputs only, not cumulative retry effort. This is not an equal-budget comparison.

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | **99.0** | 98.0 | 79.0 | 69.0 | 71.6 | 79.6 |
| Valid / 500 | **495** | 490 | 395 | 345 | 358 | 398 |
| Action Similarity - valid only | 0.8590 | 0.8750 | **0.8803** | 0.8575 | 0.8403 | 0.8350 |
| Flow Similarity - valid only | 0.6243 | **0.6385** | 0.6320 | 0.6082 | 0.5929 | 0.6084 |
| Action Similarity - overall | 0.8504 | **0.8575** | 0.6954 | 0.5917 | 0.6017 | 0.6646 |
| Flow Similarity - overall | 0.6180 | **0.6258** | 0.4993 | 0.4197 | 0.4245 | 0.4843 |
| Average input tokens | 2,763.5 | 2,582.7 | 2,601.6 | 2,526.8 | 2,754.5 | 2,590.6 |
| Average output tokens | 294.4 | 286.9 | 269.4 | 281.4 | 288.2 | 284.5 |
| Generation latency (s) | 8.303 | 1.667 | 2.191 | 16.985 | 12.253 | 4.835 |
| Generation API cost, 500 ($) | 0.460017 | 0.083190 | 0.262465 | 0.155916 | 0.103313 | 0.081661 |
| Cost/workflow ($) | 0.0009200 | 0.0001664 | 0.0005249 | 0.0003118 | 0.0002066 | 0.0001633 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

Within B, overall Action leads numerically for **DeepSeek**, while overall Flow leads for **DeepSeek**. Cross-model differences have not been subjected to a new confirmatory hypothesis test; these are matched descriptive comparisons.

### 8.4 Matched Dense RAG (OpenAI) (D)

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | **99.2** | 97.8 | 89.4 | 92.2 | 79.6 | 91.4 |
| Valid / 500 | **496** | 489 | 447 | 461 | 398 | 457 |
| Action Similarity - valid only | 0.8764 | **0.8860** | 0.8852 | 0.8756 | 0.8600 | 0.8732 |
| Flow Similarity - valid only | 0.6395 | 0.6540 | **0.7146** | 0.7049 | 0.6992 | 0.6392 |
| Action Similarity - overall | **0.8694** | 0.8665 | 0.7914 | 0.8073 | 0.6846 | 0.7981 |
| Flow Similarity - overall | 0.6344 | 0.6396 | 0.6388 | **0.6499** | 0.5565 | 0.5842 |
| Average input tokens | 2,681.0 | 2,527.5 | 2,556.9 | 2,469.0 | 2,672.0 | 2,545.9 |
| Average output tokens | 319.1 | 308.8 | 280.8 | 269.3 | 297.5 | 295.1 |
| Generation latency (s) | 10.394 | 2.210 | 2.238 | 14.061 | 15.050 | 6.960 |
| Generation API cost, 500 ($) | 0.214673 | 0.100369 | 0.261977 | 0.151499 | 0.124415 | 0.167373 |
| Cost/workflow ($) | 0.0004293 | 0.0002007 | 0.0005240 | 0.0003030 | 0.0002488 | 0.0003347 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

Within D, overall Action leads numerically for **Gemma 4**, while overall Flow leads for **Qwen**. Cross-model differences have not been subjected to a new confirmatory hypothesis test; these are matched descriptive comparisons.

### 8.5 Matched Hybrid RAG (E)

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | **99.2** | 98.4 | 91.2 | 91.6 | 80.4 | 90.2 |
| Valid / 500 | **496** | 492 | 456 | 458 | 402 | 451 |
| Action Similarity - valid only | 0.8796 | **0.8885** | 0.8875 | 0.8798 | 0.8661 | 0.8731 |
| Flow Similarity - valid only | 0.6417 | 0.6572 | 0.7167 | **0.7261** | 0.7043 | 0.6354 |
| Action Similarity - overall | 0.8725 | **0.8742** | 0.8094 | 0.8059 | 0.6963 | 0.7875 |
| Flow Similarity - overall | 0.6366 | 0.6467 | 0.6537 | **0.6651** | 0.5662 | 0.5732 |
| Average input tokens | 2,758.5 | 2,602.4 | 2,633.4 | 2,543.0 | 2,749.5 | 2,622.4 |
| Average output tokens | 318.0 | 309.1 | 280.5 | 267.2 | 298.4 | 296.7 |
| Generation latency (s) | 8.430 | 2.225 | 2.342 | 10.991 | 14.896 | 8.344 |
| Generation API cost, 500 ($) | 0.219264 | 0.097673 | 0.267639 | 0.154520 | 0.131933 | 0.179532 |
| Cost/workflow ($) | 0.0004385 | 0.0001953 | 0.0005353 | 0.0003090 | 0.0002639 | 0.0003591 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

Within E, overall Action leads numerically for **DeepSeek**, while overall Flow leads for **Qwen**. Cross-model differences have not been subjected to a new confirmatory hypothesis test; these are matched descriptive comparisons.

### 8.6 Matched Hybrid RAG + reranking (F)

| Metric | Gemma 4 | DeepSeek | Nemotron | Qwen | Gemma 3 12B | Ministral 3 14B |
|---|---|---|---|---|---|---|
| Syntactic validity (%) | 98.0 | **98.6** | 89.0 | 91.0 | 79.6 | 88.2 |
| Valid / 500 | 490 | **493** | 445 | 455 | 398 | 441 |
| Action Similarity - valid only | 0.8822 | **0.8900** | 0.8892 | 0.8836 | 0.8701 | 0.8798 |
| Flow Similarity - valid only | 0.6468 | 0.6604 | 0.7305 | **0.7407** | 0.7265 | 0.6434 |
| Action Similarity - overall | 0.8645 | **0.8776** | 0.7914 | 0.8041 | 0.6926 | 0.7760 |
| Flow Similarity - overall | 0.6339 | 0.6511 | 0.6502 | **0.6740** | 0.5783 | 0.5675 |
| Average input tokens | 2,694.9 | 2,545.2 | 2,573.9 | 2,485.6 | 2,685.9 | 2,562.9 |
| Average output tokens | 319.8 | 309.1 | 278.0 | 262.7 | 296.3 | 295.2 |
| Generation latency (s) | 8.277 | 2.244 | 2.321 | 9.711 | 14.399 | 8.488 |
| Generation API cost, 500 ($) | 0.214375 | 0.098137 | 0.262531 | 0.151262 | 0.123959 | 0.164025 |
| Cost/workflow ($) | 0.0004288 | 0.0001963 | 0.0005251 | 0.0003025 | 0.0002479 | 0.0003281 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Parser timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

Within F, overall Action leads numerically for **DeepSeek**, while overall Flow leads for **Qwen**. Cross-model differences have not been subjected to a new confirmatory hypothesis test; these are matched descriptive comparisons.

## 9. Complete six-method results

All six models have completed A-F results; none is marked pending. These tables complement the
matched-model tables above with the full within-model retrieval progression. Each column has
500 workflows. Timing components reflect saved data; N/A is not replaced by zero.

### Gemma 4: A-F

| Metric | A: Zero-shot | B: Fixed few-shot (after selective retries) | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | 98.0 | 99.0 | 99.0 | **99.2** | **99.2** | 98.0 |
| Action valid-only | 0.8411 | 0.8590 | 0.8789 | 0.8764 | 0.8796 | **0.8822** |
| Flow valid-only | 0.6002 | 0.6243 | 0.6381 | 0.6395 | 0.6417 | **0.6468** |
| Action overall | 0.8242 | 0.8504 | 0.8701 | 0.8694 | **0.8725** | 0.8645 |
| Flow overall | 0.5882 | 0.6180 | 0.6317 | 0.6344 | **0.6366** | 0.6339 |
| Input tokens | 1,588.5 | 2,763.5 | 2,561.9 | 2,681.0 | 2,758.5 | 2,694.9 |
| Output tokens | 304.7 | 294.4 | 320.6 | 319.1 | 318.0 | 319.8 |
| Generation (s) | 8.508 | 8.303 | 7.552 | 10.394 | 8.430 | 8.277 |
| Retrieval (s) | 0.0000 | 0.0000 | 0.0130 | 0.0470 | 0.0543 | 0.0509 |
| Query embedding (s) | N/A | 0.0000 | 0.0000 | 0.0027 | 0.0025 | 0.0022 |
| Reranking (s) | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.1257 |
| Generation API cost ($) | 0.142200 | 0.460017 | 0.208965 | 0.214673 | 0.219264 | 0.214375 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### DeepSeek: A-F

| Metric | A: Zero-shot | B: Fixed few-shot | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | 97.2 | 98.0 | 97.6 | 97.8 | 98.4 | **98.6** |
| Action valid-only | 0.8517 | 0.8750 | 0.8841 | 0.8860 | 0.8885 | **0.8900** |
| Flow valid-only | 0.6101 | 0.6385 | 0.6524 | 0.6540 | 0.6572 | **0.6604** |
| Action overall | 0.8279 | 0.8575 | 0.8629 | 0.8665 | 0.8742 | **0.8776** |
| Flow overall | 0.5930 | 0.6258 | 0.6367 | 0.6396 | 0.6467 | **0.6511** |
| Input tokens | 1,499.7 | 2,582.7 | 2,415.3 | 2,527.5 | 2,602.4 | 2,545.2 |
| Output tokens | 319.6 | 286.9 | 308.8 | 308.8 | 309.1 | 309.1 |
| Generation (s) | 2.054 | 1.667 | 2.499 | 2.210 | 2.225 | 2.244 |
| Retrieval (s) | 0.0000 | 0.0000 | 0.0191 | 0.0500 | 0.0485 | 0.0484 |
| Query embedding (s) | N/A | N/A | 0.0000 | 0.6879 | 0.0019 | 0.0016 |
| Reranking (s) | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.1430 |
| Generation API cost ($) | 0.087359 | 0.083190 | 0.099037 | 0.100369 | 0.097673 | 0.098137 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### Nemotron: A-F

| Metric | A: Zero-shot | B: Fixed few-shot | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | 77.0 | 79.0 | 90.2 | 89.4 | **91.2** | 89.0 |
| Action valid-only | 0.8375 | 0.8803 | 0.8861 | 0.8852 | 0.8875 | **0.8892** |
| Flow valid-only | 0.6022 | 0.6320 | 0.7162 | 0.7146 | 0.7167 | **0.7305** |
| Action overall | 0.6448 | 0.6954 | 0.7993 | 0.7914 | **0.8094** | 0.7914 |
| Flow overall | 0.4637 | 0.4993 | 0.6460 | 0.6388 | **0.6537** | 0.6502 |
| Input tokens | 1,521.6 | 2,601.6 | 2,443.0 | 2,556.9 | 2,633.4 | 2,573.9 |
| Output tokens | 288.1 | 269.4 | 280.8 | 280.8 | 280.5 | 278.0 |
| Generation (s) | 2.352 | 2.191 | 2.269 | 2.238 | 2.342 | 2.321 |
| Retrieval (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Query embedding (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Reranking (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Generation API cost ($) | 0.186153 | 0.262465 | 0.253415 | 0.261977 | 0.267639 | 0.262531 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### Qwen: A-F

| Metric | A: Zero-shot | B: Fixed few-shot | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | 91.6 | 69.0 | 91.6 | **92.2** | 91.6 | 91.0 |
| Action valid-only | 0.8282 | 0.8575 | 0.8740 | 0.8756 | 0.8798 | **0.8836** |
| Flow valid-only | 0.5214 | 0.6082 | 0.7142 | 0.7049 | 0.7261 | **0.7407** |
| Action overall | 0.7586 | 0.5917 | 0.8006 | **0.8073** | 0.8059 | 0.8041 |
| Flow overall | 0.4776 | 0.4197 | 0.6542 | 0.6499 | 0.6651 | **0.6740** |
| Input tokens | 1,469.8 | 2,526.8 | 2,357.9 | 2,469.0 | 2,543.0 | 2,485.6 |
| Output tokens | 312.4 | 281.4 | 269.9 | 269.3 | 267.2 | 262.7 |
| Generation (s) | 14.320 | 16.985 | 14.417 | 14.061 | 10.991 | 9.711 |
| Retrieval (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Query embedding (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Reranking (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Generation API cost ($) | 0.113006 | 0.155916 | 0.146590 | 0.151499 | 0.154520 | 0.151262 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### Gemma 3 12B: A-F

| Metric | A: Zero-shot | B: Fixed few-shot | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | **82.8** | 71.6 | 82.0 | 79.6 | 80.4 | 79.6 |
| Action valid-only | 0.8145 | 0.8403 | 0.8599 | 0.8600 | 0.8661 | **0.8701** |
| Flow valid-only | 0.5557 | 0.5929 | 0.6895 | 0.6992 | 0.7043 | **0.7265** |
| Action overall | 0.6744 | 0.6017 | **0.7051** | 0.6846 | 0.6963 | 0.6926 |
| Flow overall | 0.4601 | 0.4245 | 0.5654 | 0.5565 | 0.5662 | **0.5783** |
| Input tokens | 1,579.5 | 2,754.5 | 2,552.9 | 2,672.0 | 2,749.5 | 2,685.9 |
| Output tokens | 321.9 | 288.2 | 299.0 | 297.5 | 298.4 | 296.3 |
| Generation (s) | 13.064 | 12.253 | 13.710 | 15.050 | 14.896 | 14.399 |
| Retrieval (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Query embedding (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Reranking (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Generation API cost ($) | 0.074767 | 0.103313 | 0.108803 | 0.124415 | 0.131933 | 0.123959 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### Ministral 3 14B: A-F

| Metric | A: Zero-shot | B: Fixed few-shot | C: Dense RAG (MiniLM) | D: Dense RAG (OpenAI) | E: Hybrid RAG | F: Hybrid RAG + reranking |
|---|---|---|---|---|---|---|
| Validity (%) | 87.0 | 79.6 | 88.8 | **91.4** | 90.2 | 88.2 |
| Action valid-only | 0.8289 | 0.8350 | 0.8716 | 0.8732 | 0.8731 | **0.8798** |
| Flow valid-only | 0.5787 | 0.6084 | 0.6350 | 0.6392 | 0.6354 | **0.6434** |
| Action overall | 0.7212 | 0.6646 | 0.7740 | **0.7981** | 0.7875 | 0.7760 |
| Flow overall | 0.5034 | 0.4843 | 0.5639 | **0.5842** | 0.5732 | 0.5675 |
| Input tokens | 1,510.6 | 2,590.6 | 2,432.0 | 2,545.9 | 2,622.4 | 2,562.9 |
| Output tokens | 300.8 | 284.5 | 294.7 | 295.1 | 296.7 | 295.2 |
| Generation (s) | 4.915 | 4.835 | 5.258 | 6.960 | 8.344 | 8.488 |
| Retrieval (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Query embedding (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Reranking (s) | N/A | N/A | N/A | N/A | N/A | N/A |
| Generation API cost ($) | 0.061371 | 0.081661 | 0.153190 | 0.167373 | 0.179532 | 0.164025 |
| Token-limit outputs | 0 | 0 | 0 | 0 | 0 | 0 |
| Unresolved timeouts | 0 | 0 | 0 | 0 | 0 | 0 |

### 9.1 Numerical changes and timing consistency

Absolute score differences are preferred to "percentage improvement in correctness".
Validity differences are percentage points. Relative Flow change below is explicitly the
ratio of two numeric metric means, not a fraction of workflows repaired.
Gemma 4 B deltas use the corrected outputs, consistently with all comparison tables.

| Model | Comparison | Validity delta (pp) | Action delta | Flow delta | Relative Flow metric change (%) |
|---|---|---|---|---|---|
| Gemma 4 | A->B | 1.0 | 0.0262 | 0.0298 | 5.1 |
| Gemma 4 | B->C | 0.0 | 0.0197 | 0.0137 | 2.2 |
| Gemma 4 | C->D | 0.2 | -0.0007 | 0.0026 | 0.4 |
| Gemma 4 | D->E | 0.0 | 0.0031 | 0.0022 | 0.3 |
| Gemma 4 | E->F | -1.2 | -0.0080 | -0.0026 | -0.4 |
| Gemma 4 | A->F | 0.0 | 0.0403 | 0.0457 | 7.8 |
| Gemma 4 | B->F | -1.0 | 0.0141 | 0.0159 | 2.6 |
| DeepSeek | A->B | 0.8 | 0.0297 | 0.0327 | 5.5 |
| DeepSeek | B->C | -0.4 | 0.0054 | 0.0109 | 1.7 |
| DeepSeek | C->D | 0.2 | 0.0036 | 0.0029 | 0.5 |
| DeepSeek | D->E | 0.6 | 0.0078 | 0.0070 | 1.1 |
| DeepSeek | E->F | 0.2 | 0.0033 | 0.0045 | 0.7 |
| DeepSeek | A->F | 1.4 | 0.0497 | 0.0581 | 9.8 |
| DeepSeek | B->F | 0.6 | 0.0200 | 0.0254 | 4.1 |
| Nemotron | A->B | 2.0 | 0.0506 | 0.0356 | 7.7 |
| Nemotron | B->C | 11.2 | 0.1039 | 0.1467 | 29.4 |
| Nemotron | C->D | -0.8 | -0.0079 | -0.0072 | -1.1 |
| Nemotron | D->E | 1.8 | 0.0180 | 0.0149 | 2.3 |
| Nemotron | E->F | -2.2 | -0.0180 | -0.0035 | -0.5 |
| Nemotron | A->F | 12.0 | 0.1466 | 0.1865 | 40.2 |
| Nemotron | B->F | 10.0 | 0.0960 | 0.1508 | 30.2 |
| Qwen | A->B | -22.6 | -0.1669 | -0.0579 | -12.1 |
| Qwen | B->C | 22.6 | 0.2089 | 0.2345 | 55.9 |
| Qwen | C->D | 0.6 | 0.0068 | -0.0043 | -0.7 |
| Qwen | D->E | -0.6 | -0.0015 | 0.0152 | 2.3 |
| Qwen | E->F | -0.6 | -0.0018 | 0.0089 | 1.3 |
| Qwen | A->F | -0.6 | 0.0454 | 0.1964 | 41.1 |
| Qwen | B->F | 22.0 | 0.2124 | 0.2543 | 60.6 |
| Gemma 3 12B | A->B | -11.2 | -0.0727 | -0.0356 | -7.7 |
| Gemma 3 12B | B->C | 10.4 | 0.1034 | 0.1409 | 33.2 |
| Gemma 3 12B | C->D | -2.4 | -0.0205 | -0.0089 | -1.6 |
| Gemma 3 12B | D->E | 0.8 | 0.0118 | 0.0097 | 1.7 |
| Gemma 3 12B | E->F | -0.8 | -0.0037 | 0.0121 | 2.1 |
| Gemma 3 12B | A->F | -3.2 | 0.0183 | 0.1182 | 25.7 |
| Gemma 3 12B | B->F | 8.0 | 0.0910 | 0.1538 | 36.2 |
| Ministral 3 14B | A->B | -7.4 | -0.0565 | -0.0192 | -3.8 |
| Ministral 3 14B | B->C | 9.2 | 0.1094 | 0.0796 | 16.4 |
| Ministral 3 14B | C->D | 2.6 | 0.0241 | 0.0203 | 3.6 |
| Ministral 3 14B | D->E | -1.2 | -0.0106 | -0.0110 | -1.9 |
| Ministral 3 14B | E->F | -2.0 | -0.0116 | -0.0057 | -1.0 |
| Ministral 3 14B | A->F | 1.2 | 0.0548 | 0.0641 | 12.7 |
| Ministral 3 14B | B->F | 8.6 | 0.1113 | 0.0832 | 17.2 |

DeepSeek's larger dense query-embedding time reflects uncached query API calls;
Gemma reused that cache. Hybrid/F query embeddings are cache reads. Nemotron/Qwen's existing
reports label generation-only sums "end-to-end" after turning missing timing into zero.
This report preserves **unmeasured retrieval components as N/A** and labels that subtotal
generation-only; it is not online end-to-end retrieval latency. The report also does not
force wall times to equal summed request latencies divided by concurrency.

Gemma 4 B uses the corrected higher-budget outputs throughout. Original outcomes remain
in Section 12.2; recorded costs include both original and retry requests. Tokens and
generation latency describe the final outputs, not cumulative retry effort. Selective
recovery does not establish equal-budget superiority.

![RAG progression](report_support/assets/rag_flow_progression.svg)

*Figure 3. Overall Flow progression; bars are means, not significance tests.*

## 10. Paired statistical analysis

The existing analysis computes right-minus-left per-workflow differences, then a percentile
paired bootstrap of the mean with **10,000 draws, seed 42**, keeping cases paired.
95% intervals excluding zero support a directional difference under this resampling model,
not causality or universal generalization. McNemar uses the exact two-sided binomial test
on discordant valid/invalid pairs. All tests are **exploratory, unadjusted** for multiple
comparisons. Choosing the highest-Flow advanced method on the same test set is post hoc.

| Model | Pair | Action mean delta | Action 95% CI | Flow mean delta | Flow 95% CI | CI includes zero? |
|---|---|---|---|---|---|---|
| Gemma 4 | B->C | 0.0197 | [0.0094, 0.0304] | 0.0137 | [0.0040, 0.0237] | Action: no; Flow: no |
| Gemma 4 | C->D | -0.0007 | [-0.0108, 0.0090] | 0.0026 | [-0.0055, 0.0107] | Action: yes; Flow: yes |
| Gemma 4 | D->E | 0.0031 | [-0.0059, 0.0123] | 0.0022 | [-0.0041, 0.0086] | Action: yes; Flow: yes |
| Gemma 4 | E->F | -0.0080 | [-0.0191, 0.0024] | -0.0026 | [-0.0099, 0.0043] | Action: yes; Flow: yes |
| Gemma 4 | B->F | 0.0141 | [0.0013, 0.0262] | 0.0159 | [0.0064, 0.0257] | Action: no; Flow: no |
| Gemma 4 | B->E | 0.0221 | [0.0127, 0.0319] | 0.0185 | [0.0100, 0.0276] | Action: no; Flow: no |
| DeepSeek | B->C | 0.0054 | [-0.0073, 0.0181] | 0.0109 | [0.0002, 0.0217] | Action: yes; Flow: no |
| DeepSeek | C->D | 0.0036 | [-0.0109, 0.0180] | 0.0029 | [-0.0085, 0.0143] | Action: yes; Flow: yes |
| DeepSeek | D->E | 0.0078 | [-0.0051, 0.0207] | 0.0070 | [-0.0030, 0.0173] | Action: yes; Flow: yes |
| DeepSeek | E->F | 0.0033 | [-0.0074, 0.0144] | 0.0045 | [-0.0046, 0.0138] | Action: yes; Flow: yes |
| DeepSeek | B->F | 0.0200 | [0.0079, 0.0326] | 0.0254 | [0.0149, 0.0365] | Action: no; Flow: no |
| Nemotron | B->C | 0.1039 | [0.0689, 0.1391] | 0.1467 | [0.1188, 0.1744] | Action: no; Flow: no |
| Nemotron | C->D | -0.0079 | [-0.0335, 0.0178] | -0.0072 | [-0.0276, 0.0135] | Action: yes; Flow: yes |
| Nemotron | D->E | 0.0180 | [-0.0071, 0.0435] | 0.0149 | [-0.0054, 0.0347] | Action: yes; Flow: yes |
| Nemotron | E->F | -0.0180 | [-0.0439, 0.0066] | -0.0035 | [-0.0258, 0.0184] | Action: yes; Flow: yes |
| Nemotron | B->F | 0.0960 | [0.0582, 0.1326] | 0.1508 | [0.1216, 0.1806] | Action: no; Flow: no |
| Nemotron | B->E | 0.1140 | [0.0789, 0.1500] | 0.1543 | [0.1258, 0.1834] | Action: no; Flow: no |
| Qwen | B->C | 0.2089 | [0.1735, 0.2451] | 0.2345 | [0.2064, 0.2627] | Action: no; Flow: no |
| Qwen | C->D | 0.0068 | [-0.0146, 0.0285] | -0.0043 | [-0.0220, 0.0134] | Action: yes; Flow: yes |
| Qwen | D->E | -0.0015 | [-0.0244, 0.0211] | 0.0152 | [-0.0043, 0.0349] | Action: yes; Flow: yes |
| Qwen | E->F | -0.0018 | [-0.0237, 0.0200] | 0.0089 | [-0.0123, 0.0295] | Action: yes; Flow: yes |
| Qwen | B->F | 0.2124 | [0.1753, 0.2499] | 0.2543 | [0.2227, 0.2856] | Action: no; Flow: no |
| Gemma 3 12B | B->C | 0.1034 | [0.0617, 0.1460] | 0.1409 | [0.1080, 0.1733] | Action: no; Flow: no |
| Gemma 3 12B | C->D | -0.0205 | [-0.0501, 0.0086] | -0.0089 | [-0.0329, 0.0145] | Action: yes; Flow: yes |
| Gemma 3 12B | D->E | 0.0118 | [-0.0162, 0.0405] | 0.0097 | [-0.0141, 0.0339] | Action: yes; Flow: yes |
| Gemma 3 12B | E->F | -0.0037 | [-0.0328, 0.0248] | 0.0121 | [-0.0114, 0.0363] | Action: yes; Flow: yes |
| Gemma 3 12B | B->F | 0.0910 | [0.0464, 0.1359] | 0.1538 | [0.1194, 0.1884] | Action: no; Flow: no |
| Ministral 3 14B | B->C | 0.1094 | [0.0744, 0.1443] | 0.0796 | [0.0527, 0.1068] | Action: no; Flow: no |
| Ministral 3 14B | C->D | 0.0241 | [-0.0030, 0.0513] | 0.0203 | [0.0003, 0.0401] | Action: yes; Flow: no |
| Ministral 3 14B | D->E | -0.0106 | [-0.0354, 0.0149] | -0.0110 | [-0.0296, 0.0073] | Action: yes; Flow: yes |
| Ministral 3 14B | E->F | -0.0116 | [-0.0416, 0.0181] | -0.0057 | [-0.0280, 0.0165] | Action: yes; Flow: yes |
| Ministral 3 14B | B->F | 0.1113 | [0.0752, 0.1466] | 0.0832 | [0.0557, 0.1109] | Action: no; Flow: no |
| Ministral 3 14B | B->D | 0.1335 | [0.0990, 0.1678] | 0.0999 | [0.0743, 0.1253] | Action: no; Flow: no |

| Model | Pair | Left valid/right invalid | Left invalid/right valid | Exact McNemar p |
|---|---|---|---|---|
| Gemma 4 | B->C | 4 | 4 | 1 |
| Gemma 4 | C->D | 4 | 5 | 1 |
| Gemma 4 | D->E | 3 | 3 | 1 |
| Gemma 4 | E->F | 7 | 1 | 0.0703125 |
| Gemma 4 | B->F | 8 | 3 | 0.226562 |
| Gemma 4 | B->E | 2 | 3 | 1 |
| DeepSeek | B->C | 7 | 5 | 0.774414 |
| DeepSeek | C->D | 8 | 9 | 1 |
| DeepSeek | D->E | 5 | 8 | 0.581055 |
| DeepSeek | E->F | 4 | 5 | 1 |
| DeepSeek | B->F | 4 | 7 | 0.548828 |
| Nemotron | B->C | 30 | 86 | 1.91827e-07 |
| Nemotron | C->D | 30 | 26 | 0.68888 |
| Nemotron | D->E | 22 | 31 | 0.271679 |
| Nemotron | E->F | 33 | 22 | 0.177001 |
| Nemotron | B->F | 38 | 88 | 9.84804e-06 |
| Nemotron | B->E | 30 | 91 | 2.49573e-08 |
| Qwen | B->C | 14 | 127 | 5.81532e-24 |
| Qwen | C->D | 18 | 21 | 0.749259 |
| Qwen | D->E | 22 | 19 | 0.755229 |
| Qwen | E->F | 22 | 19 | 0.755229 |
| Qwen | B->F | 19 | 129 | 2.76848e-21 |
| Gemma 3 12B | B->C | 54 | 106 | 4.79954e-05 |
| Gemma 3 12B | C->D | 40 | 28 | 0.18181 |
| Gemma 3 12B | D->E | 30 | 34 | 0.707981 |
| Gemma 3 12B | E->F | 36 | 32 | 0.716301 |
| Gemma 3 12B | B->F | 67 | 107 | 0.00299994 |
| Ministral 3 14B | B->C | 36 | 82 | 2.75838e-05 |
| Ministral 3 14B | C->D | 25 | 38 | 0.129918 |
| Ministral 3 14B | D->E | 29 | 23 | 0.488456 |
| Ministral 3 14B | E->F | 43 | 33 | 0.301872 |
| Ministral 3 14B | B->F | 38 | 81 | 0.000100579 |
| Ministral 3 14B | B->D | 27 | 86 | 2.34061e-08 |

Most **incremental advanced retrieval comparisons C->D, D->E, E->F include zero**.
The tables above identify individual exceptions; they do not establish a consistent advantage
for stronger embeddings, hybrid fusion or reranking across all models.
Nemotron/Qwen/Gemma 3 12B B->C changes are much larger and their reported intervals exclude zero;
the poor fixed demonstrations remain a plausible model-specific explanation, not an isolated
causal proof. DeepSeek B->C Flow barely excludes zero; multiplicity makes this marginal.
DeepSeek B->F intervals exclude zero, but F was also selected post hoc as its strongest
advanced method. Gemma 4 B comparisons use the corrected 500-workflow set, with no unresolved
validity outcomes. Its selectively increased output budget remains a comparison limitation.

## 11. Performance by reference structure

Definitions and denominators are identical for all models. Delta columns subtract the
**fixed few-shot B** for that model. Strata overlap. The 14 combined and
11 nested cases are particularly small; point differences there should not be interpreted
as reliable subgroup effects. A join-presence stratum is not a complete semantic
synchronization classification.

### Gemma 4: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | **100.0** | 0.7621 | 0.5745 | 0.7621 | 0.5745 | -0.0035 | -0.0223 |
| decisions | B | 129 | 98.4 | 0.7777 | 0.6061 | 0.7656 | 0.5967 | 0.0000 | 0.0000 |
| decisions | C | 129 | 97.7 | **0.8102** | **0.6280** | 0.7913 | 0.6134 | 0.0257 | 0.0167 |
| decisions | D | 129 | 99.2 | 0.8043 | 0.6244 | **0.7981** | 0.6196 | 0.0325 | 0.0228 |
| decisions | E | 129 | 99.2 | 0.8035 | 0.6252 | 0.7973 | **0.6203** | 0.0317 | 0.0236 |
| decisions | F | 129 | 97.7 | 0.8092 | 0.6262 | 0.7904 | 0.6116 | 0.0248 | 0.0149 |
| decisions_and_parallelism | A | 14 | **100.0** | 0.7848 | 0.6305 | 0.7848 | 0.6305 | -0.0445 | -0.0536 |
| decisions_and_parallelism | B | 14 | **100.0** | 0.8293 | 0.6842 | 0.8293 | 0.6842 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | **100.0** | 0.8048 | 0.6639 | 0.8048 | 0.6639 | -0.0245 | -0.0203 |
| decisions_and_parallelism | D | 14 | 92.9 | 0.8126 | 0.6817 | 0.7546 | 0.6330 | -0.0747 | -0.0511 |
| decisions_and_parallelism | E | 14 | **100.0** | **0.8389** | **0.6998** | **0.8389** | **0.6998** | 0.0096 | 0.0157 |
| decisions_and_parallelism | F | 14 | **100.0** | 0.8150 | 0.6692 | 0.8150 | 0.6692 | -0.0143 | -0.0150 |
| nested_control_flow | A | 11 | **100.0** | 0.8202 | 0.6394 | 0.8202 | 0.6394 | -0.0167 | -0.0117 |
| nested_control_flow | B | 11 | **100.0** | 0.8369 | 0.6511 | 0.8369 | 0.6511 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | **100.0** | 0.8394 | 0.6746 | **0.8394** | 0.6746 | 0.0025 | 0.0235 |
| nested_control_flow | D | 11 | 90.9 | **0.8450** | **0.6962** | 0.7682 | 0.6329 | -0.0686 | -0.0182 |
| nested_control_flow | E | 11 | **100.0** | 0.8253 | 0.6836 | 0.8253 | **0.6836** | -0.0116 | 0.0325 |
| nested_control_flow | F | 11 | **100.0** | 0.8339 | 0.6759 | 0.8339 | 0.6759 | -0.0029 | 0.0248 |
| parallel | A | 65 | 98.5 | 0.8205 | 0.7131 | 0.8079 | 0.7021 | -0.0267 | -0.0322 |
| parallel | B | 65 | 98.5 | 0.8476 | 0.7458 | 0.8346 | 0.7343 | 0.0000 | 0.0000 |
| parallel | C | 65 | **100.0** | 0.8629 | 0.7495 | 0.8629 | 0.7495 | 0.0283 | 0.0152 |
| parallel | D | 65 | 96.9 | 0.8687 | 0.7561 | 0.8419 | 0.7329 | 0.0074 | -0.0014 |
| parallel | E | 65 | 98.5 | **0.8765** | **0.7640** | **0.8630** | **0.7522** | 0.0284 | 0.0179 |
| parallel | F | 65 | 98.5 | 0.8706 | 0.7606 | 0.8572 | 0.7489 | 0.0226 | 0.0146 |
| sequential | A | 278 | 96.8 | 0.8692 | 0.6491 | 0.8411 | 0.6281 | -0.0401 | -0.0384 |
| sequential | B | 278 | 99.3 | 0.8876 | 0.6713 | 0.8812 | 0.6665 | 0.0000 | 0.0000 |
| sequential | C | 278 | 99.3 | 0.9001 | 0.6822 | 0.8937 | 0.6773 | 0.0125 | 0.0108 |
| sequential | D | 278 | **99.6** | 0.8991 | 0.6850 | 0.8959 | 0.6825 | 0.0147 | 0.0160 |
| sequential | E | 278 | **99.6** | 0.9045 | 0.6876 | **0.9013** | 0.6852 | 0.0201 | 0.0187 |
| sequential | F | 278 | 99.3 | **0.9066** | **0.6908** | 0.9001 | **0.6859** | 0.0189 | 0.0194 |
| synchronization | A | 98 | 99.0 | 0.8599 | 0.5113 | 0.8512 | 0.5060 | -0.0168 | -0.0168 |
| synchronization | B | 98 | 99.0 | 0.8769 | 0.5282 | 0.8679 | 0.5228 | 0.0000 | 0.0000 |
| synchronization | C | 98 | **100.0** | 0.8982 | 0.5383 | **0.8982** | **0.5383** | 0.0303 | 0.0155 |
| synchronization | D | 98 | 98.0 | 0.8988 | 0.5413 | 0.8805 | 0.5302 | 0.0126 | 0.0074 |
| synchronization | E | 98 | 98.0 | **0.9033** | 0.5455 | 0.8849 | 0.5344 | 0.0170 | 0.0116 |
| synchronization | F | 98 | 94.9 | 0.9001 | **0.5577** | 0.8541 | 0.5292 | -0.0138 | 0.0064 |

### DeepSeek: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | 90.7 | 0.7776 | 0.6077 | 0.7053 | 0.5511 | -0.0614 | -0.0486 |
| decisions | B | 129 | 94.6 | 0.8107 | 0.6342 | 0.7667 | 0.5998 | 0.0000 | 0.0000 |
| decisions | C | 129 | 95.3 | 0.8213 | **0.6620** | 0.7831 | 0.6313 | 0.0164 | 0.0315 |
| decisions | D | 129 | 96.9 | 0.8223 | 0.6571 | 0.7968 | 0.6367 | 0.0301 | 0.0369 |
| decisions | E | 129 | **97.7** | 0.8244 | 0.6559 | **0.8052** | 0.6407 | 0.0385 | 0.0409 |
| decisions | F | 129 | 96.9 | **0.8248** | **0.6620** | 0.7992 | **0.6415** | 0.0325 | 0.0417 |
| decisions_and_parallelism | A | 14 | 85.7 | 0.7755 | 0.6731 | 0.6647 | 0.5769 | 0.0177 | 0.0180 |
| decisions_and_parallelism | B | 14 | 78.6 | 0.8235 | 0.7113 | 0.6470 | 0.5589 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | 85.7 | 0.8204 | 0.7041 | 0.7032 | 0.6035 | 0.0562 | 0.0446 |
| decisions_and_parallelism | D | 14 | **92.9** | 0.8518 | 0.7065 | **0.7909** | 0.6560 | 0.1439 | 0.0971 |
| decisions_and_parallelism | E | 14 | **92.9** | 0.8445 | **0.7267** | 0.7841 | **0.6748** | 0.1371 | 0.1159 |
| decisions_and_parallelism | F | 14 | 85.7 | **0.8519** | 0.7255 | 0.7302 | 0.6218 | 0.0832 | 0.0630 |
| nested_control_flow | A | 11 | 81.8 | 0.8009 | 0.6821 | 0.6553 | 0.5580 | -0.0986 | -0.0190 |
| nested_control_flow | B | 11 | 90.9 | 0.8293 | 0.6348 | 0.7539 | 0.5771 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | **100.0** | 0.8300 | 0.6780 | 0.8300 | 0.6780 | 0.0761 | 0.1009 |
| nested_control_flow | D | 11 | **100.0** | 0.8512 | 0.6845 | 0.8512 | 0.6845 | 0.0973 | 0.1075 |
| nested_control_flow | E | 11 | **100.0** | 0.8541 | 0.7001 | **0.8541** | **0.7001** | 0.1002 | 0.1230 |
| nested_control_flow | F | 11 | 90.9 | **0.8576** | **0.7003** | 0.7796 | 0.6366 | 0.0257 | 0.0595 |
| parallel | A | 65 | **95.4** | 0.8383 | 0.7387 | 0.7996 | 0.7046 | -0.0173 | -0.0151 |
| parallel | B | 65 | 93.8 | 0.8705 | 0.7669 | 0.8170 | 0.7197 | 0.0000 | 0.0000 |
| parallel | C | 65 | **95.4** | 0.8752 | 0.7710 | 0.8349 | 0.7354 | 0.0179 | 0.0157 |
| parallel | D | 65 | **95.4** | 0.8857 | 0.7747 | **0.8448** | 0.7389 | 0.0278 | 0.0192 |
| parallel | E | 65 | **95.4** | 0.8835 | 0.7843 | 0.8428 | **0.7481** | 0.0258 | 0.0284 |
| parallel | F | 65 | 93.8 | **0.8916** | **0.7910** | 0.8367 | 0.7423 | 0.0198 | 0.0226 |
| sequential | A | 278 | **99.6** | 0.8694 | 0.6456 | 0.8663 | 0.6433 | -0.0200 | -0.0320 |
| sequential | B | 278 | 99.3 | 0.8927 | 0.6801 | 0.8862 | 0.6752 | 0.0000 | 0.0000 |
| sequential | C | 278 | 98.6 | 0.9024 | 0.6895 | 0.8894 | 0.6796 | 0.0032 | 0.0044 |
| sequential | D | 278 | 98.6 | 0.9045 | 0.6936 | 0.8915 | 0.6836 | 0.0053 | 0.0083 |
| sequential | E | 278 | 99.3 | 0.9078 | 0.6980 | 0.9013 | 0.6930 | 0.0150 | 0.0177 |
| sequential | F | 278 | **99.6** | **0.9089** | **0.7014** | **0.9057** | **0.6989** | 0.0194 | 0.0237 |
| synchronization | A | 98 | **99.0** | 0.8850 | 0.5248 | 0.8760 | 0.5195 | -0.0156 | -0.0161 |
| synchronization | B | 98 | **99.0** | 0.9008 | 0.5411 | 0.8916 | 0.5356 | 0.0000 | 0.0000 |
| synchronization | C | 98 | 98.0 | 0.9051 | 0.5486 | 0.8866 | 0.5374 | -0.0050 | 0.0018 |
| synchronization | D | 98 | 96.9 | 0.9129 | 0.5536 | 0.8850 | 0.5366 | -0.0066 | 0.0010 |
| synchronization | E | 98 | 96.9 | 0.9119 | **0.5584** | 0.8839 | 0.5413 | -0.0077 | 0.0057 |
| synchronization | F | 98 | 98.0 | **0.9145** | 0.5542 | **0.8958** | **0.5429** | 0.0042 | 0.0073 |

### Nemotron: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | 62.8 | 0.7495 | 0.5698 | 0.4706 | 0.3578 | 0.2756 | 0.2098 |
| decisions | B | 129 | 24.8 | 0.7861 | 0.5966 | 0.1950 | 0.1480 | 0.0000 | 0.0000 |
| decisions | C | 129 | 84.5 | 0.8194 | 0.6605 | 0.6924 | 0.5581 | 0.4974 | 0.4101 |
| decisions | D | 129 | 82.9 | 0.8097 | 0.6436 | 0.6716 | 0.5339 | 0.4766 | 0.3859 |
| decisions | E | 129 | **88.4** | 0.8192 | 0.6540 | **0.7240** | **0.5780** | 0.5290 | 0.4300 |
| decisions | F | 129 | 84.5 | **0.8209** | **0.6669** | 0.6936 | 0.5635 | 0.4986 | 0.4155 |
| decisions_and_parallelism | A | 14 | **85.7** | 0.7866 | 0.5498 | 0.6742 | 0.4712 | 0.4037 | 0.3012 |
| decisions_and_parallelism | B | 14 | 35.7 | 0.7575 | 0.4760 | 0.2705 | 0.1700 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | **85.7** | 0.8287 | 0.6782 | **0.7103** | **0.5813** | 0.4398 | 0.4113 |
| decisions_and_parallelism | D | 14 | 78.6 | 0.8163 | 0.6591 | 0.6414 | 0.5179 | 0.3709 | 0.3479 |
| decisions_and_parallelism | E | 14 | **85.7** | 0.8223 | 0.6621 | 0.7049 | 0.5675 | 0.4343 | 0.3976 |
| decisions_and_parallelism | F | 14 | 50.0 | **0.8629** | **0.7355** | 0.4314 | 0.3677 | 0.1609 | 0.1978 |
| nested_control_flow | A | 11 | 81.8 | 0.7777 | 0.5727 | 0.6363 | 0.4686 | 0.2618 | 0.2519 |
| nested_control_flow | B | 11 | 45.5 | 0.8238 | 0.4768 | 0.3745 | 0.2167 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | **100.0** | 0.8362 | 0.6592 | 0.8362 | 0.6592 | 0.4618 | 0.4425 |
| nested_control_flow | D | 11 | 81.8 | 0.8108 | 0.6396 | 0.6634 | 0.5233 | 0.2889 | 0.3066 |
| nested_control_flow | E | 11 | **100.0** | 0.8402 | 0.6616 | **0.8402** | **0.6616** | 0.4657 | 0.4448 |
| nested_control_flow | F | 11 | 72.7 | **0.8795** | **0.6797** | 0.6396 | 0.4944 | 0.2652 | 0.2776 |
| parallel | A | 65 | 83.1 | 0.8280 | 0.6887 | 0.6879 | 0.5721 | -0.0305 | -0.0536 |
| parallel | B | 65 | 84.6 | 0.8490 | 0.7395 | 0.7184 | 0.6257 | 0.0000 | 0.0000 |
| parallel | C | 65 | 86.2 | 0.8837 | 0.7922 | 0.7614 | 0.6825 | 0.0429 | 0.0568 |
| parallel | D | 65 | 89.2 | 0.8796 | 0.7695 | 0.7849 | 0.6867 | 0.0665 | 0.0609 |
| parallel | E | 65 | **90.8** | 0.8956 | 0.7840 | **0.8130** | **0.7116** | 0.0945 | 0.0859 |
| parallel | F | 65 | 80.0 | **0.9037** | **0.8194** | 0.7230 | 0.6555 | 0.0046 | 0.0298 |
| sequential | A | 278 | 83.8 | 0.8544 | 0.6394 | 0.7161 | 0.5359 | -0.1480 | -0.1247 |
| sequential | B | 278 | **97.5** | 0.8864 | 0.6777 | 0.8641 | 0.6606 | 0.0000 | 0.0000 |
| sequential | C | 278 | 96.0 | 0.9043 | 0.7631 | **0.8685** | **0.7329** | 0.0045 | 0.0722 |
| sequential | D | 278 | 95.0 | **0.9075** | 0.7716 | 0.8618 | 0.7327 | -0.0023 | 0.0721 |
| sequential | E | 278 | 93.9 | 0.9046 | 0.7757 | 0.8493 | 0.7283 | -0.0148 | 0.0676 |
| sequential | F | 278 | 92.4 | 0.9071 | **0.7853** | 0.8386 | 0.7260 | -0.0255 | 0.0653 |
| synchronization | A | 98 | 75.5 | 0.8743 | 0.5328 | 0.6602 | 0.4023 | -0.1554 | -0.0643 |
| synchronization | B | 98 | **91.8** | 0.8881 | 0.5081 | **0.8156** | 0.4666 | 0.0000 | 0.0000 |
| synchronization | C | 98 | 82.7 | 0.9048 | 0.6376 | 0.7479 | 0.5270 | -0.0678 | 0.0604 |
| synchronization | D | 98 | 80.6 | 0.9045 | 0.6287 | 0.7291 | 0.5068 | -0.0865 | 0.0402 |
| synchronization | E | 98 | 86.7 | 0.9164 | 0.6326 | 0.7948 | 0.5487 | -0.0208 | 0.0821 |
| synchronization | F | 98 | 85.7 | **0.9185** | **0.6474** | 0.7873 | **0.5549** | -0.0284 | 0.0883 |

### Qwen: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | 82.2 | 0.7241 | 0.4609 | 0.5950 | 0.3787 | 0.5290 | 0.3420 |
| decisions | B | 129 | 9.3 | 0.7100 | 0.3942 | 0.0661 | 0.0367 | 0.0000 | 0.0000 |
| decisions | C | 129 | 83.7 | 0.7977 | 0.6289 | 0.6679 | **0.5265** | 0.6018 | 0.4899 |
| decisions | D | 129 | **86.0** | 0.7998 | 0.6012 | **0.6882** | 0.5173 | 0.6221 | 0.4806 |
| decisions | E | 129 | 83.7 | 0.8051 | 0.6225 | 0.6740 | 0.5212 | 0.6080 | 0.4845 |
| decisions | F | 129 | 82.9 | **0.8087** | **0.6306** | 0.6708 | 0.5230 | 0.6047 | 0.4863 |
| decisions_and_parallelism | A | 14 | 57.1 | 0.7324 | 0.6869 | 0.4185 | 0.3925 | 0.3567 | 0.3427 |
| decisions_and_parallelism | B | 14 | 7.1 | **0.8661** | 0.6971 | 0.0619 | 0.0498 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | **64.3** | 0.7668 | 0.6291 | 0.4929 | **0.4044** | 0.4311 | 0.3547 |
| decisions_and_parallelism | D | 14 | **64.3** | 0.7752 | 0.6196 | **0.4983** | 0.3983 | 0.4365 | 0.3485 |
| decisions_and_parallelism | E | 14 | 57.1 | 0.7858 | 0.6350 | 0.4491 | 0.3629 | 0.3872 | 0.3131 |
| decisions_and_parallelism | F | 14 | 28.6 | 0.8204 | **0.7059** | 0.2344 | 0.2017 | 0.1725 | 0.1519 |
| nested_control_flow | A | 11 | **81.8** | 0.7634 | 0.6196 | 0.6246 | 0.5070 | 0.4731 | 0.4068 |
| nested_control_flow | B | 11 | 18.2 | 0.8331 | 0.5508 | 0.1515 | 0.1001 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | **81.8** | 0.8148 | **0.6852** | **0.6667** | **0.5606** | 0.5152 | 0.4605 |
| nested_control_flow | D | 11 | **81.8** | 0.7953 | 0.6437 | 0.6507 | 0.5266 | 0.4992 | 0.4265 |
| nested_control_flow | E | 11 | **81.8** | 0.8091 | 0.6296 | 0.6620 | 0.5151 | 0.5105 | 0.4150 |
| nested_control_flow | F | 11 | 54.5 | **0.8456** | 0.6494 | 0.4612 | 0.3542 | 0.3098 | 0.2541 |
| parallel | A | 65 | 86.2 | 0.8195 | 0.6122 | 0.7060 | 0.5274 | 0.1123 | 0.0010 |
| parallel | B | 65 | 72.3 | 0.8211 | 0.7281 | 0.5937 | 0.5264 | 0.0000 | 0.0000 |
| parallel | C | 65 | 87.7 | 0.8712 | 0.7641 | 0.7640 | 0.6700 | 0.1702 | 0.1436 |
| parallel | D | 65 | 83.1 | 0.8785 | 0.7680 | 0.7298 | 0.6381 | 0.1361 | 0.1116 |
| parallel | E | 65 | **89.2** | 0.8871 | 0.7650 | **0.7916** | **0.6826** | 0.1978 | 0.1562 |
| parallel | F | 65 | 76.9 | **0.8975** | **0.8020** | 0.6904 | 0.6169 | 0.0967 | 0.0905 |
| sequential | A | 278 | 96.4 | 0.8554 | 0.5777 | 0.8246 | 0.5570 | 0.0467 | -0.0353 |
| sequential | B | 278 | 90.3 | 0.8616 | 0.6559 | 0.7779 | 0.5922 | 0.0000 | 0.0000 |
| sequential | C | 278 | **96.8** | 0.8943 | 0.7664 | 0.8654 | 0.7416 | 0.0874 | 0.1493 |
| sequential | D | 278 | **96.8** | 0.8946 | 0.7648 | **0.8657** | 0.7400 | 0.0877 | 0.1478 |
| sequential | E | 278 | 95.0 | 0.8989 | 0.7818 | 0.8536 | 0.7424 | 0.0757 | 0.1502 |
| sequential | F | 278 | 94.6 | **0.9028** | **0.7899** | 0.8541 | **0.7472** | 0.0761 | 0.1550 |
| synchronization | A | 98 | **89.8** | 0.8623 | 0.4434 | 0.7743 | 0.3982 | 0.0661 | -0.0078 |
| synchronization | B | 98 | 81.6 | 0.8675 | 0.4973 | 0.7081 | 0.4060 | 0.0000 | 0.0000 |
| synchronization | C | 98 | 85.7 | 0.8967 | 0.6631 | 0.7686 | 0.5684 | 0.0604 | 0.1624 |
| synchronization | D | 98 | 85.7 | 0.9066 | 0.6564 | 0.7771 | 0.5627 | 0.0689 | 0.1567 |
| synchronization | E | 98 | **89.8** | 0.9071 | 0.6921 | **0.8145** | 0.6215 | 0.1064 | 0.2155 |
| synchronization | F | 98 | 86.7 | **0.9137** | **0.7325** | 0.7925 | **0.6353** | 0.0843 | 0.2294 |

### Gemma 3 12B: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | 69.8 | 0.7009 | 0.4839 | 0.4890 | 0.3376 | 0.1548 | 0.0912 |
| decisions | B | 129 | 45.7 | 0.7307 | 0.5388 | 0.3342 | 0.2464 | 0.0000 | 0.0000 |
| decisions | C | 129 | 79.1 | 0.7901 | 0.5961 | 0.6247 | 0.4713 | 0.2905 | 0.2249 |
| decisions | D | 129 | 77.5 | 0.7972 | 0.6134 | 0.6180 | 0.4755 | 0.2838 | 0.2291 |
| decisions | E | 129 | **79.8** | 0.7983 | 0.6031 | **0.6374** | 0.4815 | 0.3032 | 0.2351 |
| decisions | F | 129 | 79.1 | **0.7993** | **0.6159** | 0.6320 | **0.4870** | 0.2978 | 0.2405 |
| decisions_and_parallelism | A | 14 | 64.3 | 0.6704 | 0.5730 | 0.4310 | 0.3684 | 0.2769 | 0.2412 |
| decisions_and_parallelism | B | 14 | 21.4 | 0.7189 | 0.5934 | 0.1540 | 0.1271 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | 50.0 | 0.7918 | 0.6353 | 0.3959 | 0.3177 | 0.2418 | 0.1905 |
| decisions_and_parallelism | D | 14 | **71.4** | **0.8315** | **0.7096** | **0.5940** | **0.5069** | 0.4399 | 0.3797 |
| decisions_and_parallelism | E | 14 | 64.3 | 0.8035 | 0.6276 | 0.5165 | 0.4035 | 0.3625 | 0.2763 |
| decisions_and_parallelism | F | 14 | 57.1 | 0.7849 | 0.6088 | 0.4485 | 0.3479 | 0.2945 | 0.2208 |
| nested_control_flow | A | 11 | 63.6 | 0.7025 | 0.6062 | 0.4471 | 0.3858 | 0.1311 | 0.1581 |
| nested_control_flow | B | 11 | 45.5 | 0.6951 | 0.5008 | 0.3160 | 0.2276 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | 72.7 | 0.8303 | 0.6525 | 0.6039 | 0.4745 | 0.2879 | 0.2469 |
| nested_control_flow | D | 11 | **90.9** | 0.8311 | **0.6591** | 0.7556 | **0.5992** | 0.4396 | 0.3716 |
| nested_control_flow | E | 11 | **90.9** | **0.8415** | 0.6152 | **0.7650** | 0.5592 | 0.4491 | 0.3316 |
| nested_control_flow | F | 11 | **90.9** | 0.7943 | 0.5482 | 0.7221 | 0.4984 | 0.4061 | 0.2707 |
| parallel | A | 65 | **86.2** | 0.7801 | 0.6694 | 0.6721 | 0.5767 | 0.1291 | 0.0949 |
| parallel | B | 65 | 67.7 | 0.8021 | 0.7117 | 0.5430 | 0.4818 | 0.0000 | 0.0000 |
| parallel | C | 65 | 84.6 | 0.8607 | 0.7480 | 0.7282 | 0.6329 | 0.1853 | 0.1511 |
| parallel | D | 65 | **86.2** | 0.8753 | **0.7719** | **0.7541** | **0.6650** | 0.2112 | 0.1833 |
| parallel | E | 65 | 84.6 | **0.8794** | 0.7664 | 0.7441 | 0.6485 | 0.2011 | 0.1667 |
| parallel | F | 65 | 80.0 | 0.8739 | 0.7694 | 0.6991 | 0.6156 | 0.1561 | 0.1338 |
| sequential | A | 278 | **87.1** | 0.8453 | 0.6159 | 0.7358 | 0.5362 | 0.0519 | 0.0110 |
| sequential | B | 278 | 79.1 | 0.8642 | 0.6637 | 0.6839 | 0.5252 | 0.0000 | 0.0000 |
| sequential | C | 278 | 85.6 | 0.8812 | 0.7375 | 0.7544 | 0.6314 | 0.0705 | 0.1062 |
| sequential | D | 278 | 85.3 | 0.8760 | 0.7360 | 0.7468 | 0.6274 | 0.0629 | 0.1022 |
| sequential | E | 278 | 84.2 | 0.8861 | 0.7537 | 0.7459 | 0.6344 | 0.0619 | 0.1092 |
| sequential | F | 278 | 84.9 | **0.8931** | **0.7729** | **0.7582** | **0.6561** | 0.0743 | 0.1309 |
| synchronization | A | 98 | **89.8** | 0.8316 | 0.4682 | **0.7467** | 0.4205 | 0.0599 | 0.0650 |
| synchronization | B | 98 | 80.6 | 0.8520 | 0.4409 | 0.6869 | 0.3554 | 0.0000 | 0.0000 |
| synchronization | C | 98 | 73.5 | 0.8818 | 0.6725 | 0.6478 | **0.4941** | -0.0390 | 0.1387 |
| synchronization | D | 98 | 68.4 | **0.8913** | 0.7088 | 0.6094 | 0.4846 | -0.0775 | 0.1292 |
| synchronization | E | 98 | 71.4 | 0.8881 | 0.6898 | 0.6344 | 0.4927 | -0.0525 | 0.1373 |
| synchronization | F | 98 | 64.3 | 0.8891 | **0.7298** | 0.5716 | 0.4692 | -0.1153 | 0.1137 |

### Ministral 3 14B: overlapping structure strata

| Stratum | Method | N | Validity (%) | Action valid-only | Flow valid-only | Action overall | Flow overall | Action delta vs B | Flow delta vs B |
|---|---|---|---|---|---|---|---|---|---|
| decisions | A | 129 | 73.6 | 0.7422 | 0.5097 | 0.5466 | 0.3754 | 0.0225 | -0.0196 |
| decisions | B | 129 | 68.2 | 0.7683 | 0.5790 | 0.5241 | 0.3950 | 0.0000 | 0.0000 |
| decisions | C | 129 | 76.0 | 0.8068 | **0.6197** | 0.6129 | 0.4708 | 0.0888 | 0.0758 |
| decisions | D | 129 | **87.6** | 0.8105 | 0.6026 | **0.7100** | **0.5278** | 0.1859 | 0.1328 |
| decisions | E | 129 | 80.6 | 0.8006 | 0.6086 | 0.6454 | 0.4906 | 0.1213 | 0.0956 |
| decisions | F | 129 | 79.1 | **0.8142** | 0.6175 | 0.6438 | 0.4883 | 0.1197 | 0.0933 |
| decisions_and_parallelism | A | 14 | 64.3 | 0.7736 | 0.5238 | 0.4973 | 0.3367 | -0.0811 | -0.1548 |
| decisions_and_parallelism | B | 14 | 71.4 | 0.8097 | **0.6882** | 0.5784 | 0.4915 | 0.0000 | 0.0000 |
| decisions_and_parallelism | C | 14 | 64.3 | 0.7831 | 0.5963 | 0.5034 | 0.3834 | -0.0750 | -0.1082 |
| decisions_and_parallelism | D | 14 | 78.6 | 0.8291 | 0.6179 | 0.6514 | 0.4855 | 0.0731 | -0.0061 |
| decisions_and_parallelism | E | 14 | **85.7** | 0.8244 | 0.6594 | **0.7067** | **0.5652** | 0.1283 | 0.0737 |
| decisions_and_parallelism | F | 14 | 64.3 | **0.8431** | 0.6378 | 0.5420 | 0.4100 | -0.0364 | -0.0815 |
| nested_control_flow | A | 11 | 63.6 | 0.8042 | 0.6272 | 0.5118 | 0.3992 | -0.1514 | -0.1245 |
| nested_control_flow | B | 11 | 81.8 | 0.8106 | 0.6401 | 0.6632 | 0.5237 | 0.0000 | 0.0000 |
| nested_control_flow | C | 11 | 72.7 | 0.8085 | 0.5990 | 0.5880 | 0.4356 | -0.0752 | -0.0881 |
| nested_control_flow | D | 11 | 81.8 | 0.8492 | 0.6271 | 0.6948 | 0.5131 | 0.0316 | -0.0106 |
| nested_control_flow | E | 11 | **90.9** | 0.8414 | **0.6830** | **0.7649** | **0.6209** | 0.1017 | 0.0972 |
| nested_control_flow | F | 11 | 72.7 | **0.8590** | 0.6725 | 0.6247 | 0.4891 | -0.0385 | -0.0346 |
| parallel | A | 65 | 87.7 | 0.7992 | 0.6721 | 0.7008 | 0.5894 | 0.1280 | 0.0937 |
| parallel | B | 65 | 70.8 | 0.8094 | 0.7005 | 0.5728 | 0.4957 | 0.0000 | 0.0000 |
| parallel | C | 65 | 86.2 | 0.8547 | 0.7264 | 0.7364 | 0.6258 | 0.1636 | 0.1301 |
| parallel | D | 65 | **89.2** | 0.8706 | **0.7457** | 0.7769 | **0.6654** | 0.2041 | 0.1697 |
| parallel | E | 65 | **89.2** | 0.8723 | 0.7376 | **0.7784** | 0.6582 | 0.2056 | 0.1625 |
| parallel | F | 65 | 83.1 | **0.8772** | 0.7442 | 0.7288 | 0.6183 | 0.1560 | 0.1226 |
| sequential | A | 278 | 91.0 | 0.8552 | 0.6435 | 0.7783 | 0.5856 | 0.0113 | 0.0084 |
| sequential | B | 278 | 89.6 | 0.8563 | 0.6444 | 0.7669 | 0.5772 | 0.0000 | 0.0000 |
| sequential | C | 278 | 93.5 | 0.8888 | 0.6855 | 0.8312 | 0.6412 | 0.0643 | 0.0639 |
| sequential | D | 278 | 95.0 | 0.8925 | 0.6868 | 0.8475 | 0.6522 | 0.0806 | 0.0750 |
| sequential | E | 278 | **95.3** | 0.8933 | 0.6876 | **0.8515** | **0.6555** | 0.0846 | 0.0783 |
| sequential | F | 278 | 92.4 | **0.8989** | **0.6961** | 0.8310 | 0.6436 | 0.0641 | 0.0663 |
| synchronization | A | 98 | **91.8** | 0.8395 | 0.4728 | 0.7710 | 0.4342 | 0.2191 | 0.0831 |
| synchronization | B | 98 | 66.3 | 0.8321 | 0.5294 | 0.5519 | 0.3511 | 0.0000 | 0.0000 |
| synchronization | C | 98 | 89.8 | 0.8840 | 0.5111 | **0.7938** | 0.4589 | 0.2419 | 0.1078 |
| synchronization | D | 98 | 84.7 | 0.8909 | **0.5474** | 0.7545 | **0.4637** | 0.2026 | 0.1125 |
| synchronization | E | 98 | 88.8 | 0.8906 | 0.5203 | 0.7906 | 0.4619 | 0.2388 | 0.1107 |
| synchronization | F | 98 | 86.7 | **0.8949** | 0.5251 | 0.7762 | 0.4555 | 0.2243 | 0.1043 |

Sequential workflows dominate the sample and can benefit from demonstration syntax
without requiring complex control reconstruction. Decisions and combined/nested structures
show larger failures for several configurations. Advanced retrieval sometimes improves
parallel Flow numerically, but reranking can lose parser yield and therefore overall scores.
The category tables are descriptive and post hoc, not adjusted interaction tests.
To test "RAG helps complexity more", a prospectively stratified holdout with sufficient
combined/nested cases is necessary.

## 12. Error analysis and recovery

### 12.1 Parser diagnostics

The following counts are **workflows** with at least one matching saved raw error message,
not error-line totals. Classes are explicit regex groupings in the report-support script;
they overlap. No taxonomy claims to identify all semantic faults or to infer an omitted
`specializes` solely from a generic typing message.

| Model | Method | Confirmed invalid | Unknown | Grammar | Unresolved ref. | Boolean type | Typing/feature | Description feature | Result/condition/agent ref. |
|---|---|---|---|---|---|---|---|---|---|
| Gemma 4 | A | 10 | 0 | 9 | 1 | 0 | 0 | 0 | 0 |
| Gemma 4 | B | 5 | 0 | 3 | 2 | 1 | 1 | 0 | 1 |
| Gemma 4 | C | 5 | 0 | 2 | 1 | 0 | 2 | 0 | 1 |
| Gemma 4 | D | 4 | 0 | 2 | 1 | 0 | 1 | 1 | 0 |
| Gemma 4 | E | 4 | 0 | 1 | 1 | 0 | 2 | 0 | 1 |
| Gemma 4 | F | 10 | 0 | 4 | 2 | 0 | 4 | 0 | 1 |
| DeepSeek | A | 14 | 0 | 3 | 11 | 0 | 0 | 0 | 11 |
| DeepSeek | B | 10 | 0 | 5 | 5 | 0 | 0 | 0 | 5 |
| DeepSeek | C | 12 | 0 | 3 | 6 | 0 | 3 | 0 | 6 |
| DeepSeek | D | 11 | 0 | 2 | 4 | 0 | 5 | 0 | 4 |
| DeepSeek | E | 8 | 0 | 2 | 3 | 0 | 3 | 0 | 2 |
| DeepSeek | F | 7 | 0 | 3 | 2 | 0 | 2 | 0 | 2 |
| Nemotron | A | 115 | 0 | 13 | 40 | 15 | 79 | 0 | 12 |
| Nemotron | B | 105 | 0 | 9 | 96 | 57 | 57 | 0 | 21 |
| Nemotron | C | 49 | 0 | 7 | 34 | 1 | 9 | 15 | 12 |
| Nemotron | D | 53 | 0 | 7 | 41 | 3 | 9 | 19 | 13 |
| Nemotron | E | 44 | 0 | 3 | 38 | 1 | 8 | 21 | 15 |
| Nemotron | F | 55 | 0 | 10 | 39 | 0 | 6 | 22 | 13 |
| Qwen | A | 42 | 0 | 26 | 15 | 0 | 5 | 0 | 9 |
| Qwen | B | 155 | 0 | 22 | 133 | 119 | 127 | 0 | 7 |
| Qwen | C | 42 | 0 | 13 | 26 | 4 | 10 | 3 | 11 |
| Qwen | D | 39 | 0 | 16 | 16 | 0 | 8 | 4 | 7 |
| Qwen | E | 42 | 0 | 12 | 23 | 1 | 11 | 2 | 12 |
| Qwen | F | 45 | 0 | 13 | 21 | 1 | 13 | 1 | 17 |
| Gemma 3 12B | A | 86 | 0 | 62 | 20 | 0 | 9 | 3 | 5 |
| Gemma 3 12B | B | 142 | 0 | 58 | 84 | 31 | 35 | 0 | 8 |
| Gemma 3 12B | C | 90 | 0 | 21 | 69 | 8 | 42 | 53 | 11 |
| Gemma 3 12B | D | 102 | 0 | 28 | 74 | 9 | 47 | 59 | 10 |
| Gemma 3 12B | E | 98 | 0 | 23 | 75 | 13 | 46 | 62 | 11 |
| Gemma 3 12B | F | 102 | 0 | 30 | 71 | 9 | 48 | 60 | 9 |
| Ministral 3 14B | A | 65 | 0 | 47 | 16 | 0 | 13 | 0 | 4 |
| Ministral 3 14B | B | 102 | 0 | 79 | 20 | 2 | 8 | 0 | 1 |
| Ministral 3 14B | C | 56 | 0 | 35 | 10 | 0 | 14 | 0 | 2 |
| Ministral 3 14B | D | 43 | 0 | 28 | 9 | 0 | 11 | 0 | 2 |
| Ministral 3 14B | E | 49 | 0 | 27 | 11 | 0 | 14 | 0 | 2 |
| Ministral 3 14B | F | 59 | 0 | 37 | 10 | 0 | 15 | 1 | 1 |

Gemma B includes the selective higher-budget retry results, consistent with Section 9;
its original parser timeouts are not counted as remaining unknown outcomes.

Nemotron and Qwen commonly emit unresolved `Boolean`, `result` or `description` references,
typing/feature constraints, and grammar errors at `then`, `first`, `if` or `else`.
Unresolved Boolean often indicates a missing scalar import, not necessarily a missing output;
full code inspection is required. Invalid `agent ...` declarations, undeclared instances,
type/instance collisions, nonstandard forks/joins and missing outputs are distinguishable
in representative outputs, but their causal subtype counts are not inferred from all
generic parser messages. Disconnected actions can be parser-valid and are a flow/IR issue,
not counted as grammar failure. Warnings on valid workflows are retained and nonfatal.
Full diagnostic grouping: [parser_error_inventory.json](report_support/parser_error_inventory.json).

### 12.2 Gemma fixed few-shot recovery

| Outcome | Original B | B with selective higher-budget recovery |
|---|---|---|
| Validity (%) | 93.2 | **99.0** |
| Action valid-only | 0.8584 | **0.8590** |
| Flow valid-only | 0.6230 | **0.6243** |
| Action overall | 0.8000 | **0.8504** |
| Flow overall | 0.5806 | **0.6180** |
| Token-limit outcomes | 30 | 0 |
| Unresolved parser timeouts | 25 | 0 |
| Total incurred generation cost ($) | 0.429594 | 0.460017 |

All **30** original `finish_reason=length` outputs were retried, not just the 25
parser timeouts. The output budget increased 16,384->32,768 while exact saved prompts,
temperature and provider were preserved; request timeout also increased to 600 seconds.
29/30 retries passed, none hit the new cap, and no unresolved
timeouts remain in the combined500. Additional recorded charge was
$0.030423. The observed success does not prove that more tokens
caused recovery: retries at the same limit were not tested and server generations may vary.

This is **selective retry/higher-budget sensitivity analysis**, not an equal-budget B cell.
Keep both original and recovered results; total cost includes original failed/capped attempts.
The original null endpoint configuration bug failed client initialization before API calls;
it is infrastructure failure, not an LLM output failure.
Artifacts: [rag_experiments/results/gemma4_31b_deepinfra/few_shot_token_recovery_32768](rag_experiments/results/gemma4_31b_deepinfra/few_shot_token_recovery_32768).

## 13. Qualitative retrieval cases

Cases are selected **post hoc by extreme Flow differences**, not representative population
sampling. They show that helpful and harmful retrieval coexist. Full targets, selected NL/code
examples, generated SysML and diagnostics are in
[case_studies.json](report_support/case_studies.json); no oversized warning logs are pasted here.

### Case 1: DeepSeek `worfbench::wikihow::train::5545` (B->C)

Reference strata: sequential.
**Target excerpt:** The process begins with opening up the MRE bag. Then, a plastic bag labeled with "heater" is located. Next, the heater is filled with water until it reaches the fill line. Afterward, the heater is allowed to sit for a minute so it can heat up. Once the heater has heated, the entrée, still in its package, is inserted into the heater. The h...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.9372** | **0.6279** | `fixed_example_1`, `fixed_example_2` |
| After | False | 0.0000 | 0.0000 | `sapsam::380000::1256`, `sapsam::180000::3894` |

**After diagnostic excerpt:** `ERROR:Must be a valid feature (425.sysml line : 15 column : 21)`.

Recognized output structure before->after: actions
7->7, decisions
0->0, forks
0->0, joins
0->0.
Observed Flow delta: -0.6279; Action delta:
-0.9372. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
first start then openMREBag;
first openMREBag then locateHeaterBag;
first locateHeaterBag then fillHeaterWithWater;
first fillHeaterWithWater then letHeaterSit;
first letHeaterSit then insertEntree;
first insertEntree then propUpHeater;
```

### Case 2: DeepSeek `sapsam::80000::1945` (B->C)

Reference strata: sequential.
**Target excerpt:** The process begins with the start of the workflow, after which the first activity is performed by the workflow coordinator. This initial activity is the initialize step, which performs the first step in the workflow sequence. Once the initialize step is complete, the write step is executed by the workflow coordinator to perform the write ...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | False | 0.0000 | 0.0000 | `fixed_example_1`, `fixed_example_2` |
| After | True | **0.9823** | **0.9766** | `sapsam::290000::2471`, `sapsam::320000::7251` |

**Before diagnostic excerpt:** `ERROR:no viable alternative at input 'action' (109.sysml line : 23 column : 9)`.

Recognized output structure before->after: actions
4->4, decisions
0->0, forks
0->0, joins
0->0.
Observed Flow delta: +0.9766; Action delta:
+0.9823. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
first start then initializeStep;
first initializeStep then writeStep;
first writeStep then sendStep;
first sendStep then finalizeStep;
first finalizeStep then done;
```

### Case 3: DeepSeek `sapsam::130000::7135` (C->E)

Reference strata: decisions.
**Target excerpt:** The process begins when the Flight Chief initiates the workflow. The Flight Chief then discusses with the Dock Chief and Mechanic whether the situation is an Aircraft on Ground event. Following this discussion, the Flight Chief checks the minimum equipment list. Next, the Flight Chief requests the article if it is available in SAP; if it ...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | False | 0.0000 | 0.0000 | `sapsam::780000::1084`, `sapsam::880000::1984` |
| After | True | **0.8325** | **0.7334** | `sapsam::910000::9736`, `sapsam::510000::333` |

**Before diagnostic excerpt:** `ERROR:Couldn't resolve reference to Element 'result'. (34.sysml line : 71 column : 38)`.

Recognized output structure before->after: actions
9->9, decisions
2->2, forks
0->0, joins
0->0.
Observed Flow delta: +0.7334; Action delta:
+0.8325. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
decide decisionArticleAvailability;
decide decisionCondition;
first start then initiateWorkflow;
first initiateWorkflow then discussAOGEvent;
first discussAOGEvent then checkMinimumEquipmentList;
first checkMinimumEquipmentList then requestArticleIfAvailableInSAP;
```

### Case 4: DeepSeek `sapsam::600000::3471` (C->E)

Reference strata: decisions.
**Target excerpt:** The process begins with the ministerial inquiry being received. The inquiry is then registered, followed by an investigation of the ministerial inquiry. After the investigation, a decision is made regarding the investigation. If the investigation decision does not lead to the preparation of a response, the process proceeds to prepare a mi...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.8377** | **0.7238** | `sapsam::840000::9462`, `sapsam::170000::5452` |
| After | False | 0.0000 | 0.0000 | `sapsam::840000::9462`, `sapsam::0::9684` |

**After diagnostic excerpt:** `ERROR:Couldn't resolve reference to Element 'result'. (194.sysml line : 63 column : 42)`.

Recognized output structure before->after: actions
8->8, decisions
2->2, forks
0->0, joins
0->0.
Observed Flow delta: -0.7238; Action delta:
-0.8377. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
decide investigationDecision;
decide branchDecision;
first start then receiveMinisterialInquiry;
first receiveMinisterialInquiry then registerInquiry;
first registerInquiry then investigateMinisterialInquiry;
first investigateMinisterialInquiry then makeInvestigationDecision;
```

### Case 5: DeepSeek `sapsam::600000::3471` (E->F)

Reference strata: decisions.
**Target excerpt:** The process begins with the ministerial inquiry being received. The inquiry is then registered, followed by an investigation of the ministerial inquiry. After the investigation, a decision is made regarding the investigation. If the investigation decision does not lead to the preparation of a response, the process proceeds to prepare a mi...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | False | 0.0000 | 0.0000 | `sapsam::840000::9462`, `sapsam::0::9684` |
| After | True | **0.8240** | **0.8461** | `sapsam::840000::9462`, `sapsam::840000::9778` |

**Before diagnostic excerpt:** `ERROR:Couldn't resolve reference to Element 'result'. (194.sysml line : 63 column : 42)`.

Recognized output structure before->after: actions
8->8, decisions
2->2, forks
0->0, joins
0->0.
Observed Flow delta: +0.8461; Action delta:
+0.8240. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
decide investigationDecision;
decide branchDecision;
first start then receiveMinisterialInquiry;
first receiveMinisterialInquiry then registerInquiry;
first registerInquiry then investigateMinisterialInquiry;
first investigateMinisterialInquiry then makeInvestigationDecision;
```

### Case 6: DeepSeek `sapsam::130000::7135` (E->F)

Reference strata: decisions.
**Target excerpt:** The process begins when the Flight Chief initiates the workflow. The Flight Chief then discusses with the Dock Chief and Mechanic whether the situation is an Aircraft on Ground event. Following this discussion, the Flight Chief checks the minimum equipment list. Next, the Flight Chief requests the article if it is available in SAP; if it ...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.8325** | **0.7334** | `sapsam::910000::9736`, `sapsam::510000::333` |
| After | False | 0.0000 | 0.0000 | `sapsam::250000::7456`, `sapsam::710000::6710` |

**After diagnostic excerpt:** `ERROR:Couldn't resolve reference to Element 'result'. (43.sysml line : 71 column : 42)`.

Recognized output structure before->after: actions
9->9, decisions
2->2, forks
0->0, joins
0->0.
Observed Flow delta: -0.7334; Action delta:
-0.8325. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
decide availabilityDecision;
decide conditionDecision;
first start then initiateWorkflow;
first initiateWorkflow then discussSituation;
first discussSituation then checkMinimumEquipmentList;
first checkMinimumEquipmentList then availabilityDecision;
```

### Case 7: Gemma 4 `sapsam::570000::814` (E->F)

Reference strata: decisions.
**Target excerpt:** The process begins with the workflow coordinator performing the initial step of the workflow. Following this, the coordinator carries out a simple risk assessment. After the simple risk assessment is complete, the coordinator evaluates a condition to determine the next course of action. If the condition is met, the process proceeds to a p...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.9198** | **0.6993** | `sapsam::870000::3164`, `sapsam::430000::2620` |
| After | False | 0.0000 | 0.0000 | `sapsam::80000::9650`, `sapsam::250000::7456` |

**After diagnostic excerpt:** `ERROR:Couldn't resolve reference to Feature 'postAssessmentDecision'. (295.sysml line : 46 column : 46)`.

Recognized output structure before->after: actions
5->5, decisions
1->1, forks
0->0, joins
0->0.
Observed Flow delta: -0.6993; Action delta:
-0.9198. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
decide conditionDecision;
first start then initialStep;
first initialStep then simpleRiskAssessment;
first simpleRiskAssessment then evaluateCondition;
first evaluateCondition then conditionDecision;
first conditionDecision;
```

### Case 8: Nemotron `worfbench::toolalpaca::test::1589` (E->F)

Reference strata: sequential.
**Target excerpt:** The process begins with filtering articles from the RSS feed "https://energyblog.com/rss" that contain the words "Solar" and "Wind" in the description and sorting them by publication date in ascending order. Then, the articles from the RSS feed "https://energyblog.com/rss" are sorted by their publication date in ascending order after filt...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.9945** | **0.9927** | `worfbench::toolalpaca::train::10385`, `worfbench::toolalpaca::train::6924` |
| After | False | 0.0000 | 0.0000 | `worfbench::toolalpaca::train::14032`, `worfbench::toolalpaca::train::11265` |

**After diagnostic excerpt:** `ERROR:Couldn't resolve reference to Feature 'description'. (436.sysml line : 11 column : 17)`.

Recognized output structure before->after: actions
2->2, decisions
0->0, forks
0->0, joins
0->0.
Observed Flow delta: -0.9927; Action delta:
-0.9945. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
first start then filterArticles;
first filterArticles then sortArticles;
first sortArticles then done;
```

### Case 9: Qwen `worfbench::wikihow::train::15058` (E->F)

Reference strata: synchronization.
**Target excerpt:** The process begins with developing a support group. After that, stimulants are eliminated. Then alcohol intake is limited. Then a balanced diet is followed. Then more sleep is obtained. The process finishes after these activities are completed.

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.9388** | **0.9541** | `worfbench::wikihow::train::11848`, `sapsam::30000::7414` |
| After | True | **0.9388** | 0.0000 | `sapsam::300000::9127`, `worfbench::wikihow::train::13518` |

Recognized output structure before->after: actions
5->5, decisions
0->0, forks
0->0, joins
1->0.
Observed Flow delta: -0.9541; Action delta:
+0.0000. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
first start then developSupportGroup;
first developSupportGroup then eliminateStimulants;
first eliminateStimulants then limitAlcoholIntake;
first limitAlcoholIntake then followBalancedDiet;
first followBalancedDiet then obtainMoreSleep;
first obtainMoreSleep then done;
```

### Case 10: Gemma 3 12B `worfbench::wikihow::train::3589` (E->F)

Reference strata: synchronization.
**Target excerpt:** The process begins with PreventFridgeClutterShedding, which prevents clutter shedding from the fridge. At the same time, StoreAppliancesAfterUse puts appliances away after using them, DiscardUnneededItems throws out unneeded items, and RelocateNonKitchenItems moves items out of the kitchen that do not belong. These four actions occur in p...

| Side | Valid | Action | Flow | Selected demonstrations |
|---|---|---|---|---|
| Before | True | **0.9975** | **0.9981** | `worfbench::wikihow::train::4626`, `worfbench::wikihow::train::9900` |
| After | False | 0.0000 | 0.0000 | `worfbench::wikihow::train::9900`, `sapsam::940000::2935` |

**After diagnostic excerpt:** `ERROR:no viable alternative at input 'then' (49.sysml line : 41 column : 9)`.

Recognized output structure before->after: actions
4->4, decisions
0->0, forks
0->1, joins
1->0.
Observed Flow delta: -0.9981; Action delta:
-0.9975. These counts are explanatory IR observations, not
new scores or proof that a retrieved structure caused the change. Parser-invalid outputs
receive zero; a guard/typing error can therefore dominate an apparent semantic gain.

After-generation control-flow excerpt (full output in linked JSON):

```sysml
fork clutterFork;
first start then clutterFork;
first clutterFork then PreventFridgeClutterShedding;
first clutterFork then StoreAppliancesAfterUse;
first clutterFork then DiscardUnneededItems;
first clutterFork then RelocateNonKitchenItems;
```

## 14. Resources and scaling to 74000 workflows

### 14.1 Measured-cost extrapolation

Primary formula: **generation cost74k = recorded cost500 / 500 * 74,000 = cost500 * 148**.
These are linear estimates, not measured 74k bills. Use the same model/provider/method;
do not substitute a cost from another cell. Cache discounts, output lengths, retry rates,
pricing, input distribution and server revision can change. Gemma 4 B includes
original+retry spending throughout these tables.

| Model | Method | Measured generation ($) | N | $/workflow | Generation 74k ($) |
|---|---|---|---|---|---|
| Gemma 4 | A | 0.142200 | 500 | 0.0002844 | 21.05 |
| Gemma 4 | B | 0.460017 | 500 | 0.0009200 | 68.08 |
| Gemma 4 | C | 0.208965 | 500 | 0.0004179 | 30.93 |
| Gemma 4 | D | 0.214673 | 500 | 0.0004293 | 31.77 |
| Gemma 4 | E | 0.219264 | 500 | 0.0004385 | 32.45 |
| Gemma 4 | F | 0.214375 | 500 | 0.0004288 | 31.73 |
| DeepSeek | A | 0.087359 | 500 | 0.0001747 | 12.93 |
| DeepSeek | B | 0.083190 | 500 | 0.0001664 | 12.31 |
| DeepSeek | C | 0.099037 | 500 | 0.0001981 | 14.66 |
| DeepSeek | D | 0.100369 | 500 | 0.0002007 | 14.85 |
| DeepSeek | E | 0.097673 | 500 | 0.0001953 | 14.46 |
| DeepSeek | F | 0.098137 | 500 | 0.0001963 | 14.52 |
| Nemotron | A | 0.186153 | 500 | 0.0003723 | 27.55 |
| Nemotron | B | 0.262465 | 500 | 0.0005249 | 38.84 |
| Nemotron | C | 0.253415 | 500 | 0.0005068 | 37.51 |
| Nemotron | D | 0.261977 | 500 | 0.0005240 | 38.77 |
| Nemotron | E | 0.267639 | 500 | 0.0005353 | 39.61 |
| Nemotron | F | 0.262531 | 500 | 0.0005251 | 38.85 |
| Qwen | A | 0.113006 | 500 | 0.0002260 | 16.72 |
| Qwen | B | 0.155916 | 500 | 0.0003118 | 23.08 |
| Qwen | C | 0.146590 | 500 | 0.0002932 | 21.70 |
| Qwen | D | 0.151499 | 500 | 0.0003030 | 22.42 |
| Qwen | E | 0.154520 | 500 | 0.0003090 | 22.87 |
| Qwen | F | 0.151262 | 500 | 0.0003025 | 22.39 |
| Gemma 3 12B | A | 0.074767 | 500 | 0.0001495 | 11.07 |
| Gemma 3 12B | B | 0.103313 | 500 | 0.0002066 | 15.29 |
| Gemma 3 12B | C | 0.108803 | 500 | 0.0002176 | 16.10 |
| Gemma 3 12B | D | 0.124415 | 500 | 0.0002488 | 18.41 |
| Gemma 3 12B | E | 0.131933 | 500 | 0.0002639 | 19.53 |
| Gemma 3 12B | F | 0.123959 | 500 | 0.0002479 | 18.35 |
| Ministral 3 14B | A | 0.061371 | 500 | 0.0001227 | 9.08 |
| Ministral 3 14B | B | 0.081661 | 500 | 0.0001633 | 12.09 |
| Ministral 3 14B | C | 0.153190 | 500 | 0.0003064 | 22.67 |
| Ministral 3 14B | D | 0.167373 | 500 | 0.0003347 | 24.77 |
| Ministral 3 14B | E | 0.179532 | 500 | 0.0003591 | 26.57 |
| Ministral 3 14B | F | 0.164025 | 500 | 0.0003281 | 24.28 |

![Projected generation spending](report_support/assets/cost_74k.svg)

*Figure 2. Measured-cost extrapolation for Dense RAG (MiniLM), C, and Hybrid RAG, E, excluding embeddings.*

### 14.2 Token estimates

Input74k = average input tokens * 74,000; output74k likewise. Units below are millions
of provider-reported tokens. Prompt examples increase input tokens; capped repetitive
Gemma B's original capped attempts increased incurred consumption; the averages below use
final corrected outputs only. Tokenizer differences mean equal prompt
characters do not imply equal token counts across models.

| Model | Method | Input tokens (M) | Output tokens (M) | Combined (M) |
|---|---|---|---|---|
| Gemma 4 | A | 117.552 | 22.550 | 140.102 |
| Gemma 4 | B | 204.502 | 21.782 | 226.284 |
| Gemma 4 | C | 189.581 | 23.722 | 213.304 |
| Gemma 4 | D | 198.397 | 23.612 | 222.009 |
| Gemma 4 | E | 204.130 | 23.532 | 227.662 |
| Gemma 4 | F | 199.420 | 23.666 | 223.086 |
| DeepSeek | A | 110.980 | 23.648 | 134.628 |
| DeepSeek | B | 191.122 | 21.232 | 212.354 |
| DeepSeek | C | 178.730 | 22.849 | 201.578 |
| DeepSeek | D | 187.037 | 22.848 | 209.885 |
| DeepSeek | E | 192.580 | 22.873 | 215.454 |
| DeepSeek | F | 188.342 | 22.871 | 211.213 |
| Nemotron | A | 112.595 | 21.323 | 133.918 |
| Nemotron | B | 192.515 | 19.935 | 212.450 |
| Nemotron | C | 180.780 | 20.777 | 201.557 |
| Nemotron | D | 189.211 | 20.782 | 209.993 |
| Nemotron | E | 194.870 | 20.760 | 215.630 |
| Nemotron | F | 190.467 | 20.569 | 211.036 |
| Qwen | A | 108.767 | 23.119 | 131.887 |
| Qwen | B | 186.985 | 20.823 | 207.808 |
| Qwen | C | 174.481 | 19.973 | 194.455 |
| Qwen | D | 182.706 | 19.928 | 202.633 |
| Qwen | E | 188.181 | 19.775 | 207.957 |
| Qwen | F | 183.931 | 19.443 | 203.374 |
| Gemma 3 12B | A | 116.886 | 23.817 | 140.704 |
| Gemma 3 12B | B | 203.836 | 21.325 | 225.161 |
| Gemma 3 12B | C | 188.915 | 22.127 | 211.042 |
| Gemma 3 12B | D | 197.731 | 22.011 | 219.742 |
| Gemma 3 12B | E | 203.464 | 22.084 | 225.548 |
| Gemma 3 12B | F | 198.754 | 21.923 | 220.677 |
| Ministral 3 14B | A | 111.781 | 22.261 | 134.042 |
| Ministral 3 14B | B | 191.701 | 21.054 | 212.756 |
| Ministral 3 14B | C | 179.966 | 21.809 | 201.775 |
| Ministral 3 14B | D | 188.397 | 21.836 | 210.233 |
| Ministral 3 14B | E | 194.056 | 21.959 | 216.015 |
| Ministral 3 14B | F | 189.653 | 21.843 | 211.495 |

### 14.3 Runtime and concurrency scenarios

Sequential generation hours = mean request latency * 74,000 / 3,600.
Ideal concurrent hours divide that by 4, 8, 16 or 20. These **idealized service-time**
projections are not guaranteed wall time: coordinator retrieval, API limits, queuing,
network latency, retry/backoff and server saturation are excluded. Syntax/semantic
evaluation requires additional local runtime and can stall; no validated 74k evaluation
throughput projection is available.

| Model | Method | Sequential h | Ideal C4 h | Ideal C8 h | Ideal C16 h | Ideal C20 h |
|---|---|---|---|---|---|---|
| Gemma 4 | A | 174.88 | 43.72 | 21.86 | 10.93 | 8.74 |
| Gemma 4 | B | 170.67 | 42.67 | 21.33 | 10.67 | 8.53 |
| Gemma 4 | C | 155.23 | 38.81 | 19.40 | 9.70 | 7.76 |
| Gemma 4 | D | 213.65 | 53.41 | 26.71 | 13.35 | 10.68 |
| Gemma 4 | E | 173.28 | 43.32 | 21.66 | 10.83 | 8.66 |
| Gemma 4 | F | 170.13 | 42.53 | 21.27 | 10.63 | 8.51 |
| DeepSeek | A | 42.22 | 10.55 | 5.28 | 2.64 | 2.11 |
| DeepSeek | B | 34.27 | 8.57 | 4.28 | 2.14 | 1.71 |
| DeepSeek | C | 51.37 | 12.84 | 6.42 | 3.21 | 2.57 |
| DeepSeek | D | 45.43 | 11.36 | 5.68 | 2.84 | 2.27 |
| DeepSeek | E | 45.75 | 11.44 | 5.72 | 2.86 | 2.29 |
| DeepSeek | F | 46.13 | 11.53 | 5.77 | 2.88 | 2.31 |
| Nemotron | A | 48.34 | 12.09 | 6.04 | 3.02 | 2.42 |
| Nemotron | B | 45.04 | 11.26 | 5.63 | 2.82 | 2.25 |
| Nemotron | C | 46.64 | 11.66 | 5.83 | 2.91 | 2.33 |
| Nemotron | D | 46.00 | 11.50 | 5.75 | 2.88 | 2.30 |
| Nemotron | E | 48.14 | 12.03 | 6.02 | 3.01 | 2.41 |
| Nemotron | F | 47.71 | 11.93 | 5.96 | 2.98 | 2.39 |
| Qwen | A | 294.35 | 73.59 | 36.79 | 18.40 | 14.72 |
| Qwen | B | 349.14 | 87.28 | 43.64 | 21.82 | 17.46 |
| Qwen | C | 296.35 | 74.09 | 37.04 | 18.52 | 14.82 |
| Qwen | D | 289.03 | 72.26 | 36.13 | 18.06 | 14.45 |
| Qwen | E | 225.92 | 56.48 | 28.24 | 14.12 | 11.30 |
| Qwen | F | 199.62 | 49.91 | 24.95 | 12.48 | 9.98 |
| Gemma 3 12B | A | 268.54 | 67.13 | 33.57 | 16.78 | 13.43 |
| Gemma 3 12B | B | 251.86 | 62.97 | 31.48 | 15.74 | 12.59 |
| Gemma 3 12B | C | 281.82 | 70.45 | 35.23 | 17.61 | 14.09 |
| Gemma 3 12B | D | 309.36 | 77.34 | 38.67 | 19.33 | 15.47 |
| Gemma 3 12B | E | 306.19 | 76.55 | 38.27 | 19.14 | 15.31 |
| Gemma 3 12B | F | 295.99 | 74.00 | 37.00 | 18.50 | 14.80 |
| Ministral 3 14B | A | 101.04 | 25.26 | 12.63 | 6.32 | 5.05 |
| Ministral 3 14B | B | 99.39 | 24.85 | 12.42 | 6.21 | 4.97 |
| Ministral 3 14B | C | 108.08 | 27.02 | 13.51 | 6.75 | 5.40 |
| Ministral 3 14B | D | 143.07 | 35.77 | 17.88 | 8.94 | 7.15 |
| Ministral 3 14B | E | 171.51 | 42.88 | 21.44 | 10.72 | 8.58 |
| Ministral 3 14B | F | 174.48 | 43.62 | 21.81 | 10.90 | 8.72 |

Recorded `invocation_wall_seconds` in resumed DeepSeek/Gemma generation summaries can
refer only to the final invocation, not all earlier work. For example, a finished resumed
F summary contains a short final invocation despite 500 durable records. Nemotron/Qwen
replication does not persist full batch throughput timing. Therefore a comparable full-run
throughput-based 74k projection is **N/A**, rather than treating partial wall times as total.
Local full-model inference is not the six-model experiment; local memory/compute limits
belong to the historical MLX pilot and cannot be extrapolated from remote API latency.

A separate local Ollama enrichment CSV records 57 calls across
30 workflow IDs: aggregate output tokens / generation seconds =
30.06 tokens/s; aggregate input tokens /
prompt-evaluation seconds = 719.06 tokens/s.
These are measured token-throughput ratios, not remote SysML generation throughput.
The CSV lacks a recorded model identifier/hardware configuration and is not a complete
60-call batch. Current script settings do not establish its historical backend.
No six-model 74k wall-time projection is derived from it.
Sources: [local_ollama_throughput.csv](local_ollama_throughput.csv), [scripts/benchmark_local_ollama.py](scripts/benchmark_local_ollama.py).

### 14.4 Embedding and local retrieval expenditure

| Recorded component | Tokens | API charge ($) | Interpretation |
|---|---|---|---|
| Corpus description embeddings | 242417 | 0.00484834 | One-time fixed corpus |
| Target-description/query embeddings | 42664 | 0.00085328 | Shared benchmark cache |
| Total | 285081 | 0.00570162 | 561 requests / 561 attempts |

This audit attributes each saved usage batch by matching its recorded texts to the corpus and evaluation set,
verifying that the $0.00570162 figure includes **both corpus and query** embeddings.
The ledger contains 63 corpus batches and 498
query requests covering all 498 unique revised500 descriptions;
the two duplicate evaluation descriptions reuse vectors. No unrelated queries are
silently included in this projection.
It is not a generation bill and is not charged once per retrieval method or model.
The benchmark queries total 42,664 tokens, about
85.328 tokens per evaluated case. At the recorded $0.02/M-token
embedding rate, another 74k comparable uncached descriptions project to **$0.126285**.
This assumes description lengths represent the deployment workload and ignores further
duplicate cache savings. The recorded query spend came from the shared cache, not 74k
actually embedded workflows.

- Existing deployment: corpus and benchmark query vectors are cached; incremental reuse of
  those exact descriptions has no new API charge, not zero CPU/lookup cost.
- New 74k descriptions with fixed cached corpus: query estimate $0.126285.
- Cold deployment of the same 2k corpus plus 74k queries: $0.131134.
- MiniLM embedding/index and local reranking: zero external API charge; compute/RAM/energy
  prices were not recorded and are **N/A**, not free infrastructure.
- Reused frozen Nemotron/Qwen benchmark retrieval is not an online deployment. Scaling those
  methods assumes running the same retrieval algorithm or preparing frozen examples offline.

Usage source: [rag_experiments/cache/40bbdaa1f191d9569556/usage.jsonl](rag_experiments/cache/40bbdaa1f191d9569556/usage.jsonl).
Do not multiply fixed indexing/query embeddings by six models or by D/E/F when shared.

### 14.5 Complete external-API budget estimate

The cold-deployment table adds measured generation extrapolation, fixed corpus embedding
once and a single 74k query pass for D-F. MiniLM has no external embedding fee. Local
compute and parser evaluation costs are excluded because no monetary measurements exist.
Each row is a stand-alone deployment; summing D-F rows would double-count shared retrieval.

| Model | Method | Generation 74k ($) | Embedding ($) | Reranking API | External API total ($) |
|---|---|---|---|---|---|
| Gemma 4 | A | 21.05 | 0.0000 | Not used | 21.05 |
| Gemma 4 | B | 68.08 | 0.0000 | Not used | 68.08 |
| Gemma 4 | C | 30.93 | 0.0000 | Not used | 30.93 |
| Gemma 4 | D | 31.77 | 0.1311 | Not used | 31.90 |
| Gemma 4 | E | 32.45 | 0.1311 | Not used | 32.58 |
| Gemma 4 | F | 31.73 | 0.1311 | 0 API; local compute unpriced | 31.86 |
| DeepSeek | A | 12.93 | 0.0000 | Not used | 12.93 |
| DeepSeek | B | 12.31 | 0.0000 | Not used | 12.31 |
| DeepSeek | C | 14.66 | 0.0000 | Not used | 14.66 |
| DeepSeek | D | 14.85 | 0.1311 | Not used | 14.99 |
| DeepSeek | E | 14.46 | 0.1311 | Not used | 14.59 |
| DeepSeek | F | 14.52 | 0.1311 | 0 API; local compute unpriced | 14.66 |
| Nemotron | A | 27.55 | 0.0000 | Not used | 27.55 |
| Nemotron | B | 38.84 | 0.0000 | Not used | 38.84 |
| Nemotron | C | 37.51 | 0.0000 | Not used | 37.51 |
| Nemotron | D | 38.77 | 0.1311 | Not used | 38.90 |
| Nemotron | E | 39.61 | 0.1311 | Not used | 39.74 |
| Nemotron | F | 38.85 | 0.1311 | 0 API; local compute unpriced | 38.99 |
| Qwen | A | 16.72 | 0.0000 | Not used | 16.72 |
| Qwen | B | 23.08 | 0.0000 | Not used | 23.08 |
| Qwen | C | 21.70 | 0.0000 | Not used | 21.70 |
| Qwen | D | 22.42 | 0.1311 | Not used | 22.55 |
| Qwen | E | 22.87 | 0.1311 | Not used | 23.00 |
| Qwen | F | 22.39 | 0.1311 | 0 API; local compute unpriced | 22.52 |
| Gemma 3 12B | A | 11.07 | 0.0000 | Not used | 11.07 |
| Gemma 3 12B | B | 15.29 | 0.0000 | Not used | 15.29 |
| Gemma 3 12B | C | 16.10 | 0.0000 | Not used | 16.10 |
| Gemma 3 12B | D | 18.41 | 0.1311 | Not used | 18.54 |
| Gemma 3 12B | E | 19.53 | 0.1311 | Not used | 19.66 |
| Gemma 3 12B | F | 18.35 | 0.1311 | 0 API; local compute unpriced | 18.48 |
| Ministral 3 14B | A | 9.08 | 0.0000 | Not used | 9.08 |
| Ministral 3 14B | B | 12.09 | 0.0000 | Not used | 12.09 |
| Ministral 3 14B | C | 22.67 | 0.0000 | Not used | 22.67 |
| Ministral 3 14B | D | 24.77 | 0.1311 | Not used | 24.90 |
| Ministral 3 14B | E | 26.57 | 0.1311 | Not used | 26.70 |
| Ministral 3 14B | F | 24.28 | 0.1311 | 0 API; local compute unpriced | 24.41 |

| Corrected few-shot cost audit | Original + retry cost ($) | Cost per evaluated workflow ($) | Generation cost for 74k ($) |
|---|---|---|---|
| Gemma fixed few-shot + selective higher-budget retries | 0.460017 | 0.0009200 | 68.08 |

This cost audit repeats the corrected Gemma 4 B cost used above; it is not an additional charge.
The linear projection includes the original 500 requests and 30 additional
requests. It assumes the same token-limit incidence and selective retry policy at scale;
it is not the price of a fresh 500-case run performed entirely at the higher output limit.

No payment fees/taxes are added: the repository's `api_cost` records usage, not payment
processing. Unknown billed failed attempts and future provider price changes cannot be
quantified here. Low/central/high future-spend scenarios are **not assigned arbitrary
multipliers**: the empirically observed configurations provide a $9.08 to
$68.08 measured-generation range,
but not a prediction interval or a spending cap. Retrying every invalid result could add
cost; actual retry success rates are known only for the selective Gemma recovery.

**Illustrative budget comparison:** DeepSeek F generation $14.52
and cold fixed-corpus/query embedding $0.1311, approximately
$14.66 external API cost.
DeepSeek C is simpler at $14.66 generation without external
embedding charges, essentially the same recorded external-API budget rather than a cheaper
configuration. Local validation and contingency remain separate from these recorded API charges.

## 15. Comparative interpretation

| Comparison dimension | Observed configuration | Measurement | Important qualification |
|---|---|---|---|
| Highest parser yield | Gemma 4 D/E | 99.2% valid | Higher latency/cost than DeepSeek; not highest Flow |
| Highest overall Action | DeepSeek F | 0.8776 | F vs E interval includes zero |
| Highest overall Flow | Qwen F | 0.6740 | 91.0% valid; 9.711s vs DeepSeek F 2.244s |
| Lowest generation cost | Ministral 3 14B A | $0.061371/500 | 87.0% valid; Flow 0.5034 |
| Lowest generation latency | DeepSeek B | 1.667s | Flow 0.6258 below RAG cells |
| DeepSeek retrieval variants | DeepSeek C/E/F | High validity, low API cost, fast requests | Added retrieval complexity is not consistently supported by paired differences |
| Gemma 4 hybrid | Gemma 4 E | 99.2%; Action 0.8725 | 8.430s mean request |
| Gemma 3 12B retrieval variants | C versus F | C validity 82.0%; F Flow 0.5783 | C has higher overall Action; F has higher overall Flow |
| Nemotron retrieval variants | Nemotron C/E | C 2.269s; E Flow 0.6537 | E validity 91.2%; higher cost than DeepSeek |

### 15.1 Descriptive Pareto analysis

Pareto dimensions here are validity, overall Action, overall Flow (maximize), mean
generation latency and recorded generation charge (minimize). No arbitrary weighted score
is introduced. This is descriptive and ignores statistical uncertainty, local retrieval
cost and provider changes. Dominance in a matched method does not establish universal
model-family dominance.

| Method | Model | Descriptive dominators |
|---|---|---|
| A | Gemma 4 | None (nondominated within method) |
| A | DeepSeek | None (nondominated within method) |
| A | Nemotron | DeepSeek |
| A | Qwen | DeepSeek |
| A | Gemma 3 12B | Ministral 3 14B |
| A | Ministral 3 14B | None (nondominated within method) |
| B | Gemma 4 | None (nondominated within method) |
| B | DeepSeek | None (nondominated within method) |
| B | Nemotron | DeepSeek |
| B | Qwen | DeepSeek, Gemma 3 12B, Ministral 3 14B |
| B | Gemma 3 12B | DeepSeek, Ministral 3 14B |
| B | Ministral 3 14B | None (nondominated within method) |
| C | Gemma 4 | None (nondominated within method) |
| C | DeepSeek | None (nondominated within method) |
| C | Nemotron | None (nondominated within method) |
| C | Qwen | None (nondominated within method) |
| C | Gemma 3 12B | DeepSeek |
| C | Ministral 3 14B | DeepSeek |
| D | Gemma 4 | None (nondominated within method) |
| D | DeepSeek | None (nondominated within method) |
| D | Nemotron | DeepSeek |
| D | Qwen | None (nondominated within method) |
| D | Gemma 3 12B | DeepSeek |
| D | Ministral 3 14B | DeepSeek |
| E | Gemma 4 | None (nondominated within method) |
| E | DeepSeek | None (nondominated within method) |
| E | Nemotron | None (nondominated within method) |
| E | Qwen | None (nondominated within method) |
| E | Gemma 3 12B | DeepSeek |
| E | Ministral 3 14B | DeepSeek |
| F | Gemma 4 | DeepSeek |
| F | DeepSeek | None (nondominated within method) |
| F | Nemotron | DeepSeek |
| F | Qwen | None (nondominated within method) |
| F | Gemma 3 12B | DeepSeek |
| F | Ministral 3 14B | DeepSeek |

### 15.2 Synthesis of research findings

**Measured:** zero-shot can yield high syntax validity for DeepSeek/Gemma 4, but Nemotron
zero-shot is substantially lower. Fixed demonstrations are not uniformly beneficial;
Qwen's original B has only 69.0% validity. RAG C improves overall Action and Flow relative
to B in every model, strongly for Nemotron/Qwen; Gemma 4 B includes corrected outputs. Dense RAG (OpenAI), D, does not consistently beat Dense RAG (MiniLM), C. Hybrid E is the
numerical best overall Action/Flow retrieval setting for Gemma 4/Nemotron, while DeepSeek
F and Qwen F have higher Flow than E. Reranking is therefore **not consistently best**.

Gemma 3 12B has its highest validity in zero-shot A (82.8%), highest overall Action
in Dense RAG (MiniLM), C (0.7051), and highest overall Flow in F (0.5783).
Fixed few-shot B lowers validity to 71.6%; C raises it to 82.0%, with Action and Flow
improvements whose paired intervals exclude zero. Its incremental C->D, D->E and E->F
Action/Flow intervals all include zero. No output reaches the token limit in any of
its six methods. Ministral 3 14B shows a different prompting pattern: fixed few-shot
reduces validity from 87.0% in A to 79.6% in B, while valid-only Action/Flow rise slightly
from 0.8289/0.5787 to 0.8350/0.6084; Dense RAG (MiniLM), C, reaches 88.8% validity and
0.8716/0.6350 valid-only Action/Flow. This illustrates that example effects depend on the
model and method, rather than supporting a uniform benefit from fixed examples.

**Plausible hypotheses:** example syntax consistency and domain/control-flow relevance
may reduce grammar errors and improve reconstruction; text relevance may favor action
meaning without demonstrating useful synchronization. A passage-trained reranker can
prefer lexically relevant but structurally less useful demonstrations. These are hypotheses,
not direct experimental measurements of causes.

These comparisons characterize the recorded benchmark rather than establish a preferred
deployment configuration. Repeated generations, more complex holdouts and expert behavioral
assessment remain outside the scope of the present evidence.

## 16. Historical fine-tuning context

This project also contains an **MLX QLoRA-style Qwen3.5-4B** pilot, separate from remote
Qwen3-30B-A3B-Instruct-2507. The original500 benchmark, short prompt, local quantized weights
and dialect differences prevent pooling it with the current six-model benchmark.
Training used 200 train + 200 validation SAP-SAM examples, balanced by four structural
selection strata, seed42 and exclusion/grouping checks.

| Historical configuration | Valid / 500 | Action valid-only | Flow valid-only | Action overall | Flow overall |
|---|---|---|---|---|---|
| Short-prompt local base Qwen3.5-4B | 0 | N/A | N/A | 0.000 | 0.000 |
| Local base + Dense RAG (MiniLM), top-2 | 423 | 0.859 | 0.563 | 0.727 | 0.476 |
| Local fine-tuned Qwen3.5-4B | **480** | **0.884** | **0.668** | **0.849** | **0.641** |

These rounded historical values are from the saved local comparison report and summaries,
not remote Qwen results. The base failures include invented syntax and truncation; local RAG
improves grammar but can replace decisions with unguarded ordinary Step successions.

Training completed 400 iterations in
68.0 minutes, with 170,202 trained tokens,
peak memory 23.871 GB, best validation loss
0.1130 at iteration 199, and eight saved checkpoints.
LoRA rank8/alpha16, learning rate1e-4, two epochs, batch1, gradient checkpointing.
The README's pre-run 2.5-3h/~20GB estimate is superseded by this actual 68.0min/23.871GB
training summary. Optimizer moments are not restored on resume, another historical limitation.
API cost for local inference is zero external calls, not zero hardware cost.
Sources: [finetuning/README.md](finetuning/README.md), [finetuning/results/comparison.json](finetuning/results/comparison.json),
[finetuning/results/training_summary.json](finetuning/results/training_summary.json),
[finetuning/results/base_rag_k2/comparison_report.md](finetuning/results/base_rag_k2/comparison_report.md).

### 16.1 Older two-call enrichment benchmarks

`benchmark_results/` contains a separate 20-workflow, two-call description/enrichment
comparison. Its timing and costs do not represent one-call NL-to-SysML generation on
revised500. It is excluded from the primary comparison and 74k generation projections.

| Historical enrichment run | Successful / sampled | Mean two-call seconds | Recorded charge ($) | Source |
|---|---|---|---|---|
| gemma_deepinfra | 20/20 | 19.772 | 0.012399 | [benchmark_results/gemma_deepinfra/summary.json](benchmark_results/gemma_deepinfra/summary.json) |
| deepseek_relace | 20/20 | 5.968 | 0.010192 | [benchmark_results/deepseek_relace/summary.json](benchmark_results/deepseek_relace/summary.json) |
| nemotron_together | 20/20 | 1.799 | 0.012232 | [benchmark_results/nemotron_together/summary.json](benchmark_results/nemotron_together/summary.json) |

### 16.2 Historical semantic-embedding diagnostic

The project also contains a **75-pair hand-crafted diagnostic** comparing
MiniLM and MPNet semantic action embeddings. It is not a workflow-generation experiment
or a dense/RAG-retriever comparison. Its reference threshold of
0.7 belongs to that separate binary diagnostic and is
not applied to the continuous Action/Flow scores in this report.

| Diagnostic representation | Encoder | Accuracy at diagnostic threshold | False positives | False negatives |
|---|---|---|---|---|
| pipeline | MiniLM | 0.4267 | 25 | 18 |
| pipeline | MPNet | 0.4400 | 29 | 13 |
| description | MiniLM | 0.4267 | 32 | 11 |
| description | MPNet | 0.5467 | 26 | 8 |

The low diagnostic accuracy and false positives caution against interpreting
cosine similarity as logical/behavioral equivalence. The diagnostic has
39 tuning pairs and 36
held-out pairs, but its manually constructed sample does not establish population-wide
metric validity or justify changing the current evaluator retrospectively.
Source: [embedding_benchmark_results/summary.json](embedding_benchmark_results/summary.json).

## 17. Threats to validity

- **Representativeness:** 500 cases, source imbalance, only 3 SOPBench cases, 14 combined
  and 11 nested cases; inherited internal duplicates weaken independent-case assumptions.
- **Reference quality:** enriched/generated SysML and potentially incomplete descriptions;
  multiple equivalent implementations can be penalized. External provenance is limited.
- **Contamination:** no overlap detected by the recorded exact/TF-IDF audit, but that is
  not proof against paraphrases, undocumented derivations or model pretraining exposure.
- **Measurement:** parser warnings are nonfatal; persistent kernels accumulate definitions;
  IR extraction is not the grammar parser; action embeddings ignore some agent/type semantics.
  Flow depends on semantic correspondence and projection, not behavior-preserving equivalence.
  MiniLM is used both for C retrieval and for semantic evaluation; this is not an independent
  human assessment of workflow fidelity. The separate hand-crafted embedding diagnostic
  illustrates limitations but does not quantify metric error in the 500-workflow benchmark.
- **Evaluation selection:** valid-only means condition on different subsets; overall zeros
  intertwine syntax and reconstruction. Corrected Gemma 4 B has no unresolved validity.
- **Configuration:** providers, tokenizer, backend precision, output budgets, invocation
  concurrency and unversioned server revisions differ; temperature0 is not deterministic proof.
- **Retrieval:** exactly2 full examples can vary widely in token size; no demonstration
  count ablation; passage relevance need not match control structure; max pooling may privilege
  a short relevant window rather than complete workflow analogy.
- **Inference:** one recorded generation per primary cell/case; server variability and rerun
  effects are unmeasured. Gemma recovery changes budget and retry policy selectively.
- **Statistics:** bootstrap CIs/McNemar are unadjusted and exploratory; many pairs, strata
  and post hoc best-method selections invite optimistic interpretation.
- **Cost/runtime:** recorded response cost may omit lost/billed failed attempts; cached
  discounts, latency drift, coordinator overhead and queue limits make 74k extrapolation uncertain.
  No 74k generation run, complete billing invoice, parser-throughput benchmark or hardware
  energy price is claimed.

## 18. Reproducibility and artifact inventory

### 18.1 Authoritative artifacts and historical/default distinctions

SQL `state.sqlite` is authoritative for old standard A/B generations; selected raw score
CSVs/JSON and raw diagnostics govern no-repair comparisons. New generation/evaluation JSONL
is authoritative per workflow. Saved run configurations, not current defaults, establish
historic model/decoding. Existing README reports provide context, never override completed
raw results. A/B standard runs may store repaired outputs too; only `raw_response` and raw
evaluation scores enter these tables. Gemma 4 B replaces the 30 original token-limited
outputs with validated raw higher-budget retries; original scores remain in Section 12.2.

The audit compares recomputed scores with saved aggregate JSON reports. Older Gemma 4 B
reports may still reflect the original token-limited run rather than the corrected results
used here. It also identified methodological/reporting limitations:
legacy Gemma C lacks explicit inline scoring-policy metadata;
`README_EXPERIMENTS.md` now points to a different 200 no-decision default, not revised500;
some old reports contain pending statements despite completed files; Nemotron/Qwen
"end-to-end" excludes unmeasured reused retrieval; final-invocation wall time is not a full
resumed-run throughput measure. None of the underlying artifacts was changed to reconcile this.

| Model | Method | Run directory | Evidence scope |
|---|---|---|---|
| Gemma 4 | A | [experiments/gemma4_31b_deepinfra/zero_shot/run_001](experiments/gemma4_31b_deepinfra/zero_shot/run_001) | 500 completed raw/no-repair scores |
| Gemma 4 | B | [experiments/gemma4_31b_deepinfra/few_shot/run_002](experiments/gemma4_31b_deepinfra/few_shot/run_002) + [rag_experiments/results/gemma4_31b_deepinfra/few_shot_token_recovery_32768](rag_experiments/results/gemma4_31b_deepinfra/few_shot_token_recovery_32768) | 500 completed raw/no-repair scores; 30 higher-budget retry replacements |
| Gemma 4 | C | [experiments/rag_retrieval/results/20261102T100547Z_gemma4_31b_deepinfra_k2_b22ef6db](experiments/rag_retrieval/results/20261102T100547Z_gemma4_31b_deepinfra_k2_b22ef6db) | 500 completed raw/no-repair scores |
| Gemma 4 | D | [rag_experiments/results/gemma4_31b_deepinfra/dense_500](rag_experiments/results/gemma4_31b_deepinfra/dense_500) | 500 completed raw/no-repair scores |
| Gemma 4 | E | [rag_experiments/results/gemma4_31b_deepinfra/hybrid_500](rag_experiments/results/gemma4_31b_deepinfra/hybrid_500) | 500 completed raw/no-repair scores |
| Gemma 4 | F | [rag_experiments/results/gemma4_31b_deepinfra/hybrid_rerank_500](rag_experiments/results/gemma4_31b_deepinfra/hybrid_rerank_500) | 500 completed raw/no-repair scores |
| DeepSeek | A | [experiments/deepseek_relace/zero_shot/run_009](experiments/deepseek_relace/zero_shot/run_009) | 500 completed raw/no-repair scores |
| DeepSeek | B | [experiments/deepseek_relace/few_shot/run_011](experiments/deepseek_relace/few_shot/run_011) | 500 completed raw/no-repair scores |
| DeepSeek | C | [experiments/rag_retrieval/results/deepseek_k2_parallel_v2](experiments/rag_retrieval/results/deepseek_k2_parallel_v2) | 500 completed raw/no-repair scores |
| DeepSeek | D | [rag_experiments/results/dense_500](rag_experiments/results/dense_500) | 500 completed raw/no-repair scores |
| DeepSeek | E | [rag_experiments/results/hybrid_500](rag_experiments/results/hybrid_500) | 500 completed raw/no-repair scores |
| DeepSeek | F | [rag_experiments/results/hybrid_rerank_500](rag_experiments/results/hybrid_rerank_500) | 500 completed raw/no-repair scores |
| Nemotron | A | [rag_experiments/results/nemotron_together/zero_shot_500](rag_experiments/results/nemotron_together/zero_shot_500) | 500 completed raw/no-repair scores |
| Nemotron | B | [rag_experiments/results/nemotron_together/few_shot_500](rag_experiments/results/nemotron_together/few_shot_500) | 500 completed raw/no-repair scores |
| Nemotron | C | [rag_experiments/results/nemotron_together/minilm_500](rag_experiments/results/nemotron_together/minilm_500) | 500 completed raw/no-repair scores |
| Nemotron | D | [rag_experiments/results/nemotron_together/dense_500](rag_experiments/results/nemotron_together/dense_500) | 500 completed raw/no-repair scores |
| Nemotron | E | [rag_experiments/results/nemotron_together/hybrid_500](rag_experiments/results/nemotron_together/hybrid_500) | 500 completed raw/no-repair scores |
| Nemotron | F | [rag_experiments/results/nemotron_together/hybrid_rerank_500](rag_experiments/results/nemotron_together/hybrid_rerank_500) | 500 completed raw/no-repair scores |
| Qwen | A | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/zero_shot_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/zero_shot_500) | 500 completed raw/no-repair scores |
| Qwen | B | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/few_shot_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/few_shot_500) | 500 completed raw/no-repair scores |
| Qwen | C | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/minilm_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/minilm_500) | 500 completed raw/no-repair scores |
| Qwen | D | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/dense_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/dense_500) | 500 completed raw/no-repair scores |
| Qwen | E | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/hybrid_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/hybrid_500) | 500 completed raw/no-repair scores |
| Qwen | F | [rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/hybrid_rerank_500](rag_experiments/results/qwen3_30b_a3b_instruct_2507_siliconflow/hybrid_rerank_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | A | [rag_experiments/results/gemma3_12b_deepinfra/zero_shot_500](rag_experiments/results/gemma3_12b_deepinfra/zero_shot_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | B | [rag_experiments/results/gemma3_12b_deepinfra/few_shot_500](rag_experiments/results/gemma3_12b_deepinfra/few_shot_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | C | [rag_experiments/results/gemma3_12b_deepinfra/minilm_500](rag_experiments/results/gemma3_12b_deepinfra/minilm_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | D | [rag_experiments/results/gemma3_12b_deepinfra/dense_500](rag_experiments/results/gemma3_12b_deepinfra/dense_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | E | [rag_experiments/results/gemma3_12b_deepinfra/hybrid_500](rag_experiments/results/gemma3_12b_deepinfra/hybrid_500) | 500 completed raw/no-repair scores |
| Gemma 3 12B | F | [rag_experiments/results/gemma3_12b_deepinfra/hybrid_rerank_500](rag_experiments/results/gemma3_12b_deepinfra/hybrid_rerank_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | A | [rag_experiments/results/ministral3_14b_openrouter_auto/zero_shot_500](rag_experiments/results/ministral3_14b_openrouter_auto/zero_shot_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | B | [rag_experiments/results/ministral3_14b_openrouter_auto/few_shot_500](rag_experiments/results/ministral3_14b_openrouter_auto/few_shot_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | C | [rag_experiments/results/ministral3_14b_openrouter_auto/minilm_500](rag_experiments/results/ministral3_14b_openrouter_auto/minilm_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | D | [rag_experiments/results/ministral3_14b_openrouter_auto/dense_500](rag_experiments/results/ministral3_14b_openrouter_auto/dense_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | E | [rag_experiments/results/ministral3_14b_openrouter_auto/hybrid_500](rag_experiments/results/ministral3_14b_openrouter_auto/hybrid_500) | 500 completed raw/no-repair scores |
| Ministral 3 14B | F | [rag_experiments/results/ministral3_14b_openrouter_auto/hybrid_rerank_500](rag_experiments/results/ministral3_14b_openrouter_auto/hybrid_rerank_500) | 500 completed raw/no-repair scores |

Additional evidence/support:

- [Source artifact inventory](report_support/source_inventory.json).
- [Recomputed aggregates, statistics and projections inputs](report_support/evidence_summary.json).
- [Exact 74k cost, token and idealized-runtime projections](report_support/projections_74000.json).
- [Diagnostic counts and exact top messages](report_support/parser_error_inventory.json).
- [Post hoc case study records](report_support/case_studies.json).
- [Report-support script](report_support/build_benchmark_report.py) and SVG figures in
  [report_support/assets](report_support/assets).
- [Model registry](configs/models.json), [DeepSeek config](rag_experiments/config.json),
  [Gemma config](rag_experiments/config_gemma.json),
  [Nemotron config](rag_experiments/config_nemotron.json), [Qwen config](rag_experiments/config_qwen.json),
  [Gemma 3 12B config](rag_experiments/config_gemma3_12b_deepinfra.json).
- [Original experiment README](README_EXPERIMENTS.md),
  [isolated RAG README](experiments/rag_retrieval/README.md),
  [advanced RAG README](rag_experiments/README.md),
  [fine-tuning README](finetuning/README.md).

### 18.2 Reproduce this document without model calls

From the project root using the existing virtual environment:

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python report_support/build_benchmark_report.py
```

This reads saved source artifacts and recalculates summaries, paired statistics,
strata, diagnostic counts and 74k projections. It only writes `benchmark_report_500.md` and
`report_support/` outputs; it does not start inference, paid HTTP calls, syntax kernels,
training, repair or prediction generation. IR extraction is reused offline. The bootstrap
uses seed42/10,000 draws; selection audit uses seed42/TF-IDF0.8; reranker revision and
model, dataset and prompt metadata are saved in the original configuration artifacts.

### 18.3 Actual experiment entry points (paid generation: reference only)

Do not run the following merely to regenerate this document. Existing runs reject changed
configurations and must be resumed or given a fresh isolated output directory.

```bash
# DeepSeek/Gemma online advanced retrieval: select the matching config.
.venv/bin/python rag_experiments/run_experiment.py   --config rag_experiments/config_gemma.json   --method hybrid --limit 500 --allow-paid --concurrency 20 --resume

# Frozen six-method Nemotron/Qwen replication.
.venv/bin/python rag_experiments/run_replication.py   --config rag_experiments/config_qwen.json   --method hybrid --limit 500 --allow-paid --concurrency 20 --resume

# Saved-output evaluation only (no generation API).
.venv/bin/python rag_experiments/run_replication.py   --config rag_experiments/config_qwen.json --method hybrid --limit 500 --evaluate

# Existing per-model report: this writes that model's report, not raw generations.
.venv/bin/python rag_experiments/report.py --config rag_experiments/config_qwen.json
```

Those public CLIs/configs are real existing project paths. API credentials belong only in
the environment, never report text or source files. Parallel requests share no target
reference information with the generator. A resumed run may reject subsequent source changes;
that protection is part of reproducibility, not permission to alter saved configurations.

## 19. Conclusions

The benchmark supports using retrieved demonstrations to improve natural-language-to-SysML
generation, particularly versus model-specific poor fixed few-shot outcomes. It does
**not** establish a universal superiority ordering from dense to hybrid to reranking.
Gemma 4 yields the best syntax, DeepSeek offers a low-cost/fast comparison point and
highest overall Action at F, and Qwen offers the highest reported overall Flow at F with
lower parser yield. Nemotron is fast but its primary syntax failure rate is substantial.
Ministral 3 14B zero-shot has the lowest recorded generation charge; its validity and
valid-only Action/Flow improve under Dense RAG (MiniLM), while fixed few-shot reduces its
validity. This is a model-dependent prompting pattern, not a universal advantage for examples.

The study characterizes differences across models and prompting/retrieval methods without
selecting one configuration. Gemma 4 B uses corrected selective-retry results throughout,
with original outcomes retained in the recovery audit and unequal budgets explicitly noted.
High parser validity or a slightly higher
mean does not establish semantic correctness for every collaboration workflow.
The resource extrapolations are estimates, not measured 74k invoices or guarantees of
complete end-to-end research cost.
