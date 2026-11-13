"""Description-only cached OpenRouter embeddings, BM25/RRF, and local reranking."""
from __future__ import annotations

import os
import time
from pathlib import Path

import numpy as np

from experiments.rag_retrieval.runner import (
    _api_call, append_jsonl, canonical_hash, load_json, run_lock, write_json,
)
from retrieval.keyword import tokenize

HERE = Path(__file__).resolve().parent


def stratified_counts(cfg):
    counts = cfg.get("stratum_counts", {"sequential": 1, "complex": 1})
    if (not isinstance(counts, dict) or set(counts) != {"sequential", "complex"}
            or any(type(value) is not int or value < 1 for value in counts.values())
            or sum(counts.values()) != cfg["top_k"]):
        raise ValueError("Stratum counts must be positive integers summing to top_k")
    return counts


def normalized(vectors):
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or not np.isfinite(array).all():
        raise ValueError("Invalid embedding matrix")
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    if np.any(norms == 0):
        raise ValueError("Zero embedding vector")
    return array / norms


def rank(scores, ids, count):
    return sorted(range(len(ids)), key=lambda i: (-float(scores[i]), ids[i]))[:count]


def reciprocal_rank_fusion(rankings, k=60):
    if k <= 0:
        raise ValueError("rrf_k must be positive")
    scores = {}
    for ranking in rankings:
        for position, identifier in enumerate(dict.fromkeys(ranking), 1):
            scores[identifier] = scores.get(identifier, 0.0) + 1 / (k + position)
    return sorted(scores, key=lambda identifier: (-scores[identifier], identifier)), scores


class EmbeddingClient:
    def __init__(self, cfg):
        import requests
        self.cfg = cfg
        self.session = requests.Session()

    def generate(self, texts):
        from experiment_runner.clients import FatalError, TransientError, _post
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise FatalError("OPENROUTER_API_KEY is not set")
        response = _post(self.session, "https://openrouter.ai/api/v1/embeddings",
                         json_body={"model": self.cfg["embedding_model"], "input": texts,
                                    "dimensions": self.cfg["embedding_dimensions"],
                                    "encoding_format": "float"},
                         headers={"Authorization": f"Bearer {key}"}, timeout=120)
        payload = response.json()
        data = payload.get("data", [])
        if sorted(item["index"] for item in data) != list(range(len(texts))):
            raise TransientError("Embedding response indices are missing or duplicated")
        vectors = normalized([item["embedding"] for item in sorted(data, key=lambda x: x["index"])])
        if vectors.shape[1] != self.cfg["embedding_dimensions"]:
            raise FatalError("Embedding dimensions do not match configuration")
        usage = payload.get("usage", {})
        return vectors, usage


class DenseCache:
    def __init__(self, cfg, paid=False):
        self.cfg, self.paid = cfg, paid
        identity = {key: cfg[key] for key in ("embedding_model", "embedding_dimensions")}
        cache_base = Path(cfg.get("embedding_cache_dir", HERE / "cache"))
        if not cache_base.is_absolute():
            cache_base = HERE.parent / cache_base
        if not cache_base.resolve().is_relative_to(HERE.parent):
            raise ValueError("Embedding cache must be inside the repository")
        self.root = cache_base / canonical_hash(identity)[:20]
        self.root.mkdir(parents=True, exist_ok=True)
        self.identity = identity

    def encode(self, texts):
        with run_lock(self.root):
            return self._encode(texts)

    def _encode(self, texts):
        vectors, missing = {}, {}
        for text in texts:
            key = canonical_hash({"text": text, **self.identity})
            path = self.root / f"{key}.json"
            if path.exists():
                vectors[text] = load_json(path)["embedding"]
            else:
                missing[text] = (key, path)
        if missing and not self.paid:
            raise RuntimeError("Embedding cache incomplete. Paid calls require --allow-paid.")
        if missing:
            import tiktoken
            tokenizer = tiktoken.get_encoding("cl100k_base")
            for text in missing:
                if len(tokenizer.encode(text)) > self.cfg["embedding_max_tokens"]:
                    raise ValueError("Embedding input exceeds model limit; text will not be truncated")
            client = EmbeddingClient(self.cfg)
            try:
                pending = list(missing)
                for start in range(0, len(pending), self.cfg["embedding_batch_size"]):
                    batch = pending[start:start + self.cfg["embedding_batch_size"]]
                    (array, usage), attempts, errors, seconds = _api_call(client, batch, {})
                    tokens = usage.get("prompt_tokens", usage.get("total_tokens"))
                    append_jsonl(self.root / "usage.jsonl", {
                        "text_hashes": [missing[text][0] for text in batch],
                        "usage": usage, "attempts": attempts, "errors": errors,
                        "seconds": seconds, "reported_cost": usage.get("cost"),
                        "estimated_cost": (tokens * self.cfg["embedding_price_per_million"] / 1e6
                                           if tokens is not None else None)})
                    for text, vector in zip(batch, array):
                        vectors[text] = vector.tolist()
                        write_json(missing[text][1], {"embedding": vector.tolist(),
                                                     "text_sha256": canonical_hash(text),
                                                     **self.identity})
            finally:
                client.session.close()
        result = normalized([vectors[text] for text in texts])
        if result.shape != (len(texts), self.cfg["embedding_dimensions"]):
            raise ValueError("Cached embedding dimensions do not match configuration")
        return result


