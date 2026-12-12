"""Action item service: validates raw model drafts into ``ActionItem`` objects.

The LLM supplies actor, action, a raw time phrase and a confidence. This
module validates the whole result (all or nothing), converts the time phrase
with ``normalize_when``, and builds ``ActionItem`` objects. A structurally
invalid draft rejects the complete result; an unsupported time phrase only
sets ``when`` to ``None``.
"""

from __future__ import annotations

import math
from typing import NamedTuple
from datetime import date

from pydantic import ValidationError

from src.app.models import ACTIONS_MAX, ActionItem, Tone
from src.app.services.clock import Clock
from src.app.services.dates import normalize_when
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    LLMGateway,
    LLMOutputInvalidError,
)
from src.app.services.reply import normalize_reply_text


class ActionsAndReply(NamedTuple):
    """Validated combined output: action items plus a normalized reply body."""

    actions: list[ActionItem]
    reply_text: str


def _invalid(message: str) -> LLMOutputInvalidError:
    return LLMOutputInvalidError(message)


def _valid_confidence(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _invalid("action confidence must be numeric")
    number = float(value)
    if not math.isfinite(number):
        raise _invalid("action confidence must be finite")
    if not 0.0 <= number <= 1.0:
        raise _invalid("action confidence must be between 0 and 1")
    return number


def _validated_fields(draft: object) -> tuple[str, str, str | None, float]:
    """Check one draft's structure; return (actor, action, when_text, confidence)."""
    if not isinstance(draft, ActionDraft):
        raise _invalid("action draft has an unexpected type")
    if not isinstance(draft.actor, str) or not isinstance(draft.action, str):
        raise _invalid("action actor and action must be strings")
    if draft.when_text is not None and not isinstance(draft.when_text, str):
        raise _invalid("action when_text must be a string or None")
    return draft.actor, draft.action, draft.when_text, _valid_confidence(draft.confidence)


def normalize_actions(drafts: object, today: date) -> list[ActionItem]:
    """Validate every draft, then build ``ActionItem`` objects.

    Raises ``LLMOutputInvalidError`` (with no model content in the message) if
    the list is malformed, has more than ``ACTIONS_MAX`` entries, or any draft
    is structurally invalid. Unknown time phrases become ``when=None``.
    """
    if not isinstance(drafts, (list, tuple)):
        raise _invalid("action drafts must be a list")
    if len(drafts) > ACTIONS_MAX:
        raise _invalid("too many action drafts")

    validated = [_validated_fields(draft) for draft in drafts]

    items: list[ActionItem] = []
    for actor, action, when_text, confidence in validated:
        try:
            items.append(
                ActionItem(
                    actor=actor,
                    action=action,
                    when=normalize_when(when_text, today),
                    confidence=confidence,
                )
            )
        except ValidationError:
            # Drop pydantic's message: it echoes the rejected input.
            raise _invalid("action draft failed validation") from None
    return items


async def extract_actions(
    gateway: LLMGateway,
    email_text: str,
    clock: Clock,
) -> list[ActionItem]:
    """Extract action items with exactly one gateway call."""
    today = clock.today()
    drafts = await gateway.extract_actions(email_text)
    return normalize_actions(drafts, today)


async def extract_actions_and_reply(
    gateway: LLMGateway,
    email_text: str,
    tone: Tone,
    clock: Clock,
) -> ActionsAndReply:
    """Extract actions and draft a reply with exactly one gateway call."""
    today = clock.today()
    draft = await gateway.extract_actions_and_reply(email_text, tone)
    if not isinstance(draft, ActionsAndReplyDraft):
        raise _invalid("combined result has an unexpected type")
    actions = normalize_actions(draft.actions, today)
    reply_text = normalize_reply_text(draft.reply_text)
    return ActionsAndReply(actions=actions, reply_text=reply_text)
