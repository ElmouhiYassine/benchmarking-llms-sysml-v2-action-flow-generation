from retrieval.keyword import retrieve_by_keywords
from retrieval.semantic import SemanticRetriever


class RetrievalStore:
    def __init__(self, examples, method="keyword"):
        self.examples = examples
        self.method = method

        self.semantic_retriever = None
        if method == "semantic":
            self.semantic_retriever = SemanticRetriever()
            self.semantic_retriever.build_index(examples)

    def retrieve(
        self,
        query,
        top_k=2,
        exclude_id=None,
        exclude_origin=None,
        exclude_text=None,
    ):
        if self.method == "keyword":
            return retrieve_by_keywords(
                query=query,
                examples=self.examples,
                top_k=top_k,
                exclude_id=exclude_id,
                exclude_origin=exclude_origin,
                exclude_text=exclude_text,
            )

        if self.method == "semantic":
            return self.semantic_retriever.retrieve(
                query=query,
                top_k=top_k,
                exclude_id=exclude_id,
                exclude_origin=exclude_origin,
                exclude_text=exclude_text,
            )

        raise ValueError(f"Unsupported retrieval method: {self.method}")