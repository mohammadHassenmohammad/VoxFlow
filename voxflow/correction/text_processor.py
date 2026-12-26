"""Unified text correction pipeline combining RAW, SMART, and PROFESSIONAL modes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List

from voxflow.core.constants import (
    CONTEXT_GENERAL,
    CORRECTION_PROFESSIONAL,
    CORRECTION_RAW,
    CORRECTION_SMART,
)
from voxflow.correction.formatting import (
    apply_spoken_punctuation,
    normalize_spacing_and_punctuation,
    protect_entities,
    restore_entities,
    smart_capitalize,
)
from voxflow.correction.grammar import (
    apply_grammar_fixes,
    apply_professional_polish,
    remove_fillers,
    remove_repeated_words,
)
from voxflow.correction.llm_optional import refine_with_local_llm
from voxflow.correction.vocabulary import apply_vocabulary
from voxflow.database.vocabulary_store import VocabularyEntry


@dataclass
class CorrectionOptions:
    """Configuration controlling the correction pipeline."""

    mode: str = CORRECTION_SMART
    context_mode: str = CONTEXT_GENERAL
    remove_fillers: bool = True
    remove_repeats: bool = True
    spoken_punctuation: bool = True
    smart_capitalization: bool = True
    apply_vocabulary: bool = True
    expression_aware_formatting: bool = True
    local_llm_enabled: bool = False
    local_llm_endpoint: str = "http://127.0.0.1:11434/api/generate"
    local_llm_model: str = "llama3.2:1b"
    local_llm_timeout_s: int = 12


@dataclass
class CorrectionResult:
    """Result returned by TextProcessor.process()."""

    original_text: str
    corrected_text: str
    mode_used: str
    context_used: str
    applied_steps: List[str] = field(default_factory=list)
    used_local_llm: bool = False
    note: str = ""


class TextProcessor:
    """Lightweight deterministic text processor with optional loopback LLM refinement."""

    def process(
        self,
        raw_text: str,
        options: CorrectionOptions,
        vocabulary: Iterable[VocabularyEntry] = (),
    ) -> CorrectionResult:
        original = (raw_text or "").strip()
        if not original:
            return CorrectionResult(
                original_text="",
                corrected_text="",
                mode_used=options.mode,
                context_used=options.context_mode,
            )

        steps: List[str] = []
        mode = options.mode if options.mode in (CORRECTION_RAW, CORRECTION_SMART, CORRECTION_PROFESSIONAL) else CORRECTION_SMART
        text = original

        # Step 1: Protect URLs, emails, code identifiers, numbers
        text, protected = protect_entities(text)

        # Step 2: Spoken punctuation (available in all modes if enabled)
        if options.spoken_punctuation and mode != CORRECTION_RAW:
            after_sp = apply_spoken_punctuation(text)
            if after_sp != text:
                steps.append("spoken punctuation")
                text = after_sp

        # RAW mode stops after basic punctuation cleanup & optional custom dictionary
        if mode == CORRECTION_RAW:
            text = normalize_spacing_and_punctuation(text)
            text = restore_entities(text, protected)
            if options.apply_vocabulary and vocabulary:
                after_vocab = apply_vocabulary(text, vocabulary)
                if after_vocab != text:
                    steps.append("vocabulary")
                    text = after_vocab
            return CorrectionResult(
                original_text=original,
                corrected_text=text,
                mode_used=mode,
                context_used=options.context_mode,
                applied_steps=steps or ["basic cleanup"],
            )

        # SMART & PROFESSIONAL deterministic pipeline
        if options.remove_fillers:
            after_fill = remove_fillers(text)
            if after_fill != text:
                steps.append("filler removal")
                text = after_fill

        if options.remove_repeats:
            after_rep = remove_repeated_words(text)
            if after_rep != text:
                steps.append("repeat cleanup")
                text = after_rep

        after_gram = apply_grammar_fixes(text, context_mode=options.context_mode)
        if after_gram != text:
            steps.append("grammar & spelling")
            text = after_gram

        if mode == CORRECTION_PROFESSIONAL:
            after_prof = apply_professional_polish(text, context_mode=options.context_mode)
            if after_prof != text:
                steps.append("professional phrasing")
                text = after_prof

        text = normalize_spacing_and_punctuation(text)

        if options.smart_capitalization:
            text = smart_capitalize(
                text,
                ensure_terminal_punctuation=options.expression_aware_formatting,
                context_mode=options.context_mode,
            )
            steps.append("capitalization & punctuation")

        # Restore protected entities BEFORE custom vocabulary so exact names match cleanly
        text = restore_entities(text, protected)

        if options.apply_vocabulary and vocabulary:
            after_vocab = apply_vocabulary(text, vocabulary)
            if after_vocab != text:
                steps.append("custom vocabulary")
                text = after_vocab

        used_llm = False
        note = ""
        if options.local_llm_enabled and text:
            llm_out, used_llm, note = refine_with_local_llm(
                text=text,
                mode=mode,
                context_mode=options.context_mode,
                endpoint=options.local_llm_endpoint,
                model=options.local_llm_model,
                timeout_s=options.local_llm_timeout_s,
            )
            if used_llm and llm_out:
                text = llm_out
                steps.append(f"local LLM ({options.local_llm_model})")

        return CorrectionResult(
            original_text=original,
            corrected_text=text,
            mode_used=mode,
            context_used=options.context_mode,
            applied_steps=steps,
            used_local_llm=used_llm,
            note=note,
        )

