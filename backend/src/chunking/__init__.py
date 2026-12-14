"""Text chunking and section metadata preservation package."""

from src.chunking.chunker import TextChunk, chunk_document_pages, detect_section_heading

__all__ = ["TextChunk", "chunk_document_pages", "detect_section_heading"]
