# Enriched SysML v2 dataset: semantic characterisation

> All numbers below were produced by `Analysis/enriched_pipeline.py` and `Analysis/enriched_report.py`. Category labels are **analyst-proposed from cluster keywords and examples; they are not manually validated** (see `tables/category_validation_samples.csv`).

## 1. Dataset composition

| dataset | workflows | percent_of_total | unique_origins | missing_descriptions | too_short_descriptions | unique_descriptions | duplicate_descriptions_beyond_first | n_words_mean | n_words_median | n_words_std | n_words_min | n_words_max | n_sentences_mean |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sopbench | 900 | 1.2 | 900 | 0 | 0 | 875 | 25 | 397.2 | 320.5 | 390.5 | 31.0 | 3805.0 | 28.0 |
| worfbench | 17667 | 23.6 | 17667 | 0 | 1 | 17663 | 4 | 61.3 | 53.0 | 31.6 | 5.0 | 310.0 | 3.9 |
| sapsam | 56159 | 75.2 | 56159 | 0 | 0 | 53849 | 2310 | 143.3 | 113.0 | 127.5 | 10.0 | 3704.0 | 9.8 |
| ALL | 74726 | 100.0 | 74726 | 0 | 1 | 72387 | 2339 | 126.9 | 96.0 | 128.0 | 5.0 | 3805.0 | 8.6 |

Loaded workflows: **74,726**; used in semantic clustering: **74,725** (excluded: 1 with a description shorter than the minimum word count). No record was deleted; exact duplicate descriptions are retained and flagged (`duplicate_descriptions_beyond_first`).

## 2. Description characteristics

Enriched descriptions are narrative process descriptions (`detailed_description` column). Token counts (model tokenizer): median 117, p95 392, max 4788. 10551 descriptions (14.12%) exceed the model window of 254 tokens and would have been truncated; they were split into overlapping chunks instead (see below).

Structural statistics (regex-based on the SysML text; see limitations):

| dataset | num_actions_mean | num_decisions_mean | num_forks_mean | num_joins_mean | pct_with_branching | pct_with_parallelism | pct_with_iteration |
|---|---|---|---|---|---|---|---|
| sopbench | 9.25 | 8.25 | 1.98 | 1.98 | 98.67 | 88.67 | 0.00 |
| worfbench | 3.82 | 0.00 | 0.40 | 0.39 | 0.00 | 37.10 | 0.00 |
| sapsam | 10.08 | 1.95 | 0.45 | 0.33 | 63.38 | 34.02 | 3.45 |
| ALL | 8.59 | 1.56 | 0.45 | 0.36 | 48.82 | 35.41 | 2.59 |

## 3. Embedding methodology

Model `sentence-transformers/all-MiniLM-L6-v2` on device `mps`; unit-normalised embeddings; long-text strategy `chunk` (64-token overlap; 90,250 chunks for 74,725 descriptions); pooling: length-weighted mean of chunk embeddings, L2-normalised. Only whitespace/markup normalisation was applied; wording, negation and terminology are untouched.

MiniLM vs MPNet on a shared random sample of 15,000 workflows (K=20): ARI=0.564, NMI=0.699, best-match purity MiniLM→MPNet=0.758; silhouette (cosine) MiniLM=0.061 vs MPNet=0.099; Davies–Bouldin MiniLM=3.54 vs MPNet=3.15.

## 4. Clustering methodology and choice of K

K-Means directly on the embeddings (cosine ≈ Euclidean on unit vectors), n_init=10, final K=20. Candidate K values were compared with silhouette (cosine, fixed 10k sample), Davies–Bouldin, size balance, seed-to-seed stability (ARI) and dataset NMI:

| k | silhouette_mean | davies_bouldin_mean | stability_ari_mean | nmi_with_dataset | smallest_cluster_pct | largest_cluster_pct |
|---|---|---|---|---|---|---|
| 5.000 | 0.057 | 3.608 | 0.709 | 0.384 | 3.766 | 29.514 |
| 6.000 | 0.063 | 3.589 | 0.596 | 0.361 | 3.512 | 26.398 |
| 7.000 | 0.057 | 3.740 | 0.557 | 0.324 | 3.517 | 25.464 |
| 8.000 | 0.033 | 3.585 | 0.666 | 0.331 | 3.471 | 26.088 |
| 9.000 | 0.038 | 3.713 | 0.683 | 0.301 | 3.486 | 19.032 |
| 10.000 | 0.045 | 3.753 | 0.564 | 0.296 | 3.490 | 18.737 |
| 11.000 | 0.044 | 3.755 | 0.584 | 0.288 | 2.800 | 17.740 |
| 12.000 | 0.049 | 3.703 | 0.564 | 0.280 | 2.517 | 17.519 |
| 13.000 | 0.053 | 3.651 | 0.543 | 0.291 | 2.468 | 17.903 |
| 14.000 | 0.053 | 3.586 | 0.565 | 0.288 | 2.462 | 16.076 |
| 15.000 | 0.057 | 3.616 | 0.577 | 0.283 | 2.458 | 16.035 |
| 16.000 | 0.059 | 3.533 | 0.667 | 0.282 | 2.390 | 15.968 |
| 17.000 | 0.063 | 3.452 | 0.704 | 0.272 | 2.389 | 13.220 |
| 18.000 | 0.063 | 3.455 | 0.681 | 0.278 | 2.387 | 12.029 |
| 19.000 | 0.065 | 3.430 | 0.716 | 0.275 | 1.215 | 11.893 |
| 20.000 | 0.068 | 3.386 | 0.703 | 0.269 | 1.208 | 10.860 |

