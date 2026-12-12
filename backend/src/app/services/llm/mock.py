"""Deterministic, credential-free LLM gateway.

Used for tests, CI, PromptFoo mock evaluations and local development. It makes
no network calls and reads no secrets. Every heuristic is a small, explainable
rule so the outputs can be reasoned about and asserted in tests.

Named entity recognition is deliberately absent: it is deterministic code that
lives outside the LLM surface.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from src.app.models import ACTION_MAX_CHARS, ACTIONS_MAX, ACTOR_MAX_CHARS, Tone
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
)

# ---- Classification ---------------------------------------------------------

# Keyword rules for the common taxonomy labels. Matching is case-insensitive and
# on whole words. Unknown labels fall back to their own words (SUPPORT -> "support").
_LABEL_KEYWORDS: Mapping[str, tuple[str, ...]] = {
    "BILLING": ("invoice", "billing", "payment", "charge", "charged", "refund", "receipt", "overdue", "subscription"),
    "BUG": ("bug", "error", "crash", "crashes", "broken", "fails", "failing", "exception", "not working", "regression"),
    "FEATURE_REQUEST": ("feature", "feature request", "enhancement", "would be great", "could you add", "wish", "support for"),
    "SCHEDULING": ("meeting", "schedule", "reschedule", "calendar", "availability", "available", "call", "demo", "slot"),
    "SALES": ("quote", "pricing", "proposal", "purchase", "buy", "trial", "license", "licence", "contract", "discount"),
}

_NO_MATCH_SCORE = 0.1
_FIRST_MATCH_SCORE = 0.6
_PER_EXTRA_MATCH = 0.15
_MAX_SCORE = 0.95

# ---- Actions ----------------------------------------------------------------

# Paragraphs are separated by blank lines. Inside a paragraph, a single newline is a
# hard wrap and joins lines, except where a line starts a bullet item or a greeting.
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n\s*")
_BULLET_PREFIX = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_GREETING_START = re.compile(r"^(?:hi|hello|hey|dear|good (?:morning|afternoon|evening))\b", re.IGNORECASE)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+")
_ACTION_VERB = (
    r"(?:send|schedule|book|review|confirm|share|provide|update|prepare|draft|approve|sign|reply|call|"
    r"follow up|arrange|fix|resolve)"
)
_REQUEST_CUE = re.compile(
    rf"\b(?:(?:can|could|would|will) you|please|need you to)\b|^\s*{_ACTION_VERB}\b",
    re.IGNORECASE,
)
_COMMITMENT_CUE = re.compile(r"\bI(?:'|’)?(?:ll|\s+will)\b", re.IGNORECASE)
_WEEKDAY = r"(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
# Raw relative phrases only. The phrase is returned as written, never converted.
_WHEN_PHRASE = re.compile(
    rf"\b(?:today|tonight|tomorrow|(?:this|next) (?:morning|afternoon|evening|week|month|quarter)"
    rf"|(?:next|this) {_WEEKDAY}|{_WEEKDAY}|end of (?:the )?(?:week|month|quarter)"
    rf"|in \d{{1,2}} (?:days?|weeks?))\b",
    re.IGNORECASE,
)

# ---- Replies ----------------------------------------------------------------

_REPLY_TEMPLATES: Mapping[Tone, str] = {
    Tone.PROFESSIONAL: (
        "Hello,\n\nThank you for your email. I have read it and noted the points you raised.{points}"
        "\n\nPlease let me know if there is anything else you would like me to consider.\n\nKind regards"
    ),
    Tone.FRIENDLY: (
        "Hi there,\n\nThanks so much for your email! I have read through everything you sent.{points}"
        "\n\nLet me know if there is anything else you would like to add, and we can take it from there.\n\nCheers"
    ),
    Tone.CONCISE: "Hi,\n\nThanks for your email. Noted.{points}\n\nLet me know if anything else is needed.",
    Tone.EMPATHETIC: (
        "Hi there,\n\nThank you for taking the time to write. I appreciate you explaining things so clearly, "
        "and I understand this matters to you.{points}"
        "\n\nPlease tell me if anything else is on your mind, and we can work through it together.\n\nWarm regards"
    ),
}


def _score_for_hits(hits: int) -> float:
    if hits == 0:
        return _NO_MATCH_SCORE
    return min(_MAX_SCORE, _FIRST_MATCH_SCORE + _PER_EXTRA_MATCH * (hits - 1))


def _keywords_for_label(label: str) -> tuple[str, ...]:
    if label in _LABEL_KEYWORDS:
        return _LABEL_KEYWORDS[label]
    return tuple(part.lower() for part in label.split("_") if part)


def _label_score(email_text: str, label: str) -> float:
    keywords = _keywords_for_label(label)
    if not keywords:
        return _NO_MATCH_SCORE
    pattern = re.compile(r"\b(?:" + "|".join(re.escape(k) for k in keywords) + r")\b", re.IGNORECASE)
    matched = {m.group(0).lower() for m in pattern.finditer(email_text)}
    return _score_for_hits(len(matched))


def _lines_to_units(paragraph: str) -> list[str]:
    """Join hard-wrapped lines. Bullet items and greeting lines start new units."""
    units: list[str] = []
    joinable = False  # True while the last unit may still absorb wrapped lines.
    for line in paragraph.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _BULLET_PREFIX.match(line):
            units.append(_BULLET_PREFIX.sub("", stripped, count=1))
            joinable = True
        elif _GREETING_START.match(stripped):
            units.append(stripped)
            joinable = False
        elif not joinable:
            units.append(stripped)
            joinable = True
        else:
            units[-1] = f"{units[-1]} {stripped}"
    return units


def _split_sentences(email_text: str) -> list[str]:
    sentences: list[str] = []
    for paragraph in _PARAGRAPH_BREAK.split(email_text):
        for unit in _lines_to_units(paragraph):
            for sentence in _SENTENCE_BOUNDARY.split(unit):
                cleaned = " ".join(sentence.split())
                if cleaned:
                    sentences.append(cleaned)
    return sentences


def _clean_sentence(sentence: str) -> str:
    cleaned = " ".join(sentence.split()).strip('"').strip()
    return cleaned[:ACTION_MAX_CHARS]


def _action_from_sentence(sentence: str) -> ActionDraft | None:
    if _REQUEST_CUE.search(sentence):
        actor = "Me"
    elif _COMMITMENT_CUE.search(sentence):
        actor = "Sender"
    else:
        return None

    action = _clean_sentence(sentence)
    if not any(ch.isalpha() for ch in action):
        return None

    when = _WHEN_PHRASE.search(sentence)
    when_text = when.group(0) if when else None

    confidence = 0.6
    if _REQUEST_CUE.search(sentence):
        confidence += 0.15
    if _COMMITMENT_CUE.search(sentence):
        confidence += 0.1
    if when_text is not None:
        confidence += 0.1

    return ActionDraft(
        actor=actor[:ACTOR_MAX_CHARS],
        action=action,
        when_text=when_text,
        confidence=round(min(_MAX_SCORE, confidence), 2),
    )


def _points_block(hints: Sequence[str]) -> str:
    if not hints:
        return ""
    lines = "\n".join(f"- {hint}" for hint in hints)
    return f"\n\nPoints to cover:\n{lines}"


class MockLLMGateway:
    """Deterministic gateway implementing every LLMGateway operation."""

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft:
        scores = {label: _label_score(email_text, label) for label in dict.fromkeys(taxonomy)}
        return ClassificationDraft(scores=scores)

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        actions: list[ActionDraft] = []
        for sentence in _split_sentences(email_text):
            draft = _action_from_sentence(sentence)
            if draft is not None:
                actions.append(draft)
                if len(actions) == ACTIONS_MAX:
                    break
        return actions

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str:
        del email_text  # Templates depend on tone and hints only, which keeps replies predictable.
        template = _REPLY_TEMPLATES[Tone(tone)]
        return template.format(points=_points_block(list(hints)))

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        actions = await self.extract_actions(email_text)
        reply_text = await self.draft_reply(email_text, tone, [])
        return ActionsAndReplyDraft(actions=actions, reply_text=reply_text)
