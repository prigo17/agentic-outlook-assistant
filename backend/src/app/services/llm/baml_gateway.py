"""BAML-backed LLM gateway.

Calls the generated BAML client with a runtime ``ClientRegistry`` built from
configuration, so the provider, model and key are never hardcoded. Generated
results are validated here before they become gateway drafts.

Privacy: prompts, email text, raw model output and keys never appear in raise
messages or logs. Provider exceptions are replaced with generic gateway errors
and their details are dropped (``from None``).
"""

from __future__ import annotations

import asyncio
import math
import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

# Privacy: BAML's runtime writes the full rendered prompt, including the email
# body, to stderr on warnings and errors. Turn that logging off before the BAML
# runtime is created, which happens when the generated client is imported below.
os.environ["BAML_LOG"] = "off"

import baml_py  # noqa: E402
from baml_py.errors import (  # noqa: E402
    BamlClientError,
    BamlClientFinishReasonError,
    BamlValidationError,
)

from src.app.baml_client import types as baml_types  # noqa: E402
from src.app.models import (
    ACTION_MAX_CHARS,
    ACTIONS_MAX,
    ACTOR_MAX_CHARS,
    REPLY_MAX_CHARS,
    Tone,
)
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMError,
    LLMOutputInvalidError,
    LLMUnavailableError,
)

# Name of the single runtime client registered per gateway instance.
RUNTIME_CLIENT_NAME = "SigmintRuntime"

# Providers accepted for live calls. Any other value fails configuration.
SUPPORTED_PROVIDERS: frozenset[str] = frozenset({"openai", "openai-generic", "anthropic", "google-ai"})

