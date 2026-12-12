"""Tests for reply text normalization and the single-call reply path."""

from __future__ import annotations

import logging
from collections.abc import Sequence

import pytest

from src.app.models import REPLY_MAX_CHARS, ReplySuggestResponse, Tone
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMOutputInvalidError,
    LLMUnavailableError,
)
from src.app.services.reply import normalize_reply_text, suggest_reply


class FakeGateway:
    """Records draft_reply calls; returns a canned value or raises."""

    def __init__(self, reply: object = "Thanks for the note.", error: BaseException | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[tuple[str, Tone, tuple[str, ...]]] = []

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft:
        raise AssertionError("not used by reply")

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        raise AssertionError("not used by reply")

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str:
        self.calls.append((email_text, tone, tuple(hints)))
        if self.error is not None:
            raise self.error
        return self.reply  # type: ignore[return-value]

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        raise AssertionError("not used by suggest_reply")


# ---- normalize_reply_text: accepted input -----------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Hello", "Hello"),
        ("  Hello  ", "Hello"),
        ("\n\n Hello \n\t", "Hello"),
        ("Line one\nLine two", "Line one\nLine two"),
        ("Col A\tCol B", "Col A\tCol B"),
        ("Para one\n\nPara two", "Para one\n\nPara two"),
        ("Hi é — \U0001F600", "Hi é — \U0001F600"),
        ("x", "x"),
    ],
)
def test_valid_text_is_trimmed_and_internal_whitespace_kept(raw: str, expected: str) -> None:
    assert normalize_reply_text(raw) == expected


def test_crlf_is_converted_to_lf() -> None:
    assert normalize_reply_text("Hi\r\nthere\r\n") == "Hi\nthere"


def test_lone_cr_is_converted_to_lf() -> None:
    assert normalize_reply_text("Hi\rthere") == "Hi\nthere"


def test_mixed_line_endings_all_become_lf() -> None:
    assert normalize_reply_text("a\r\nb\rc\nd") == "a\nb\nc\nd"


def test_leading_and_trailing_crlf_are_trimmed() -> None:
    assert normalize_reply_text("\r\n\r\nBody\r\n\r\n") == "Body"


def test_unicode_whitespace_at_edges_is_trimmed() -> None:
    assert normalize_reply_text("  Body　") == "Body"


# ---- normalize_reply_text: rejected input -----------------------------------


@pytest.mark.parametrize("raw", [None, 123, 1.5, b"bytes", ["list"], {"text": "x"}, True])
def test_non_string_input_is_rejected(raw: object) -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text(raw)


@pytest.mark.parametrize("control", ["\x00", "\x01", "\x07", "\x08", "\x0b", "\x0c", "\x1b", "\x7f", "\x9b"])
def test_control_characters_are_rejected(control: str) -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text(f"Hello{control}world")


@pytest.mark.parametrize("edge", ["\x00Hello", "Hello\x0b", "\x0cHello\x0c"])
def test_control_characters_at_edges_are_rejected_not_silently_trimmed(edge: str) -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text(edge)


def test_escape_sequence_is_rejected() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text("Hello\x1b[31m red")


@pytest.mark.parametrize("raw", ["", " ", "\n", "\t", " \r\n\t ", "\r", "  "])
def test_blank_output_is_rejected(raw: str) -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text(raw)


def test_length_boundary_is_inclusive() -> None:
    text = "a" * REPLY_MAX_CHARS
    assert normalize_reply_text(text) == text


def test_oversized_output_is_rejected_not_truncated() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text("a" * (REPLY_MAX_CHARS + 1))


def test_length_is_measured_after_trimming() -> None:
    padded = "  " + "a" * REPLY_MAX_CHARS + "\n\n"
    assert normalize_reply_text(padded) == "a" * REPLY_MAX_CHARS


def test_length_is_measured_after_crlf_conversion() -> None:
    # CRLF collapses to LF, so the normalized length is what counts.
    text = "a" * (REPLY_MAX_CHARS - 1) + "\r\n"
    assert normalize_reply_text(text) == "a" * (REPLY_MAX_CHARS - 1)


def test_oversized_after_normalization_is_rejected() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_reply_text("a" * REPLY_MAX_CHARS + "b")


def test_rejection_message_never_echoes_model_content() -> None:
    secret = "PRIVATE-REPLY-CONTENT-marker"
    with pytest.raises(LLMOutputInvalidError) as info:
        normalize_reply_text(secret + "\x00")

    assert secret not in str(info.value)
    assert info.value.code == "llm_output_invalid"
    assert info.value.status_code == 502


# ---- suggest_reply ----------------------------------------------------------


@pytest.mark.asyncio
async def test_suggest_reply_calls_gateway_exactly_once_with_tone_and_hints() -> None:
    gateway = FakeGateway(reply="Sure, Tuesday works.")
    hints = ["confirm Tuesday", "ask for agenda"]

    response = await suggest_reply(gateway, "Can we meet?", Tone.FRIENDLY, hints)

    assert gateway.calls == [("Can we meet?", Tone.FRIENDLY, ("confirm Tuesday", "ask for agenda"))]
    assert isinstance(response, ReplySuggestResponse)
    assert response.text == "Sure, Tuesday works."


@pytest.mark.asyncio
async def test_suggest_reply_with_no_hints_passes_empty_sequence() -> None:
    gateway = FakeGateway()

    await suggest_reply(gateway, "email", Tone.CONCISE, [])

    assert gateway.calls == [("email", Tone.CONCISE, ())]


@pytest.mark.asyncio
async def test_suggest_reply_normalizes_gateway_text() -> None:
    gateway = FakeGateway(reply="\r\n  Hi Jane,\r\n\r\nThanks.\r\n  ")

    response = await suggest_reply(gateway, "email", Tone.PROFESSIONAL, [])

    assert response.text == "Hi Jane,\n\nThanks."


@pytest.mark.asyncio
async def test_suggest_reply_rejects_invalid_gateway_text() -> None:
    gateway = FakeGateway(reply="   ")

    with pytest.raises(LLMOutputInvalidError):
        await suggest_reply(gateway, "email", Tone.PROFESSIONAL, [])


@pytest.mark.asyncio
async def test_suggest_reply_propagates_gateway_errors_unchanged() -> None:
    error = LLMUnavailableError()
    gateway = FakeGateway(error=error)

    with pytest.raises(LLMUnavailableError) as info:
        await suggest_reply(gateway, "email", Tone.EMPATHETIC, ["hint"])

    assert info.value is error


@pytest.mark.asyncio
async def test_suggest_reply_does_not_log_email_or_model_text(caplog: pytest.LogCaptureFixture) -> None:
    email = "CONFIDENTIAL-EMAIL-BODY-marker"
    model_text = "RAW-REPLY-OUTPUT-marker"
    gateway = FakeGateway(reply=model_text)

    caplog.set_level(logging.DEBUG)
    response = await suggest_reply(gateway, email, Tone.FRIENDLY, [])
    assert response.text == model_text

    bad_gateway = FakeGateway(reply=model_text + "\x00")
    with pytest.raises(LLMOutputInvalidError):
        await suggest_reply(bad_gateway, email, Tone.FRIENDLY, [])

    combined = "\n".join(record.getMessage() for record in caplog.records)
    assert email not in combined
    assert model_text not in combined
