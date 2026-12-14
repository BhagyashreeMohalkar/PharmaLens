"""FastAPI route definitions for PharmaLens."""

import json
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from src.api.schemas import (
    AssistantAskRequest,
    AssistantAskResponse,
    ChunkPreview,
    CitationResponse,
    CompareRequest,
    CompareResponse,
    ComparisonRowResponse,
    ComparisonSideResponse,
    DashboardStatsResponse,
    DeleteDocumentResponse,
    DocumentChunksResponse,
    DocumentDetailResponse,
    DocumentPageResponse,
    DocumentResponse,
    HealthResponse,
    PageSummary,
    QAHistoryItem,
    RecentQueryItem,
    RetrievalDebugInfo,
    SemanticMatchResponse,
    SemanticSearchRequest,
    SemanticSearchResponse,
)
from src.comparison.comparator import (
    InvalidComparisonError,
    compare_documents,
    list_comparisons,
)
from src.config.settings import Settings, get_settings
from src.db.database import get_db
from src.db.models import Document, QAHistory
from src.embeddings.embedder import Embedder, get_embedder
from src.ingestion.loader import PDFExtractionError
from src.ingestion.processor import (
    DocumentNotFoundError,
    FileTooLargeError,
    InvalidUploadError,
    PageOutOfRangeError,
    delete_document,
    get_document_chunks,
    get_document_detail,
    get_document_page,
    ingest_uploaded_pdf,
    list_documents,
)
from src.llm.gemini_client import (
    LLMClient,
    LLMNotConfiguredError,
    LLMServiceError,
    get_llm_client,
)
from src.retrieval.qa_service import answer_question
from src.retrieval.retriever import ConversationTurn
from src.vectordb.vector_store import ChromaVectorStore, get_vector_store

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["pharmalens"])


def get_embedder_dep(settings: Settings = Depends(get_settings)) -> Embedder:
    """FastAPI dependency providing the configured SentenceTransformer embedder."""
    return get_embedder(settings.embedding_model)


def get_vector_store_dep(settings: Settings = Depends(get_settings)) -> ChromaVectorStore:
    """FastAPI dependency providing the persistent ChromaDB vector store."""
    return get_vector_store(str(settings.chroma_persist_path))