# Matches the email delimiter in any case or spacing, including a broken-off
# opening bracket, so email text cannot close the untrusted-data block early.
_EMAIL_DELIMITER = re.compile(r"<\s*(/?\s*email_untrusted_data)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class BamlRuntimeConfig:
    """Live provider settings supplied at runtime (usually from environment)."""

    provider: str
    model: str
    api_key: str = field(repr=False)
    base_url: str | None = None

    def __post_init__(self) -> None:
        if self.provider not in SUPPORTED_PROVIDERS:
            raise ValueError("unsupported BAML provider")
        if not self.model.strip():
            raise ValueError("BAML model must not be blank")
        if not self.api_key.strip():
            raise ValueError("BAML API key must not be blank")


class BamlClientProtocol(Protocol):
    """The subset of the generated async client that the gateway calls."""

    async def ClassifyEmail(
        self, email_text: str, taxonomy: list[str], baml_options: dict[str, Any] | None = None
    ) -> list[baml_types.LabelScore]: ...

    async def ExtractActions(
        self, email_text: str, baml_options: dict[str, Any] | None = None
    ) -> list[baml_types.ActionCandidate]: ...

    async def DraftReply(
        self, email_text: str, tone: baml_types.Tone, hints: list[str], baml_options: dict[str, Any] | None = None
    ) -> baml_types.ReplyText: ...

    async def ExtractActionsAndReply(
        self, email_text: str, tone: baml_types.Tone, baml_options: dict[str, Any] | None = None
    ) -> baml_types.ActionsAndReply: ...


_BAML_TONE: Mapping[Tone, baml_types.Tone] = {
    Tone.PROFESSIONAL: baml_types.Tone.PROFESSIONAL,
    Tone.FRIENDLY: baml_types.Tone.FRIENDLY,
    Tone.CONCISE: baml_types.Tone.CONCISE,
    Tone.EMPATHETIC: baml_types.Tone.EMPATHETIC,
}


# ---- Adapter helpers --------------------------------------------------------


def _build_registry(config: BamlRuntimeConfig) -> baml_py.ClientRegistry:
    options: dict[str, Any] = {"model": config.model, "api_key": config.api_key}
    if config.base_url:
        options["base_url"] = config.base_url
    registry = baml_py.ClientRegistry()
    registry.add_llm_client(name=RUNTIME_CLIENT_NAME, provider=config.provider, options=options)
    registry.set_primary(RUNTIME_CLIENT_NAME)
    return registry


def _escape_email_delimiters(email_text: str) -> str:
    return _EMAIL_DELIMITER.sub(lambda m: "&lt;" + m.group(1), email_text)


def _unit_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LLMOutputInvalidError()
    number = float(value)
    if not math.isfinite(number) or not 0.0 <= number <= 1.0:
        raise LLMOutputInvalidError()
    return number


def _bounded_text(value: object, max_chars: int) -> str:
    if not isinstance(value, str):
        raise LLMOutputInvalidError()
    text = value.strip()
    if not text or len(text) > max_chars:
        raise LLMOutputInvalidError()
    return text


def _when_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise LLMOutputInvalidError()
    text = value.strip()
    return text or None


def _to_classification(rows: Sequence[baml_types.LabelScore], taxonomy: Sequence[str]) -> ClassificationDraft:
    expected = set(taxonomy)
    seen: set[str] = set()
    for row in rows:
        label = getattr(row, "label", None)
        if not isinstance(label, str) or label in seen:
            raise LLMOutputInvalidError()
        seen.add(label)
    # Exactly one score per supplied label: no unknown and no missing labels.
    if seen != expected:
        raise LLMOutputInvalidError()

    scores: dict[str, float] = {}
    for row in rows:
        scores[row.label] = _unit_float(row.score)
    return ClassificationDraft(scores=scores)


def _to_actions(candidates: Sequence[baml_types.ActionCandidate]) -> list[ActionDraft]:
    if len(candidates) > ACTIONS_MAX:
        raise LLMOutputInvalidError()
    return [
        ActionDraft(
            actor=_bounded_text(item.actor, ACTOR_MAX_CHARS),
            action=_bounded_text(item.action, ACTION_MAX_CHARS),
            when_text=_when_text(item.when_text),
            confidence=_unit_float(item.confidence),
        )
        for item in candidates
    ]


def _map_error(exc: BaseException) -> LLMError:
    """Translate BAML and transport failures into generic gateway errors."""
    if isinstance(exc, (BamlValidationError, BamlClientFinishReasonError)):
        return LLMOutputInvalidError()
    if isinstance(exc, (BamlClientError, asyncio.TimeoutError, OSError)):
        return LLMUnavailableError()
    return LLMError()


# ---- Gateway ----------------------------------------------------------------


class BamlLLMGateway:
    """LLMGateway implementation over the generated BAML client.

    ``client`` may be injected (tests pass a fake). When omitted, the generated
    async client is imported lazily, so importing this module stays cheap.
    """

    def __init__(self, config: BamlRuntimeConfig, *, client: BamlClientProtocol | None = None) -> None:
        self._client: BamlClientProtocol = client if client is not None else _default_client()
        self._call_options: dict[str, Any] = {"client_registry": _build_registry(config)}

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft:
        labels = list(dict.fromkeys(taxonomy))
        try:
            rows = await self._client.ClassifyEmail(
                _escape_email_delimiters(email_text), labels, baml_options=self._call_options
            )
        except Exception as exc:
            raise _map_error(exc) from None
        return _to_classification(rows, labels)

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        try:
            candidates = await self._client.ExtractActions(
                _escape_email_delimiters(email_text), baml_options=self._call_options
            )
        except Exception as exc:
            raise _map_error(exc) from None
        return _to_actions(candidates)

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str:
        try:
            reply = await self._client.DraftReply(
                _escape_email_delimiters(email_text),
                _BAML_TONE[Tone(tone)],
                list(hints),
                baml_options=self._call_options,
            )
        except Exception as exc:
            raise _map_error(exc) from None
        return _bounded_text(reply.text, REPLY_MAX_CHARS)

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        try:
            result = await self._client.ExtractActionsAndReply(
                _escape_email_delimiters(email_text),
                _BAML_TONE[Tone(tone)],
                baml_options=self._call_options,
            )
        except Exception as exc:
            raise _map_error(exc) from None
        return ActionsAndReplyDraft(
            actions=_to_actions(result.actions),
            reply_text=_bounded_text(result.reply_text, REPLY_MAX_CHARS),
        )


def _default_client() -> BamlClientProtocol:
    from src.app.baml_client.async_client import b

    return b  # type: ignore[return-value]


__all__ = [
    "RUNTIME_CLIENT_NAME",
    "SUPPORTED_PROVIDERS",
    "BamlClientProtocol",
    "BamlLLMGateway",
    "BamlRuntimeConfig",
]
