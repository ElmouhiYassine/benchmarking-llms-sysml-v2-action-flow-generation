# Benchmark metrics

`metrics.evaluate_sysml_similarity` invokes `workflow_parser.py`,
`semantic_metrics.py`, `semantic_flow_metrics.py` and `structural_metrics.py`.
The parser uses pattern-based extraction, not a complete SysML compiler.
Syntactic validity is checked separately through the Jupyter kernel.

Action Similarity embeds normalized action names using MiniLM, uses cosine
similarity and Hungarian one-to-one matching, and computes a weighted F1.
Workflow Similarity combines the defined start, end, action-to-action,
decision, fork and join components. A component absent from both sides is
undefined and excluded; a one-sided absence scores zero. Structural
Similarity compares normalized node, directed-edge and local-topology profiles
independently of action meaning. See the implementation for exact formulas,
matching, boundary and continuous-scoring behavior.

The evaluation fingerprint includes every Python file in this directory.
Removing experimental metric files changed that fingerprint even though the
benchmark metric implementation did not change. Historical evaluation
checkpoints cannot be resumed or rechecked under the new fingerprint; retain
the original code version for those checkpoints, or run a fresh evaluation.
