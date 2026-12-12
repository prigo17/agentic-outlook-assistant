"""HTTP routes. Thin adapters: parse, call one service, return its result.

The gateway and clock are created once per app in ``create_app`` and stored on
``app.state``. Routes reach them through the dependency functions below, so no
route builds its own dependencies.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request

from src.app.models import (
    ActionItem,
    ActionsRequest,
    AnalyzeRequest,
    AnalyzeResponse,
    Classification,
    ClassifyRequest,
    EntityMatch,
    NerRequest,
    ReplySuggestRequest,
    ReplySuggestResponse,
)
from src.app.services.actions import extract_actions
from src.app.services.analyze import analyze_email
from src.app.services.classifier import classify_email
from src.app.services.clock import Clock
from src.app.services.llm.gateway import LLMGateway
from src.app.services.ner import find_entities
from src.app.services.reply import suggest_reply

router = APIRouter()


def get_gateway(request: Request) -> LLMGateway:
    gateway: LLMGateway = request.app.state.gateway
    return gateway


def get_clock(request: Request) -> Clock:
    clock: Clock = request.app.state.clock
    return clock


GatewayDep = Annotated[LLMGateway, Depends(get_gateway)]
ClockDep = Annotated[Clock, Depends(get_clock)]


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(body: AnalyzeRequest, gateway: GatewayDep, clock: ClockDep) -> AnalyzeResponse:
    return await analyze_email(
        gateway,
        body.email_text,
        body.tone,
        body.taxonomy,
        body.entities,
        clock,
    )


@router.post("/classify", response_model=Classification)
async def classify(body: ClassifyRequest, gateway: GatewayDep) -> Classification:
    return await classify_email(gateway, body.email_text, body.taxonomy)


@router.post("/ner", response_model=list[EntityMatch])
async def ner(body: NerRequest) -> list[EntityMatch]:
    # Deterministic and catalog-only: no gateway dependency, no LLM call.
    return find_entities(body.email_text, body.entities)


@router.post("/actions", response_model=list[ActionItem])
async def actions(body: ActionsRequest, gateway: GatewayDep, clock: ClockDep) -> list[ActionItem]:
    return await extract_actions(gateway, body.email_text, clock)


@router.post("/reply/suggest", response_model=ReplySuggestResponse)
async def reply_suggest(body: ReplySuggestRequest, gateway: GatewayDep) -> ReplySuggestResponse:
    return await suggest_reply(gateway, body.email_text, body.tone, body.hints)
