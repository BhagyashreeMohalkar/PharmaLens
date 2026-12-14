"""Phase 3 verification tests: section detection, overlapping chunking, and metadata."""

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.api.routes import get_embedder_dep, get_vector_store_dep
from src.chunking.chunker import chunk_document_pages, detect_section_heading
from src.config.settings import Settings, get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.ingestion.loader import ExtractedPage
from src.vectordb.vector_store import ChromaVectorStore


class _DeterministicEmbedder:
    model_name = "test-deterministic"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [[float((idx % 5) + 1), 1.0, 0.5, 0.25] for idx, _ in enumerate(texts)]

    def embed_query(self, query: str) -> list[float]:
        return [1.0, 1.0, 0.5, 0.25]


def _build_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_client(tmp_path: Path, chunk_size: int = 250, chunk_overlap: int = 50):
    db_path = tmp_path / "test_phase3.db"
    upload_dir = tmp_path / "raw_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    test_settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        raw_upload_dir=str(upload_dir),
        chroma_persist_dir=str(tmp_path / "chroma"),
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )

    vector_store = ChromaVectorStore(persist_dir=tmp_path / "chroma")

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_embedder_dep] = lambda: _DeterministicEmbedder()
    app.dependency_overrides[get_vector_store_dep] = lambda: vector_store
    return TestClient(app), test_engine


def test_detect_section_heading_recognizes_pharma_headings_and_skips_sentences():
    assert detect_section_heading("4 CONTRAINDICATIONS") == "4 CONTRAINDICATIONS"
    assert detect_section_heading("5.1 Lactic Acidosis") == "5.1 Lactic Acidosis"
    assert detect_section_heading("ADVERSE REACTIONS") == "ADVERSE REACTIONS"
    assert detect_section_heading("Metformin is contraindicated in severe renal disease.") is None


def test_chunk_document_pages_preserves_sections_across_pages():
    pages = [
        ExtractedPage(
            page_number=1,
            text=(
                "1 INDICATIONS AND USAGE\n"
                "Indicated as an adjunct to diet and exercise.\n\n"
                "4 CONTRAINDICATIONS\n"
                "Severe renal impairment (eGFR below 30 mL/min)."
            ),
            char_count=140,
        ),
        ExtractedPage(
            page_number=2,
            text=(
                "Known hypersensitivity to metformin hydrochloride.\n\n"
                "5 WARNINGS AND PRECAUTIONS\n"
                "Monitor renal function at least annually."
            ),
            char_count=120,
        ),
    ]

    chunks = chunk_document_pages(
        pages=pages,
        document_id="doc-1",
        document_name="metformin.pdf",
        drug_name="Metformin",
        chunk_size=400,
        chunk_overlap=60,
    )

    assert len(chunks) == 4
    assert chunks[0].page_number == 1
    assert chunks[0].section == "1 INDICATIONS AND USAGE"
    assert chunks[1].page_number == 1
    assert chunks[1].section == "4 CONTRAINDICATIONS"
    # Page 2 starts without a heading, so it inherits page 1's active section
    assert chunks[2].page_number == 2
    assert chunks[2].section == "4 CONTRAINDICATIONS"
    assert chunks[3].page_number == 2
    assert chunks[3].section == "5 WARNINGS AND PRECAUTIONS"
    assert chunks[3].to_chroma_metadata()["drug_name"] == "Metformin"


def test_chunk_document_pages_applies_overlap_on_long_text():
    long_text = " ".join([f"Sentence {i} describes adverse reaction monitoring." for i in range(1, 25)])
    pages = [
        ExtractedPage(
            page_number=1,
            text=f"6 ADVERSE REACTIONS\n{long_text}",
            char_count=len(long_text) + 20,
        )
    ]

    chunks = chunk_document_pages(
        pages=pages,
        document_id="doc-2",
        document_name="label.pdf",
        chunk_size=240,
        chunk_overlap=50,
    )

    assert len(chunks) >= 3
    for idx, chunk in enumerate(chunks):
        assert chunk.chunk_index == idx
        assert len(chunk.text) <= 240
        assert chunk.section == "6 ADVERSE REACTIONS"

    # Verify trailing text from chunk 0 overlaps into the start of chunk 1
    tail_words = chunks[0].text.split()[-3:]
    assert any(word in chunks[1].text for word in tail_words)


def test_chunks_endpoint_inspects_uploaded_pdf(tmp_path: Path):
    client, test_engine = _make_client(tmp_path)
    try:
        pdf_bytes = _build_pdf(
            [
                "1 INDICATIONS AND USAGE\nUsed for glycemic control in adults.",
                "4 CONTRAINDICATIONS\nAcute or chronic metabolic acidosis.",
            ]
        )
        upload_res = client.post(
            "/api/v1/documents/upload",
            files={"file": ("drug.pdf", pdf_bytes, "application/pdf")},
            data={"drug_name": "Metformin"},
        )
        assert upload_res.status_code == 201
        doc_id = upload_res.json()["id"]

        chunks_res = client.get(f"/api/v1/documents/{doc_id}/chunks")
        assert chunks_res.status_code == 200
        payload = chunks_res.json()
        assert payload["total_chunks"] == 2
        assert payload["chunks"][0]["section"] == "1 INDICATIONS AND USAGE"
        assert payload["chunks"][1]["section"] == "4 CONTRAINDICATIONS"
        assert payload["chunks"][1]["page_number"] == 2

        page2_res = client.get(f"/api/v1/documents/{doc_id}/chunks?page_number=2")
        assert page2_res.status_code == 200
        assert page2_res.json()["total_chunks"] == 1
        assert page2_res.json()["chunks"][0]["page_number"] == 2
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