Metrics were used as guidance only; the final K was chosen for interpretability (distinct, coherent keyword profiles).

## 5. Interpreted categories

`tables/category_mapping.csv` maps `cluster_id → category` (editable). Supporting keywords, representative and random examples are in `tables/cluster_keywords.csv` and `tables/cluster_representative_examples.csv`.

| cluster_id | category | n_workflows | supporting_keywords | explanation |
|---|---|---|---|---|
| 15 | API & Tool-Based Information Retrieval | 4776 | retrieving, api, retrieved, information, user, time, list, data, id, retrieval, tool, specific | WorFBench tool-use: retrieve data/lists/details via APIs (ToolBench, ToolAlpaca, SealTools) |
| 0 | Administrative Requests, Applications & Approvals | 5863 | student, application, protocol, request, manager, research, approval, applicant, response, test, complete, design | student/application/approval/research request handling (university, HR, inspections); examples mixed but dominated by request-review-approve flows |
| 7 | Airport & Travel Operations | 950 | passenger, security, luggage, screening, boarding, check-in, departure, security check, boarding pass, pass, security screening, luggage screening | passenger check-in, security/luggage screening, boarding |
| 17 | Calculation & Everyday Procedural Tasks | 5791 | calculating, number, calculated, total, added, complete, water, placed, total number, calculating total, cut, mixture | calculating totals, household/physical task steps (WikiHow, ALFWorld, Lumos math) |
| 3 | Data Lookup, Verification & Validation Checks | 5558 | successful, point, retrieval, database, user, check, login, coordinator, invoice, evaluates, second, request | database retrieval, login/user checks, success/failure checks, parallel check branches; holds 87% of SOPBench; heterogeneous and low confidence |
| 11 | Financial Services: Claims, Loans & Credit | 3030 | claim, claims, officer, claim rejected, recommendation, senior, claims officer, rejected, settlement, payment, supervisor, staff | insurance claims, settlement recommendation, rejection |
| 14 | Financial Services: Claims, Loans & Credit | 3811 | loan, application, loan application, credit, applicant, assessment, home, risk, officer, home loan, loan officer, approved | loan application, credit history, home loan, risk assessment, offer acceptance |
| 8 | Food Preparation & Restaurant Service | 2428 | meal, food, customer, order, pizza, preparation, pasta, waiter, salad, coordinator, cook, cake | meal, pizza, waiter, chef, dish preparation |
| 10 | Generic Process Flows (Domain-Agnostic) | 3982 | agent, activity, complete, task, activities, school, paths, agent agent, finished, final, splits, student | generic 'initial step / second step / agent / activity' narratives with no domain content (template-driven) |
| 12 | Generic Process Flows (Domain-Agnostic) | 5293 | coordinator, true, second, false, executes, point, initial, coordinator executes, final, task, initial coordinator, true coordinator | generic workflow-coordinator branch/condition narratives (Step A/B/C), no domain content |
| 13 | Generic Process Flows (Domain-Agnostic) | 5523 | coordinator, sequence, second, coordinator second, initial, final, finished, task, coordinator final, performing, coordinator performing, second coordinator | generic linear workflow-coordinator narratives (initial/second/final step) |
| 18 | Generic Process Flows (Domain-Agnostic) | 6445 | coordinator, coordinator evaluates, complete coordinator, complete, evaluates, risk, initialization, assessment, request, coordinator initializing, initializing, performing | coordinator-driven generic processes mixing risk/request/payment wording; no coherent domain |
| 5 | Healthcare, Pharmacy & Care Services | 1926 | patient, treatment, coordinator, dog, vaccinee, physician, nurse, examination, emergency, medical, hospital, patient coordinator | patient, treatment, physician, nurse, hospital, vaccination, veterinary grooming |
| 19 | Healthcare, Pharmacy & Care Services | 2359 | pharmacist, prescription, script, customer, doctor, details, unfilled, patient, check, software, data, drug | pharmacist, prescription, labels, customer notification |
| 1 | Order Processing & Purchasing | 5048 | order, stock, purchase, purchase order, product, warehouse, invoice, goods, products, received, order rejected, rejected | purchase order, stock, warehouse, invoice, delivery, shipment |
| 2 | Order Processing & Purchasing | 2533 | order, received, product, shipped, purchase, purchase order, invoice, order received, address, order confirmed, confirmed, received order | short purchase-order receive/confirm/ship/archive flows |
| 9 | Question Answering & Fact Identification | 2629 | identifying, country, identified, determined, located, determining, city, state, performer, location, county, place | WorFBench QA-style steps: identify country/location/performer/birthplace |
| 16 | Question Answering & Fact Identification | 1775 | choice, answer choices, choices, answer, choice selected, selected answer, choice selected answer, selected answer choices, identifying, selected, choice answer choices, choice answer | multiple-choice answer selection (answer choices in 98% of descriptions) |
| 6 | Retail Payment & Checkout | 3178 | payment, shopper, cashier, items, card, cash, customer, credit, credit card, item, payment method, method | payment method, cashier, credit card, trolley checkout |
| 4 | Web Shopping & Product Selection | 1827 | clicked, buy, searching, clicking, selected, product, buy button, size, button, user clicks, option, purchase | WebShop interactions: search, select size/colour, click buy |

