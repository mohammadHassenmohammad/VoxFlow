"""Privacy helpers ensuring dictated content is never leaked to logs or network."""

from __future__ import annotations


def summarize_text_for_log(text: str, allow_content: bool = False) -> str:
    """Return a privacy-safe representation of dictated text for logs."""
    if not text:
        return "<empty>"
    if allow_content:
        snippet = text.replace("\n", "\\n")
        if len(snippet) > 120:
            snippet = snippet[:117] + "..."
        return f"'{snippet}'"
    words = len(text.split())
    return f"<redacted: {len(text)} chars, {words} words>"

