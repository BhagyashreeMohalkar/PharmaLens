"""PDF text extraction and normalization using PyMuPDF."""

from dataclasses import dataclass
from pathlib import Path
import re

import pymupdf


class PDFExtractionError(Exception):
    """Raised when a PDF file cannot be opened or read."""


@dataclass(frozen=True)
class ExtractedPage:
    """Text and metadata extracted from a single PDF page (1-indexed)."""

    page_number: int
    text: str
    char_count: int


@dataclass(frozen=True)
class ExtractedDocument:
    """Full page-by-page extraction output for a PDF file."""

    page_count: int
    pages: list[ExtractedPage]
    metadata: dict[str, str]

    @property
    def total_chars(self) -> int:
        return sum(page.char_count for page in self.pages)


def clean_extracted_text(raw_text: str) -> str:
    """Normalize line endings, whitespace, and spacing while preserving paragraphs."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    # Collapse horizontal whitespace on each line
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    normalized = "\n".join(lines)
    # Collapse 3+ consecutive newlines to a single blank line
    normalized = re.sub(r"\n{3,}", "\n\n", normalized)
    return normalized.strip()


def extract_pdf_pages(file_path: Path) -> ExtractedDocument:
    """Extract cleaned text page-by-page from a PDF, preserving 1-based page numbers."""
    if not file_path.exists():
        raise PDFExtractionError(f"PDF file not found: {file_path}")

    try:
        with pymupdf.open(file_path) as doc:
            if doc.is_encrypted:
                raise PDFExtractionError("Encrypted or password-protected PDFs are not supported.")

            raw_meta = doc.metadata or {}
            metadata = {
                "title": (raw_meta.get("title") or "").strip(),
                "author": (raw_meta.get("author") or "").strip(),
                "subject": (raw_meta.get("subject") or "").strip(),
            }

            pages: list[ExtractedPage] = []
            for page_number, page in enumerate(doc, start=1):
                cleaned = clean_extracted_text(page.get_text("text"))
                pages.append(
                    ExtractedPage(
                        page_number=page_number,
                        text=cleaned,
                        char_count=len(cleaned),
                    )
                )

            return ExtractedDocument(
                page_count=len(pages),
                pages=pages,
                metadata=metadata,
            )
    except PDFExtractionError:
        raise
    except Exception as exc:
        raise PDFExtractionError(f"Failed to parse PDF: {exc}") from exc


def extract_single_page(file_path: Path, page_number: int) -> ExtractedPage:
    """Extract cleaned text for a specific 1-based page number."""
    if page_number < 1:
        raise ValueError("Page number must be >= 1.")
    if not file_path.exists():
        raise PDFExtractionError(f"PDF file not found: {file_path}")

    try:
        with pymupdf.open(file_path) as doc:
            if page_number > len(doc):
                raise IndexError(f"Page {page_number} out of range (total pages: {len(doc)}).")
            page = doc[page_number - 1]
            cleaned = clean_extracted_text(page.get_text("text"))
            return ExtractedPage(
                page_number=page_number,
                text=cleaned,
                char_count=len(cleaned),
            )
    except (IndexError, ValueError):
        raise
    except Exception as exc:
        raise PDFExtractionError(f"Failed to read page {page_number}: {exc}") from exc
