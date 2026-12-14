"""Pydantic request and response schemas for PharmaLens API."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    app_name: str
    database: str
    llm_configured: bool
    embedding_model: str


class RecentQueryItem(BaseModel):
    """Summary of a recent Q&A query for the Dashboard."""

    id: str
    question: str
    evidence_sufficient: bool
    created_at: datetime


class DashboardStatsResponse(BaseModel):
    """Aggregate knowledge base metrics for the Dashboard."""

    total_documents: int
    indexed_documents: int
    total_chunks: int
    recent_queries: list[RecentQueryItem]


class DocumentResponse(BaseModel):
    """Metadata summary for an uploaded pharmaceutical document."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    filename: str
    title: str
    drug_name: str | None
    file_size_bytes: int
    page_count: int
    chunk_count: int
    status: str
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class PageSummary(BaseModel):
    """Lightweight preview of an extracted PDF page."""

    page_number: int
    char_count: int
    preview: str


class DocumentDetailResponse(DocumentResponse):
    """Detailed document metadata with page-level extraction previews."""

    pages: list[PageSummary]


class DocumentPageResponse(BaseModel):
    """Full cleaned text for a specific page of a document."""

    document_id: str
    filename: str
    title: str
    page_number: int
    total_pages: int
    char_count: int
    text: str


class DeleteDocumentResponse(BaseModel):
    """Confirmation payload after deleting a document."""

    deleted: bool
    id: str


class ChunkPreview(BaseModel):
    """Inspectable chunk representation with preserved metadata."""

    chunk_id: str
    document_id: str
    document_name: str
    drug_name: str | None
    page_number: int
    section: str
    chunk_index: int
    char_count: int
    text: str


class DocumentChunksResponse(BaseModel):
    """Paginated/inspectable list of chunks generated for a document."""

    document_id: str
    filename: str
    chunk_size: int
    chunk_overlap: int
    total_chunks: int
    chunks: list[ChunkPreview]


class SemanticSearchRequest(BaseModel):
    """Query payload for raw semantic vector retrieval (without LLM generation)."""

    query: str = Field(..., min_length=1, max_length=1000)
    document_ids: list[str] | None = None
    top_k: int = Field(default=5, ge=1, le=20)


class SemanticMatchResponse(BaseModel):
    """Single vector similarity match returned from ChromaDB."""

    chunk_id: str
    document_id: str
    document_name: str
    drug_name: str
    page_number: int
    section: str
    chunk_index: int
    similarity_score: float
    distance: float
    text: str


class SemanticSearchResponse(BaseModel):
    """Response for direct semantic similarity search."""

    query: str
    embedding_model: str
    total_matches: int
    matches: list[SemanticMatchResponse]


class ConversationTurnSchema(BaseModel):
    """Single message turn passed for multi-turn follow-up resolution."""

    role: str = Field(..., pattern="^(user|assistant)$")
    content: str = Field(..., min_length=1, max_length=4000)


class AssistantAskRequest(BaseModel):
    """Natural-language question request for the AI Drug Information Assistant."""

    question: str = Field(..., min_length=1, max_length=2000)
    document_ids: list[str] | None = None
    session_id: str | None = None
    conversation_history: list[ConversationTurnSchema] | None = None
    top_k: int = Field(default=5, ge=1, le=15)


class CitationResponse(BaseModel):
    """Traceable source reference paired with an assistant answer."""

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


class RetrievalDebugInfo(BaseModel):
    """Transparency metrics showing what retrieval passed to the LLM."""

    effective_query: str
    chunks_retrieved: int
    chunks_filtered_out: int
    min_similarity_score: float
    embedding_model: str
    llm_model: str


class AssistantAskResponse(BaseModel):
    """Grounded answer with validated citations and retrieval debug metadata."""

    history_id: str
    session_id: str
    question: str
    answer: str
    evidence_sufficient: bool
    missing_information_note: str | None
    citations: list[CitationResponse]
    retrieval_debug: RetrievalDebugInfo


class QAHistoryItem(BaseModel):
    """Persisted Q&A turn from SQLite history."""

    id: str
    session_id: str
    question: str
    answer: str
    evidence_sufficient: bool
    citations: list[CitationResponse]
    created_at: datetime


class CompareRequest(BaseModel):
    """Request payload to compare two indexed pharmaceutical documents."""

    doc_a_id: str = Field(..., min_length=1)
    doc_b_id: str = Field(..., min_length=1)
    sections: list[str] | None = None
    top_k_per_section: int = Field(default=3, ge=1, le=8)


class ComparisonSideResponse(BaseModel):
    """Comparison findings and citations for one document in a section."""

    status: Literal["present", "confirmed_absent", "not_found_in_retrieved"]
    summary: str
    citations: list[CitationResponse]


class ComparisonRowResponse(BaseModel):
    """Side-by-side comparison row for one pharmaceutical category."""

    section_key: str
    section_label: str
    comparability: Literal["comparable", "partial_evidence", "not_comparable"]
    key_differences: str
    doc_a: ComparisonSideResponse
    doc_b: ComparisonSideResponse


class CompareResponse(BaseModel):
    """Full structured comparison across two pharmaceutical documents."""

    comparison_id: str
    doc_a_id: str
    doc_a_name: str
    doc_a_drug: str | None
    doc_b_id: str
    doc_b_name: str
    doc_b_drug: str | None
    rows: list[ComparisonRowResponse]
    llm_model: str
    created_at: datetime
