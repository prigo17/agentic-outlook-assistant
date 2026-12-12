"""Deterministic normalization of action time phrases to civil dates.

The LLM only extracts a raw phrase (``when_text``); this module turns the
phrase into a ``date`` or ``None``. Nothing here reads the system clock: the
caller supplies ``today``, typically from an injected ``Clock``.

Supported forms (case-insensitive, surrounding whitespace and trailing
sentence punctuation ignored):

- ``YYYY-MM-DD`` (a valid calendar date)
- ``today``, ``tomorrow``
- ``next <weekday>``: first occurrence strictly after ``today``
- ``next week``: Monday of the following Monday-start week
- ``in N days``: N from 1 through 90

Anything else, including ambiguous or impossible values, returns ``None``.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

MAX_RELATIVE_DAYS = 90

_WEEKDAYS: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}

_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_IN_N_DAYS = re.compile(r"in ([1-9][0-9]?) days", re.ASCII)
_TRAILING_PUNCTUATION = ".!?"


def _canonical(raw: str) -> str:
    """Lowercase, collapse internal whitespace, drop trailing sentence punctuation."""
    text = " ".join(raw.split()).casefold()
    return text.rstrip(_TRAILING_PUNCTUATION).rstrip()


def normalize_when(raw: str | None, today: date) -> date | None:
    """Return the civil date a time phrase refers to, or ``None`` if unknown.

    ``today`` is the current civil date in the caller's zone (Australia/Sydney
    for the service). Unsupported, ambiguous or impossible input yields ``None``.
    """
    if not isinstance(raw, str):
        return None

    text = _canonical(raw)
    if not text:
        return None

    try:
        return _resolve(text, today)
    except OverflowError:
        # Relative offset falls outside the representable date range.
        return None


def _resolve(text: str, today: date) -> date | None:
    """Resolve an already-canonicalized phrase. Raises OverflowError past date.max."""

    if _ISO_DATE.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None

    if text == "today":
        return today
    if text == "tomorrow":
        return today + timedelta(days=1)

    if text == "next week":
        return today + timedelta(days=7 - today.weekday())

    if text.startswith("next "):
        weekday = _WEEKDAYS.get(text[len("next ") :])
        if weekday is None:
            return None
        delta = (weekday - today.weekday()) % 7
        if delta == 0:
            delta = 7
        return today + timedelta(days=delta)

    match = _IN_N_DAYS.fullmatch(text)
    if match is not None:
        count = int(match.group(1))
        if 1 <= count <= MAX_RELATIVE_DAYS:
            return today + timedelta(days=count)
        return None

    return None
