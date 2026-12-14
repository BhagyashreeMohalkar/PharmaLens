"""Retrieval pipeline: query expansion, ChromaDB filtering, thresholding, and context formatting."""

from dataclasses import dataclass

from src.embeddings.embedder import Embedder
from src.vectordb.vector_store import ChromaVectorStore, RetrievedVectorMatch


@dataclass(frozen=True)
class ConversationTurn:
    """Single prior message in a multi-turn conversation."""

    role: str  # "user" or "assistant"
    content: str


@dataclass(frozen=True)
class RetrievedPassage:
    """A retrieved chunk assigned a 1-based citation index for prompt grounding."""

    citation_index: int
    chunk_id: str
    document_id: str
    document_name: str
    drug_name: str
    page_number: int
    section: str
    passage: str
    similarity_score: float
    distance: float


@dataclass(frozen=True)
class RetrievalResult:
    """Output of the retrieval stage before LLM generation."""

    effective_query: str
    passages: list[RetrievedPassage]
    raw_matches_count: int
    filtered_out_count: int

    @property
    def has_evidence(self) -> bool:
        return len(self.passages) > 0


def build_retrieval_query(
    question: str,
    conversation_history: list[ConversationTurn] | None = None,
) -> str:
    """Combine short follow-up questions with the last user turn for better vector recall.

    Previous assistant answers are intentionally excluded from the retrieval query so
    only the user's topic context guides vector lookup.
    """
    cleaned_question = question.strip()
    if not conversation_history:
        return cleaned_question

    # Heuristic: enrich brief follow-ups (e.g., "What about side effects?") with prior user turn
    word_count = len(cleaned_question.split())
    referential_tokens = ("it", "this", "that", "they", "them", "its", "drug", "above")
    needs_context = word_count <= 7 or any(
        token in cleaned_question.lower().split() for token in referential_tokens
    )
    if not needs_context:
        return cleaned_question

    prior_user_turns = [
        turn.content.strip()
        for turn in conversation_history
        if turn.role == "user" and turn.content.strip()
    ]
    if not prior_user_turns:
        return cleaned_question

    return f"{prior_user_turns[-1]} {cleaned_question}"


def retrieve_relevant_passages(
    question: str,
    embedder: Embedder,
    vector_store: ChromaVectorStore,
    top_k: int = 5,
    document_ids: list[str] | None = None,
    conversation_history: list[ConversationTurn] | None = None,
    min_similarity_score: float = 0.25,
) -> RetrievalResult:
    """Embed the query, search ChromaDB, filter weak matches, and number citations."""
    effective_query = build_retrieval_query(question, conversation_history)
    query_embedding = embedder.embed_query(effective_query)

    raw_matches: list[RetrievedVectorMatch] = vector_store.query(
        query_embedding=query_embedding,
        top_k=top_k,
        document_ids=document_ids,
    )

    strong_matches = [
        match for match in raw_matches if match.similarity_score >= min_similarity_score
    ]
    passages = [
        RetrievedPassage(
            citation_index=idx,
            chunk_id=match.chunk_id,
            document_id=match.document_id,
            document_name=match.document_name,
            drug_name=match.drug_name,
            page_number=match.page_number,
            section=match.section,
            passage=match.text,
            similarity_score=match.similarity_score,
            distance=match.distance,
        )
        for idx, match in enumerate(strong_matches, start=1)
    ]

    return RetrievalResult(
        effective_query=effective_query,
        passages=passages,
        raw_matches_count=len(raw_matches),
        filtered_out_count=len(raw_matches) - len(strong_matches),
    )


def format_context_for_prompt(passages: list[RetrievedPassage]) -> str:
    """Format retrieved passages with numbered citation headers for the LLM."""
    blocks: list[str] = []
    for item in passages:
        drug_label = item.drug_name or "Unspecified"
        header = (
            f"[{item.citation_index}] Document: {item.document_name} | "
            f"Drug: {drug_label} | Page: {item.page_number} | "
            f"Section: {item.section} | Relevance: {item.similarity_score:.2f}"
        )
        blocks.append(f"{header}\nPassage:\n{item.passage}")
    return "\n\n---\n\n".join(blocks)
