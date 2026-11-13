"""Compatibility imports for the shared LLM JSON utilities."""

from marvis.llm_json import (
    extract_sole_json_object,
    load_json_object,
    rejects_positive_decision,
    strip_thinking,
)

__all__ = [
    "extract_sole_json_object",
    "load_json_object",
    "rejects_positive_decision",
    "strip_thinking",
]
