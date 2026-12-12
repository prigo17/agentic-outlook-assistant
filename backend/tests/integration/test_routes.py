"""Integration tests for the FastAPI routes, through TestClient.

Each test builds its own app with a deterministic stub gateway and a FixedClock.
Nothing touches the network, a live provider, sleep or the real current date.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from src.app.main import create_app
from src.app.models import Tone
from src.app.services.clock import SYDNEY_TZ, FixedClock
from src.app.services.llm.gateway import (
    ActionDraft,
    ActionsAndReplyDraft,
    ClassificationDraft,
    LLMError,
    LLMOutputInvalidError,
    LLMUnavailableError,
)

EMAIL = "Hi, Acme Corp needs the invoice for SignalDesk. Can you send it next Monday?"
SECRET_MARKER = "CONFIDENTIAL-MARKER-7431"
CLOCK = FixedClock(datetime(2026, 11, 6, 9, 0, tzinfo=SYDNEY_TZ))  # Friday in Sydney
ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


class StubGateway:
    """Records calls by operation name. Returns fixed drafts, or raises ``error``."""

    def __init__(self, *, error: LLMError | None = None) -> None:
        self.calls: list[str] = []
        self.error = error
        self.reply_tone: Tone | None = None
        self.reply_hints: list[str] | None = None

    def _maybe_raise(self) -> None:
        if self.error is not None:
            raise self.error

    async def classify(self, email_text: str, taxonomy: Any) -> ClassificationDraft:
        self.calls.append("classify")
        self._maybe_raise()
        scores = {label: (0.9 if index == 0 else 0.2) for index, label in enumerate(taxonomy)}
        return ClassificationDraft(scores=scores)

    async def extract_actions(self, email_text: str) -> list[ActionDraft]:
        self.calls.append("extract_actions")
        self._maybe_raise()
        return [_action_draft()]

    async def draft_reply(self, email_text: str, tone: Tone, hints: Any) -> str:
        self.calls.append("draft_reply")
        self._maybe_raise()
        self.reply_tone = tone
        self.reply_hints = list(hints)
        return "Hello, thanks for the update."

    async def extract_actions_and_reply(self, email_text: str, tone: Tone) -> ActionsAndReplyDraft:
        self.calls.append("extract_actions_and_reply")
        self._maybe_raise()
        return ActionsAndReplyDraft(actions=[_action_draft()], reply_text="Hello, the invoice is on its way.")


def _action_draft() -> ActionDraft:
    return ActionDraft(actor="Me", action="Send the invoice", when_text="next Monday", confidence=0.8)


def _client(gateway: StubGateway) -> TestClient:
    return TestClient(create_app(gateway=gateway, clock=CLOCK))


# ---- Request bodies --------------------------------------------------------

TAXONOMY = ["BILLING", "SCHEDULING", "BUG"]
CATALOG = [{"id": "ACC-001", "name": "Acme Corp", "type": "Account"}]

ANALYZE_BODY = {
    "emailText": EMAIL,
    "tone": "professional",
    "taxonomy": TAXONOMY,
    "entities": CATALOG,
}
CLASSIFY_BODY = {"emailText": EMAIL, "taxonomy": TAXONOMY}
NER_BODY = {"emailText": EMAIL, "entities": CATALOG}
ACTIONS_BODY = {"emailText": EMAIL}
REPLY_BODY = {"emailText": EMAIL, "tone": "empathetic", "hints": ["Confirm date", "Ask for agenda"]}

# Route, body and whether the route calls the gateway (used for error mapping).
GATEWAY_ROUTES = [
    ("/analyze", ANALYZE_BODY),
    ("/classify", CLASSIFY_BODY),
    ("/actions", ACTIONS_BODY),
    ("/reply/suggest", REPLY_BODY),
]

EXPECTED_ENTITY_START = EMAIL.index("Acme Corp")


# ---- Health ----------------------------------------------------------------


def test_healthz_is_ok() -> None:
    response = _client(StubGateway()).get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ---- Happy paths and JSON shapes ------------------------------------------


def test_analyze_returns_composite_shape_with_aliases() -> None:
    response = _client(StubGateway()).post("/analyze", json=ANALYZE_BODY)

    assert response.status_code == 200
    assert response.json() == {
        "classification": {
            "labels": ["BILLING"],
            "scores": {"BILLING": 0.9, "SCHEDULING": 0.2, "BUG": 0.2},
        },
        "entities": [
            {
                "match": "Acme Corp",
                "id": "ACC-001",
                "type": "Account",
                "start": EXPECTED_ENTITY_START,
                "end": EXPECTED_ENTITY_START + len("Acme Corp"),
            }
        ],
        "actions": [
            {"actor": "Me", "action": "Send the invoice", "when": "2026-11-09", "confidence": 0.8},
        ],
        "reply": {"tone": "professional", "text": "Hello, the invoice is on its way."},
    }


def test_classify_returns_labels_and_scores() -> None:
    response = _client(StubGateway()).post("/classify", json=CLASSIFY_BODY)

    assert response.status_code == 200
    assert response.json() == {
        "labels": ["BILLING"],
        "scores": {"BILLING": 0.9, "SCHEDULING": 0.2, "BUG": 0.2},
    }


def test_ner_returns_catalog_matches_with_aliases() -> None:
    response = _client(StubGateway()).post("/ner", json=NER_BODY)

    assert response.status_code == 200
    assert response.json() == [
        {
            "match": "Acme Corp",
            "id": "ACC-001",
            "type": "Account",
            "start": EXPECTED_ENTITY_START,
            "end": EXPECTED_ENTITY_START + len("Acme Corp"),
        }
    ]


def test_actions_returns_list_with_resolved_dates() -> None:
    response = _client(StubGateway()).post("/actions", json=ACTIONS_BODY)

    assert response.status_code == 200
    assert response.json() == [
        {"actor": "Me", "action": "Send the invoice", "when": "2026-11-09", "confidence": 0.8},
    ]


def test_reply_suggest_returns_text_only() -> None:
    response = _client(StubGateway()).post("/reply/suggest", json=REPLY_BODY)

    assert response.status_code == 200
    assert response.json() == {"text": "Hello, thanks for the update."}


# ---- Gateway call counts ---------------------------------------------------


def test_ner_makes_zero_gateway_calls() -> None:
    gateway = StubGateway()

    _client(gateway).post("/ner", json=NER_BODY)

    assert gateway.calls == []


def test_analyze_uses_the_two_call_path() -> None:
    gateway = StubGateway()

    _client(gateway).post("/analyze", json=ANALYZE_BODY)

    assert Counter(gateway.calls) == Counter({"classify": 1, "extract_actions_and_reply": 1})


def test_reply_suggest_forwards_tone_and_hints() -> None:
    gateway = StubGateway()

    _client(gateway).post("/reply/suggest", json=REPLY_BODY)

    assert gateway.calls == ["draft_reply"]
    assert gateway.reply_tone is Tone.EMPATHETIC
    assert gateway.reply_hints == ["Confirm date", "Ask for agenda"]


# ---- Generic 422 for rejected input ----------------------------------------

INVALID_BODIES: list[tuple[str, dict[str, Any]]] = [
    ("blank email", {**ANALYZE_BODY, "emailText": "   "}),
    ("missing email", {k: v for k, v in ANALYZE_BODY.items() if k != "emailText"}),
    ("extra field", {**ANALYZE_BODY, "unexpected": SECRET_MARKER}),
    ("bad tone", {**ANALYZE_BODY, "tone": "angry"}),
    ("duplicate taxonomy", {**ANALYZE_BODY, "taxonomy": ["BUG", "BUG"]}),
]


@pytest.mark.parametrize(("label", "body"), INVALID_BODIES, ids=[case[0] for case in INVALID_BODIES])
def test_invalid_analyze_request_returns_generic_422(label: str, body: dict[str, Any]) -> None:
    gateway = StubGateway()

    response = _client(gateway).post("/analyze", json=body)

    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "request_invalid"}}
    assert gateway.calls == []


def test_422_does_not_echo_rejected_input() -> None:
    # The email is valid, but the tone is not, so the email must not be echoed back.
    body = {**ANALYZE_BODY, "emailText": f"{SECRET_MARKER} please call", "tone": "angry"}

    response = _client(StubGateway()).post("/analyze", json=body)

    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "request_invalid"}}
    assert SECRET_MARKER not in response.text


def test_malformed_json_returns_generic_422() -> None:
    response = _client(StubGateway()).post(
        "/classify",
        content=f'{{"emailText": "{SECRET_MARKER}"',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "request_invalid"}}
    assert SECRET_MARKER not in response.text


def test_ner_rejects_invalid_catalog_with_generic_422() -> None:
    body = {"emailText": EMAIL, "entities": [{"id": "X", "name": "  padded  ", "type": "Account"}]}
    gateway = StubGateway()

    response = _client(gateway).post("/ner", json=body)

    assert response.status_code == 422
    assert response.json() == {"detail": {"code": "request_invalid"}}
    assert gateway.calls == []


# ---- LLM error mapping -----------------------------------------------------


@pytest.mark.parametrize(("path", "body"), GATEWAY_ROUTES)
def test_unavailable_llm_maps_to_503(path: str, body: dict[str, Any]) -> None:
    response = _client(StubGateway(error=LLMUnavailableError())).post(path, json=body)

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "llm_unavailable"}}


@pytest.mark.parametrize(("path", "body"), GATEWAY_ROUTES)
def test_invalid_llm_output_maps_to_502(path: str, body: dict[str, Any]) -> None:
    response = _client(StubGateway(error=LLMOutputInvalidError())).post(path, json=body)

    assert response.status_code == 502
    assert response.json() == {"detail": {"code": "llm_output_invalid"}}


def test_llm_error_response_never_includes_the_message() -> None:
    leaky = LLMUnavailableError(f"provider said {SECRET_MARKER}")

    response = _client(StubGateway(error=leaky)).post("/actions", json=ACTIONS_BODY)

    assert response.status_code == 503
    assert response.json() == {"detail": {"code": "llm_unavailable"}}
    assert SECRET_MARKER not in response.text


# ---- CORS ------------------------------------------------------------------


@pytest.mark.parametrize("origin", ALLOWED_ORIGINS)
def test_allowed_origin_preflight_succeeds(origin: str) -> None:
    response = _client(StubGateway()).options(
        "/analyze",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "POST" in response.headers["access-control-allow-methods"]
    assert "content-type" in response.headers["access-control-allow-headers"].lower()


def test_allowed_origin_gets_allow_origin_on_real_request() -> None:
    response = _client(StubGateway()).post(
        "/classify",
        json=CLASSIFY_BODY,
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_unapproved_origin_gets_no_allow_origin_header() -> None:
    client = _client(StubGateway())

    preflight = client.options(
        "/analyze",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    real = client.post("/classify", json=CLASSIFY_BODY, headers={"Origin": "https://evil.example"})

    assert "access-control-allow-origin" not in preflight.headers
    assert "access-control-allow-origin" not in real.headers
    assert "access-control-allow-credentials" not in real.headers


# ---- Health route still exposed alongside injected routes ------------------


def test_expected_paths_are_exposed_as_post_or_get() -> None:
    schema = create_app(gateway=StubGateway(), clock=CLOCK).openapi()

    assert set(schema["paths"]["/healthz"]) == {"get"}
    for path in ("/analyze", "/classify", "/ner", "/actions", "/reply/suggest"):
        assert set(schema["paths"][path]) == {"post"}
