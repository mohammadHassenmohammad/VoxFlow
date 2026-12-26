"""Tests for deterministic text correction, entity protection, vocabulary, and privacy guard."""

from voxflow.core.constants import (
    CONTEXT_EMAIL,
    CONTEXT_TECHNICAL,
    CORRECTION_PROFESSIONAL,
    CORRECTION_RAW,
    CORRECTION_SMART,
)
from voxflow.correction.llm_optional import refine_with_local_llm
from voxflow.correction.text_processor import CorrectionOptions, TextProcessor
from voxflow.database.vocabulary_store import VocabularyEntry


def _sample_vocab():
    return [
        VocabularyEntry(1, "react js", "React.js", "tech", False, True, ""),
        VocabularyEntry(2, "java script", "JavaScript", "tech", False, True, ""),
        VocabularyEntry(3, "task bar os", "TaskBar OS", "product", False, True, ""),
    ]


def test_raw_mode_preserves_meaning_and_applies_vocab():
    proc = TextProcessor()
    opts = CorrectionOptions(mode=CORRECTION_RAW, apply_vocabulary=True)
    res = proc.process("um i like react js  and java script", opts, _sample_vocab())
    assert "um" in res.corrected_text
    assert "React.js" in res.corrected_text
    assert "JavaScript" in res.corrected_text


def test_smart_mode_fillers_repeats_grammar_and_entities():
    proc = TextProcessor()
    opts = CorrectionOptions(mode=CORRECTION_SMART, context_mode=CONTEXT_TECHNICAL)
    raw = "um i dont think the the bug is in my_variable_name at https://example.com/a_b?x=123 comma check react js"
    res = proc.process(raw, opts, _sample_vocab())
    out = res.corrected_text
    assert "um" not in out.lower().split()
    assert "the the" not in out.lower()
    assert "don't" in out
    assert "my_variable_name" in out
    assert "https://example.com/a_b?x=123" in out
    assert "React.js" in out
    assert "," in out


def test_smart_mode_question_detection_and_spoken_newline():
    proc = TextProcessor()
    opts = CorrectionOptions(mode=CORRECTION_SMART)
    res = proc.process("can you review this new line thanks", opts, [])
    assert "\n" in res.corrected_text
    res_q = proc.process("how do we configure task bar os", opts, _sample_vocab())
    assert res_q.corrected_text.endswith("?")
    assert "TaskBar OS" in res_q.corrected_text


def test_professional_email_mode():
    proc = TextProcessor()
    opts = CorrectionOptions(mode=CORRECTION_PROFESSIONAL, context_mode=CONTEXT_EMAIL)
    raw = "hey rahul i cant make it tommorow so can you fix this issue thanks"
    res = proc.process(raw, opts, [])
    out = res.corrected_text
    assert "cannot" in out
    assert "tomorrow" in out
    assert "could you" in out.lower()
    assert "resolve" in out.lower()
    assert "thank you" in out.lower()
    assert "rahul," in out.lower()


def test_smart_mode_preserves_dotted_tech_names():
    proc = TextProcessor()
    opts = CorrectionOptions(mode=CORRECTION_SMART)
    res = proc.process(
        "Hello, please open React.js, Next.js, Node.js, and main.py inside VoxFlow.",
        opts,
        _sample_vocab(),
    )
    assert "React.js" in res.corrected_text
    assert "Next.js" in res.corrected_text
    assert "Node.js" in res.corrected_text
    assert "main.py" in res.corrected_text
    assert "VoxFlow" in res.corrected_text


def test_local_llm_blocks_non_localhost_for_privacy():
    text, used, note = refine_with_local_llm(
        text="hello world",
        mode=CORRECTION_SMART,
        context_mode="general",
        endpoint="https://api.openai.com/v1/chat/completions",
        model="gpt-4",
    )
    assert not used
    assert text == "hello world"
    assert "blocked" in note.lower()

