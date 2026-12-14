"""Phase 5 verification tests: retrieval thresholding, multi-turn query building, and grounded Q&A."""

import math
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.api.routes import get_embedder_dep, get_llm_client_dep, get_vector_store_dep
from src.config.settings import Settings, get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.llm.gemini_client import GeminiClient
from src.prompts.templates import GroundedQASchema
from src.retrieval.retriever import ConversationTurn, build_retrieval_query
from src.vectordb.vector_store import ChromaVectorStore


class _TopicEmbedder:
    """Deterministic orthogonal embedder so irrelevant topics drop below similarity threshold."""

    model_name = "test-topic-embedder"

    @staticmethod
    def _encode(text: str) -> list[float]:
        lower = text.lower()
        vec = [
            1.0 if any(w in lower for w in ("renal", "kidney", "egfr", "contraindic")) else 0.0,
            1.0 if any(w in lower for w in ("nausea", "diarrhea", "adverse", "side effect")) else 0.0,
            1.0 if any(w in lower for w in ("diabetes", "glycemic", "metformin", "indication")) else 0.0,
            1.0 if any(w in lower for w in ("quantum", "astronomy", "recipe")) else 0.0,
        ]
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0:
            return [0.0, 0.0, 0.0, 1.0]
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(text) for text in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode(query)


class _FakeGroundedLLM:
    """Fake LLM returning deterministic grounded JSON and recording calls."""

    model_name = "fake-gemini-2.5-flash"

    def __init__(self, response: GroundedQASchema | None = None) -> None:
        self.calls: list[tuple[str, str]] = []
        self.response = response

    def generate_structured(self, system_prompt: str, user_prompt: str, response_schema):
        self.calls.append((system_prompt, user_prompt))
        if self.response is not None:
            return self.response
        return GroundedQASchema(
            answer="Metformin is contraindicated in severe renal impairment (eGFR < 30 mL/min) [1].",
            evidence_sufficient=True,
            cited_indices=[1, 99],  # 99 is intentionally invalid to verify sanitization
            missing_information_note=None,
        )


def _build_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_client(tmp_path: Path, llm_client=None, min_similarity_score: float = 0.25):
    db_path = tmp_path / "test_phase5.db"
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
        min_similarity_score=min_similarity_score,
        gemini_api_key="",
    )
    embedder = _TopicEmbedder()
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
    if llm_client is not None:
        app.dependency_overrides[get_llm_client_dep] = lambda: llm_client
    return TestClient(app), test_engine


def test_build_retrieval_query_uses_prior_user_turn_only_not_assistant():
    history = [
        ConversationTurn(role="user", content="Tell me about Metformin contraindications."),
        ConversationTurn(role="assistant", content="Metformin is contraindicated in renal impairment."),
    ]
    expanded = build_retrieval_query("What about side effects?", history)
    assert "Tell me about Metformin contraindications." in expanded
    assert "What about side effects?" in expanded
    assert "renal impairment" not in expanded


def test_assistant_ask_returns_grounded_citations_and_logs_history(tmp_path: Path):
    fake_llm = _FakeGroundedLLM()
    client, test_engine = _make_client(tmp_path, llm_client=fake_llm)
    try:
        pdf_bytes = _build_pdf(
            [
                "1 INDICATIONS AND USAGE\nMetformin is indicated for type 2 diabetes.",
                "4 CONTRAINDICATIONS\nSevere renal impairment (eGFR below 30 mL/min).",
            ]
        )
        up = client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin.pdf", pdf_bytes, "application/pdf")},
            data={"drug_name": "Metformin"},
        )
        doc_id = up.json()["id"]

        res = client.post(
            "/api/v1/assistant/ask",
            json={
                "question": "What are the renal contraindications?",
                "document_ids": [doc_id],
                "top_k": 3,
            },
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["evidence_sufficient"] is True
        assert "[1]" in payload["answer"]
        assert len(payload["citations"]) >= 1
        assert payload["citations"][0]["document_id"] == doc_id
        assert payload["citations"][0]["page_number"] == 2
        assert payload["citations"][0]["section"] == "4 CONTRAINDICATIONS"
        assert payload["citations"][0]["cited_in_answer"] is True
        # Hallucinated index 99 was NOT added to citations
        assert all(c["citation_index"] != 99 for c in payload["citations"])
        assert len(fake_llm.calls) == 1

        # Persisted in history & reflected in dashboard recent_queries
        history_res = client.get(f"/api/v1/assistant/history?session_id={payload['session_id']}")
        assert history_res.status_code == 200
        assert len(history_res.json()) == 1

        stats = client.get("/api/v1/dashboard/stats").json()
        assert len(stats["recent_queries"]) == 1
        assert stats["recent_queries"][0]["question"] == "What are the renal contraindications?"
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_assistant_skips_llm_when_no_relevant_evidence_found(tmp_path: Path):
    fake_llm = _FakeGroundedLLM()
    client, test_engine = _make_client(tmp_path, llm_client=fake_llm, min_similarity_score=0.4)
    try:
        pdf_bytes = _build_pdf(["4 CONTRAINDICATIONS\nSevere renal impairment."])
        client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin.pdf", pdf_bytes, "application/pdf")},
        )

        res = client.post(
            "/api/v1/assistant/ask",
            json={"question": "What is the recipe for quantum astronomy?"},
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["evidence_sufficient"] is False
        assert payload["citations"] == []
        assert "Insufficient evidence" in payload["answer"]
        assert len(fake_llm.calls) == 0
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_missing_gemini_key_returns_503(tmp_path: Path):
    unconfigured_llm = GeminiClient(api_key="", model_name="gemini-3.5-flash-lite")
    client, test_engine = _make_client(tmp_path, llm_client=unconfigured_llm)
    try:
        pdf_bytes = _build_pdf(["4 CONTRAINDICATIONS\nSevere renal impairment."])
        client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin.pdf", pdf_bytes, "application/pdf")},
        )

        res = client.post(
            "/api/v1/assistant/ask",
            json={"question": "What are the contraindications?"},
        )
        assert res.status_code == 503
        assert "GEMINI_API_KEY" in res.json()["detail"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
