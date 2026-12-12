"""Tests for LLM gateway draft structures, protocol shape and error codes."""

from __future__ import annotations

import dataclasses

import pytest

from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMError,
    LLMGateway,
    LLMOutputInvalidError,
    LLMUnavailableError,
)


def test_classification_draft_holds_scores() -> None:
    draft = ClassificationDraft(scores={"BILLING": 0.9, "SUPPORT": 0.1})

    assert draft.scores == {"BILLING": 0.9, "SUPPORT": 0.1}


def test_action_draft_allows_missing_when_text() -> None:
    draft = ActionDraft(actor="Sam", action="Send invoice", when_text=None, confidence=0.8)

    assert draft.when_text is None
    assert draft.confidence == 0.8


def test_actions_and_reply_draft_holds_actions_and_reply() -> None:
    action = ActionDraft(actor="Sam", action="Call back", when_text="tomorrow", confidence=0.5)
    draft = ActionsAndReplyDraft(actions=[action], reply_text="Thanks")

    assert draft.actions == [action]
    assert draft.reply_text == "Thanks"


@pytest.mark.parametrize(
    "draft",
    [
        ClassificationDraft(scores={"BILLING": 0.2}),
        ActionDraft(actor="Sam", action="Call", when_text=None, confidence=0.1),
        ActionsAndReplyDraft(actions=[], reply_text="Hi"),
    ],
)
def test_drafts_are_frozen(draft: object) -> None:
    field_name = dataclasses.fields(draft)[0].name  # type: ignore[arg-type]

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(draft, field_name, "changed")


def test_gateway_protocol_declares_all_operations() -> None:
    for name in ("classify", "extract_actions", "draft_reply", "extract_actions_and_reply"):
        assert hasattr(LLMGateway, name), name


@pytest.mark.parametrize(
    ("error_type", "code", "status_code"),
    [
        (LLMUnavailableError, "llm_unavailable", 503),
        (LLMOutputInvalidError, "llm_output_invalid", 502),
    ],
)
def test_llm_error_codes_and_status(error_type: type[LLMError], code: str, status_code: int) -> None:
    error = error_type()

    assert error.code == code
    assert error.status_code == status_code
    assert isinstance(error, LLMError)
    assert isinstance(error, Exception)


def test_llm_error_default_messages_are_generic() -> None:
    assert str(LLMUnavailableError()) == "LLM provider is unavailable"
    assert str(LLMOutputInvalidError()) == "LLM output failed validation"


def test_llm_error_subclasses_are_distinct() -> None:
    assert not isinstance(LLMUnavailableError(), LLMOutputInvalidError)
    assert not isinstance(LLMOutputInvalidError(), LLMUnavailableError)
