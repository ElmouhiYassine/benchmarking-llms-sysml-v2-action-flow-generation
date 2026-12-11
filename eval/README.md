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

`different_approach_metrics.py` and `new_metrics.py` are separate alternative
implementations, **not** the metric used for the reported full benchmark.
They remain present because existing code and tests reference them.
