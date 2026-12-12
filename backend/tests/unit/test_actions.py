"""Tests for action normalization and the single-call action paths."""

from __future__ import annotations

import logging
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime

import pytest

from src.app.models import ACTIONS_MAX, ACTION_MAX_CHARS, ACTOR_MAX_CHARS, ActionItem, Tone
from src.app.services.actions import (
    ActionsAndReply,
    extract_actions,
    extract_actions_and_reply,
    normalize_actions,
)
from src.app.services.clock import FixedClock
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMOutputInvalidError,
    LLMUnavailableError,
)

TODAY = date(2026, 11, 6)  # Friday


def _draft(
    actor: object = "Me",
    action: object = "Send the report",
    when_text: object = None,
    confidence: object = 0.8,
) -> ActionDraft:
    # Bypass dataclass typing so tests can feed structurally invalid values.
    return ActionDraft(actor=actor, action=action, when_text=when_text, confidence=confidence)  # type: ignore[arg-type]


# ---- Fake gateway -----------------------------------------------------------


class FakeGateway:
    """Records calls; returns canned drafts or raises a configured error."""

    def __init__(
        self,
        *,
        actions: object = None,
        combined: object = None,
        reply: object = "Thanks, that works.",
        error: BaseException | None = None,
    ) -> None:
        self.actions = actions if actions is not None else []
        self.combined = combined
        self.reply = reply
        self.error = error
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft:
        raise AssertionError("not used by actions")

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        self.calls.append(("extract_actions", (email_text,)))
        if self.error is not None:
            raise self.error
        return self.actions  # type: ignore[return-value]

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str:
        raise AssertionError("not used by actions")

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        self.calls.append(("extract_actions_and_reply", (email_text, tone)))
        if self.error is not None:
            raise self.error
        if self.combined is not None:
            return self.combined  # type: ignore[return-value]
        return ActionsAndReplyDraft(actions=self.actions, reply_text=self.reply)  # type: ignore[arg-type]


# ---- normalize_actions: valid results ----------------------------------------


def test_valid_draft_becomes_action_item_with_resolved_date() -> None:
    items = normalize_actions([_draft(when_text="tomorrow", confidence=0.82)], TODAY)

    assert items == [
        ActionItem(actor="Me", action="Send the report", when=date(2026, 11, 7), confidence=0.82),
    ]
    assert isinstance(items[0], ActionItem)


def test_empty_list_is_valid() -> None:
    assert normalize_actions([], TODAY) == []


def test_tuple_of_drafts_is_accepted() -> None:
    items = normalize_actions((_draft(),), TODAY)
    assert len(items) == 1


def test_unknown_time_phrase_becomes_none_and_keeps_the_action() -> None:
    items = normalize_actions([_draft(when_text="sometime soon", confidence=0.4)], TODAY)

    assert items == [ActionItem(actor="Me", action="Send the report", when=None, confidence=0.4)]


@pytest.mark.parametrize("when_text", [None, "", "   ", "2026-02-29", "in 91 days", "next month"])
def test_missing_blank_impossible_or_unsupported_when_text_becomes_none(when_text: str | None) -> None:
    items = normalize_actions([_draft(when_text=when_text)], TODAY)

    assert items[0].when is None
    assert items[0].action == "Send the report"


def test_multiple_drafts_preserve_order_and_each_resolves_independently() -> None:
    items = normalize_actions(
        [
            _draft(actor="Me", action="Book demo", when_text="next monday"),
            _draft(actor="Jane", action="Send pricing", when_text="bogus"),
            _draft(actor="Team", action="Review bug", when_text="in 3 days"),
        ],
        TODAY,
    )

    assert [item.actor for item in items] == ["Me", "Jane", "Team"]
    assert [item.when for item in items] == [date(2026, 11, 9), None, date(2026, 11, 9)]


def test_exactly_twenty_drafts_is_allowed() -> None:
    items = normalize_actions([_draft() for _ in range(ACTIONS_MAX)], TODAY)
    assert len(items) == ACTIONS_MAX


# ---- normalize_actions: whole-result rejection -------------------------------


def test_more_than_twenty_drafts_is_rejected() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([_draft() for _ in range(ACTIONS_MAX + 1)], TODAY)


