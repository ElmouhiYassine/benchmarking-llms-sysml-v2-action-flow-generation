"""Prompt construction for zero-shot, few-shot and RAG generation.

Prompt text is produced by the builders in prompts/few_shot_detailed_description.py (separate system and user prompts);
this module only records what was used (examples, scores, snapshots) and adds leakage guards.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Optional

from prompts.few_shot_detailed_description import (
    FIXED_EXAMPLES,
    build_prompts,
)

from .dataset import check_leakage, resolve_path
from .util import ROOT, fingerprint, sha256_file

PROMPT_SOURCE = ROOT / "prompts" / "few_shot_detailed_description.py"
USER_PLACEHOLDER = "<<WORKFLOW_DESCRIPTION>>"
STRATEGIES = ("zero_shot", "few_shot", "rag")


@dataclass
class PromptBundle:
    system_prompt: str
    user_prompt: str
    few_shot_examples: Optional[list] = None
    retrieved_examples: Optional[list] = None
    retrieval_config: Optional[dict] = None


def _example_record(order, ex):
    return {
        "order": order,
        "id": ex.get("id"),
        "origin": ex.get("origin"),
        "description": ex["input"],
        "sysml": ex["target"],
        **({"similarity": ex["similarity"]} if "similarity" in ex else {}),
    }


def _base_snapshot(prompts: tuple) -> dict:
    system, template = prompts
    return {
        "builder": "prompts.few_shot_detailed_description",
        "source_file": PROMPT_SOURCE.relative_to(ROOT).as_posix(),
        "source_sha256": sha256_file(PROMPT_SOURCE),
        "system_prompt": system,
        "user_template": template,
        "user_placeholder": USER_PLACEHOLDER,
    }


class ZeroShotStrategy:
    name = "zero_shot"

    def __init__(self, strategy_cfg, test_rows, leakage_policy):
        pass

    def snapshot(self) -> dict:
        return {"prompt": _base_snapshot(build_prompts(USER_PLACEHOLDER, include_examples=False))}

    def setup(self) -> None:
        pass

    def build(self, row) -> PromptBundle:
        system, user = build_prompts(row["description"], include_examples=False)
        return PromptBundle(system, user)


class FewShotStrategy:
    name = "few_shot"

    def __init__(self, strategy_cfg, test_rows, leakage_policy):
        self.examples = [
            {"id": f"fixed_example_{i}", "origin": None, **ex}
            for i, ex in enumerate(FIXED_EXAMPLES, start=1)
        ]
        # Fixed examples are part of the prompt, so overlap can never be silently excluded.
        check_leakage(test_rows, self.examples, "error", "few-shot examples")

    def snapshot(self) -> dict:
        return {
            "prompt": _base_snapshot(build_prompts(USER_PLACEHOLDER)),
            "few_shot": {
                "selection": "fixed_examples",
                "examples": [_example_record(i, e) for i, e in enumerate(self.examples, start=1)],
            },
        }

    def setup(self) -> None:
        pass

    def build(self, row) -> PromptBundle:
        system, user = build_prompts(row["description"])
        return PromptBundle(
            system, user, few_shot_examples=[_example_record(i, e) for i, e in enumerate(self.examples, start=1)]
        )


class RagStrategy:
    name = "rag"

    def __init__(self, strategy_cfg, test_rows, leakage_policy):
        from data.loaders import load_quality_instances

        corpus_cfg = strategy_cfg["corpus"]
        self.method = strategy_cfg.get("retrieval_method", "semantic")
        if self.method not in ("semantic", "keyword"):
            raise ValueError(f"Unsupported retrieval_method: {self.method}")
        self.embedding_model = strategy_cfg.get("embedding_model", "all-MiniLM-L6-v2")
        self.top_k = int(strategy_cfg.get("top_k", 2))
        self.min_score = int(strategy_cfg.get("min_score", 1))
        self.corpus_id = corpus_cfg["id"]
        self.input_field = corpus_cfg.get("input_field", "detailed_description")

        pool = []
        for path in corpus_cfg["paths"]:
            pool.extend(load_quality_instances(resolve_path(path), input_field=self.input_field))
        ids = [p["id"] for p in pool]
        if len(set(ids)) != len(ids):
            raise ValueError(f"Retrieval corpus {self.corpus_id} contains duplicate example ids")
        self.corpus, self.excluded_ids = check_leakage(test_rows, pool, leakage_policy, "retrieval-corpus examples")
        if not self.corpus:
            raise ValueError(f"Retrieval corpus {self.corpus_id} is empty after leakage filtering")
        self.corpus_fingerprint = fingerprint([[c["id"], c["input"], c["target"]] for c in self.corpus])
        self._retriever = None
        self._lock = threading.Lock()

    def retrieval_config(self) -> dict:
        return {
            "method": self.method,
            "embedding_model": self.embedding_model if self.method == "semantic" else None,
            "top_k": self.top_k,
            "min_score": self.min_score if self.method == "keyword" else None,
            "retrieval_input": self.input_field,
            "corpus_id": self.corpus_id,
            "corpus_size": len(self.corpus),
            "corpus_fingerprint": self.corpus_fingerprint,
            "leakage_excluded_ids": self.excluded_ids,
            "exclusions_per_query": ["id", "origin", "description_text"],
        }

    def snapshot(self) -> dict:
        template = build_prompts(
            USER_PLACEHOLDER,
            examples=[{"input": "<<RETRIEVED_DESCRIPTION>>", "target": "<<RETRIEVED_SYSML>>"}],
        )
        return {"prompt": _base_snapshot(template), "rag": self.retrieval_config()}

    def setup(self) -> None:
        # Embedding weights are loaded only when a run actually starts.
        if self.method == "semantic" and self._retriever is None:
            from retrieval.semantic import SemanticRetriever

            retriever = SemanticRetriever(self.embedding_model)
            retriever.build_index(self.corpus)
            self._retriever = retriever

    def retrieve(self, row) -> list:
        query = row["description"]
        kwargs = dict(
            top_k=self.top_k,
            exclude_id=row["workflow_id"],
            exclude_origin=row["workflow_id"],
            exclude_text=query,
        )
        with self._lock:
            if self.method == "semantic":
                return self._retriever.retrieve_with_scores(query=query, **kwargs)
            from retrieval.keyword import keyword_score, retrieve_by_keywords

            found = retrieve_by_keywords(query=query, examples=self.corpus, min_score=self.min_score, **kwargs)
            return [{**ex, "similarity": float(keyword_score(query, ex["input"]))} for ex in found]

    def build(self, row) -> PromptBundle:
        retrieved = self.retrieve(row)
        system, user = build_prompts(row["description"], examples=retrieved)
        return PromptBundle(
            system,
            user,
            retrieved_examples=[_example_record(i, e) for i, e in enumerate(retrieved, start=1)],
            retrieval_config=self.retrieval_config(),
        )


_STRATEGY_CLASSES = {"zero_shot": ZeroShotStrategy, "few_shot": FewShotStrategy, "rag": RagStrategy}


def build_strategy(name: str, experiment_cfg: dict, test_rows: list[dict]):
    if name not in _STRATEGY_CLASSES:
        raise ValueError(f"Unknown strategy {name!r}; expected one of {list(STRATEGIES)}")
    strategy_cfg = (experiment_cfg.get("strategies") or {}).get(name) or {}
    return _STRATEGY_CLASSES[name](strategy_cfg, test_rows, experiment_cfg.get("leakage_policy", "error"))
