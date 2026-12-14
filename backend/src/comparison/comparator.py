"""Two-document pharmaceutical comparison engine with citation grounding."""

from dataclasses import dataclass
from datetime import datetime
import json
import re
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.config.settings import Settings
from src.db.models import Comparison, Document
from src.embeddings.embedder import Embedder
from src.ingestion.processor import get_document_or_raise
from src.llm.gemini_client import LLMClient
from src.prompts.templates import (
    PHARMA_COMPARISON_SYSTEM_PROMPT,
    ComparisonLLMOutput,
    ComparisonLLMRow,
    build_comparison_user_prompt,
)
from src.retrieval.qa_service import CitationItem
from src.retrieval.retriever import RetrievedPassage, retrieve_relevant_passages
from src.vectordb.vector_store import ChromaVectorStore

SideStatus = Literal["present", "confirmed_absent", "not_found_in_retrieved"]
ComparabilityStatus = Literal["comparable", "partial_evidence", "not_comparable"]


class InvalidComparisonError(Exception):
    """Raised when comparison inputs are invalid (e.g., same document or unindexed)."""


SECTION_DEFINITIONS: dict[str, tuple[str, str]] = {
    "indications": (
        "Indications & Usage",
        "indications and usage approved conditions therapeutic uses",
    ),
    "contraindications": (
        "Contraindications",
        "contraindications do not use hypersensitivity severe renal impairment",
    ),
    "warnings_and_precautions": (
        "Warnings & Precautions",
        "warnings and precautions boxed warning monitoring risk",
    ),
    "adverse_reactions": (
        "Adverse Reactions",
        "adverse reactions side effects common reactions clinical trials",
    ),
    "dosage_and_administration": (
        "Dosage & Administration",
        "dosage and administration recommended dose titration maximum dose",
    ),
    "drug_interactions": (
        "Drug Interactions",
        "drug interactions concomitant therapy contraindicated combinations",
    ),
    "use_in_specific_populations": (
        "Use in Specific Populations",
        "pregnancy lactation pediatric geriatric renal hepatic impairment",
    ),
}

DEFAULT_COMPARISON_SECTIONS: list[str] = [
    "indications",
    "contraindications",
    "warnings_and_precautions",
    "adverse_reactions",
]


@dataclass(frozen=True)
class ComparisonSideResult:
    """Comparison outcome and source citations for one document in one section."""

    status: SideStatus
    summary: str
    citations: list[CitationItem]


@dataclass(frozen=True)
class ComparisonRowResult:
    """Side-by-side comparison row for a pharmaceutical section."""

    section_key: str
    section_label: str
    comparability: ComparabilityStatus
    key_differences: str
    doc_a: ComparisonSideResult
    doc_b: ComparisonSideResult


@dataclass(frozen=True)
class ComparisonResult:
    """Full comparison output across two drug documents."""

    comparison_id: str
    doc_a_id: str
    doc_a_name: str
    doc_a_drug: str | None
    doc_b_id: str
    doc_b_name: str
    doc_b_drug: str | None
    rows: list[ComparisonRowResult]
    llm_model: str
    created_at: datetime


def _resolve_section_spec(section_key: str) -> tuple[str, str, str]:
    normalized = section_key.strip().lower().replace(" ", "_")
    if normalized in SECTION_DEFINITIONS:
        label, query = SECTION_DEFINITIONS[normalized]
        return normalized, label, query
    label = section_key.strip().replace("_", " ").title()
    return normalized, label, f"{label} {section_key}"


def _extract_prefixed_citations(
    summary: str,
    prefix: str,
    model_cited_indices: list[int],
    passages: list[RetrievedPassage],
) -> set[int]:
    if not passages:
        return set()
    pattern = re.compile(rf"\[{prefix}(\d+)\]")
    inline = {int(m.group(1)) for m in pattern.finditer(summary)}
    combined = inline | set(model_cited_indices)
    return {idx for idx in combined if 1 <= idx <= len(passages)}


def _build_side_result(
    passages: list[RetrievedPassage],
    prefix: str,
    llm_side,
    min_similarity_score: float,
) -> ComparisonSideResult:
    if not passages:
        return ComparisonSideResult(
            status="not_found_in_retrieved",
            summary=(
                "No passages met the similarity threshold "
                f"({min_similarity_score:.2f}) for this section."
            ),
            citations=[],
        )

    if llm_side is None:
        return ComparisonSideResult(
            status="not_found_in_retrieved",
            summary="No findings returned for this section.",
            citations=[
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
                    cited_in_answer=False,
                )
                for p in passages
            ],
        )

    valid_cited = _extract_prefixed_citations(
        summary=llm_side.summary,
        prefix=prefix,
        model_cited_indices=llm_side.cited_indices,
        passages=passages,
    )
    return ComparisonSideResult(
        status=llm_side.status,
        summary=llm_side.summary.strip(),
        citations=[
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
            for p in passages
        ],
    )


def _derive_comparability(
    side_a_status: SideStatus,
    side_b_status: SideStatus,
    llm_comparability: ComparabilityStatus | None,
) -> ComparabilityStatus:
    a_has_evidence = side_a_status in ("present", "confirmed_absent")
    b_has_evidence = side_b_status in ("present", "confirmed_absent")

    if not a_has_evidence and not b_has_evidence:
        return "not_comparable"
    if a_has_evidence != b_has_evidence:
        return "partial_evidence"
    if llm_comparability == "not_comparable":
        return "not_comparable"
    return "comparable"