def test_non_list_container_is_rejected() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions("not a list", TODAY)
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions(None, TODAY)


def test_draft_of_wrong_type_is_rejected() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([{"actor": "Me", "action": "x", "when_text": None, "confidence": 0.5}], TODAY)


@pytest.mark.parametrize(
    "bad_draft",
    [
        _draft(actor=None),
        _draft(actor=42),
        _draft(action=["Send"]),
        _draft(actor=""),
        _draft(actor="   "),
        _draft(action=""),
        _draft(action="\n\t "),
        _draft(actor="A" * (ACTOR_MAX_CHARS + 1)),
        _draft(action="A" * (ACTION_MAX_CHARS + 1)),
        _draft(when_text=20261120),
        _draft(when_text=["tomorrow"]),
        _draft(confidence="0.5"),
        _draft(confidence=None),
        _draft(confidence=True),
        _draft(confidence=False),
        _draft(confidence=math.nan),
        _draft(confidence=math.inf),
        _draft(confidence=-math.inf),
        _draft(confidence=-0.01),
        _draft(confidence=1.01),
        _draft(confidence=2),
    ],
)
def test_one_structurally_invalid_draft_rejects_the_whole_result(bad_draft: ActionDraft) -> None:
    good = _draft(actor="Jane", action="Send pricing", when_text="tomorrow", confidence=0.9)

    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([good, bad_draft, good], TODAY)


def test_invalid_actor_length_boundary_is_inclusive() -> None:
    items = normalize_actions([_draft(actor="A" * ACTOR_MAX_CHARS)], TODAY)
    assert len(items[0].actor) == ACTOR_MAX_CHARS

    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([_draft(actor="A" * (ACTOR_MAX_CHARS + 1))], TODAY)


def test_invalid_action_length_boundary_is_inclusive() -> None:
    items = normalize_actions([_draft(action="A" * ACTION_MAX_CHARS)], TODAY)
    assert len(items[0].action) == ACTION_MAX_CHARS

    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([_draft(action="A" * (ACTION_MAX_CHARS + 1))], TODAY)


def test_rejection_message_never_echoes_model_content() -> None:
    secret = "SECRET-BODY-TEXT-do-not-leak"
    with pytest.raises(LLMOutputInvalidError) as info:
        normalize_actions([_draft(actor=secret, confidence=9.9)], TODAY)

    assert secret not in str(info.value)
    assert info.value.code == "llm_output_invalid"
    assert info.value.status_code == 502


# ---- Confidence edge cases ---------------------------------------------------


@pytest.mark.parametrize("confidence", [0, 0.0, 1, 1.0, 0.5, 1e-12, 0.999999])
def test_confidence_boundaries_and_numeric_types_are_accepted(confidence: float) -> None:
    items = normalize_actions([_draft(confidence=confidence)], TODAY)

    assert items[0].confidence == float(confidence)
    assert isinstance(items[0].confidence, float)


def test_confidence_is_never_clamped() -> None:
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([_draft(confidence=1.5)], TODAY)
    with pytest.raises(LLMOutputInvalidError):
        normalize_actions([_draft(confidence=-0.2)], TODAY)


# ---- Clock injection ---------------------------------------------------------


def test_normalize_uses_the_supplied_today() -> None:
    items_a = normalize_actions([_draft(when_text="today")], date(2026, 1, 1))
    items_b = normalize_actions([_draft(when_text="today")], date(2030, 6, 15))

    assert items_a[0].when == date(2026, 1, 1)
    assert items_b[0].when == date(2030, 6, 15)


@pytest.mark.asyncio
async def test_extract_actions_resolves_relative_dates_with_clock_sydney_day() -> None:
    # 14:00 UTC on 6 Nov is already 7 Nov in Sydney.
    clock = FixedClock(datetime(2026, 11, 6, 14, 0, tzinfo=UTC))
    gateway = FakeGateway(actions=[_draft(when_text="tomorrow")])

    items = await extract_actions(gateway, "email", clock)

    assert items[0].when == date(2026, 11, 8)


# ---- extract_actions ---------------------------------------------------------


