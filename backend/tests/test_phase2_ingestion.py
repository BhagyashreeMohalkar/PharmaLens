"""Phase 2 verification tests: PDF upload, validation, PyMuPDF extraction, and deletion."""

from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.api.routes import get_embedder_dep, get_vector_store_dep
from src.config.settings import Settings, get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.ingestion.loader import clean_extracted_text, extract_pdf_pages
from src.vectordb.vector_store import ChromaVectorStore


class _DeterministicEmbedder:
    model_name = "test-deterministic"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [[float((idx % 5) + 1), 1.0, 0.5, 0.25] for idx, _ in enumerate(texts)]

    def embed_query(self, query: str) -> list[float]:
        return [1.0, 1.0, 0.5, 0.25]


def _build_sample_pdf_bytes(pages_text: list[str]) -> bytes:
    """Generate a real multi-page PDF in memory using PyMuPDF."""
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_text((72, 72), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _make_isolated_client(tmp_path: Path, max_upload_size_mb: int = 20):
    """Create a TestClient with isolated SQLite DB and upload directory."""
    db_path = tmp_path / "test_phase2.db"
    upload_dir = tmp_path / "raw_uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)

    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    test_settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        raw_upload_dir=str(upload_dir),
        chroma_persist_dir=str(tmp_path / "chroma"),
        max_upload_size_mb=max_upload_size_mb,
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
    return TestClient(app), test_settings, test_engine


def test_clean_extracted_text_normalizes_whitespace():
    raw = "INDICATIONS\r\n\r\n\r\nTreatment   of\u00a0type 2\tdiabetes.\n\n\nContraindications."
    cleaned = clean_extracted_text(raw)
    assert cleaned == "INDICATIONS\n\nTreatment of type 2 diabetes.\n\nContraindications."


def test_extract_pdf_pages_preserves_page_numbers(tmp_path: Path):
    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(
        _build_sample_pdf_bytes(
            [
                "Page 1: INDICATIONS AND USAGE\nMetformin is indicated for type 2 diabetes.",
                "Page 2: CONTRAINDICATIONS\nSevere renal impairment (eGFR below 30 mL/min).",
            ]
        )
    )

    extracted = extract_pdf_pages(pdf_path)
    assert extracted.page_count == 2
    assert extracted.pages[0].page_number == 1
    assert "INDICATIONS AND USAGE" in extracted.pages[0].text
    assert extracted.pages[1].page_number == 2
    assert "CONTRAINDICATIONS" in extracted.pages[1].text


def test_upload_list_inspect_page_and_delete_pdf(tmp_path: Path):
    client, test_settings, test_engine = _make_isolated_client(tmp_path)
    try:
        pdf_bytes = _build_sample_pdf_bytes(
            [
                "1 INDICATIONS\nUsed as an adjunct to diet and exercise.",
                "4 CONTRAINDICATIONS\nHypersensitivity to metformin hydrochloride.",
            ]
        )

        # 1. Upload PDF
        upload_res = client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin_label.pdf", pdf_bytes, "application/pdf")},
            data={"title": "Metformin Label", "drug_name": "Metformin"},
        )
        assert upload_res.status_code == 201
        doc = upload_res.json()
        doc_id = doc["id"]
        assert doc["filename"] == "metformin_label.pdf"
        assert doc["title"] == "Metformin Label"
        assert doc["drug_name"] == "Metformin"
        assert doc["page_count"] == 2
        assert doc["chunk_count"] == 2
        assert doc["status"] == "indexed"

        # 2. List documents
        list_res = client.get("/api/v1/documents")
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        # 3. Inspect document detail & page previews
        detail_res = client.get(f"/api/v1/documents/{doc_id}")
        assert detail_res.status_code == 200
        detail = detail_res.json()
        assert len(detail["pages"]) == 2
        assert detail["pages"][0]["page_number"] == 1

        # 4. Read specific page text (Evidence Viewer endpoint)
        page_res = client.get(f"/api/v1/documents/{doc_id}/pages/2")
        assert page_res.status_code == 200
        page_payload = page_res.json()
        assert page_payload["page_number"] == 2
        assert "CONTRAINDICATIONS" in page_payload["text"]

        # 5. Out-of-range page returns 404
        bad_page_res = client.get(f"/api/v1/documents/{doc_id}/pages/99")
        assert bad_page_res.status_code == 404

        # 6. Delete document removes DB row and local PDF
        stored_files = list(test_settings.raw_upload_path.glob("*.pdf"))
        assert len(stored_files) == 1

        del_res = client.delete(f"/api/v1/documents/{doc_id}")
        assert del_res.status_code == 200
        assert del_res.json() == {"deleted": True, "id": doc_id}
        assert list(test_settings.raw_upload_path.glob("*.pdf")) == []
        assert client.get(f"/api/v1/documents/{doc_id}").status_code == 404
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_upload_validation_rejects_non_pdf_and_empty_text_pdf(tmp_path: Path):
    client, _settings, test_engine = _make_isolated_client(tmp_path)
    try:
        # Non-PDF extension
        bad_ext = client.post(
            "/api/v1/documents/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert bad_ext.status_code == 400

        # Fake PDF without %PDF- header
        fake_pdf = client.post(
            "/api/v1/documents/upload",
            files={"file": ("fake.pdf", b"not actually a pdf", "application/pdf")},
        )
        assert fake_pdf.status_code == 400

        # Valid PDF with blank page (simulates scanned/empty PDF) -> marked failed
        blank_pdf_bytes = _build_sample_pdf_bytes([""])
        blank_res = client.post(
            "/api/v1/documents/upload",
            files={"file": ("blank.pdf", blank_pdf_bytes, "application/pdf")},
        )
        assert blank_res.status_code == 201
        blank_doc = blank_res.json()
        assert blank_doc["status"] == "failed"
        assert "No extractable text" in blank_doc["error_message"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
