"""Shared PromptFoo provider logic: run one LLM-driven operation, return JSON.

Output is a JSON string of structured fields only. Errors are reduced to a
generic code or exception type, so no email or model text reaches the report.
"""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from src.app.models import Tone  # noqa: E402
from src.app.services.llm.gateway import LLMError, LLMGateway  # noqa: E402

OPERATIONS = ("classify", "actions", "reply", "combined")


def _json_list(variables: dict[str, Any], key: str) -> list[str]:
    # List-valued vars are JSON strings: PromptFoo expands real arrays into separate test cases.
    raw = variables.get(key, "[]")
    decoded = json.loads(raw) if isinstance(raw, str) else raw
    return [str(item) for item in decoded]


async def _run(gateway: LLMGateway, operation: str, variables: dict[str, Any]) -> dict[str, Any]:
    email_text = str(variables["email_text"])
    tone = Tone(str(variables.get("tone", "professional")))
    hints = _json_list(variables, "hints_json")

    if operation == "classify":
        draft = await gateway.classify(email_text, _json_list(variables, "taxonomy_json"))
        return {"scores": draft.scores}
    if operation == "actions":
        actions = await gateway.extract_actions(email_text)
        return {"actions": [asdict(action) for action in actions]}
    if operation == "reply":
        return {"reply_text": await gateway.draft_reply(email_text, tone, hints)}
    if operation == "combined":
        combined = await gateway.extract_actions_and_reply(email_text, tone)
        return {"actions": [asdict(action) for action in combined.actions], "reply_text": combined.reply_text}
    raise ValueError("unknown operation")


def call_provider(gateway_factory: Any, context: dict[str, Any] | None) -> dict[str, Any]:
    variables = (context or {}).get("vars") or {}
    operation = str(variables.get("operation", ""))
    if operation not in OPERATIONS:
        return {"error": "unknown operation"}
    try:
        gateway = gateway_factory()
        result = asyncio.run(_run(gateway, operation, variables))
    except LLMError as exc:
        return {"error": f"LLM gateway error: {exc.code}"}
    except Exception as exc:  # noqa: BLE001 - report the type only, never the message
        return {"error": f"provider error: {type(exc).__name__}"}
    return {"output": json.dumps(result, sort_keys=True)}
