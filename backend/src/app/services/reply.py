"""Reply drafting service: validates raw model text before it reaches the API.

Model output is untrusted. ``normalize_reply_text`` enforces the response
contract (string type, no control characters, non-blank, within the length
limit) and never truncates. Errors carry no model output or email text.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence

from src.app.models import REPLY_MAX_CHARS, ReplySuggestResponse, Tone
from src.app.services.llm.gateway import LLMGateway, LLMOutputInvalidError

_ALLOWED_CONTROLS = frozenset({"\n", "\t"})


def normalize_reply_text(raw: object) -> str:
    """Return a validated, trimmed reply body or raise ``LLMOutputInvalidError``.

    CRLF and lone CR become LF. Control characters other than LF and tab are
    rejected. Surrounding whitespace is trimmed; internal newlines and tabs are
    kept. Blank results and results longer than ``REPLY_MAX_CHARS`` are rejected.
    """
    if not isinstance(raw, str):
        raise LLMOutputInvalidError("reply text must be a string")

    text = raw.replace("\r\n", "\n").replace("\r", "\n")

    for char in text:
        if char in _ALLOWED_CONTROLS:
            continue
        if unicodedata.category(char) == "Cc":
            raise LLMOutputInvalidError("reply text contains control characters")

    text = text.strip()
    if not text:
        raise LLMOutputInvalidError("reply text must not be blank")
    if len(text) > REPLY_MAX_CHARS:
        raise LLMOutputInvalidError("reply text exceeds the maximum length")
    return text


async def suggest_reply(
    gateway: LLMGateway,
    email_text: str,
    tone: Tone,
    hints: Sequence[str],
) -> ReplySuggestResponse:
    """Draft a reply with one gateway call and return the validated response."""
    raw = await gateway.draft_reply(email_text, tone, hints)
    return ReplySuggestResponse(text=normalize_reply_text(raw))
