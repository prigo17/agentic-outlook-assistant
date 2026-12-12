"""Unit tests for the deterministic classification boundary.

Uses a fake gateway so no provider is called. The fake records every call so
tests can assert the single-call contract.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Any

import pytest

from src.app.services.classifier import SELECTION_THRESHOLD, classify_email
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMUnavailableError,
    LLMOutputInvalidError,
)
from src.app.models import Tone

TAXONOMY = ["BILLING", "BUG", "FEATURE_REQUEST", "SCHEDULING", "SALES"]
EMAIL = "Please add dark mode. Also the invoice total is wrong."


class FakeGateway:
    """Minimal LLMGateway double. Only ``classify`` is exercised."""

    def __init__(self, draft: Any = None, error: Exception | None = None) -> None:
        self._draft = draft
        self._error = error
        self.calls: list[tuple[str, tuple[str, ...]]] = []

    async def classify(self, email_text: str, taxonomy: Sequence[str]) -> ClassificationDraft:
        self.calls.append((email_text, tuple(taxonomy)))
        if self._error is not None:
            raise self._error
        return self._draft

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        raise NotImplementedError

    async def draft_reply(self, email_text: str, tone: Tone, hints: Sequence[str]) -> str:
        raise NotImplementedError

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        raise NotImplementedError


def _scores(**overrides: float) -> dict[str, float]:
    base = {label: 0.0 for label in TAXONOMY}
    base.update(overrides)
    return base


def test_threshold_is_half() -> None:
    assert SELECTION_THRESHOLD == 0.5


@pytest.mark.asyncio
async def test_calls_gateway_exactly_once_with_email_and_taxonomy() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=_scores()))

    await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert gateway.calls == [(EMAIL, tuple(TAXONOMY))]


@pytest.mark.asyncio
async def test_returns_every_taxonomy_score_in_taxonomy_order() -> None:
    # Draft keys arrive in a different order than the taxonomy.
    draft = ClassificationDraft(scores={"SALES": 0.1, "BILLING": 0.9, "BUG": 0.2,
                                        "SCHEDULING": 0.0, "FEATURE_REQUEST": 0.7})
    gateway = FakeGateway(draft)

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert list(result.scores) == TAXONOMY
    assert result.scores == {"BILLING": 0.9, "BUG": 0.2, "FEATURE_REQUEST": 0.7,
                             "SCHEDULING": 0.0, "SALES": 0.1}


@pytest.mark.asyncio
async def test_selects_labels_at_or_above_threshold_only() -> None:
    draft = ClassificationDraft(scores=_scores(BILLING=0.5, BUG=0.49, FEATURE_REQUEST=0.51))
    gateway = FakeGateway(draft)

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.labels == ["FEATURE_REQUEST", "BILLING"]


@pytest.mark.asyncio
async def test_sorts_selected_labels_by_descending_score() -> None:
    draft = ClassificationDraft(scores=_scores(SALES=0.6, BILLING=0.95, BUG=0.75))
    gateway = FakeGateway(draft)

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.labels == ["BILLING", "BUG", "SALES"]


@pytest.mark.asyncio
async def test_ties_are_ordered_by_taxonomy_position() -> None:
    # SCHEDULING comes after BUG in the taxonomy, and listed first in the draft.
    draft = ClassificationDraft(scores=_scores(SCHEDULING=0.8, BUG=0.8, BILLING=0.8))
    gateway = FakeGateway(draft)

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.labels == ["BILLING", "BUG", "SCHEDULING"]


@pytest.mark.asyncio
async def test_no_labels_selected_when_all_scores_below_threshold() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=_scores(BILLING=0.2, SALES=0.49)))

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.labels == []
    assert result.scores["SALES"] == 0.49


@pytest.mark.asyncio
async def test_integer_scores_zero_and_one_are_accepted() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=_scores(BILLING=1, BUG=0)))

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.labels == ["BILLING"]
    assert result.scores["BILLING"] == 1.0
    assert isinstance(result.scores["BILLING"], float)


@pytest.mark.asyncio
async def test_score_boundaries_zero_and_one_are_valid() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=_scores(BILLING=1.0, BUG=0.0)))

    result = await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert result.scores["BILLING"] == 1.0
    assert result.scores["BUG"] == 0.0


@pytest.mark.asyncio
async def test_gateway_errors_propagate_unchanged() -> None:
    error = LLMUnavailableError()
    gateway = FakeGateway(error=error)

    with pytest.raises(LLMUnavailableError) as raised:
        await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert raised.value is error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "scores",
    [
        pytest.param({k: 0.1 for k in TAXONOMY[:-1]}, id="missing-label"),
        pytest.param({**_scores(), "UNKNOWN": 0.1}, id="unknown-label"),
        pytest.param({**_scores(), "BILLING": 0.1, "EXTRA": 0.2}, id="extra-label-with-taxonomy"),
        pytest.param({}, id="empty-scores"),
        pytest.param(_scores(BILLING=True), id="bool-true"),
        pytest.param(_scores(BILLING=False), id="bool-false"),
        pytest.param(_scores(BILLING="0.9"), id="string-number"),
        pytest.param(_scores(BILLING=None), id="none-value"),
        pytest.param(_scores(BILLING=[0.9]), id="list-value"),
        pytest.param(_scores(BILLING=float("nan")), id="nan"),
        pytest.param(_scores(BILLING=float("inf")), id="positive-infinity"),
        pytest.param(_scores(BILLING=float("-inf")), id="negative-infinity"),
        pytest.param(_scores(BILLING=-0.01), id="below-zero"),
        pytest.param(_scores(BILLING=1.01), id="above-one"),
    ],
)
async def test_invalid_model_output_raises_llm_output_invalid(scores: dict[str, Any]) -> None:
    gateway = FakeGateway(ClassificationDraft(scores=scores))

    with pytest.raises(LLMOutputInvalidError):
        await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_non_mapping_scores_raise_llm_output_invalid() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=[("BILLING", 0.9)]))  # type: ignore[arg-type]

    with pytest.raises(LLMOutputInvalidError):
        await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_invalid_output_error_message_is_generic() -> None:
    gateway = FakeGateway(ClassificationDraft(scores=_scores(BILLING=float("nan"))))

    with pytest.raises(LLMOutputInvalidError) as raised:
        await classify_email(gateway, EMAIL, TAXONOMY)  # type: ignore[arg-type]

    assert str(raised.value) == "LLM output failed validation"
    assert "nan" not in str(raised.value).lower()


@pytest.mark.asyncio
async def test_email_text_and_raw_output_are_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    secret_email = "CONFIDENTIAL-EMAIL-BODY-7731"
    raw_marker = "RAW-MODEL-OUTPUT-4422"
    caplog.set_level(logging.DEBUG)

    bad = ClassificationDraft(scores={**_scores(), "BILLING": 2.0, "NOTE": 0.0})  # type: ignore[dict-item]
    gateway = FakeGateway(bad)
    with pytest.raises(LLMOutputInvalidError):
        await classify_email(gateway, secret_email, TAXONOMY)  # type: ignore[arg-type]

    ok_gateway = FakeGateway(ClassificationDraft(scores={**_scores(), "BILLING": 0.9}))
    await classify_email(ok_gateway, f"{secret_email} {raw_marker}", TAXONOMY)  # type: ignore[arg-type]

    assert secret_email not in caplog.text
    assert raw_marker not in caplog.text
