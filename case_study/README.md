# Case studies

`workflows/` and `advanced/workflows/` contain the controlled inputs used for
the benchmark similarity metrics. Their saved results are in the corresponding
`results/` directories. Both scripts use `eval.metrics.evaluate_sysml_similarity`.

These workflows use MOSAICO types, unlike the benchmark's minimal-format
workflows. Kernel validation therefore requires a SysML kernel and an
external `MOSAICO.sysml`:

```bash
python case_study/run_case_study.py --mosaico /path/to/MOSAICO.sysml
python case_study/advanced/run_advanced_case_study.py --mosaico /path/to/MOSAICO.sysml
```

Use `--skip-kernel` instead to compute similarity without syntax validation.
Both scripts overwrite their saved results; copy the case-study directory
first if the existing results must be preserved. They do not rewrite workflows.
