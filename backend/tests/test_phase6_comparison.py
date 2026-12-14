"""Phase 6 verification tests: two-document pharmaceutical comparison engine."""

import math
from pathlib import Path

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from main import app
from src.api.routes import get_embedder_dep, get_llm_client_dep, get_vector_store_dep
from src.config.settings import Settings, get_settings
from src.db.database import create_db_engine, get_db, init_db
from src.prompts.templates import (
    ComparisonLLMOutput,
    ComparisonLLMRow,
    ComparisonSideLLM,
)
from src.vectordb.vector_store import ChromaVectorStore


class _SectionTopicEmbedder:
    """Deterministic embedder separating indications, contraindications, warnings, and adverse reactions."""

    model_name = "test-section-embedder"

    @staticmethod
    def _encode(text: str) -> list[float]:
        lower = text.lower()
        vec = [
            1.0 if any(w in lower for w in ("indication", "therapeutic", "approved", "diabetes", "cholesterol")) else 0.0,
            1.0 if any(w in lower for w in ("contraindication", "hypersensitivity", "renal", "do not use")) else 0.0,
            1.0 if any(w in lower for w in ("warning", "precaution", "boxed", "acidosis", "myopathy")) else 0.0,
            1.0 if any(w in lower for w in ("adverse", "side effect", "nausea", "diarrhea")) else 0.0,
        ]
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0:
            return [0.0, 0.0, 0.0, 0.0]
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode(query)


class _FakeComparisonLLM:
    """Fake LLM returning structured ComparisonLLMOutput and recording invocation count."""

    model_name = "fake-gemini-2.5-flash"

    def __init__(self) -> None:
        self.calls: int = 0

    def generate_structured(self, system_prompt: str, user_prompt: str, response_schema):
        self.calls += 1
        return ComparisonLLMOutput(
            rows=[
                ComparisonLLMRow(
                    section_key="indications",
                    comparability="comparable",
                    key_differences="Metformin targets type 2 diabetes [A1], whereas Atorvastatin targets hyperlipidemia [B1].",
                    doc_a=ComparisonSideLLM(
                        status="present",
                        summary="Indicated for type 2 diabetes mellitus [A1].",
                        cited_indices=[1],
                    ),
                    doc_b=ComparisonSideLLM(
                        status="present",
                        summary="Indicated for lowering LDL cholesterol [B1].",
                        cited_indices=[1],
                    ),
                ),
                ComparisonLLMRow(
                    section_key="contraindications",
                    comparability="comparable",
                    key_differences="Metformin lists severe renal impairment [A1]; Drug B explicitly states none [B1].",
                    doc_a=ComparisonSideLLM(
                        status="present",
                        summary="Contraindicated in severe renal impairment [A1].",
                        cited_indices=[1],
                    ),
                    doc_b=ComparisonSideLLM(
                        status="confirmed_absent",
                        summary="Section explicitly states None [B1].",
                        cited_indices=[1],
                    ),
                ),
                ComparisonLLMRow(
                    section_key="warnings_and_precautions",
                    comparability="partial_evidence",
                    key_differences="Only Document A retrieved warnings passages.",
                    doc_a=ComparisonSideLLM(
                        status="present",
                        summary="Risk of lactic acidosis [A1].",
                        cited_indices=[1],
                    ),
                    doc_b=ComparisonSideLLM(
                        status="present",  # Should be overridden by backend because passages_b is empty
                        summary="Hallucinated claim",
                        cited_indices=[1],
                    ),
                ),
            ]
        )


def _build_pdf(pages_text: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages_text:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_client(tmp_path: Path, llm_client, min_similarity_score: float = 0.5):
    db_path = tmp_path / "test_phase6.db"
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
    )
    embedder = _SectionTopicEmbedder()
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
    app.dependency_overrides[get_llm_client_dep] = lambda: llm_client
    return TestClient(app), test_engine


