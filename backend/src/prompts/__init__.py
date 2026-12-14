"""Prompt templates and structured output contracts for grounded pharmaceutical RAG."""

from src.prompts.templates import (
    PHARMA_COMPARISON_SYSTEM_PROMPT,
    PHARMA_QA_SYSTEM_PROMPT,
    ComparisonLLMOutput,
    ComparisonLLMRow,
    ComparisonSideLLM,
    GroundedQASchema,
    build_comparison_user_prompt,
    build_qa_user_prompt,
)

__all__ = [
    "ComparisonLLMOutput",
    "ComparisonLLMRow",
    "ComparisonSideLLM",
    "GroundedQASchema",
    "PHARMA_COMPARISON_SYSTEM_PROMPT",
    "PHARMA_QA_SYSTEM_PROMPT",
    "build_comparison_user_prompt",
    "build_qa_user_prompt",
]