def get_llm_client_dep(settings: Settings = Depends(get_settings)) -> LLMClient:
    """FastAPI dependency providing the configured Gemini LLM client."""
    return get_llm_client(api_key=settings.gemini_api_key, model_name=settings.gemini_model)


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify service health and database connectivity."""
    settings = get_settings()
    db_status = "ready"
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        logger.exception("Database health check failed: %s", exc)
        db_status = "error"

    return HealthResponse(
        status="ok" if db_status == "ready" else "degraded",
        app_name=settings.app_name,
        database=db_status,
        llm_configured=settings.llm_configured,
        embedding_model=settings.embedding_model,
    )


@router.get("/dashboard/stats", response_model=DashboardStatsResponse)
def get_dashboard_stats(db: Session = Depends(get_db)) -> DashboardStatsResponse:
    """Return real document counts, chunk totals, and recent queries."""
    total_documents = db.scalar(select(func.count(Document.id))) or 0
    indexed_documents = (
        db.scalar(select(func.count(Document.id)).where(Document.status == "indexed")) or 0
    )
    total_chunks = db.scalar(select(func.coalesce(func.sum(Document.chunk_count), 0))) or 0

    recent_rows = db.scalars(
        select(QAHistory).order_by(QAHistory.created_at.desc()).limit(5)
    ).all()
    recent_queries = [
        RecentQueryItem(
            id=row.id,
            question=row.question,
            evidence_sufficient=row.evidence_sufficient,
            created_at=row.created_at,
        )
        for row in recent_rows
    ]

    return DashboardStatsResponse(
        total_documents=total_documents,
        indexed_documents=indexed_documents,
        total_chunks=total_chunks,
        recent_queries=recent_queries,
    )


@router.post(
    "/documents/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    drug_name: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder_dep),
    vector_store: ChromaVectorStore = Depends(get_vector_store_dep),
) -> DocumentResponse:
    """Upload a pharmaceutical PDF, extract text, chunk it, and index vectors in ChromaDB."""
    content = await file.read()
    try:
        document = ingest_uploaded_pdf(
            db=db,
            filename=file.filename,
            content=content,
            settings=settings,
            title=title,
            drug_name=drug_name,
            embedder=embedder,
            vector_store=vector_store,
        )
        return DocumentResponse.model_validate(document)
    except InvalidUploadError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except FileTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(exc)
        ) from exc


@router.get("/documents", response_model=list[DocumentResponse])
def get_documents(db: Session = Depends(get_db)) -> list[DocumentResponse]:
    """List all uploaded documents in the knowledge base."""
    documents = list_documents(db)
    return [DocumentResponse.model_validate(doc) for doc in documents]


@router.get("/documents/{doc_id}", response_model=DocumentDetailResponse)
def get_document_by_id(doc_id: str, db: Session = Depends(get_db)) -> DocumentDetailResponse:
    """Get document metadata and extracted page previews."""
    try:
        document, pages = get_document_detail(db, doc_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    page_summaries = [
        PageSummary(
            page_number=page.page_number,
            char_count=page.char_count,
            preview=page.text[:220] + ("..." if len(page.text) > 220 else ""),
        )
        for page in pages
    ]

    base = DocumentResponse.model_validate(document).model_dump()
    return DocumentDetailResponse(**base, pages=page_summaries)


@router.get("/documents/{doc_id}/pages/{page_number}", response_model=DocumentPageResponse)
def read_document_page(
    doc_id: str,
    page_number: int,
    db: Session = Depends(get_db),
) -> DocumentPageResponse:
    """Retrieve the full cleaned text of a specific page for source verification."""
    try:
        document, page = get_document_page(db, doc_id, page_number)
    except (DocumentNotFoundError, PageOutOfRangeError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PDFExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc

    return DocumentPageResponse(
        document_id=document.id,
        filename=document.filename,
        title=document.title,
        page_number=page.page_number,
        total_pages=document.page_count,
        char_count=page.char_count,
        text=page.text,
    )


@router.get("/documents/{doc_id}/chunks", response_model=DocumentChunksResponse)
def inspect_document_chunks(
    doc_id: str,
    page_number: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentChunksResponse:
    """Inspect how a document is split into section-tagged, overlapping chunks."""
    try:
        document, chunks = get_document_chunks(db, doc_id, settings, page_number=page_number)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PDFExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)
        ) from exc

    sliced = chunks[offset : offset + limit]
    return DocumentChunksResponse(
        document_id=document.id,
        filename=document.filename,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        total_chunks=len(chunks),
        chunks=[
            ChunkPreview(
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                document_name=chunk.document_name,
                drug_name=chunk.drug_name,
                page_number=chunk.page_number,
                section=chunk.section,
                chunk_index=chunk.chunk_index,
                char_count=chunk.char_count,
                text=chunk.text,
            )
            for chunk in sliced
        ],
    )


@router.delete("/documents/{doc_id}", response_model=DeleteDocumentResponse)
def remove_document(
    doc_id: str,
    db: Session = Depends(get_db),
    vector_store: ChromaVectorStore = Depends(get_vector_store_dep),
) -> DeleteDocumentResponse:
    """Delete a document from ChromaDB, local storage, and the knowledge base."""
    try:
        delete_document(db, doc_id, vector_store=vector_store)
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return DeleteDocumentResponse(deleted=True, id=doc_id)


@router.post("/search/semantic", response_model=SemanticSearchResponse)
def semantic_search(
    request: SemanticSearchRequest,
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder_dep),
    vector_store: ChromaVectorStore = Depends(get_vector_store_dep),
) -> SemanticSearchResponse:
    """Embed a query and run direct similarity search against ChromaDB."""
    try:
        query_embedding = embedder.embed_query(request.query)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    matches = vector_store.query(
        query_embedding=query_embedding,
        top_k=request.top_k,
        document_ids=request.document_ids,
    )
    return SemanticSearchResponse(
        query=request.query,
        embedding_model=settings.embedding_model,
        total_matches=len(matches),
        matches=[
            SemanticMatchResponse(
                chunk_id=m.chunk_id,
                document_id=m.document_id,
                document_name=m.document_name,
                drug_name=m.drug_name,
                page_number=m.page_number,
                section=m.section,
                chunk_index=m.chunk_index,
                similarity_score=m.similarity_score,
                distance=m.distance,
                text=m.text,
            )
            for m in matches
        ],
    )


@router.post("/assistant/ask", response_model=AssistantAskResponse)
def ask_assistant(
    request: AssistantAskRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder_dep),
    vector_store: ChromaVectorStore = Depends(get_vector_store_dep),
    llm_client: LLMClient = Depends(get_llm_client_dep),
) -> AssistantAskResponse:
    """Answer a natural-language pharmaceutical question grounded in retrieved PDFs."""
    history_turns = [
        ConversationTurn(role=t.role, content=t.content)
        for t in (request.conversation_history or [])
    ]
    try:
        result = answer_question(
            db=db,
            question=request.question,
            settings=settings,
            embedder=embedder,
            vector_store=vector_store,
            llm_client=llm_client,
            document_ids=request.document_ids,
            session_id=request.session_id,
            conversation_history=history_turns,
            top_k=request.top_k,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return AssistantAskResponse(
        history_id=result.history_id,
        session_id=result.session_id,
        question=result.question,
        answer=result.answer,
        evidence_sufficient=result.evidence_sufficient,
        missing_information_note=result.missing_information_note,
        citations=[
            CitationResponse(
                citation_index=c.citation_index,
                chunk_id=c.chunk_id,
                document_id=c.document_id,
                document_name=c.document_name,
                drug_name=c.drug_name,
                page_number=c.page_number,
                section=c.section,
                passage=c.passage,
                similarity_score=c.similarity_score,
                cited_in_answer=c.cited_in_answer,
            )
            for c in result.citations
        ],
        retrieval_debug=RetrievalDebugInfo(
            effective_query=result.effective_query,
            chunks_retrieved=len(result.citations),
            chunks_filtered_out=result.filtered_out_count,
            min_similarity_score=settings.min_similarity_score,
            embedding_model=result.embedding_model,
            llm_model=result.llm_model,
        ),
    )


@router.get("/assistant/history", response_model=list[QAHistoryItem])
def get_assistant_history(
    session_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> list[QAHistoryItem]:
    """Return persisted Q&A turns with citations, optionally filtered by session_id."""
    stmt = select(QAHistory)
    if session_id:
        stmt = stmt.where(QAHistory.session_id == session_id)
    rows = db.scalars(stmt.order_by(QAHistory.created_at.desc()).limit(limit)).all()

    items: list[QAHistoryItem] = []
    for row in rows:
        raw_citations = json.loads(row.citations_json or "[]")
        items.append(
            QAHistoryItem(
                id=row.id,
                session_id=row.session_id,
                question=row.question,
                answer=row.answer,
                evidence_sufficient=row.evidence_sufficient,
                citations=[CitationResponse(**c) for c in raw_citations],
                created_at=row.created_at,
            )
        )
    return items


@router.post("/compare", response_model=CompareResponse)
def compare_drug_documents(
    request: CompareRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    embedder: Embedder = Depends(get_embedder_dep),
    vector_store: ChromaVectorStore = Depends(get_vector_store_dep),
    llm_client: LLMClient = Depends(get_llm_client_dep),
) -> CompareResponse:
    """Compare two indexed pharmaceutical documents across key safety/clinical sections."""
    try:
        result = compare_documents(
            db=db,
            doc_a_id=request.doc_a_id,
            doc_b_id=request.doc_b_id,
            settings=settings,
            embedder=embedder,
            vector_store=vector_store,
            llm_client=llm_client,
            sections=request.sections,
            top_k_per_section=request.top_k_per_section,
        )
    except DocumentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidComparisonError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except LLMNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    except LLMServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    return CompareResponse(
        comparison_id=result.comparison_id,
        doc_a_id=result.doc_a_id,
        doc_a_name=result.doc_a_name,
        doc_a_drug=result.doc_a_drug,
        doc_b_id=result.doc_b_id,
        doc_b_name=result.doc_b_name,
        doc_b_drug=result.doc_b_drug,
        rows=[
            ComparisonRowResponse(
                section_key=row.section_key,
                section_label=row.section_label,
                comparability=row.comparability,
                key_differences=row.key_differences,
                doc_a=ComparisonSideResponse(
                    status=row.doc_a.status,
                    summary=row.doc_a.summary,
                    citations=[
                        CitationResponse(
                            citation_index=c.citation_index,
                            chunk_id=c.chunk_id,
                            document_id=c.document_id,
                            document_name=c.document_name,
                            drug_name=c.drug_name,
                            page_number=c.page_number,
                            section=c.section,
                            passage=c.passage,
                            similarity_score=c.similarity_score,
                            cited_in_answer=c.cited_in_answer,
                        )
                        for c in row.doc_a.citations
                    ],
                ),
                doc_b=ComparisonSideResponse(
                    status=row.doc_b.status,
                    summary=row.doc_b.summary,
                    citations=[
                        CitationResponse(
                            citation_index=c.citation_index,
                            chunk_id=c.chunk_id,
                            document_id=c.document_id,
                            document_name=c.document_name,
                            drug_name=c.drug_name,
                            page_number=c.page_number,
                            section=c.section,
                            passage=c.passage,
                            similarity_score=c.similarity_score,
                            cited_in_answer=c.cited_in_answer,
                        )
                        for c in row.doc_b.citations
                    ],
                ),
            )
            for row in result.rows
        ],
        llm_model=result.llm_model,
        created_at=result.created_at,
    )


@router.get("/comparisons", response_model=list[CompareResponse])
def get_recent_comparisons(
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> list[CompareResponse]:
    """List recently executed two-document comparisons."""
    rows = list_comparisons(db, limit=limit)
    responses: list[CompareResponse] = []
    for row in rows:
        payload = json.loads(row.result_json)
        responses.append(
            CompareResponse(
                comparison_id=row.id,
                doc_a_id=row.doc_a_id,
                doc_a_name=payload["doc_a_name"],
                doc_a_drug=payload.get("doc_a_drug"),
                doc_b_id=row.doc_b_id,
                doc_b_name=payload["doc_b_name"],
                doc_b_drug=payload.get("doc_b_drug"),
                rows=[ComparisonRowResponse(**r) for r in payload.get("rows", [])],
                llm_model=payload.get("llm_model", ""),
                created_at=row.created_at,
            )
        )
    return responses
