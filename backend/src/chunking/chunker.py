"""Section-aware overlapping text chunker for pharmaceutical documents."""

from dataclasses import dataclass
import re

from src.ingestion.loader import ExtractedPage

# Matches numbered FDA label headings (e.g., "4 CONTRAINDICATIONS", "5.1 Lactic Acidosis")
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:\d{1,2}(?:\.\d{1,2})?)\s+[A-Z][A-Za-z0-9 ,/&()-]{2,80}$"
)

# Common pharmaceutical monograph / label section keywords
_KNOWN_PHARMA_HEADINGS = (
    "BOXED WARNING",
    "HIGHLIGHTS OF PRESCRIBING INFORMATION",
    "INDICATIONS AND USAGE",
    "INDICATIONS",
    "DOSAGE AND ADMINISTRATION",
    "DOSAGE FORMS AND STRENGTHS",
    "CONTRAINDICATIONS",
    "WARNINGS AND PRECAUTIONS",
    "WARNINGS",
    "PRECAUTIONS",
    "ADVERSE REACTIONS",
    "SIDE EFFECTS",
    "DRUG INTERACTIONS",
    "USE IN SPECIFIC POPULATIONS",
    "PREGNANCY",
    "LACTATION",
    "PEDIATRIC USE",
    "GERIATRIC USE",
    "RENAL IMPAIRMENT",
    "HEPATIC IMPAIRMENT",
    "OVERDOSAGE",
    "DESCRIPTION",
    "CLINICAL PHARMACOLOGY",
    "MECHANISM OF ACTION",
    "PHARMACOKINETICS",
    "CLINICAL STUDIES",
    "HOW SUPPLIED",
    "STORAGE AND HANDLING",
    "PATIENT COUNSELING INFORMATION",
    "MEDICATION GUIDE",
)


@dataclass(frozen=True)
class TextChunk:
    """A retrievable text chunk with traceable source metadata."""

    chunk_id: str
    document_id: str
    document_name: str
    drug_name: str | None
    page_number: int
    section: str
    chunk_index: int
    text: str
    char_count: int

    def to_chroma_metadata(self) -> dict[str, str | int]:
        """Serialize metadata into ChromaDB-compatible flat primitives."""
        return {
            "document_id": self.document_id,
            "document_name": self.document_name,
            "drug_name": self.drug_name or "",
            "page_number": self.page_number,
            "section": self.section,
            "chunk_index": self.chunk_index,
            "char_count": self.char_count,
        }


def detect_section_heading(line: str) -> str | None:
    """Identify whether a single line looks like a pharmaceutical section heading."""
    cleaned = re.sub(r"\s+", " ", line).strip(" :.-•\t")
    if not cleaned or len(cleaned) < 4 or len(cleaned) > 90:
        return None

    # Ignore lines that look like complete sentences ending in a period
    if cleaned.endswith("."):
        return None

    upper = cleaned.upper()
    for known in _KNOWN_PHARMA_HEADINGS:
        if upper == known or upper.endswith(f" {known}") or upper.startswith(f"{known} "):
            return cleaned

    if _NUMBERED_HEADING_RE.match(cleaned):
        return cleaned

    # All-caps short lines without digits-only content (e.g., "CLINICAL PHARMACOLOGY")
    alpha_chars = [ch for ch in cleaned if ch.isalpha()]
    if len(alpha_chars) >= 5 and cleaned == upper and len(cleaned.split()) <= 8:
        return cleaned

    return None


def _split_long_paragraph(paragraph: str, chunk_size: int) -> list[str]:
    """Split a paragraph larger than chunk_size at sentence or word boundaries."""
    if len(paragraph) <= chunk_size:
        return [paragraph]

    pieces: list[str] = []
    remaining = paragraph.strip()
    while len(remaining) > chunk_size:
        window = remaining[:chunk_size]
        # Prefer splitting at sentence end, then whitespace
        split_at = max(
            window.rfind(". "),
            window.rfind("; "),
            window.rfind("? "),
            window.rfind("! "),
        )
        if split_at >= chunk_size // 3:
            split_at += 1  # keep the punctuation
        else:
            split_at = window.rfind(" ")
            if split_at <= 0:
                split_at = chunk_size

        pieces.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()

    if remaining:
        pieces.append(remaining)
    return pieces


def _tail_with_word_boundary(text: str, overlap: int) -> str:
    """Take up to `overlap` trailing characters without cutting a word in half."""
    if overlap <= 0 or not text:
        return ""
    if len(text) <= overlap:
        return text
    tail = text[-overlap:]
    first_space = tail.find(" ")
    if 0 < first_space < len(tail) - 1:
        return tail[first_space + 1 :].strip()
    return tail.strip()


def _split_block_into_chunks(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Pack paragraphs into chunks up to chunk_size with clean overlap."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size.")

    raw_paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    effective_unit_max = max(chunk_size - chunk_overlap - 2, chunk_size // 2)
    units: list[str] = []
    for para in raw_paragraphs:
        units.extend(_split_long_paragraph(para, effective_unit_max))

    chunks: list[str] = []
    current = ""
    for unit in units:
        separator = "\n\n" if current else ""
        if len(current) + len(separator) + len(unit) <= chunk_size:
            current = f"{current}{separator}{unit}" if current else unit
        else:
            if current:
                chunks.append(current)
                overlap_prefix = _tail_with_word_boundary(current, chunk_overlap)
                if overlap_prefix and len(overlap_prefix) + 2 + len(unit) <= chunk_size:
                    current = f"{overlap_prefix}\n\n{unit}"
                else:
                    current = unit
            else:
                current = unit

    if current:
        chunks.append(current)

    return chunks


def _segment_page_by_sections(
    page_text: str, initial_section: str
) -> tuple[list[tuple[str, str]], str]:
    """Split a page's text into (section_name, block_text) segments."""
    segments: list[tuple[str, str]] = []
    current_section = initial_section
    buffer_lines: list[str] = []

    for line in page_text.split("\n"):
        heading = detect_section_heading(line)
        if heading:
            body = "\n".join(buffer_lines).strip()
            if body:
                segments.append((current_section, body))
            current_section = heading
            buffer_lines = [line]
        else:
            buffer_lines.append(line)

    trailing_body = "\n".join(buffer_lines).strip()
    if trailing_body:
        segments.append((current_section, trailing_body))

    return segments, current_section


def chunk_document_pages(
    pages: list[ExtractedPage],
    document_id: str,
    document_name: str,
    drug_name: str | None = None,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[TextChunk]:
    """Convert extracted PDF pages into overlapping chunks with page and section metadata."""
    chunks: list[TextChunk] = []
    current_section = "General"
    chunk_index = 0

    for page in pages:
        if not page.text.strip():
            continue

        segments, current_section = _segment_page_by_sections(page.text, current_section)
        for section_name, block_text in segments:
            for piece in _split_block_into_chunks(block_text, chunk_size, chunk_overlap):
                cleaned_piece = piece.strip()
                if not cleaned_piece:
                    continue
                chunks.append(
                    TextChunk(
                        chunk_id=f"{document_id}_chunk_{chunk_index}",
                        document_id=document_id,
                        document_name=document_name,
                        drug_name=drug_name,
                        page_number=page.page_number,
                        section=section_name,
                        chunk_index=chunk_index,
                        text=cleaned_piece,
                        char_count=len(cleaned_piece),
                    )
                )
                chunk_index += 1

    return chunks
