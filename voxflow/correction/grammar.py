"""Deterministic grammar cleanup, filler removal, repeat removal, and professional polish."""

from __future__ import annotations

import re
from typing import List, Tuple

from voxflow.core.constants import (
    CONTEXT_ACADEMIC,
    CONTEXT_CASUAL,
    CONTEXT_EMAIL,
)

# Pure hesitation fillers (always safe to strip)
_PURE_FILLERS_RE = re.compile(
    r"(?:^|(?<=[\s,;]))(?:um+|uh+|erm+|er+|hmm+|ah+)(?=$|[\s,.!?;:])[,\s]*",
    flags=re.IGNORECASE,
)

# Discourse fillers only when set off by commas or at sentence starts
_CONTEXT_FILLERS_RE: List[re.Pattern[str]] = [
    re.compile(r"\b(?:you know|i mean|sort of|kind of)\s*,\s*", flags=re.IGNORECASE),
    re.compile(r",\s*(?:you know|i mean|basically|actually|literally)\s*,", flags=re.IGNORECASE),
    re.compile(r"(?:^|(?<=[.!?]\s))(?:so|well|okay|ok|alright|basically|actually)\s*,\s*", flags=re.IGNORECASE),
    re.compile(r",\s*(?:like)\s*,\s*", flags=re.IGNORECASE),
]

# Common missing apostrophes and misspellings
_COMMON_FIXES: List[Tuple[str, str]] = [
    (r"\bdont\b", "don't"),
    (r"\bcant\b", "can't"),
    (r"\bwont\b", "won't"),
    (r"\bdidnt\b", "didn't"),
    (r"\bdoesnt\b", "doesn't"),
    (r"\bisnt\b", "isn't"),
    (r"\barent\b", "aren't"),
    (r"\bwasnt\b", "wasn't"),
    (r"\bwerent\b", "weren't"),
    (r"\bhavent\b", "haven't"),
    (r"\bhasnt\b", "hasn't"),
    (r"\bhadnt\b", "hadn't"),
    (r"\bcouldnt\b", "couldn't"),
    (r"\bwouldnt\b", "wouldn't"),
    (r"\bshouldnt\b", "shouldn't"),
    (r"\bim\b", "I'm"),
    (r"\bive\b", "I've"),
    (r"\byoure\b", "you're"),
    (r"\btheyre\b", "they're"),
    (r"\bthats\b", "that's"),
    (r"\bwhats\b", "what's"),
    (r"\blets\b", "let's"),
    (r"\bteh\b", "the"),
    (r"\brecieve\b", "receive"),
    (r"\bseperate\b", "separate"),
    (r"\bdefinately\b", "definitely"),
    (r"\boccured\b", "occurred"),
    (r"\buntill\b", "until"),
    (r"\btommorow\b", "tomorrow"),
    (r"\bgonna\b", "going to"),
    (r"\bwanna\b", "want to"),
    (r"\bgotta\b", "got to"),
    (r"\bkinda\b", "kind of"),
    (r"\bsorta\b", "sort of"),
    (r"\ba\s+lot\s+of\b", "a lot of"),
    (r"\balot\b", "a lot"),
    (r"\binfront\b", "in front"),
    (r"\bplease\s+do\s+the\s+needful\b", "please take care of this"),
    (r"\bdo\s+one\s+thing\b", "here is what we can do"),
]

# Repeated-word stutters like "the the", "I I", "is is"
_REPEAT_WORD_RE = re.compile(r"\b([A-Za-z']+)\s+\1\b", flags=re.IGNORECASE)

# Words where intentional doubling occurs (e.g. "had had", "that that")
_ALLOWED_REPEATS = {"had", "that", "very", "really", "ha"}

# Casual -> professional substitutions (meaning-preserving only, zero fabrication)
_PROFESSIONAL_REPLACEMENTS: List[Tuple[str, str]] = [
    (r"\bhey\b(?=\s|,|$)", "Hello"),
    (r"\byeah\b", "yes"),
    (r"\byep\b", "yes"),
    (r"\bnope\b", "no"),
    (r"\bthanks a lot\b", "thank you very much"),
    (r"\bthanks\b", "thank you"),
    (r"\bthx\b", "thank you"),
    (r"\basap\b", "as soon as possible"),
    (r"\bfyi\b", "for your information"),
    (r"\bcan you please\b", "could you please"),
    (r"\bcan you\b", "could you"),
    (r"\bi want to\b", "I would like to"),
    (r"\bi need you to\b", "please"),
    (r"\bmake sure\b", "ensure"),
    (r"\bfix\b(?=\s+(?:this|the|that|it)\b)", "resolve"),
    (r"\bcheck out\b", "review"),
    (r"\bget back to me\b", "let me know"),
    (r"\bsorry for the delay\b", "thank you for your patience regarding the delay"),
    (r"\bmy bad\b", "I apologize"),
    (r"\bno worries\b", "no problem"),
    (r"\bpretty good\b", "strong"),
    (r"\ba bit\b", "slightly"),
    (r"\bstuff\b", "items"),
    (r"\bkids\b", "children"),
    (r"\bawesome\b", "excellent"),
    (r"\bcool\b", "great"),
]

