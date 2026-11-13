import numpy as np
from sentence_transformers import SentenceTransformer


class SemanticRetriever:
    def __init__(self, model_name="all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)
        self.examples = []
        self.embeddings = None

    def build_index(self, examples):
        self.examples = examples
        texts = [str(ex["input"]) for ex in examples]
        self.embeddings = self.model.encode(texts, normalize_embeddings=True)

    def retrieve_with_scores(
        self,
        query,
        top_k=2,
        exclude_id=None,
        exclude_origin=None,
        exclude_text=None,
    ):
        if self.embeddings is None:
            raise ValueError("Index not built. Call build_index() first.")

        query_embedding = self.model.encode([query], normalize_embeddings=True)[0]
        scores = np.dot(self.embeddings, query_embedding)

        ranked_indices = np.argsort(scores)[::-1]

        results = []
        for idx in ranked_indices:
            ex = self.examples[idx]
            if exclude_id is not None and ex.get("id") == exclude_id:
                continue
            if (
                exclude_origin is not None
                and ex.get("origin") == exclude_origin
            ):
                continue
            if (
                exclude_text is not None
                and str(ex.get("input", "")).strip()
                == str(exclude_text).strip()
            ):
                continue
            result = dict(ex)
            result["similarity"] = float(scores[idx])
            results.append(result)
            if len(results) == top_k:
                break

        return results

    def retrieve(
        self,
        query,
        top_k=2,
        exclude_id=None,
        exclude_origin=None,
        exclude_text=None,
    ):
        return self.retrieve_with_scores(
            query=query,
            top_k=top_k,
            exclude_id=exclude_id,
            exclude_origin=exclude_origin,
            exclude_text=exclude_text,
        )