def _serialize_comparison_rows(rows: list[ComparisonRowResult]) -> list[dict]:
    def _side_to_dict(side: ComparisonSideResult) -> dict:
        return {
            "status": side.status,
            "summary": side.summary,
            "citations": [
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
                for c in side.citations
            ],
        }

    return [
        {
            "section_key": r.section_key,
            "section_label": r.section_label,
            "comparability": r.comparability,
            "key_differences": r.key_differences,
            "doc_a": _side_to_dict(r.doc_a),
            "doc_b": _side_to_dict(r.doc_b),
        }
        for r in rows
    ]


def compare_documents(
    db: Session,
    doc_a_id: str,
    doc_b_id: str,
    settings: Settings,
    embedder: Embedder,
    vector_store: ChromaVectorStore,
    llm_client: LLMClient,
    sections: list[str] | None = None,
    top_k_per_section: int = 3,
) -> ComparisonResult:
    """Retrieve section-targeted passages for two drug PDFs and compare them side by side."""
    if doc_a_id == doc_b_id:
        raise InvalidComparisonError("Please select two different documents to compare.")

    doc_a: Document = get_document_or_raise(db, doc_a_id)
    doc_b: Document = get_document_or_raise(db, doc_b_id)

    for doc in (doc_a, doc_b):
        if doc.status != "indexed" or doc.chunk_count == 0:
            raise InvalidComparisonError(
                f"Document '{doc.filename}' is not indexed (status={doc.status})."
            )

    requested_sections = sections or DEFAULT_COMPARISON_SECTIONS
    resolved_specs = [_resolve_section_spec(s) for s in requested_sections if s.strip()]
    if not resolved_specs:
        raise InvalidComparisonError("At least one comparison section is required.")

    section_contexts: list[tuple[str, str, list[RetrievedPassage], list[RetrievedPassage]]] = []
    any_evidence_found = False

    for sec_key, sec_label, sec_query in resolved_specs:
        res_a = retrieve_relevant_passages(
            question=sec_query,
            embedder=embedder,
            vector_store=vector_store,
            top_k=top_k_per_section,
            document_ids=[doc_a.id],
            min_similarity_score=settings.min_similarity_score,
        )
        res_b = retrieve_relevant_passages(
            question=sec_query,
            embedder=embedder,
            vector_store=vector_store,
            top_k=top_k_per_section,
            document_ids=[doc_b.id],
            min_similarity_score=settings.min_similarity_score,
        )
        if res_a.has_evidence or res_b.has_evidence:
            any_evidence_found = True
        section_contexts.append((sec_key, sec_label, res_a.passages, res_b.passages))

    llm_rows_by_key: dict[str, ComparisonLLMRow] = {}
    if any_evidence_found:
        doc_a_label = doc_a.drug_name or doc_a.title or doc_a.filename
        doc_b_label = doc_b.drug_name or doc_b.title or doc_b.filename
        user_prompt = build_comparison_user_prompt(
            doc_a_label=doc_a_label,
            doc_b_label=doc_b_label,
            section_contexts=section_contexts,
        )
        llm_output = llm_client.generate_structured(
            system_prompt=PHARMA_COMPARISON_SYSTEM_PROMPT,
            user_prompt=user_prompt,
            response_schema=ComparisonLLMOutput,
        )
        llm_rows_by_key = {row.section_key.strip().lower(): row for row in llm_output.rows}

    final_rows: list[ComparisonRowResult] = []
    for sec_key, sec_label, passages_a, passages_b in section_contexts:
        llm_row = llm_rows_by_key.get(sec_key)
        side_a = _build_side_result(
            passages=passages_a,
            prefix="A",
            llm_side=llm_row.doc_a if llm_row else None,
            min_similarity_score=settings.min_similarity_score,
        )
        side_b = _build_side_result(
            passages=passages_b,
            prefix="B",
            llm_side=llm_row.doc_b if llm_row else None,
            min_similarity_score=settings.min_similarity_score,
        )
        comparability = _derive_comparability(
            side_a_status=side_a.status,
            side_b_status=side_b.status,
            llm_comparability=llm_row.comparability if llm_row else None,
        )

        if comparability == "not_comparable" and not passages_a and not passages_b:
            key_diff = "Cannot compare reliably: no sufficiently relevant passages were retrieved from either document."
        elif llm_row is not None:
            key_diff = llm_row.key_differences.strip()
        else:
            key_diff = "Partial or insufficient evidence retrieved to summarize differences."

        final_rows.append(
            ComparisonRowResult(
                section_key=sec_key,
                section_label=sec_label,
                comparability=comparability,
                key_differences=key_diff,
                doc_a=side_a,
                doc_b=side_b,
            )
        )

    serialized_payload = {
        "doc_a_name": doc_a.filename,
        "doc_a_drug": doc_a.drug_name,
        "doc_b_name": doc_b.filename,
        "doc_b_drug": doc_b.drug_name,
        "llm_model": llm_client.model_name if any_evidence_found else "skipped-no-evidence",
        "rows": _serialize_comparison_rows(final_rows),
    }
    comparison_row = Comparison(
        doc_a_id=doc_a.id,
        doc_b_id=doc_b.id,
        result_json=json.dumps(serialized_payload),
    )
    db.add(comparison_row)
    db.commit()
    db.refresh(comparison_row)

    return ComparisonResult(
        comparison_id=comparison_row.id,
        doc_a_id=doc_a.id,
        doc_a_name=doc_a.filename,
        doc_a_drug=doc_a.drug_name,
        doc_b_id=doc_b.id,
        doc_b_name=doc_b.filename,
        doc_b_drug=doc_b.drug_name,
        rows=final_rows,
        llm_model=serialized_payload["llm_model"],
        created_at=comparison_row.created_at,
    )


def list_comparisons(db: Session, limit: int = 10) -> list[Comparison]:
    """Return recent saved comparisons ordered newest first."""
    return list(
        db.scalars(select(Comparison).order_by(Comparison.created_at.desc()).limit(limit)).all()
    )