# Contraction expansion for Formal / Professional Email / Academic writing
_CONTRACTION_EXPANSIONS: List[Tuple[str, str]] = [
    (r"\bI'm\b", "I am"),
    (r"\bI've\b", "I have"),
    (r"\bI'll\b", "I will"),
    (r"\bI'd\b", "I would"),
    (r"\bdon't\b", "do not"),
    (r"\bdoesn't\b", "does not"),
    (r"\bdidn't\b", "did not"),
    (r"\bcan't\b", "cannot"),
    (r"\bwon't\b", "will not"),
    (r"\bisn't\b", "is not"),
    (r"\baren't\b", "are not"),
    (r"\bwasn't\b", "was not"),
    (r"\bweren't\b", "were not"),
    (r"\bhaven't\b", "have not"),
    (r"\bhasn't\b", "has not"),
    (r"\bhadn't\b", "had not"),
    (r"\bcouldn't\b", "could not"),
    (r"\bwouldn't\b", "would not"),
    (r"\bshouldn't\b", "should not"),
    (r"\byou're\b", "you are"),
    (r"\bwe're\b", "we are"),
    (r"\bthey're\b", "they are"),
    (r"\bthat's\b", "that is"),
    (r"\bit's\b", "it is"),
    (r"\bthere's\b", "there is"),
    (r"\blet's\b", "let us"),
]


def _match_case(original: str, replacement: str) -> str:
    if not original or not replacement:
        return replacement
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def remove_fillers(text: str) -> str:
    out = _PURE_FILLERS_RE.sub("", text)
    for pat in _CONTEXT_FILLERS_RE:
        out = pat.sub(lambda m: ", " if m.group(0).startswith(",") and m.group(0).rstrip().endswith(",") else "", out)
    # Leading standalone filler without comma in natural speech
    out = re.sub(r"^(?:so|uh|um|well)\s+(?=[a-zA-Z])", "", out, flags=re.IGNORECASE)
    return out


def remove_repeated_words(text: str) -> str:
    def _dedup(match: re.Match[str]) -> str:
        word = match.group(1)
        if word.lower() in _ALLOWED_REPEATS:
            return match.group(0)
        return word

    prev = ""
    out = text
    while out != prev:
        prev = out
        out = _REPEAT_WORD_RE.sub(_dedup, out)
    # Remove immediate 2-word stutters like "I think I think"
    out = re.sub(r"\b([A-Za-z']+\s+[A-Za-z']+)\s+\1\b", r"\1", out, flags=re.IGNORECASE)
    return out


def apply_grammar_fixes(text: str, context_mode: str = "general") -> str:
    out = text
    # Skip aggressive informal->formal contractions in casual chat
    for pattern, rep in _COMMON_FIXES:
        if context_mode == CONTEXT_CASUAL and rep in ("going to", "want to", "got to"):
            continue
        out = re.sub(pattern, lambda m, r=rep: _match_case(m.group(0), r), out, flags=re.IGNORECASE)
    # Fix "a" before vowel sounds for common words (conservative list)
    out = re.sub(r"\ba\s+(hour|apple|orange|email|error|issue|update|API|idea|example|option|entry|app|object|editor)\b",
                 lambda m: f"an {m.group(1)}", out, flags=re.IGNORECASE)
    return out


def apply_professional_polish(text: str, context_mode: str = "general") -> str:
    out = text
    for pattern, rep in _PROFESSIONAL_REPLACEMENTS:
        out = re.sub(pattern, lambda m, r=rep: _match_case(m.group(0), r), out, flags=re.IGNORECASE)

    if context_mode in (CONTEXT_ACADEMIC, CONTEXT_EMAIL):
        for pattern, rep in _CONTRACTION_EXPANSIONS:
            out = re.sub(pattern, lambda m, r=rep: _match_case(m.group(0), r), out)

    # Break very long comma-spliced "and then" chains cleanly
    out = re.sub(r",\s*and then\s+", ". Then ", out, flags=re.IGNORECASE)
    return out