## 6. Category distribution

![Distribution of workflow categories](figs/img.png)

*Workflow category distribution. [PDF version](figs/task_category_distribution.pdf).*

| category | n_workflows | percent | n_sopbench | n_worfbench | n_sapsam | pct_within_sopbench | pct_within_worfbench | pct_within_sapsam |
|---|---|---|---|---|---|---|---|---|
| Order Processing & Purchasing | 7581 | 10.1 | 1 | 37 | 7543 | 0.1 | 0.2 | 13.4 |
| Financial Services: Claims, Loans & Credit | 6841 | 9.2 | 11 | 30 | 6800 | 1.2 | 0.2 | 12.1 |
| Administrative Requests, Applications & Approvals | 5863 | 7.8 | 61 | 262 | 5540 | 6.8 | 1.5 | 9.9 |
| Calculation & Everyday Procedural Tasks | 5791 | 7.7 | 0 | 5225 | 566 | 0.0 | 29.6 | 1.0 |
| Data Lookup, Verification & Validation Checks | 5558 | 7.4 | 782 | 29 | 4747 | 86.9 | 0.2 | 8.5 |
| API & Tool-Based Information Retrieval | 4776 | 6.4 | 1 | 4527 | 248 | 0.1 | 25.6 | 0.4 |
| Question Answering & Fact Identification | 4404 | 5.9 | 0 | 4360 | 44 | 0.0 | 24.7 | 0.1 |
| Healthcare, Pharmacy & Care Services | 4285 | 5.7 | 0 | 189 | 4096 | 0.0 | 1.1 | 7.3 |
| Retail Payment & Checkout | 3178 | 4.3 | 30 | 117 | 3031 | 3.3 | 0.7 | 5.4 |
| Food Preparation & Restaurant Service | 2428 | 3.2 | 0 | 136 | 2292 | 0.0 | 0.8 | 4.1 |
| Web Shopping & Product Selection | 1827 | 2.4 | 0 | 1794 | 33 | 0.0 | 10.2 | 0.1 |
| Airport & Travel Operations | 950 | 1.3 | 0 | 5 | 945 | 0.0 | 0.0 | 1.7 |
| Generic Process Flows (Domain-Agnostic) | 21243 | 28.4 | 14 | 955 | 20274 | 1.6 | 5.4 | 36.1 |

Percentages sum to 100.00% (each workflow has exactly one primary category = the category of its K-Means cluster). Overall percentages are dominated by SAP-SAM (75% of workflows); use the per-dataset columns/figure for source-specific conclusions.

Figures: `figures/task_category_distribution.{png,pdf,svg}`, `task_category_bar_chart`, `category_distribution_by_dataset`, `embedding_by_category`, `embedding_by_cluster`, `cluster_size_distribution`, `description_length_distribution`.

## 7. Source bias and diversity

- NMI(cluster, dataset) = 0.257; Cramér's V = 0.685; NMI(cluster, sub-source) = 0.333.
- Share of descriptions beginning with the template phrase "The process begins": 98.1%.
- Near-duplicates (cosine ≥ 0.95): 27597 workflows (`tables/nearest_neighbor_similarity_by_dataset.csv`).
- Thematic diversity (normalised entropy of category distribution): overall 0.896; SOPBench 0.215, WorFBench 0.648, SAP-SAM 0.764.
- Largest category: Order Processing & Purchasing (10.1%); smallest: 1.3%.
- Thematic (categories), structural (`tables/category_structure_summary.csv`) and source diversity are reported separately.

## 8. Limitations

- Categories are unsupervised themes labelled by an analyst; no manual validation has been performed yet.
- Enriched descriptions are LLM-generated narratives with a recurring template, which can add stylistic signal to the embeddings.
- The datasets are business/process and tool-use workflows; categories describe the *domain of the process*, not necessarily software-engineering activity types.
- Structural features come from regular-expression counts on generated SysML, not a full parser; `has_iteration` relies on explicit `first A then B` edges and is a lower bound.
- 2-D PCA plots are illustrative and do not prove category separability.