def test_compare_two_documents_enforces_grounding_and_saves_history(tmp_path: Path):
    fake_llm = _FakeComparisonLLM()
    client, test_engine = _make_client(tmp_path, llm_client=fake_llm)
    try:
        pdf_a = _build_pdf(
            [
                "1 INDICATIONS AND USAGE\nIndicated for type 2 diabetes mellitus.",
                "4 CONTRAINDICATIONS\nSevere renal impairment.",
                "5 WARNINGS AND PRECAUTIONS\nLactic acidosis warning.",
            ]
        )
        pdf_b = _build_pdf(
            [
                "1 INDICATIONS AND USAGE\nIndicated to reduce LDL cholesterol.",
                "4 CONTRAINDICATIONS\nNone.",
            ]
        )

        doc_a = client.post(
            "/api/v1/documents/upload",
            files={"file": ("metformin.pdf", pdf_a, "application/pdf")},
            data={"drug_name": "Metformin"},
        ).json()
        doc_b = client.post(
            "/api/v1/documents/upload",
            files={"file": ("atorvastatin.pdf", pdf_b, "application/pdf")},
            data={"drug_name": "Atorvastatin"},
        ).json()

        res = client.post(
            "/api/v1/compare",
            json={
                "doc_a_id": doc_a["id"],
                "doc_b_id": doc_b["id"],
                "sections": [
                    "indications",
                    "contraindications",
                    "warnings_and_precautions",
                    "adverse_reactions",
                ],
            },
        )
        assert res.status_code == 200
        payload = res.json()
        assert fake_llm.calls == 1
        assert len(payload["rows"]) == 4

        row_ind, row_contra, row_warn, row_adv = payload["rows"]

        # Indications: both present -> comparable
        assert row_ind["comparability"] == "comparable"
        assert row_ind["doc_a"]["status"] == "present"
        assert row_ind["doc_a"]["citations"][0]["cited_in_answer"] is True
        assert row_ind["doc_b"]["status"] == "present"

        # Contraindications: present vs confirmed_absent -> comparable
        assert row_contra["comparability"] == "comparable"
        assert row_contra["doc_b"]["status"] == "confirmed_absent"

        # Warnings: Doc B has no warning passages, so backend overrides hallucinated status
        assert row_warn["comparability"] == "partial_evidence"
        assert row_warn["doc_a"]["status"] == "present"
        assert row_warn["doc_b"]["status"] == "not_found_in_retrieved"
        assert row_warn["doc_b"]["citations"] == []

        # Adverse reactions: neither document has passages -> not_comparable
        assert row_adv["comparability"] == "not_comparable"
        assert row_adv["doc_a"]["status"] == "not_found_in_retrieved"
        assert row_adv["doc_b"]["status"] == "not_found_in_retrieved"

        # Saved in /comparisons history
        hist = client.get("/api/v1/comparisons")
        assert hist.status_code == 200
        assert len(hist.json()) == 1
        assert hist.json()[0]["comparison_id"] == payload["comparison_id"]
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_compare_rejects_same_document_and_skips_llm_when_empty(tmp_path: Path):
    fake_llm = _FakeComparisonLLM()
    client, test_engine = _make_client(tmp_path, llm_client=fake_llm, min_similarity_score=0.8)
    try:
        pdf_a = _build_pdf(["General description text without target sections."])
        pdf_b = _build_pdf(["General chemistry notes only."])

        doc_a = client.post(
            "/api/v1/documents/upload",
            files={"file": ("a.pdf", pdf_a, "application/pdf")},
        ).json()
        doc_b = client.post(
            "/api/v1/documents/upload",
            files={"file": ("b.pdf", pdf_b, "application/pdf")},
        ).json()

        same_res = client.post(
            "/api/v1/compare",
            json={"doc_a_id": doc_a["id"], "doc_b_id": doc_a["id"]},
        )
        assert same_res.status_code == 400

        no_match_res = client.post(
            "/api/v1/compare",
            json={
                "doc_a_id": doc_a["id"],
                "doc_b_id": doc_b["id"],
                "sections": ["adverse_reactions"],
            },
        )
        assert no_match_res.status_code == 200
        assert no_match_res.json()["rows"][0]["comparability"] == "not_comparable"
        assert fake_llm.calls == 0
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()