class LocalReranker:
    def __init__(self, cfg):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(cfg["reranker"], revision=cfg["reranker_revision"],
                                  cache_folder=str(HERE / "cache" / "reranker"),
                                  trust_remote_code=False)
        self.tokenizer = self.model.tokenizer
        self.max_length = self.model.max_length
        self.revision = getattr(self.model.model.config, "_commit_hash", None)
        if not self.max_length or self.max_length > 100000:
            self.max_length = self.model.model.config.max_position_embeddings

    def score(self, query, descriptions):
        # Long descriptions are covered by explicit overlapping windows, never silently truncated.
        q = self.tokenizer.encode(query, add_special_tokens=False)
        specials = self.tokenizer.num_special_tokens_to_add(pair=True)
        qsize = min(128, (self.max_length - specials) // 2)
        qwindows = [q[i:i + qsize] for i in range(0, max(1, len(q)), qsize)]
        pairs, owners = [], []
        overflow_splits = 0
        for index, description in enumerate(descriptions):
            tokens = self.tokenizer.encode(description, add_special_tokens=False)
            for window in qwindows:
                width = self.max_length - len(window) - specials
                stride = max(1, width - min(64, width // 4))
                for start in range(0, max(1, len(tokens)), stride):
                    candidate = tokens[start:start + width]
                    pending = [(window, candidate)]
                    while pending:
                        query_tokens, candidate_tokens = pending.pop()
                        pair = (self.tokenizer.decode(query_tokens),
                                self.tokenizer.decode(candidate_tokens))
                        if len(self.tokenizer.encode(*pair)) <= self.max_length:
                            pairs.append(pair)
                            owners.append(index)
                            continue
                        # WordPiece decoding is not length-preserving. Cover both
                        # halves of an oversized window instead of truncating it.
                        if len(candidate_tokens) >= len(query_tokens) and len(candidate_tokens) > 1:
                            middle = len(candidate_tokens) // 2
                            pending.extend([(query_tokens, candidate_tokens[middle:]),
                                            (query_tokens, candidate_tokens[:middle])])
                        elif len(query_tokens) > 1:
                            middle = len(query_tokens) // 2
                            pending.extend([(query_tokens[middle:], candidate_tokens),
                                            (query_tokens[:middle], candidate_tokens)])
                        else:
                            raise ValueError("Reranking token cannot fit in the model's pair window")
                        overflow_splits += 1
        values = np.asarray(self.model.predict(pairs, show_progress_bar=False)).reshape(-1)
        result = np.full(len(descriptions), -np.inf)
        for owner, score in zip(owners, values):
            result[owner] = max(result[owner], float(score))
        if not np.isfinite(result).all():
            raise ValueError("Invalid reranker scores")
        return result, {"pair_windows": len(pairs), "pooling": "max", "revision": self.revision,
                        "query_window_tokens": qsize, "model_max_length": self.max_length,
                        "overflow_splits": overflow_splits}


class Retriever:
    def __init__(self, rows, embeddings, cfg, reranker=None):
        from rank_bm25 import BM25Okapi
        self.rows, self.cfg, self.reranker = rows, cfg, reranker
        self.ids = [row["id"] for row in rows]
        self.embeddings = normalized(embeddings)
        self.bm25 = BM25Okapi([tokenize(row["input"]) for row in rows])
        if cfg.get("retrieval_policy") == "rag_stratified":
            if not cfg.get("local_embeddings"):
                raise ValueError("rag_stratified requires local embeddings")
            stratified_counts(cfg)
            strata = {row["metadata"].get("rag_stratum") for row in rows}
            if strata != {"sequential", "complex"}:
                raise ValueError("rag_stratified requires only sequential and complex corpus rows")

    def retrieve(self, query, vector, method, exclude_id=None):
        if method not in ("dense", "hybrid", "hybrid_rerank"):
            raise ValueError(method)
        stratified = self.cfg.get("retrieval_policy") == "rag_stratified"
        if stratified and method != "dense":
            raise ValueError("rag_stratified supports dense retrieval only")
        start = time.perf_counter()
        # Duplicate identity/text removal never consults SysML.
        eligible, seen_ids, seen_texts = [], set(), set()
        from experiments.rag_retrieval.corpus import normalize
        for i, row in enumerate(self.rows):
            text = normalize(row["input"])
            origin = row["origin"]
            if (row["id"] == exclude_id or origin == exclude_id or text == normalize(query)
                    or origin in seen_ids or text in seen_texts):
                continue
            eligible.append(i)
            seen_ids.add(origin)
            seen_texts.add(text)
        ids = [self.ids[i] for i in eligible]
        cosine = self.embeddings[eligible] @ normalized([vector])[0]
        if stratified:
            selected = []
            choices = []
            counts = stratified_counts(self.cfg)
            for stratum in ("sequential", "complex"):
                candidates = [
                    j for j, i in enumerate(eligible)
                    if self.rows[i]["metadata"]["rag_stratum"] == stratum
                ]
                if len(candidates) < counts[stratum]:
                    raise ValueError(f"No eligible {stratum} quota for query {exclude_id}")
                ordered = sorted(candidates, key=lambda j: (-float(cosine[j]), ids[j]))
                for position, best in enumerate(ordered[:counts[stratum]], start=1):
                    selected.append(self.rows[eligible[best]])
                    choices.append({"id": ids[best], "stratum": stratum,
                                    "score": float(cosine[best]), "rank": position})
            return selected, {
                "policy": "rag_stratified", "dense": choices,
                "selected_ids": [row["id"] for row in selected],
                "retrieval_seconds": time.perf_counter() - start,
                "reranking_seconds": 0.0, "reranking_api_cost": 0.0,
            }
        count = self.cfg["candidate_k"]
        dense = rank(cosine, ids, count)
        dense_ids = [ids[i] for i in dense]
        bm25, fused, rrf = [], [], {}
        if method != "dense":
            sparse = np.asarray(self.bm25.get_scores(tokenize(query)))[eligible]
            bm25 = rank(sparse, ids, count)
            fused, rrf = reciprocal_rank_fusion(
                [dense_ids, [ids[i] for i in bm25]], self.cfg["rrf_k"])
        lookup = {self.ids[i]: self.rows[i] for i in eligible}
        selected = dense_ids if method == "dense" else fused
        audit = {"dense": [{"id": ids[i], "rank": j + 1, "score": float(cosine[i])}
                           for j, i in enumerate(dense)],
                 "bm25": [{"id": ids[i], "rank": j + 1, "score": float(sparse[i])}
                          for j, i in enumerate(bm25)],
                 "rrf": [{"id": identifier, "score": rrf[identifier], "rank": j + 1}
                         for j, identifier in enumerate(fused)]}
        retrieval_seconds = time.perf_counter() - start
        rerank_seconds = 0.0
        if method == "hybrid_rerank":
            if self.reranker is None:
                raise RuntimeError("Reranker unavailable; refusing hybrid fallback")
            candidates = fused[:count]
            started = time.perf_counter()
            scores, metadata = self.reranker.score(query, [lookup[x]["input"] for x in candidates])
            ordered = rank(scores, candidates, len(candidates))
            selected = [candidates[i] for i in ordered]
            rerank_seconds = time.perf_counter() - started
            audit["rerank"] = [{"id": candidates[i], "rank": j + 1, "score": float(scores[i])}
                               for j, i in enumerate(ordered)]
            audit["reranker"] = metadata
        selected = selected[:2]
        if len(selected) != 2:
            raise ValueError("Fewer than two distinct eligible examples")
        return [lookup[x] for x in selected], {
            **audit, "selected_ids": selected, "retrieval_seconds": retrieval_seconds,
            "reranking_seconds": rerank_seconds, "reranking_api_cost": 0.0}
