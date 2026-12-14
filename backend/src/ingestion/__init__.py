"""Document ingestion package for PDF loading, validation, and storage."""

from src.ingestion.loader import (
    ExtractedDocument,
    ExtractedPage,
    PDFExtractionError,
    clean_extracted_text,
    extract_pdf_pages,
    extract_single_page,
)
from src.ingestion.processor import (
    DocumentNotFoundError,
    FileTooLargeError,
    InvalidUploadError,
    PageOutOfRangeError,
    delete_document,
    get_document_detail,
    get_document_or_raise,
    get_document_page,
    ingest_uploaded_pdf,
    list_documents,
    sanitize_filename,
    validate_pdf_upload,
)

__all__ = [
    "DocumentNotFoundError",
    "ExtractedDocument",
    "ExtractedPage",
    "FileTooLargeError",
    "InvalidUploadError",
    "PDFExtractionError",
    "PageOutOfRangeError",
    "clean_extracted_text",
    "delete_document",
    "extract_pdf_pages",
    "extract_pdf_pages",
    "extract_single_page",
    "get_document_detail",
    "get_document_or_raise",
    "get_document_page",
    "ingest_uploaded_pdf",
    "list_documents",
    "sanitize_filename",
    "validate_pdf_upload",
]
