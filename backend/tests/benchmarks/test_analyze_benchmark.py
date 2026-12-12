"""Deterministic benchmark for POST /analyze, run in process.

What this measures: the application's own overhead for one /analyze request.
That covers routing, Pydantic validation, the deterministic catalog NER, the
mock gateway's rule-based classification and action extraction, and response
serialisation. It is driven through Starlette's TestClient.

What this does NOT measure: live-provider latency. The gateway is the in-repo
``MockLLMGateway``, so no LLM is called and no network or socket is opened. The
clock is a ``FixedClock``, so there are no real date dependencies and no sleeps.

Threshold: ``ANALYZE_MEAN_THRESHOLD_SECONDS`` (250 ms) is the upper bound on the
mean round time reported by pytest-benchmark. The mean is taken over
``ROUNDS`` timed rounds after ``WARMUP_ROUNDS`` untimed warm-up rounds.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pytest_benchmark.fixture import BenchmarkFixture

from src.app.main import create_app
from src.app.services.clock import SYDNEY_TZ, FixedClock
from src.app.services.llm.mock import MockLLMGateway

ANALYZE_MEAN_THRESHOLD_SECONDS = 0.250
ROUNDS = 50
WARMUP_ROUNDS = 5

CLOCK = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=SYDNEY_TZ))  # Friday in Sydney

EMAIL = (
    "Hi Jane,\n\n"
    "Thanks for the quick call on Tuesday. Acme Corp is still waiting on the revised invoice "
    "for the SignalDesk Enterprise licence, and their finance team has flagged it as overdue.\n\n"
    "Could you send the corrected invoice by next Monday? I'll review the line items as soon as "
    "they arrive and confirm the purchase order.\n\n"
    "Separately, it would be great to have a bulk export feature in SignalDesk. "
    "Could we book a 30-minute demo next week to walk through the roadmap?\n\n"
    "Best,\nMarcus\nAcme Corp"
)

TAXONOMY = ["BILLING", "BUG", "FEATURE_REQUEST", "SCHEDULING", "SALES"]

CATALOG = [
    {"id": "ACC-001", "name": "Acme Corp", "type": "Account"},
    {"id": "PROD-42", "name": "SignalDesk", "type": "Product"},
    {"id": "PERSON-7", "name": "Jane Doe", "type": "Person"},
]

ANALYZE_BODY: dict[str, Any] = {
    "emailText": EMAIL,
    "tone": "professional",
    "taxonomy": TAXONOMY,
    "entities": CATALOG,
}


def _assert_analyze_shape(payload: dict[str, Any]) -> None:
    assert set(payload) == {"classification", "entities", "actions", "reply"}

    classification = payload["classification"]
    assert isinstance(classification["labels"], list)
    assert isinstance(classification["scores"], dict)
    assert set(classification["labels"]) <= set(TAXONOMY)

    catalog_ids = {entity["id"] for entity in CATALOG}
    assert isinstance(payload["entities"], list)
    for entity in payload["entities"]:
        assert entity["id"] in catalog_ids
        assert {"match", "id", "type", "start", "end"} <= set(entity)

    assert isinstance(payload["actions"], list)
    for action in payload["actions"]:
        assert isinstance(action["actor"], str) and action["actor"].strip()
        assert isinstance(action["action"], str) and action["action"].strip()
        assert 0.0 <= action["confidence"] <= 1.0

    reply = payload["reply"]
    assert reply["tone"] == ANALYZE_BODY["tone"]
    assert isinstance(reply["text"], str) and reply["text"].strip()


@pytest.fixture
def client() -> TestClient:
    app = create_app(gateway=MockLLMGateway(), clock=CLOCK)
    return TestClient(app)


def test_analyze_mean_latency_within_threshold(client: TestClient, benchmark: BenchmarkFixture) -> None:
    """Benchmark POST /analyze with the mock gateway; assert shape and mean threshold.

    This measures deterministic application overhead, not live-provider latency.
    It never calls a real LLM, opens a socket, reads the real clock or sleeps.
    """
    response = benchmark.pedantic(
        client.post,
        args=("/analyze",),
        kwargs={"json": ANALYZE_BODY},
        rounds=ROUNDS,
        warmup_rounds=WARMUP_ROUNDS,
        iterations=1,
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    _assert_analyze_shape(response.json())

    if benchmark.disabled or benchmark.stats is None:
        pytest.skip("benchmark timing is disabled (--benchmark-disable); threshold not evaluated")

    mean_seconds = benchmark.stats.stats.mean
    assert mean_seconds < ANALYZE_MEAN_THRESHOLD_SECONDS, (
        f"/analyze mean {mean_seconds * 1000:.1f} ms exceeds "
        f"{ANALYZE_MEAN_THRESHOLD_SECONDS * 1000:.0f} ms threshold"
    )
