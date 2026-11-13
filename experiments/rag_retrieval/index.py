"""Persistent normalized description embeddings and deterministic cosine retrieval."""
from __future__ import annotations

import json
import os
import hashlib
from importlib.metadata import version
from pathlib import Path

import numpy as np

class CorpusIndex:
    def __init__(self, examples, embedding_model, cache_dir, corpus_sha256, *,
                 eligible_ids=None, rebuild=False):
        from retrieval.semantic import SemanticRetriever

        self.examples = list(examples)
        self.eligible_ids = set(eligible_ids) if eligible_ids is not None else {
            row["id"] for row in self.examples
        }
        self.embedding_model = embedding_model
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.metadata_path = self.cache_dir / "index.json"
        self.embeddings_path = self.cache_dir / "embeddings.npy"
        self.backend_path = self.cache_dir / "faiss.index"
        self._retriever = SemanticRetriever(embedding_model)
        identity = {
            "corpus_sha256": corpus_sha256,
            "embedding_model": embedding_model,
            "description_only": True,
            "normalized": True,
            "ids_sha256": hashlib.sha256(
                "\n".join(row["id"] for row in self.examples).encode()).hexdigest(),
            "sentence_transformers_version": version("sentence-transformers"),
        }
        cached = None
        if not rebuild and self.metadata_path.exists() and self.embeddings_path.exists():
            saved = json.loads(self.metadata_path.read_text(encoding="utf-8"))
            if all(saved.get(k) == v for k, v in identity.items()):
                loaded = np.load(self.embeddings_path, allow_pickle=False)
                if loaded.ndim == 2 and loaded.shape[0] == len(self.examples):
                    cached = loaded.astype(np.float32, copy=False)
        self.cache_reused = cached is not None
        if cached is None:
            print(f"Encoding {len(self.examples)} NL descriptions with {embedding_model}.", flush=True)
            cached = self._retriever.model.encode(
                [r["input"] for r in self.examples], normalize_embeddings=True,
                convert_to_numpy=True, show_progress_bar=True,
            ).astype(np.float32)
            temp_embeddings = self.embeddings_path.with_suffix(".npy.tmp")
            with temp_embeddings.open("wb") as handle:
                np.save(handle, cached, allow_pickle=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_embeddings, self.embeddings_path)
            identity.update({"embedding_dimension": int(cached.shape[1]),
                             "backend": self._faiss_type() or "numpy"})
            self.metadata_path.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
        self.embeddings = cached
        self._retriever.examples = self.examples
        self._retriever.embeddings = cached
        self.backend = self._build_backend(rebuild=rebuild or not self.cache_reused)
        self._retriever.model.eval() if hasattr(self._retriever.model, "eval") else None

    @staticmethod
    def _faiss_type():
        try:
            import faiss
            return "faiss.IndexFlatIP"
        except ImportError:
            return None

    def _build_backend(self, *, rebuild):
        try:
            import faiss
        except ImportError:
            return "numpy"
        if not rebuild and self.backend_path.exists():
            try:
                index = faiss.read_index(str(self.backend_path))
                if index.ntotal == len(self.examples) and index.d == self.embeddings.shape[1]:
                    self.faiss_index = index
                    return "faiss"
            except Exception:
                pass
        index = faiss.IndexFlatIP(int(self.embeddings.shape[1]))
        index.add(self.embeddings)
        temp_path = self.backend_path.with_suffix(".index.tmp")
        faiss.write_index(index, str(temp_path))
        os.replace(temp_path, self.backend_path)
        self.faiss_index = index
        return "faiss"

    def search(self, query, *, top_k=2, exclude_ids=()):
        if top_k not in (1, 2, 3, 5):
            raise ValueError("top_k must be one of 1, 2, 3, 5")
        query_vec = self._retriever.model.encode(
            [query], normalize_embeddings=True, convert_to_numpy=True,
        )[0].astype(np.float32)
        if self.backend == "faiss":
            scores = np.full(len(self.examples), -np.inf, dtype=np.float32)
            faiss_scores, faiss_indices = self.faiss_index.search(
                query_vec.reshape(1, -1), len(self.examples))
            for score, idx in zip(faiss_scores[0], faiss_indices[0]):
                if idx >= 0:
                    scores[idx] = score
        else:
            scores = self.embeddings @ query_vec
        excluded = set(map(str, exclude_ids))
        ranked = np.lexsort((np.arange(len(scores)), -scores))
        results, seen_texts, seen_targets = [], set(), set()
        for idx in ranked:
            row = self.examples[int(idx)]
            if row["id"] not in self.eligible_ids:
                continue
            if row["id"] in excluded or row["origin"] in excluded:
                continue
            description, target = row["input"].strip().casefold(), row["target"].strip().casefold()
            if description in seen_texts or target in seen_targets:
                continue
            seen_texts.add(description)
            seen_targets.add(target)
            results.append({**row, "similarity": float(scores[idx])})
            if len(results) == top_k:
                break
        if len(results) != top_k:
            raise ValueError(f"Only {len(results)} distinct eligible examples for top_k={top_k}")
        return results
