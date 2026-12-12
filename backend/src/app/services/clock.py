"""Clock abstraction for civil-date decisions in the Australia/Sydney zone.

Services receive a Clock instead of reading the current time directly, so
date normalization is deterministic in tests.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo

SYDNEY_TZ = ZoneInfo("Australia/Sydney")


class Clock(Protocol):
    def today(self) -> date:
        """Return the current civil date in Australia/Sydney."""
        ...


class SystemClock:
    """Reads the real current time."""

    def today(self) -> date:
        return datetime.now(SYDNEY_TZ).date()


class FixedClock:
    """Returns the civil date of a fixed, timezone-aware instant."""

    def __init__(self, instant: datetime) -> None:
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("FixedClock requires a timezone-aware datetime")
        self._instant = instant

    def today(self) -> date:
        return self._instant.astimezone(SYDNEY_TZ).date()
