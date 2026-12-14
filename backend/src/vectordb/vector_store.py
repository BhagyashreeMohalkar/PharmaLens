"""Persistent ChromaDB vector store for PharmaLens chunks."""

from dataclasses import dataclass
from functools import lru_cache
import logging
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.chunking.chunker import TextChunk

logger = logging.getLogger(__name__)

COLLECTION_NAME = "pharmalens_chunks"


@dataclass(frozen=True)
class RetrievedVectorMatch:
    """Single similarity search hit returned from ChromaDB."""

    chunk_id: str
    text: str
    document_id: str
    document_name: str
    drug_name: str
    page_number: int
    section: str
    chunk_index: int
    distance: float
    similarity_score: float


class ChromaVectorStore:
    """Manages chunk vector storage, deletion, and similarity queries in ChromaDB."""

    def __init__(self, persist_dir: Path, collection_name: str = COLLECTION_NAME) -> None:
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.collection_name = collection_name

        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def upsert_chunks(
        self,
        chunks: list[TextChunk],
        embeddings: list[list[float]],
    ) -> int:
        """Store or update chunk texts, embeddings, and metadata in ChromaDB."""
        if len(chunks) != len(embeddings):
            raise ValueError(
                f"Chunk count ({len(chunks)}) does not match embedding count ({len(embeddings)})."
            )
        if not chunks:
            return 0

        self._collection.upsert(
            ids=[chunk.chunk_id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            embeddings=embeddings,
            metadatas=[chunk.to_chroma_metadata() for chunk in chunks],
        )
        logger.info("Upserted %d chunks into ChromaDB collection '%s'", len(chunks), self.collection_name)
        return len(chunks)

    def delete_document_chunks(self, document_id: str) -> None:
        """Delete all vectors belonging to a given document ID."""
        self._collection.delete(where={"document_id": document_id})
        logger.info("Deleted vectors for document_id=%s from ChromaDB", document_id)

    def count(self, document_id: str | None = None) -> int:
        """Return total stored chunks, or chunks for a specific document."""
        if document_id is None:
            return self._collection.count()
        results = self._collection.get(where={"document_id": document_id}, include=[])
        return len(results.get("ids", []))

    def query(
        self,
        query_embedding: list[float],
        top_k: int = 5,
        document_ids: list[str] | None = None,
    ) -> list[RetrievedVectorMatch]:
        """Find the top_k most semantically similar chunks, optionally filtered by document IDs."""
        if top_k < 1:
            return []

        total_count = self._collection.count()
        if total_count == 0:
            return []

        where_filter: dict[str, object] | None = None
        if document_ids:
            unique_ids = [doc_id for doc_id in dict.fromkeys(document_ids) if doc_id]
            if len(unique_ids) == 1:
                where_filter = {"document_id": unique_ids[0]}
            elif len(unique_ids) > 1:
                where_filter = {"document_id": {"$in": unique_ids}}

        n_results = min(top_k, total_count)
        raw = self._collection.query(
            query_embeddings=[query_embedding],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids = (raw.get("ids") or [[]])[0]
        documents = (raw.get("documents") or [[]])[0]
        metadatas = (raw.get("metadatas") or [[]])[0]
        distances = (raw.get("distances") or [[]])[0]

        matches: list[RetrievedVectorMatch] = []
        for chunk_id, doc_text, meta, distance in zip(ids, documents, metadatas, distances):
            meta = meta or {}
            dist_val = float(distance)
            similarity = round(max(0.0, 1.0 - dist_val), 4)
            matches.append(
                RetrievedVectorMatch(
                    chunk_id=str(chunk_id),
                    text=str(doc_text),
                    document_id=str(meta.get("document_id", "")),
                    document_name=str(meta.get("document_name", "")),
                    drug_name=str(meta.get("drug_name", "")),
                    page_number=int(meta.get("page_number", 0)),
                    section=str(meta.get("section", "General")),
                    chunk_index=int(meta.get("chunk_index", 0)),
                    distance=round(dist_val, 4),
                    similarity_score=similarity,
                )
            )
        return matches


@lru_cache(maxsize=4)
def get_vector_store(persist_dir: str) -> ChromaVectorStore:
    """Return a cached ChromaVectorStore for a given persistence directory."""
    return ChromaVectorStore(persist_dir=Path(persist_dir))
