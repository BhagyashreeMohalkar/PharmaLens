"""Drug document comparison package."""

from src.comparison.comparator import (
    DEFAULT_COMPARISON_SECTIONS,
    SECTION_DEFINITIONS,
    ComparisonResult,
    ComparisonRowResult,
    ComparisonSideResult,
    InvalidComparisonError,
    compare_documents,
    list_comparisons,
)

__all__ = [
    "ComparisonResult",
    "ComparisonRowResult",
    "ComparisonSideResult",
    "DEFAULT_COMPARISON_SECTIONS",
    "InvalidComparisonError",
    "SECTION_DEFINITIONS",
    "compare_documents",
    "list_comparisons",
]
