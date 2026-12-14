"""Phase 1 verification tests: settings, database schema, and core endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.config.settings import get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.db.models import Document, QAHistory


def _make_test_client(tmp_path):
    """Create a TestClient backed by an isolated temporary SQLite database."""
    db_path = tmp_path / "test_pharmalens.db"
    test_engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    init_db(test_engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), TestingSessionLocal, test_engine


def test_settings_resolve_paths():
    settings = get_settings()
    assert settings.raw_upload_path.is_absolute()
    assert settings.chroma_persist_path.is_absolute()
    assert settings.resolved_database_url.startswith("sqlite:///")


def test_health_endpoint(tmp_path):
    client, _session_factory, test_engine = _make_test_client(tmp_path)
    try:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "ok"
        assert payload["app_name"] == "PharmaLens"
        assert payload["database"] == "ready"
        assert payload["embedding_model"] == "all-MiniLM-L6-v2"
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_dashboard_stats_reflects_database_records(tmp_path):
    client, session_factory, test_engine = _make_test_client(tmp_path)
    try:
        empty_res = client.get("/api/v1/dashboard/stats")
        assert empty_res.status_code == 200
        assert empty_res.json() == {
            "total_documents": 0,
            "indexed_documents": 0,
            "total_chunks": 0,
            "recent_queries": [],
        }

        with session_factory() as db:
            db.add(
                Document(
                    filename="metformin.pdf",
                    title="Metformin Hydrochloride Label",
                    drug_name="Metformin",
                    file_path="data/raw/metformin.pdf",
                    file_size_bytes=1024,
                    page_count=12,
                    chunk_count=48,
                    status="indexed",
                )
            )
            db.add(
                QAHistory(
                    session_id="sess-1",
                    question="What are the contraindications for Metformin?",
                    answer="Severe renal impairment...",
                    evidence_sufficient=True,
                )
            )
            db.commit()

        populated_res = client.get("/api/v1/dashboard/stats")
        assert populated_res.status_code == 200
        data = populated_res.json()
        assert data["total_documents"] == 1
        assert data["indexed_documents"] == 1
        assert data["total_chunks"] == 48
        assert len(data["recent_queries"]) == 1
        assert data["recent_queries"][0]["question"] == "What are the contraindications for Metformin?"
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
