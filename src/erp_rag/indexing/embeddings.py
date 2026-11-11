"""Local embedding models for dense retrieval (ARCHITECTURE.md §2, §4a).

The model is chosen by benchmark in Phase 5, not preselected. Until then the
Phase 4 chunking benchmark runs with a fixed stand-in so chunking is the only
variable being compared.
"""

from sentence_transformers import SentenceTransformer

# Provisional, see Phase 5: a scratch baseline for the chunking benchmark only.
# The real choice is recorded in eval/reports/embedding_benchmark.md.
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"

# Some models are trained with instruction prefixes and score worse without them.
# Applying each model's own convention keeps the Phase 5 comparison fair.
# (query prefix, document prefix)
MODEL_PREFIXES: dict[str, tuple[str, str]] = {
    "BAAI/bge-small-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""),
    "BAAI/bge-base-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""),
    "intfloat/e5-small-v2": ("query: ", "passage: "),
    "sentence-transformers/all-MiniLM-L6-v2": ("", ""),
}


class Embedder:
    """Holds a loaded sentence-transformers model: loading it is the expensive part,
    so one instance is reused for every chunk and every query."""

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL):
        self.model_name = model_name
        self._query_prefix, self._document_prefix = MODEL_PREFIXES.get(model_name, ("", ""))
        self._model = SentenceTransformer(model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode([self._document_prefix + text for text in texts])

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self._query_prefix + text])[0]

    def _encode(self, texts: list[str]) -> list[list[float]]:
        # Normalized vectors: cosine similarity then equals the dot product.
        vectors = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return vectors.tolist()
