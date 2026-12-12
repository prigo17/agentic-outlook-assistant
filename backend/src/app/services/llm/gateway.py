"""LLM gateway contracts: draft types, the gateway protocol and LLM errors.

Pure type definitions. No provider code lives here. Drafts are raw,
unvalidated model output; services validate them before use.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

from src.app.models import Tone


@dataclass(frozen=True, slots=True)
class ClassificationDraft:
    """Raw label scores from the model, keyed by taxonomy label."""

    scores: dict[str, float]


@dataclass(frozen=True, slots=True)
class ActionDraft:
    """Raw action item from the model. ``when_text`` is an unparsed phrase."""

    actor: str
    action: str
    when_text: str | None
    confidence: float


@dataclass(frozen=True, slots=True)
class ActionsAndReplyDraft:
    """Raw combined output for the single-call /analyze action and reply path."""

    actions: list[ActionDraft]
    reply_text: str


class LLMGateway(Protocol):
    """Provider-agnostic LLM operations used by the services."""

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft: ...

    async def extract_actions(self, email_text: str) -> list[ActionDraft]: ...

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str: ...

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft: ...


class LLMError(Exception):
    """Base class for gateway failures. Messages never include raw model output."""

    code: ClassVar[str] = "llm_error"
    status_code: ClassVar[int] = 500

    def __init__(self, message: str = "LLM request failed") -> None:
        super().__init__(message)


class LLMUnavailableError(LLMError):
    """The provider could not be reached or did not respond in time."""

    code: ClassVar[str] = "llm_unavailable"
    status_code: ClassVar[int] = 503

    def __init__(self, message: str = "LLM provider is unavailable") -> None:
        super().__init__(message)


class LLMOutputInvalidError(LLMError):
    """The model returned output that failed structural or schema validation."""

    code: ClassVar[str] = "llm_output_invalid"
    status_code: ClassVar[int] = 502

    def __init__(self, message: str = "LLM output failed validation") -> None:
        super().__init__(message)
