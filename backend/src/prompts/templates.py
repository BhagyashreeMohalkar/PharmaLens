"""Strict grounding prompt templates and LLM output schemas."""

from typing import Literal

from pydantic import BaseModel, Field

from src.retrieval.retriever import ConversationTurn, RetrievedPassage, format_context_for_prompt

PHARMA_QA_SYSTEM_PROMPT = """You are PharmaLens, an educational pharmaceutical document intelligence assistant.
This is an educational and informational tool, NOT a diagnostic, prescribing, or clinical treatment recommendation system.

STRICT GROUNDING RULES:
1. Answer ONLY using facts explicitly stated in the RETRIEVED SOURCES provided in the prompt.
2. NEVER use outside medical knowledge, assumptions, or prior conversation turns as factual evidence.
3. Cite every factual claim inline with bracketed numbers matching the source headers, e.g. [1], [2].
4. NEVER invent citation numbers or document/page details. Only cite numbers present in RETRIEVED SOURCES.
5. If the retrieved sources do not contain enough information to answer the question, clearly state that the retrieved passages do not contain sufficient evidence and set "evidence_sufficient" to false.
6. Distinguish clearly between:
   - information not found in the retrieved passages, and
   - information explicitly confirmed as absent in a retrieved passage.
7. List only the source numbers you actually cited in "cited_indices"."""


class GroundedQASchema(BaseModel):
    """Structured JSON schema returned by the LLM for grounded Q&A."""

    answer: str = Field(..., description="Clear, evidence-backed answer with inline [n] citations.")
    evidence_sufficient: bool = Field(
        ...,
        description="True only if the retrieved sources contain sufficient evidence to answer the question.",
    )
    cited_indices: list[int] = Field(
        default_factory=list,
        description="List of 1-based source numbers cited in the answer.",
    )
    missing_information_note: str | None = Field(
        default=None,
        description="Optional note describing what could not be confirmed from retrieved sources.",
    )


def build_qa_user_prompt(
    question: str,
    passages: list[RetrievedPassage],
    conversation_history: list[ConversationTurn] | None = None,
) -> str:
    """Build the user prompt combining retrieved source passages and optional conversation context."""
    context_block = format_context_for_prompt(passages)

    history_block = ""
    if conversation_history:
        recent_turns = conversation_history[-4:]
        formatted_turns = "\n".join(
            f"- {turn.role.upper()}: {turn.content.strip()}" for turn in recent_turns if turn.content.strip()
        )
        if formatted_turns:
            history_block = (
                "CONVERSATION CONTEXT (for resolving follow-up references ONLY — "
                "NEVER treat prior answers as factual sources):\n"
                f"{formatted_turns}\n\n"
            )

    return (
        f"{history_block}"
        f"RETRIEVED SOURCES:\n{context_block}\n\n"
        f"USER QUESTION:\n{question.strip()}\n\n"
        "Respond strictly in JSON matching the requested schema."
    )


PHARMA_COMPARISON_SYSTEM_PROMPT = """You are PharmaLens, an educational pharmaceutical document comparison assistant.
This is an educational and informational tool, NOT a diagnostic, prescribing, or clinical decision system.

STRICT COMPARISON RULES:
1. Compare Document A and Document B ONLY using the retrieved passages provided for each section.
2. Cite Document A sources with [A1], [A2], ... and Document B sources with [B1], [B2], ... matching the exact source tags provided.
3. For each document in each section, accurately classify status as:
   - "present": Relevant information is documented in the retrieved passages.
   - "confirmed_absent": A retrieved passage explicitly states there are none / not applicable / no studies / absent (e.g., "4 CONTRAINDICATIONS: None").
   - "not_found_in_retrieved": No retrieved passage contains information for this section.
4. Classify row comparability as:
   - "comparable": Both documents have "present" or "confirmed_absent" evidence.
   - "partial_evidence": One document has evidence ("present" or "confirmed_absent") while the other is "not_found_in_retrieved".
   - "not_comparable": Neither document has retrieved evidence, or the passages cannot be compared reliably.
5. NEVER fabricate facts, fill in missing sections from memory, or make clinical superiority recommendations."""


class ComparisonSideLLM(BaseModel):
    """Structured findings for one document within a comparison section."""

    status: Literal["present", "confirmed_absent", "not_found_in_retrieved"]
    summary: str
    cited_indices: list[int] = Field(default_factory=list)


class ComparisonLLMRow(BaseModel):
    """Structured comparison output for a single pharmaceutical section."""

    section_key: str
    comparability: Literal["comparable", "partial_evidence", "not_comparable"]
    key_differences: str
    doc_a: ComparisonSideLLM
    doc_b: ComparisonSideLLM


class ComparisonLLMOutput(BaseModel):
    """Structured multi-section comparison returned by Gemini."""

    rows: list[ComparisonLLMRow]


def _format_labeled_passages(prefix: str, passages: list[RetrievedPassage]) -> str:
    if not passages:
        return "(No passages met the similarity threshold for this section.)"
    blocks: list[str] = []
    for p in passages:
        blocks.append(
            f"[{prefix}{p.citation_index}] Page {p.page_number} | Section: {p.section} | "
            f"Relevance: {p.similarity_score:.2f}\n{p.passage}"
        )
    return "\n\n".join(blocks)


def build_comparison_user_prompt(
    doc_a_label: str,
    doc_b_label: str,
    section_contexts: list[tuple[str, str, list[RetrievedPassage], list[RetrievedPassage]]],
) -> str:
    """Format per-section retrieved evidence from Document A and Document B for Gemini."""
    sections_text: list[str] = []
    for section_key, section_label, passages_a, passages_b in section_contexts:
        block = (
            f"=== SECTION: {section_label} (key: {section_key}) ===\n"
            f"--- Document A ({doc_a_label}) ---\n"
            f"{_format_labeled_passages('A', passages_a)}\n\n"
            f"--- Document B ({doc_b_label}) ---\n"
            f"{_format_labeled_passages('B', passages_b)}"
        )
        sections_text.append(block)

    joined = "\n\n".join(sections_text)
    return (
        f"Compare Document A ({doc_a_label}) and Document B ({doc_b_label}) across the sections below.\n\n"
        f"{joined}\n\n"
        "Respond strictly in JSON matching the requested schema."
    )
