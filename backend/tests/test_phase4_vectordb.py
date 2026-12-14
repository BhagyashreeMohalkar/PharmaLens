"""Phase 4 verification tests: vector embeddings, ChromaDB indexing, filtering, and deletion."""

import math
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.api.routes import get_embedder_dep, get_vector_store_dep
from src.chunking.chunker import TextChunk
from src.config.settings import Settings, get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.vectordb.vector_store import ChromaVectorStore


class _KeywordTopicEmbedder:
    """Lightweight deterministic embedder mapping medical concepts to orthogonal axes."""

    model_name = "test-topic-embedder"

    @staticmethod
    def _encode(text: str) -> list[float]:
        lower = text.lower()
        vec = [
            1.0 if any(w in lower for w in ("renal", "kidney", "egfr", "contraindic")) else 0.05,
            1.0 if any(w in lower for w in ("nausea", "diarrhea", "adverse", "side effect")) else 0.05,
            1.0 if any(w in lower for w in ("diabetes", "glycemic", "indication")) else 0.05,
            1.0 if any(w in lower for w in ("lactic", "acidosis", "warning")) else 0.05,
        ]
        norm = math.sqrt(sum(v * v for v in vec))
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(text) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode(query)


def _build_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_client(tmp_path: Path):
    db_path = tmp_path / "test_phase4.db"
    upload_dir = tmp_path / "raw_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    chroma_dir = tmp_path / "chroma_db"

    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    test_settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        raw_upload_dir=str(upload_dir),
        chroma_persist_dir=str(chroma_dir),
    )
    embedder = _KeywordTopicEmbedder()
    vector_store = ChromaVectorStore(persist_dir=chroma_dir)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_embedder_dep] = lambda: embedder
    app.dependency_overrides[get_vector_store_dep] = lambda: vector_store
    return TestClient(app), vector_store, test_engine


def test_vector_store_empty_query_and_filtering(tmp_path: Path):
    store = ChromaVectorStore(persist_dir=tmp_path / "chroma_unit")
    embedder = _KeywordTopicEmbedder()

    assert store.count() == 0
    assert store.query(embedder.embed_query("renal impairment"), top_k=3) == []

    chunks = [
        TextChunk(
            chunk_id="docA_0",
            document_id="docA",
            document_name="metformin.pdf",
            drug_name="Metformin",
            page_number=2,
            section="4 CONTRAINDICATIONS",
            chunk_index=0,
            text="Contraindicated in severe renal impairment with eGFR below 30.",
            char_count=60,
        ),
        TextChunk(
            chunk_id="docB_0",
            document_id="docB",
            document_name="atorvastatin.pdf",
            drug_name="Atorvastatin",
            page_number=5,
            section="6 ADVERSE REACTIONS",
            chunk_index=0,
            text="Common adverse reactions include nausea and diarrhea.",
            char_count=52,
        ),
    ]
    embeddings = embedder.embed_texts([c.text for c in chunks])
    assert store.upsert_chunks(chunks, embeddings) == 2
    assert store.count() == 2
    assert store.count("docA") == 1

    # Query across all documents ranks renal chunk first
    hits = store.query(embedder.embed_query("kidney contraindications"), top_k=2)
    assert len(hits) == 2
    assert hits[0].document_id == "docA"
    assert hits[0].section == "4 CONTRAINDICATIONS"
    assert hits[0].similarity_score > hits[1].similarity_score

    # Filter to docB only
    filtered = store.query(
        embedder.embed_query("kidney contraindications"),
        top_k=5,
        document_ids=["docB"],
    )
    assert len(filtered) == 1
    assert filtered[0].document_id == "docB"

    # Delete docA vectors
    store.delete_document_chunks("docA")
    assert store.count() == 1
    assert store.count("docA") == 0


def test_upload_indexes_into_chromadb_and_semantic_search_endpoint(tmp_path: Path):
    client, vector_store, test_engine = _make_client(tmp_path)
    try:
        pdf_a = _build_pdf(
            [
                "1 INDICATIONS AND USAGE\nIndicated to improve glycemic control in type 2 diabetes.",
                "4 CONTRAINDICATIONS\nSevere renal impairment and acute metabolic acidosis.",
            ]
        )
        pdf_b = _build_pdf(
            [
                "6 ADVERSE REACTIONS\nGastrointestinal symptoms such as nausea and diarrhea.",
            ]
        )

        res_a = client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin.pdf", pdf_a, "application/pdf")},
            data={"drug_name": "Metformin"},
        )
        assert res_a.status_code == 201
        doc_a = res_a.json()
        assert doc_a["status"] == "indexed"
        assert doc_a["chunk_count"] == 2

        res_b = client.post(
            "/api/v1/documents/upload",
            files={"file": ("drug_b.pdf", pdf_b, "application/pdf")},
            data={"drug_name": "DrugB"},
        )
        assert res_b.status_code == 201
        doc_b = res_b.json()
        assert vector_store.count() == 3

        # Dashboard stats should now show 2 indexed docs and 3 total chunks
        stats = client.get("/api/v1/dashboard/stats").json()
        assert stats["indexed_documents"] == 2
        assert stats["total_chunks"] == 3

        # Semantic search for renal issues returns Metformin page 2 first
        search_res = client.post(
            "/api/v1/search/semantic",
            json={"query": "kidney impairment contraindication", "top_k": 2},
        )
        assert search_res.status_code == 200
        payload = search_res.json()
        assert payload["total_matches"] == 2
        top_match = payload["matches"][0]
        assert top_match["document_id"] == doc_a["id"]
        assert top_match["page_number"] == 2
        assert top_match["section"] == "4 CONTRAINDICATIONS"

        # Delete doc_a -> vectors removed from ChromaDB too
        del_res = client.delete(f"/api/v1/documents/{doc_a['id']}")
        assert del_res.status_code == 200
        assert vector_store.count(doc_a["id"]) == 0
        assert vector_store.count(doc_b["id"]) == 1
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
