"""Careful custom vocabulary and replacement rule applier."""

from __future__ import annotations

import re
from typing import Iterable

from voxflow.database.vocabulary_store import VocabularyEntry


def apply_vocabulary(text: str, entries: Iterable[VocabularyEntry]) -> str:
    """Apply enabled user replacement rules longest-match-first with word boundaries."""
    active = [e for e in entries if e.enabled and e.spoken.strip() and e.replacement.strip()]
    if not active or not text:
        return text

    # Sort longest spoken phrase first so "next js" matches before "js"
    active.sort(key=lambda e: len(e.spoken.strip()), reverse=True)

    out = text
    for entry in active:
        spoken = entry.spoken.strip()
        replacement = entry.replacement.strip()
        flags = 0 if entry.case_sensitive else re.IGNORECASE
        # Build whitespace-tolerant regex for multi-word phrases
        parts = [re.escape(p) for p in spoken.split()]
        body = r"\s+".join(parts)
        # Word boundaries only when start/end is alphanumeric
        prefix = r"\b" if spoken[0].isalnum() else ""
        suffix = r"\b" if spoken[-1].isalnum() else ""
        pattern = re.compile(f"{prefix}{body}{suffix}", flags=flags)
        out = pattern.sub(lambda _m, r=replacement: r, out)
    return out

