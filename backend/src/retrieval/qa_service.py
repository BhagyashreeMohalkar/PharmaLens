"""Orchestrates retrieval, grounded Gemini generation, citation validation, and Q&A history."""

from dataclasses import dataclass
import json
import re
import uuid

from sqlalchemy.orm import Session

from src.config.settings import Settings
from src.db.models import QAHistory
from src.embeddings.embedder import Embedder
from src.llm.gemini_client import LLMClient
from src.prompts.templates import (
    PHARMA_QA_SYSTEM_PROMPT,
    GroundedQASchema,
    build_qa_user_prompt,
)
from src.retrieval.retriever import (
    ConversationTurn,
    RetrievalResult,
    retrieve_relevant_passages,
)
from src.vectordb.vector_store import ChromaVectorStore

_INLINE_CITATION_RE = re.compile(r"\[(\d+)\]")


@dataclass(frozen=True)
class CitationItem:
    """Traceable citation returned to the client and Evidence Viewer."""

    citation_index: int
    chunk_id: str
    document_id: str
    document_name: str
    drug_name: str
    page_number: int
    section: str
    passage: str
    similarity_score: float
    cited_in_answer: bool


@dataclass(frozen=True)
class QAResult:
    """Complete RAG response including answer, validated citations, and debug info."""

    history_id: str
    session_id: str
    question: str
    effective_query: str
    answer: str
    evidence_sufficient: bool
    missing_information_note: str | None
    citations: list[CitationItem]
    raw_matches_count: int
    filtered_out_count: int
    embedding_model: str
    llm_model: str


def _extract_valid_cited_indices(
    answer: str,
    model_cited_indices: list[int],
    max_index: int,
) -> set[int]:
    """Validate citation indices against actual retrieved passages."""
    inline_indices = [int(m.group(1)) for m in _INLINE_CITATION_RE.finditer(answer)]
    combined = set(model_cited_indices) | set(inline_indices)
    return {idx for idx in combined if 1 <= idx <= max_index}


def answer_question(
    db: Session,
    question: str,
    settings: Settings,
    embedder: Embedder,
    vector_store: ChromaVectorStore,
    llm_client: LLMClient,
    document_ids: list[str] | None = None,
    session_id: str | None = None,
    conversation_history: list[ConversationTurn] | None = None,
    top_k: int = 5,
) -> QAResult:
    """Retrieve grounded passages, generate a cited answer, and log Q&A history."""
    active_session_id = (session_id or "").strip() or str(uuid.uuid4())
    cleaned_question = question.strip()

    retrieval: RetrievalResult = retrieve_relevant_passages(
        question=cleaned_question,
        embedder=embedder,
        vector_store=vector_store,
        top_k=top_k,
        document_ids=document_ids,
        conversation_history=conversation_history,
        min_similarity_score=settings.min_similarity_score,
    )

    if not retrieval.has_evidence:
        answer_text = (
            "Insufficient evidence: The uploaded documents do not contain sufficiently "
            "relevant passages to answer this question reliably."
        )
        missing_note = (
            "No retrieved chunks met the similarity threshold "
            f"({settings.min_similarity_score:.2f}). Try uploading relevant drug labels or "
            "broadening your document selection."
        )
        evidence_sufficient = False
        citations: list[CitationItem] = []
    else:
        user_prompt = build_qa_user_prompt(
            question=cleaned_question,
            passages=retrieval.passages,
            conversation_history=conversation_history,
        )
        llm_output = llm_client.generate_structured(
            system_prompt=PHARMA_QA_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_schema=GroundedQASchema,
        )
        valid_cited = _extract_valid_cited_indices(
            answer=llm_output.answer,
            model_cited_indices=llm_output.cited_indices,
            max_index=len(retrieval.passages),
        )
        answer_text = llm_output.answer.strip()
        evidence_sufficient = llm_output.evidence_sufficient
        missing_note = llm_output.missing_information_note
        citations = [
            CitationItem(
                citation_index=p.citation_index,
                chunk_id=p.chunk_id,
                document_id=p.document_id,
                document_name=p.document_name,
                drug_name=p.drug_name,
                page_number=p.page_number,
                section=p.section,
                passage=p.passage,
                similarity_score=p.similarity_score,
                cited_in_answer=(p.citation_index in valid_cited),
            )
            for p in retrieval.passages
        ]

    citations_payload = [
        {
            "citation_index": c.citation_index,
            "chunk_id": c.chunk_id,
            "document_id": c.document_id,
            "document_name": c.document_name,
            "drug_name": c.drug_name,
            "page_number": c.page_number,
            "section": c.section,
            "passage": c.passage,
            "similarity_score": c.similarity_score,
            "cited_in_answer": c.cited_in_answer,
        }
        for c in citations
    ]

    history_row = QAHistory(
        session_id=active_session_id,
        question=cleaned_question,
        answer=answer_text,
        document_ids_json=json.dumps(document_ids or []),
        citations_json=json.dumps(citations_payload),
        evidence_sufficient=evidence_sufficient,
    )
    db.add(history_row)
    db.commit()
    db.refresh(history_row)

    return QAResult(
        history_id=history_row.id,
        session_id=active_session_id,
        question=cleaned_question,
        effective_query=retrieval.effective_query,
        answer=answer_text,
        evidence_sufficient=evidence_sufficient,
        missing_information_note=missing_note,
        citations=citations,
        raw_matches_count=retrieval.raw_matches_count,
        filtered_out_count=retrieval.filtered_out_count,
        embedding_model=settings.embedding_model,
        llm_model=llm_client.model_name,
    )
