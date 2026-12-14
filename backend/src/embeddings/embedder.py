"""Local text embedding wrapper using Sentence Transformers."""

from functools import lru_cache
import logging
from typing import Protocol

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Protocol implemented by text embedding providers."""

    model_name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document passages into normalized dense vectors."""
        ...

    def embed_query(self, query: str) -> list[float]:
        """Embed a single user query into a normalized dense vector."""
        ...


class SentenceTransformerEmbedder:
    """Lazy-loading SentenceTransformer embedder for local CPU/GPU inference."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        self.model_name = model_name
        self._model = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading SentenceTransformer model '%s'...", self.model_name)
            self._model = SentenceTransformer(self.model_name)
            logger.info("SentenceTransformer model '%s' ready.", self.model_name)
        return self._model

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks with L2 normalization for cosine similarity."""
        if not texts:
            return []
        model = self._load_model()
        vectors = model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [vec.tolist() for vec in vectors]

    def embed_query(self, query: str) -> list[float]:
        """Embed a query string using the same model and normalization."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Query text cannot be empty.")
        return self.embed_texts([cleaned])[0]


@lru_cache(maxsize=2)
def get_embedder(model_name: str = "all-MiniLM-L6-v2") -> SentenceTransformerEmbedder:
    """Return a cached SentenceTransformerEmbedder instance."""
    return SentenceTransformerEmbedder(model_name=model_name)
