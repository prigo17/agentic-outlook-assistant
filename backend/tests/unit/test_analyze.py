"""Unit tests for the /analyze orchestration service.

Uses a deterministic recording gateway and a FixedClock. No network, no sleeps,
no real current date. Concurrency is proven with events, not timing.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import date, datetime
from typing import Any

import pytest

from src.app.models import (
    AnalyzeResponse,
    CatalogEntity,
    Tone,
)
from src.app.services.analyze import analyze_email
from src.app.services.clock import SYDNEY_TZ, FixedClock
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMUnavailableError,
)
from src.app.services.ner import find_entities

CLASSIFY = "classify"
COMBINED = "extract_actions_and_reply"
PEER_TIMEOUT_SECONDS = 2.0

pytestmark = pytest.mark.asyncio

TAXONOMY = ["BILLING", "SCHEDULING", "BUG"]
CATALOG = [
    CatalogEntity(id="ACC-001", name="Acme Corp", type="Account"),
    CatalogEntity(id="PROD-42", name="SignalDesk", type="Product"),
]
EMAIL = "Hi team, Acme Corp needs the invoice for SignalDesk. Can you send it next Monday? Thanks"
CLOCK = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=SYDNEY_TZ))  # Friday in Sydney


class RecordingGateway:
    """Records every gateway call. Both operations wait for each other to start.

    If the two calls were made one after another, the first would time out
    waiting for its peer, so a passing run proves they overlapped.

    ``fail_op`` makes that operation raise ``error`` once its peer has started.
    The peer then blocks forever, so the test can check it was cancelled.
    """

    def __init__(
        self,
        *,
        fail_op: str | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.calls: list[str] = []
        self.fail_op = fail_op
        self.error = error
        self.peer_cancelled = False
        self._started = {CLASSIFY: asyncio.Event(), COMBINED: asyncio.Event()}

    async def _participate(self, name: str, other: str) -> None:
        self.calls.append(name)
        self._started[name].set()
        await asyncio.wait_for(self._started[other].wait(), timeout=PEER_TIMEOUT_SECONDS)

    async def classify(self, email_text: str, taxonomy: Any) -> ClassificationDraft:
        await self._participate(CLASSIFY, COMBINED)
        if self.fail_op == CLASSIFY:
            raise self.error  # type: ignore[misc]
        if self.fail_op == COMBINED:
            await self._block_as_peer()
        return ClassificationDraft(scores={"BILLING": 0.9, "SCHEDULING": 0.6, "BUG": 0.1})

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        await self._participate(COMBINED, CLASSIFY)
        if self.fail_op == COMBINED:
            raise self.error  # type: ignore[misc]
        if self.fail_op == CLASSIFY:
            await self._block_as_peer()
        return ActionsAndReplyDraft(
            actions=[
                ActionDraft(
                    actor="Me",
                    action="Send the invoice",
                    when_text="next Monday",
                    confidence=0.8,
                )
            ],
            reply_text="  Hello, the invoice is on its way.  \n",
        )

    async def _block_as_peer(self) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.peer_cancelled = True
            raise

    # The services must never reach these operations from /analyze.
    async def extract_actions(self, email_text: str) -> list[ActionDraft]:  # pragma: no cover
        raise AssertionError("analyze must not call extract_actions")

    async def draft_reply(self, email_text: str, tone: Tone, hints: Any) -> str:  # pragma: no cover
        raise AssertionError("analyze must not call draft_reply")


async def _analyze(gateway: RecordingGateway) -> AnalyzeResponse:
    return await analyze_email(gateway, EMAIL, Tone.FRIENDLY, TAXONOMY, CATALOG, CLOCK)


# ---- Happy path -------------------------------------------------------------


async def test_composite_response_is_built_from_validated_outputs() -> None:
    gateway = RecordingGateway()

    response = await _analyze(gateway)

    assert response.classification.labels == ["BILLING", "SCHEDULING"]
    assert response.classification.scores == {"BILLING": 0.9, "SCHEDULING": 0.6, "BUG": 0.1}
    assert response.actions[0].actor == "Me"
    assert response.actions[0].action == "Send the invoice"
    assert response.actions[0].confidence == 0.8
    assert response.reply.text == "Hello, the invoice is on its way."


async def test_reply_preserves_supplied_tone() -> None:
    response = await _analyze(RecordingGateway())

    assert response.reply.tone is Tone.FRIENDLY


async def test_entities_are_catalog_only_and_deterministic() -> None:
    response = await _analyze(RecordingGateway())

    expected = find_entities(EMAIL, CATALOG)
    assert response.entities == expected
    assert [(m.match, m.id, m.entity_type) for m in response.entities] == [
        ("Acme Corp", "ACC-001", "Account"),
        ("SignalDesk", "PROD-42", "Product"),
    ]
    start = EMAIL.index("Acme Corp")
    assert (response.entities[0].start, response.entities[0].end) == (start, start + len("Acme Corp"))


async def test_relative_dates_are_normalized_with_fixed_clock() -> None:
    response = await _analyze(RecordingGateway())

    # Friday 2026-11-06 in Sydney, so "next Monday" is 2026-11-09.
    assert response.actions[0].when == date(2026, 11, 9)


# ---- Call shape -------------------------------------------------------------


async def test_exactly_one_classify_and_one_combined_call() -> None:
    gateway = RecordingGateway()

    await _analyze(gateway)

    assert Counter(gateway.calls) == Counter({CLASSIFY: 1, COMBINED: 1})


async def test_no_separate_extract_or_draft_calls() -> None:
    gateway = RecordingGateway()

    await _analyze(gateway)

    assert "extract_actions" not in gateway.calls
    assert "draft_reply" not in gateway.calls
    assert len(gateway.calls) == 2


# ---- Concurrency and cancellation ------------------------------------------


async def test_both_gateway_calls_start_concurrently() -> None:
    # Each call waits for the other to start. Sequential execution would time out.
    gateway = RecordingGateway()

    response = await _analyze(gateway)

    assert response.reply.text == "Hello, the invoice is on its way."
    assert sorted(gateway.calls) == sorted([CLASSIFY, COMBINED])


@pytest.mark.parametrize("failing_op", [CLASSIFY, COMBINED])
async def test_failure_cancels_and_awaits_peer_then_reraises_original(failing_op: str) -> None:
    error = LLMUnavailableError()
    gateway = RecordingGateway(fail_op=failing_op, error=error)

    with pytest.raises(LLMUnavailableError) as raised:
        await _analyze(gateway)

    assert raised.value is error
    # The peer was blocked, so it could only have finished by being cancelled.
    # The cancellation has run to completion before the error reaches us.
    assert gateway.peer_cancelled is True
