"""Optional local-only LLM refinement adapter (disabled by default; no cloud calls)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from urllib.parse import urlparse

from voxflow.core.constants import CORRECTION_PROFESSIONAL

logger = logging.getLogger("voxflow.llm_optional")

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def refine_with_local_llm(
    text: str,
    mode: str,
    context_mode: str,
    endpoint: str,
    model: str,
    timeout_s: int = 12,
) -> tuple[str, bool, str]:
    """Send text ONLY to a verified loopback local LLM (e.g., Ollama).

    Returns (result_text, used_llm, note). Never sends data to external hosts.
    """
    if not text.strip():
        return (text, False, "Empty text.")

    parsed = urlparse(endpoint.strip())
    host = (parsed.hostname or "").lower()
    if host not in _LOCAL_HOSTS:
        return (
            text,
            False,
            f"Blocked non-local LLM endpoint '{host}' for privacy. Only localhost/127.0.0.1 is allowed.",
        )

    style = (
        "Rewrite cleanly in polished professional English while preserving exact facts, names, URLs, and code identifiers."
        if mode == CORRECTION_PROFESSIONAL
        else "Correct grammar, spelling, and punctuation lightly while preserving exact meaning, tone, names, URLs, and code identifiers."
    )
    prompt = (
        f"You are a precise dictation editor for context '{context_mode}'. {style} "
        "Do NOT add new information, greetings, or explanations. Output ONLY the edited text.\n\n"
        f"Text:\n{text}"
    )
    payload = json.dumps(
        {
            "model": model.strip(),
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.1},
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        endpoint.strip(),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=max(3, min(60, int(timeout_s)))) as resp:
            raw = resp.read().decode("utf-8")
        data = json.loads(raw)
        edited = str(data.get("response", "")).strip()
        if not edited:
            return (text, False, "Local LLM returned an empty response; used deterministic correction.")
        # Strip accidental wrapping quotes
        if len(edited) >= 2 and edited[0] == edited[-1] == '"' and text[0] != '"':
            edited = edited[1:-1].strip()
        return (edited, True, f"Refined locally with {model}.")
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        logger.warning("Optional local LLM unavailable: %s", exc)
        return (text, False, f"Local LLM unavailable ({exc}); used deterministic correction.")

