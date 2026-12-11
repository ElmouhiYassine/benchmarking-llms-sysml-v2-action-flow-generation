"""Evaluator registry. Evaluators are thin adapters over the existing evaluation code.

Heavy dependencies (Jupyter kernel, sentence-transformers) are imported lazily, only when
an evaluator is opened. No evaluator ever calls an LLM. New metrics are added by
registering a new evaluator class here (and bumping its version id when behaviour changes).
"""
from __future__ import annotations

import logging
from pathlib import Path

from .util import ROOT

logger = logging.getLogger("experiment")


class Evaluator:
    name = ""
    depends_on: tuple = ()

    def open(self):
        pass

    def close(self):
        pass

    def evaluate(self, record: dict, context: dict):
        """Return (metrics_dict, status) with status in {'ok', 'skipped'}."""
        raise NotImplementedError


class SyntacticValidity(Evaluator):
    """Kernel validity of the raw and post-repair SysML.

    Two persistent kernels are started lazily on first use: one only ever sees raw texts, the
    other only repaired texts. Like the original single-kernel evaluation, definitions accumulate
    within a kernel across workflows, but raw and repaired variants can never contaminate each
    other. A kernel is restarted only after an exception.
    """
    name = "syntactic_validity"
    VARIANTS = ("repaired", "raw")

    def __init__(self, mosaico_path=ROOT / "library" / "MOSAICO.sysml", validation_timeout=60,
                 load_mosaico_library=True):
        if validation_timeout <= 0:
            raise ValueError("validation_timeout must be positive")
        if type(load_mosaico_library) is not bool:
            raise TypeError("load_mosaico_library must be a bool")
        self.mosaico_path = Path(mosaico_path)
        self.validation_timeout = validation_timeout
        self.load_mosaico_library = load_mosaico_library
        self._kernels = {}

    def open(self):
        pass

    def close(self):
        for variant in list(self._kernels):
            self._stop(variant)

    def _start(self, variant):
        from utils.sysml import start_sysml_kernel

        km, kc = start_sysml_kernel()
        if self.load_mosaico_library:
            from utils.sysml import load_mosaico_library
            try:
                load_mosaico_library(kc, self.mosaico_path)
            except Exception:
                km.shutdown_kernel(now=True)
                raise
        self._kernels[variant] = (km, kc)
        return kc

    def _stop(self, variant):
        km, kc = self._kernels.pop(variant, (None, None))
        if km is not None:
            try:
                kc.stop_channels()
            finally:
                km.shutdown_kernel(now=True)

    def _check(self, text, variant="repaired"):
        """Returns (status, result) from the persistent kernel of this variant."""
        from utils.sysml import check_sysml

        if not (text or "").strip():
            return "empty", {"valid": False, "errors": ["Empty generation"], "warnings": []}
        try:
            kc = self._kernels[variant][1] if variant in self._kernels else self._start(variant)
            return "ok", check_sysml(kc, text, timeout=self.validation_timeout)
        except TimeoutError as exc:
            logger.warning("SysML validation timed out (%s); restarting kernel: %s", variant, exc)
            self._stop(variant)
            return "timeout", {"valid": None, "errors": [str(exc)], "warnings": []}
        except Exception as exc:
            self._stop(variant)
            return "exception", {"valid": False, "errors": [f"Validator exception: {exc}"], "warnings": []}

    @staticmethod
    def _raw_text(record):
        """(source, raw SysML) for the pre-repair variant; None for JSON-converted runs."""
        if record.get("_json_format"):
            return "not_applicable", None
        artifact = record.get("_direct_artifact")
        if artifact is not None and artifact.get("raw_sysml") is not None:
            return "artifact", artifact["raw_sysml"]
        from .extract import extract_sysml

        return "extracted_raw_response", extract_sysml(record.get("raw_response") or "")

    def evaluate(self, record, context):
        generated = record.get("generated_sysml") or ""
        status, result = self._check(generated)
        context["valid"] = bool(result["valid"])
        metrics = {"valid": result["valid"], "errors": result["errors"], "warnings": result["warnings"]}

        source, raw = self._raw_text(record)
        metrics["post_repair_status"] = status
        metrics["raw_source"] = source
        if source == "not_applicable":
            raw_status, raw_result = "not_applicable", None
        elif raw == generated:
            raw_status, raw_result = status, result
        else:
            raw_status, raw_result = self._check(raw, "raw")
        metrics["raw_status"] = raw_status
        metrics["raw_valid"] = None if raw_result is None else raw_result["valid"]
        metrics["raw_errors"] = [] if raw_result is None else raw_result["errors"]
        metrics["raw_warnings"] = [] if raw_result is None else raw_result["warnings"]
        repair = (record.get("_direct_artifact") or {}).get("repair") or {}
        if repair:
            kinds = {}
            for item in repair.get("repairs") or []:
                kind = item.get("type", "unknown") if isinstance(item, dict) else "unknown"
                kinds[kind] = kinds.get(kind, 0) + 1
            metrics["repair_applied"] = bool(repair.get("repair_applied"))
            metrics["repair_type_counts"] = kinds
            metrics["repair_remaining_errors"] = len(repair.get("remaining_errors") or [])
            metrics["repair_version"] = repair.get("repair_version")
        broken = (raw_result is not None and raw_result["valid"] is True
                  and result["valid"] is False)
        metrics["broken_by_repair"] = bool(broken)
        if broken:
            logger.warning("%s: repair made kernel-valid raw SysML invalid: %s",
                           record.get("workflow_id"), "; ".join(result["errors"]) or "unknown error")
        return metrics, "ok"


class SemanticSimilarity(Evaluator):
    name = "semantic_similarity"
    depends_on = ("syntactic_validity",)

    def __init__(self, semantic_threshold=0.8, scoring="continuous"):
        self.semantic_threshold = semantic_threshold
        self.scoring = scoring

    def evaluate(self, record, context):
        # Same gating as the original scripts: only syntactically valid outputs are scored.
        if context.get("valid") is False:
            return {"reason": "syntactically invalid output"}, "skipped"
        from eval.evaluation_utils import extract_similarity_metrics
        from eval.metrics import evaluate_sysml_similarity

        result = evaluate_sysml_similarity(
            gold_sysml=record["reference_sysml"],
            generated_sysml=record["generated_sysml"],
            semantic_threshold=self.semantic_threshold,
            scoring=self.scoring,
            debug=False,
        )
        return extract_similarity_metrics(result), "ok"


REGISTRY = {
    SyntacticValidity.name: SyntacticValidity,
    SemanticSimilarity.name: SemanticSimilarity,
}


def create_evaluators(names, options=None) -> list[Evaluator]:
    options = options or {}
    unknown = [n for n in names if n not in REGISTRY]
    if unknown:
        raise ValueError(f"Unknown evaluators {unknown}; available: {sorted(REGISTRY)}")
    return [REGISTRY[n](**(options.get(n) or {})) for n in names]
