"""Entity protection, spoken punctuation, whitespace, and context-aware formatting."""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

from voxflow.core.constants import CONTEXT_EMAIL, CONTEXT_TECHNICAL

# Patterns that must never be corrupted by grammar/case/filler rules
_PROTECT_RE = re.compile(
    r"(https?://\S+|www\.\S+|[\w.+-]+@[\w-]+\.[\w.-]+|`[^`]+`"
    r"|\b[A-Za-z0-9_-]+\.(?i:js|jsx|ts|tsx|mjs|cjs|py|java|kt|go|rs|cpp|cs|css|scss|html|json|yaml|yml|toml|xml|md|txt|csv|sql|db|exe|dll|iss|spec|ps1|sh|bat|io|ai|dev|app|com|org|net|edu|gov|in|co|uk)\b"
    r"|\b[a-zA-Z_][a-zA-Z0-9]*_[a-zA-Z0-9_]+\b|\b[a-z]+[A-Z][a-zA-Z0-9]*\b|\b[A-Z][a-z]+[A-Z][a-zA-Z0-9]*\b|\b\d+(?:[.,:/-]\d+)*%?\b)"
)

# Spoken punctuation phrases -> literal symbol
_SPOKEN_PUNCTUATION: List[Tuple[str, str]] = [
    (r"\bnew\s+paragraph\b", "\n\n"),
    (r"\bnext\s+paragraph\b", "\n\n"),
    (r"\bnew\s+line\b", "\n"),
    (r"\bnext\s+line\b", "\n"),
    (r"\bquestion\s+mark\b", "?"),
    (r"\bexclamation\s+(?:mark|point)\b", "!"),
    (r"\bfull\s+stop\b", "."),
    (r"\bsemicolon\b", ";"),
    (r"\bsemi\s+colon\b", ";"),
    (r"\bopen\s+(?:parenthesis|bracket|paren)\b", "("),
    (r"\bclose\s+(?:parenthesis|bracket|paren)\b", ")"),
    (r"\bopen\s+quote\b", '"'),
    (r"\bclose\s+quote\b", '"'),
    (r"\bcomma\b", ","),
    (r"\bcolon\b", ":"),
    (r"\bperiod\b", "."),
    (r"\bellipsis\b", "..."),
]


def protect_entities(text: str) -> tuple[str, Dict[str, str]]:
    """Replace URLs, emails, code identifiers, and numbers with safe placeholders."""
    tokens: Dict[str, str] = {}

    def _sub(match: re.Match[str]) -> str:
        key = f"\x00ENT{len(tokens)}\x00"
        tokens[key] = match.group(0)
        return key

    return (_PROTECT_RE.sub(_sub, text), tokens)


def restore_entities(text: str, tokens: Dict[str, str]) -> str:
    """Restore previously protected entity placeholders."""
    for key, val in tokens.items():
        text = text.replace(key, val)
    return text


def apply_spoken_punctuation(text: str) -> str:
    """Convert explicit spoken punctuation commands into symbols carefully."""
    out = text
    for pattern, symbol in _SPOKEN_PUNCTUATION:
        out = re.sub(pattern, f" {symbol} ", out, flags=re.IGNORECASE)
    return out


