# Paper results and evidence

`paper_metrics.csv` contains the reconstructed overall scores for the
64,970-workflow full comparison and 1,000-workflow preliminary comparison.
Invalid workflows contribute zero to overall similarity. The 1,000-case
few-shot and RAG scores are selected by ID from the full runs. `scripts/paper_results.py`
checks the IDs, ScalarValues baseline JSONL hash, recheck coverage, validity
and required score fields before producing this table. It also checks the
latest JSONL rows against their CSV exports. The original recheck metadata
does not independently hash-pin the recheck JSONL.

Ministral zero-shot is omitted: its raw evaluation includes one unresolved
timeout. A session-only recheck of the other 999 rows reported no valid
outputs, but does not preserve enough error status to establish that all
rechecks completed definitively. The original summary's 0.0% should not be
treated as a verified 0/1,000.

The controlled benchmark-metric case-study outputs are in
`case_study/results/metrics.csv` and `case_study/advanced/results/metrics.csv`.
Files named `fauzan_*` and `new_metrics*` are alternative metrics and must not
be substituted for the benchmark values.

The original raw generation and evaluation artifacts, including prompt/task
snapshots, rechecks, provider audits, and session-only analyses, are preserved
in a local archive outside the repository and are not intended for inclusion
in the code release. They are not currently publicly hosted. These records
are required for independent row-level verification and for regenerating the
exact tables; the archive also contains earlier experiments and unreviewed
data. Contact and distribution arrangements have not been established.
The local archive has a `MANIFEST.sha256` covering its files.