@pytest.mark.asyncio
async def test_extract_actions_calls_gateway_exactly_once() -> None:
    gateway = FakeGateway(actions=[_draft(when_text="next friday")])
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    items = await extract_actions(gateway, "hello there", clock)

    assert gateway.calls == [("extract_actions", ("hello there",))]
    assert items[0].when == date(2026, 11, 13)


@pytest.mark.asyncio
async def test_extract_actions_propagates_gateway_errors_unchanged() -> None:
    error = LLMUnavailableError()
    gateway = FakeGateway(error=error)
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMUnavailableError) as info:
        await extract_actions(gateway, "email", clock)

    assert info.value is error


@pytest.mark.asyncio
async def test_extract_actions_rejects_invalid_gateway_result() -> None:
    gateway = FakeGateway(actions=[_draft(confidence=2.0)])
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMOutputInvalidError):
        await extract_actions(gateway, "email", clock)


# ---- extract_actions_and_reply -----------------------------------------------


@pytest.mark.asyncio
async def test_combined_path_calls_gateway_exactly_once_with_tone() -> None:
    gateway = FakeGateway(actions=[_draft(when_text="tomorrow")], reply="Hi there.")
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    result = await extract_actions_and_reply(gateway, "email", Tone.FRIENDLY, clock)

    assert gateway.calls == [("extract_actions_and_reply", ("email", Tone.FRIENDLY))]
    assert isinstance(result, ActionsAndReply)
    assert result.actions == [ActionItem(actor="Me", action="Send the report", when=date(2026, 11, 7), confidence=0.8)]
    assert result.reply_text == "Hi there."


@pytest.mark.asyncio
async def test_combined_path_reuses_the_action_normalizer() -> None:
    gateway = FakeGateway(actions=[_draft(when_text="in 2 days", confidence=0.3)])
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    result = await extract_actions_and_reply(gateway, "email", Tone.PROFESSIONAL, clock)

    assert result.actions == normalize_actions([_draft(when_text="in 2 days", confidence=0.3)], date(2026, 11, 6))


@pytest.mark.asyncio
async def test_combined_path_applies_reply_normalization() -> None:
    gateway = FakeGateway(actions=[], reply="\r\n  Line one\r\nLine two\r  \n")
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    result = await extract_actions_and_reply(gateway, "email", Tone.CONCISE, clock)

    assert result.reply_text == "Line one\nLine two"


@pytest.mark.asyncio
async def test_combined_path_rejects_invalid_reply_as_whole_result() -> None:
    gateway = FakeGateway(actions=[], reply="   ")
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMOutputInvalidError):
        await extract_actions_and_reply(gateway, "email", Tone.CONCISE, clock)


@pytest.mark.asyncio
async def test_combined_path_rejects_invalid_action_as_whole_result() -> None:
    gateway = FakeGateway(actions=[_draft(confidence=float("nan"))], reply="Fine.")
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMOutputInvalidError):
        await extract_actions_and_reply(gateway, "email", Tone.CONCISE, clock)


@pytest.mark.asyncio
async def test_combined_path_rejects_wrong_result_type() -> None:
    gateway = FakeGateway(combined={"actions": [], "reply_text": "hi"})
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMOutputInvalidError):
        await extract_actions_and_reply(gateway, "email", Tone.CONCISE, clock)


@pytest.mark.asyncio
async def test_combined_path_propagates_gateway_errors_unchanged() -> None:
    error = LLMOutputInvalidError("provider said no")
    gateway = FakeGateway(error=error)
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    with pytest.raises(LLMOutputInvalidError) as info:
        await extract_actions_and_reply(gateway, "email", Tone.CONCISE, clock)

    assert info.value is error


# ---- Logging -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_no_email_or_model_text_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    email = "CONFIDENTIAL-EMAIL-BODY-marker"
    model_text = "RAW-MODEL-OUTPUT-marker"
    gateway = FakeGateway(actions=[_draft(actor=model_text, confidence=9.0)], reply=model_text)
    clock = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))

    caplog.set_level(logging.DEBUG)
    with pytest.raises(LLMOutputInvalidError):
        await extract_actions(gateway, email, clock)
    with pytest.raises(LLMOutputInvalidError):
        await extract_actions_and_reply(gateway, email, Tone.CONCISE, clock)

    combined = "\n".join(record.getMessage() for record in caplog.records)
    assert email not in combined
    assert model_text not in combined
