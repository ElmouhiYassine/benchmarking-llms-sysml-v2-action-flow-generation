"""Resumable generation infrastructure for SysML v2 workflow experiments.

Generation (this package) is strictly separated from evaluation
(`experiment_runner.evaluation`): generation stores complete records in SQLite
and never computes metrics; evaluation reads those records and never calls an LLM.
"""