def normalize_spacing_and_punctuation(text: str) -> str:
    """Clean up spaces around punctuation, newlines, and repeated marks."""
    if not text:
        return ""
    # Normalize line endings
    out = text.replace("\r\n", "\n").replace("\r", "\n")
    # Collapse horizontal spaces per line while preserving newlines
    lines = out.split("\n")
    cleaned_lines: List[str] = []
    for line in lines:
        s = re.sub(r"[ \t]+", " ", line).strip()
        # Remove space before punctuation
        s = re.sub(r"\s+([,.;:!?])", r"\1", s)
        # Ensure space after punctuation when followed by a word char (avoid decimals/URLs)
        s = re.sub(r"([,;!?])([A-Za-z])", r"\1 \2", s)
        s = re.sub(r"(\.)([A-Za-z])", lambda m: f"{m.group(1)} {m.group(2)}", s)
        # Fix spaces just inside parentheses
        s = re.sub(r"\(\s+", "(", s)
        s = re.sub(r"\s+\)", ")", s)
        # Collapse duplicate punctuation like ",," or ".." (keep "...")
        s = re.sub(r",{2,}", ",", s)
        s = re.sub(r"\?{2,}", "?", s)
        s = re.sub(r"!{2,}", "!", s)
        s = re.sub(r"\.{4,}", "...", s)
        s = re.sub(r"(?<!\.)\.\.(?!\.)", ".", s)
        s = re.sub(r",\s*\.", ".", s)
        s = re.sub(r",\s*\?", "?", s)
        s = re.sub(r",\s*!", "!", s)
        cleaned_lines.append(s)

    out = "\n".join(cleaned_lines)
    # Collapse 3+ blank lines to 2
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def smart_capitalize(text: str, ensure_terminal_punctuation: bool = True, context_mode: str = "general") -> str:
    """Capitalize sentence starts and standalone 'I', and optionally end with punctuation."""
    if not text:
        return ""
    out = text

    # Standalone lowercase 'i' and contractions
    out = re.sub(r"\bi\b", "I", out)
    out = re.sub(r"\bi'(m|ve|ll|d)\b", lambda m: "I'" + m.group(1), out, flags=re.IGNORECASE)

    # Capitalize start of text and start after ., !, ?, or newline
    def _cap_match(m: re.Match[str]) -> str:
        return m.group(1) + m.group(2).upper()

    out = re.sub(r"(^|[.!?]\s+|\n+)([a-z])", _cap_match, out)

    if ensure_terminal_punctuation and out and out[-1] not in ".!?:;\"')]}":
        # Avoid forcing a period on short single-token coding snippets
        if context_mode == CONTEXT_TECHNICAL and len(out.split()) <= 2:
            pass
        else:
            out = _infer_terminal_mark(out)

    # Subtle paragraph formatting for emails (only break after a real 1–2 word greeting name)
    if context_mode == CONTEXT_EMAIL:
        def _fmt_greeting(m: re.Match[str]) -> str:
            greet = m.group(1).capitalize()
            raw_name = m.group(2).strip()
            name = " ".join(w.capitalize() if w.islower() else w for w in raw_name.split())
            return f"{greet} {name},\n\n"

        out = re.sub(
            r"^(hi|hello|dear)\s+([A-Za-z]{2,20}(?:\s+(?!I\b|we\b|please\b|could\b|would\b|can\b|just\b|thank\b|hope\b|wanted\b|let\b|this\b|that\b|our\b|my\b)[A-Za-z]{2,20})?)(?:\s*[,.:]\s*|\s+)(?=(?:I|we|please|could|would|can|just|thank|hope|wanted|let|this|that|our|my)\b)",
            _fmt_greeting,
            out,
            flags=re.IGNORECASE,
        )
        out = re.sub(
            r"\s+(best regards|kind regards|warm regards|regards|sincerely|thanks and regards)[,.]?\s+",
            lambda m: f"\n\n{m.group(1).capitalize()},\n",
            out,
            flags=re.IGNORECASE,
        )

    return out


def _infer_terminal_mark(text: str) -> str:
    """Choose '?' for clear questions, otherwise '.'."""
    last_line = text.split("\n")[-1].strip()
    last_sentence = re.split(r"[.!?]\s+", last_line)[-1].strip()
    if re.match(
        r"^(?:who|what|when|where|why|how|can|could|would|should|will|shall|do|does|did|is|are|was|were|have|has|had)\b",
        last_sentence,
        flags=re.IGNORECASE,
    ):
        # Only add '?' if it looks like a real question (not "How nice" / "What a day")
        if not re.match(r"^(?:what a|how (?:nice|great|awesome|cool|weird|amazing))\b", last_sentence, flags=re.IGNORECASE):
            return text + "?"
    return text + "."
