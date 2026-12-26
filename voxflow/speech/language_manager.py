"""Language selection and Whisper prompt hints (including Indian English optimization)."""

from __future__ import annotations

from typing import List, Optional

from voxflow.core.constants import CONTEXT_TECHNICAL, LANGUAGES


def list_languages() -> List[tuple[str, str]]:
    """Return all supported (code, label) language entries."""
    return list(LANGUAGES)


def get_language_label(code: str) -> str:
    for c, label in LANGUAGES:
        if c == code:
            return label
    return code


def resolve_whisper_language(code: str) -> Optional[str]:
    """Map UI language code to Faster-Whisper's ISO language argument."""
    if not code or code == "auto":
        return None
    if code == "en-IN":
        return "en"
    return code.split("-")[0].lower()


def build_initial_prompt(
    language_code: str,
    context_mode: str = "",
    vocab_terms: List[str] | None = None,
    user_hint: str = "",
) -> str:
    """Build a minimal, hallucination-safe initial_prompt.

    Avoids injecting long default word lists that can cause Whisper repetition loops
    or misspellings during verbatim dictation. Only uses explicit user hints.
    """
    if user_hint and user_hint.strip():
        return user_hint.strip()[:400]
    if vocab_terms:
        joined = ", ".join(vocab_terms[:12])
        return f"{joined}."[:300]
    return ""

