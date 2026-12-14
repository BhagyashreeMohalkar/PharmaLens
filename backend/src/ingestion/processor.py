"""Upload validation, file storage, and document lifecycle management."""

import logging
from pathlib import Path
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.chunking.chunker import TextChunk, chunk_document_pages
from src.config.settings import Settings
from src.db.models import Document
from src.embeddings.embedder import Embedder
from src.ingestion.loader import (
    ExtractedPage,
    PDFExtractionError,
    extract_pdf_pages,
    extract_single_page,
)
from src.vectordb.vector_store import ChromaVectorStore

logger = logging.getLogger(__name__)


class InvalidUploadError(Exception):
    """Raised when an uploaded file fails format or content validation."""


class FileTooLargeError(Exception):
    """Raised when an uploaded file exceeds the configured size limit."""


class DocumentNotFoundError(Exception):
    """Raised when a document ID does not exist."""


class PageOutOfRangeError(Exception):
    """Raised when a requested page number does not exist in the document."""


def sanitize_filename(filename: str) -> str:
    """Strip directory paths and unsafe characters from an uploaded filename."""
    base_name = Path(filename).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base_name).strip("._")
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned or 'document'}.pdf"
    return cleaned


def validate_pdf_upload(filename: str | None, content: bytes, max_size_mb: int) -> str:
    """Validate PDF filename, size limit, and magic header bytes."""
    if not filename or not filename.strip():
        raise InvalidUploadError("A filename is required.")
    if not filename.strip().lower().endswith(".pdf"):
        raise InvalidUploadError("Only PDF files (.pdf) are supported.")
    if not content:
        raise InvalidUploadError("Uploaded file is empty.")

    max_bytes = max_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise FileTooLargeError(f"File exceeds maximum allowed size of {max_size_mb} MB.")

    if not content.lstrip().startswith(b"%PDF-"):
        raise InvalidUploadError("File does not appear to be a valid PDF document.")

    return sanitize_filename(filename)


def ingest_uploaded_pdf(
    db: Session,
    filename: str | None,
    content: bytes,
    settings: Settings,
    title: str | None = None,
    drug_name: str | None = None,
    embedder: Embedder | None = None,
    vector_store: ChromaVectorStore | None = None,
) -> Document:
    """Validate, store, extract text from, and persist metadata for an uploaded PDF."""
    safe_name = validate_pdf_upload(filename, content, settings.max_upload_size_mb)

    doc_id = str(uuid.uuid4())
    settings.raw_upload_path.mkdir(parents=True, exist_ok=True)
    stored_path = settings.raw_upload_path / f"{doc_id}_{safe_name}"
    stored_path.write_bytes(content)

    display_title = (title or "").strip() or Path(safe_name).stem.replace("_", " ")
    document = Document(
        id=doc_id,
        filename=Path(filename or safe_name).name,
        title=display_title,
        drug_name=(drug_name or "").strip() or None,
        file_path=str(stored_path),
        file_size_bytes=len(content),
        page_count=0,
        chunk_count=0,
        status="processing",
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    try:
        extracted = extract_pdf_pages(stored_path)
        document.page_count = extracted.page_count

        if not (title or "").strip() and extracted.metadata.get("title"):
            document.title = extracted.metadata["title"][:255]

        if extracted.total_chars == 0:
            document.status = "failed"
            document.error_message = (
                "No extractable text found in PDF (it may contain only scanned images)."
            )
        else:
            chunks = chunk_document_pages(
                pages=extracted.pages,
                document_id=document.id,
                document_name=document.filename,
                drug_name=document.drug_name,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            document.chunk_count = len(chunks)

            if chunks and embedder is not None and vector_store is not None:
                try:
                    embeddings = embedder.embed_texts([chunk.text for chunk in chunks])
                    vector_store.upsert_chunks(chunks, embeddings)
                    document.status = "indexed"
                    document.error_message = None
                except Exception as exc:
                    try:
                        vector_store.delete_document_chunks(document.id)
                    except Exception:
                        pass
                    document.status = "failed"
                    document.error_message = f"Vector indexing failed: {exc}"
                    logger.exception("Vector indexing failed for %s: %s", document.id, exc)
            else:
                document.status = "extracted"
                document.error_message = None

        logger.info(
            "Processed PDF %s (id=%s, pages=%d, chars=%d, status=%s)",
            document.filename,
            document.id,
            document.page_count,
            extracted.total_chars,
            document.status,
        )
    except PDFExtractionError as exc:
        document.status = "failed"
        document.error_message = str(exc)
        logger.warning("PDF extraction failed for %s: %s", document.id, exc)

    db.commit()
    db.refresh(document)
    return document


def list_documents(db: Session) -> list[Document]:
    """Return all uploaded documents ordered newest first."""
    return list(db.scalars(select(Document).order_by(Document.created_at.desc())).all())


def get_document_or_raise(db: Session, doc_id: str) -> Document:
    """Fetch a document by ID or raise DocumentNotFoundError."""
    document = db.get(Document, doc_id)
    if document is None:
        raise DocumentNotFoundError(f"Document '{doc_id}' not found.")
    return document


def get_document_detail(db: Session, doc_id: str) -> tuple[Document, list[ExtractedPage]]:
    """Return a document along with per-page extraction summaries."""
    document = get_document_or_raise(db, doc_id)
    file_path = Path(document.file_path)
    if not file_path.exists():
        return document, []

    try:
        extracted = extract_pdf_pages(file_path)
        return document, extracted.pages
    except PDFExtractionError:
        return document, []


def get_document_page(db: Session, doc_id: str, page_number: int) -> tuple[Document, ExtractedPage]:
    """Extract and return a single page's cleaned text for the Evidence Viewer."""
    document = get_document_or_raise(db, doc_id)
    file_path = Path(document.file_path)
    if not file_path.exists():
        raise PDFExtractionError("Stored PDF file is missing on disk.")

    try:
        page = extract_single_page(file_path, page_number)
        return document, page
    except (IndexError, ValueError) as exc:
        raise PageOutOfRangeError(str(exc)) from exc


def get_document_chunks(
    db: Session,
    doc_id: str,
    settings: Settings,
    page_number: int | None = None,
) -> tuple[Document, list[TextChunk]]:
    """Build section-aware overlapping chunks for a document (optionally filtered by page)."""
    document = get_document_or_raise(db, doc_id)
    file_path = Path(document.file_path)
    if not file_path.exists():
        raise PDFExtractionError("Stored PDF file is missing on disk.")

    extracted = extract_pdf_pages(file_path)
    chunks = chunk_document_pages(
        pages=extracted.pages,
        document_id=document.id,
        document_name=document.filename,
        drug_name=document.drug_name,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    if page_number is not None:
        chunks = [c for c in chunks if c.page_number == page_number]
    return document, chunks


def delete_document(
    db: Session,
    doc_id: str,
    vector_store: ChromaVectorStore | None = None,
) -> None:
    """Delete a document's vectors, local PDF file, and database record."""
    document = get_document_or_raise(db, doc_id)
    if vector_store is not None:
        vector_store.delete_document_chunks(document.id)

    file_path = Path(document.file_path)
    if file_path.exists():
        file_path.unlink()

    db.delete(document)
    db.commit()
    logger.info("Deleted document %s (%s)", document.id, document.filename)
