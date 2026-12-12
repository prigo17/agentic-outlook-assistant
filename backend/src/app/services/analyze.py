"""End-to-end /analyze orchestration.

Runs the deterministic catalog NER locally, then issues exactly two gateway
calls: one classification and one combined actions-and-reply call. The two
calls are independent, so they run concurrently. If either fails, the other
is cancelled and awaited before the original error is re-raised.

No email text or model output is logged or placed in error messages.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Sequence
from typing import Any

from src.app.models import AnalyzeResponse, CatalogEntity, Classification, ReplyDraft, Tone
from src.app.services.actions import ActionsAndReply, extract_actions_and_reply
from src.app.services.classifier import classify_email
from src.app.services.clock import Clock
from src.app.services.llm.gateway import LLMGateway
from src.app.services.ner import find_entities


async def _cancel_and_settle(tasks: Sequence[asyncio.Task[Any]]) -> None:
    """Cancel every task and wait until each has actually finished."""
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def _run_pair(
    classify_call: Coroutine[Any, Any, Classification],
    combined_call: Coroutine[Any, Any, ActionsAndReply],
) -> tuple[Classification, ActionsAndReply]:
    """Run both calls concurrently and return their results.

    On the first failure the peer is cancelled and awaited, then the original
    exception is re-raised. Cancelling the caller also cancels and awaits both.
    """
    classify_task = asyncio.ensure_future(classify_call)
    combined_task = asyncio.ensure_future(combined_call)
    tasks: tuple[asyncio.Task[Any], asyncio.Task[Any]] = (classify_task, combined_task)

    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
    except BaseException:
        await _cancel_and_settle(tasks)
        raise

    for task in tasks:
        if task.done() and not task.cancelled() and task.exception() is not None:
            await _cancel_and_settle(tasks)
            raise task.exception()  # type: ignore[misc]

    return classify_task.result(), combined_task.result()


async def analyze_email(
    gateway: LLMGateway,
    email_text: str,
    tone: Tone,
    taxonomy: Sequence[str],
    entities: Sequence[CatalogEntity],
    clock: Clock,
) -> AnalyzeResponse:
    """Build the composite /analyze response from validated outputs."""
    matches = find_entities(email_text, entities)

    classification, combined = await _run_pair(
        classify_email(gateway, email_text, taxonomy),
        extract_actions_and_reply(gateway, email_text, tone, clock),
    )

    return AnalyzeResponse(
        classification=classification,
        entities=matches,
        actions=combined.actions,
        reply=ReplyDraft(tone=tone, text=combined.reply_text),
    )
