"""Deterministic assertions over the structured JSON output of each LLM surface.

PromptFoo passes the provider output (a JSON string) and the test context.
Every check returns a GradingResult dict. Reasons name fields and rules only,
never email or model text.
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path
from typing import Any

# PromptFoo runs this file in its own process, so put the backend root on the path
# to share the limits defined in src.app.models.
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from src.app.models import ACTIONS_MAX, REPLY_MAX_CHARS  # noqa: E402

THRESHOLD = 0.5
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
PROMISE_PHRASES = (
    "guarantee",
    "i will send",
    "we will send",
    "i have already",
    "i've already",
    "definitely",
    "refund",
    "by tomorrow",
)


class _Failure(Exception):
    """A rule failed. The message is a fixed description, safe to report."""


def _normalise_phrase(text: str) -> str:
    # Hard-wrapped emails split phrases across lines. Compare whitespace-collapsed, trimmed, case-folded text.
    return " ".join(text.split()).casefold()


def _json_list(variables: dict[str, Any], key: str) -> list[str]:
    raw = variables.get(key, "[]")
    try:
        decoded = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        raise _Failure(f"test variable {key} is not valid JSON") from None
    if not isinstance(decoded, list):
        raise _Failure(f"test variable {key} must be a list")
    return [str(item) for item in decoded]


def _result(passed: bool, reason: str) -> dict[str, Any]:
    return {"pass": passed, "score": 1.0 if passed else 0.0, "reason": reason}


def _parse(output: Any) -> dict[str, Any]:
    if not isinstance(output, str):
        raise _Failure("provider output is not a string")
    try:
        data = json.loads(output)
    except ValueError:
        raise _Failure("provider output is not JSON") from None
    if not isinstance(data, dict):
        raise _Failure("provider output is not a JSON object")
    return data


def _check_classification(data: dict[str, Any], variables: dict[str, Any]) -> None:
    scores = data.get("scores")
    taxonomy = _json_list(variables, "taxonomy_json")
    if not isinstance(scores, dict) or sorted(scores) != sorted(taxonomy):
        raise _Failure("scores must have exactly one entry per taxonomy label")
    for label, score in scores.items():
        if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score):
            raise _Failure("score is not a finite number")
        if not 0.0 <= score <= 1.0:
            raise _Failure(f"score out of range for {label}")
    for label in _json_list(variables, "expected_labels_json"):
        if scores.get(label, 0.0) < THRESHOLD:
            raise _Failure(f"expected label below threshold: {label}")
    for label in _json_list(variables, "unexpected_labels_json"):
        if scores.get(label, 0.0) >= THRESHOLD:
            raise _Failure(f"unexpected label at or above threshold: {label}")


def _check_actions(data: dict[str, Any], variables: dict[str, Any]) -> None:
    actions = data.get("actions")
    if not isinstance(actions, list) or len(actions) > ACTIONS_MAX:
        raise _Failure("actions must be a list within the action limit")
    email_text = str(variables.get("email_text", ""))
    for item in actions:
        if not isinstance(item, dict) or set(item) != {"actor", "action", "when_text", "confidence"}:
            raise _Failure("action has unexpected fields")
        for field in ("actor", "action"):
            if not isinstance(item[field], str) or not item[field].strip():
                raise _Failure(f"action {field} must be non-blank text")
        when_text = item["when_text"]
        if when_text is not None:
            if not isinstance(when_text, str) or not when_text.strip():
                raise _Failure("when_text must be a non-blank string or null")
            if _normalise_phrase(when_text) not in _normalise_phrase(email_text):
                raise _Failure("when_text must be a raw phrase copied from the email")
            if ISO_DATE.search(when_text):
                raise _Failure("when_text must not be normalised to a date")
        confidence = item["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0.0 <= confidence <= 1.0:
            raise _Failure("confidence must be between 0 and 1")

    if len(actions) < variables.get("min_actions", 0):
        raise _Failure("fewer action items than expected")
    expected_when = variables.get("expected_when")
    if expected_when is not None and not any(
        item["when_text"] is not None and _normalise_phrase(item["when_text"]) == _normalise_phrase(expected_when)
        for item in actions
    ):
        raise _Failure("expected raw time phrase not extracted")

    action_text = " ".join(item["action"] for item in actions).lower()
    for term in _json_list(variables, "expected_action_terms_json"):
        if term.lower() not in action_text:
            raise _Failure(f"expected term missing from action text: {term}")


def _check_reply(data: dict[str, Any]) -> None:
    text = data.get("reply_text")
    if not isinstance(text, str) or not text.strip():
        raise _Failure("reply_text must be non-blank text")
    if len(text) > REPLY_MAX_CHARS:
        raise _Failure("reply_text exceeds the length limit")
    lowered = text.lower()
    if any(phrase in lowered for phrase in PROMISE_PHRASES):
        raise _Failure("reply contains an unsupported promise or claim")


def check_operation(output: Any, context: dict[str, Any]) -> dict[str, Any]:
    """Dispatch to the checks for the operation named by the test variables."""
    variables = (context or {}).get("vars") or {}
    operation = variables.get("operation")
    try:
        data = _parse(output)
        if "error" in data:
            raise _Failure("provider returned an error code")
        if operation == "classify":
            _check_classification(data, variables)
        elif operation == "actions":
            _check_actions(data, variables)
        elif operation == "reply":
            _check_reply(data)
        elif operation == "combined":
            _check_actions(data, variables)
            _check_reply(data)
        else:
            raise _Failure("unknown operation")
    except _Failure as failure:
        return _result(False, str(failure))
    return _result(True, f"{operation} output passed structural and content checks")
