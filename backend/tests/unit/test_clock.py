"""Tests for the Clock protocol implementations and Sydney civil-date conversion."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from src.app.services.clock import SYDNEY_TZ, Clock, FixedClock, SystemClock


def test_fixed_clock_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2026, 3, 2, 9, 0))


def test_fixed_clock_rejects_naive_datetime_with_zero_time() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2026, 3, 2))


def test_fixed_clock_accepts_aware_datetime() -> None:
    clock = FixedClock(datetime(2026, 3, 2, 9, 0, tzinfo=SYDNEY_TZ))

    assert clock.today() == date(2026, 3, 2)


def test_fixed_clock_converts_utc_instant_to_next_sydney_day() -> None:
    # 14:00 UTC on 1 March is 01:00 on 2 March in Sydney (AEDT, UTC+11).
    clock = FixedClock(datetime(2026, 3, 1, 14, 0, tzinfo=UTC))

    assert clock.today() == date(2026, 3, 2)


def test_fixed_clock_uses_sydney_date_at_midnight_boundary() -> None:
    # 14:00 UTC on 30 June is exactly midnight on 1 July in Sydney (AEST, UTC+10).
    clock = FixedClock(datetime(2026, 6, 30, 14, 0, tzinfo=UTC))

    assert clock.today() == date(2026, 7, 1)


def test_fixed_clock_converts_non_utc_offset_to_sydney_date() -> None:
    # 23:30 on 1 March at UTC-5 is 15:30 on 2 March in Sydney.
    clock = FixedClock(datetime(2026, 3, 1, 23, 30, tzinfo=timezone(timedelta(hours=-5))))

    assert clock.today() == date(2026, 3, 2)


def test_fixed_clock_keeps_previous_day_when_sydney_is_still_behind() -> None:
    # 12:00 UTC on 1 March is 23:00 on 1 March in Sydney.
    clock = FixedClock(datetime(2026, 3, 1, 12, 0, tzinfo=UTC))

    assert clock.today() == date(2026, 3, 1)


def test_system_clock_returns_current_sydney_date_within_bounds() -> None:
    # Bounds bracket the call so a midnight rollover during the test cannot flake it.
    before = datetime.now(SYDNEY_TZ).date()
    result = SystemClock().today()
    after = datetime.now(SYDNEY_TZ).date()

    assert isinstance(result, date)
    assert before <= result <= after


def test_fixed_and_system_clocks_satisfy_clock_protocol() -> None:
    clocks: list[Clock] = [SystemClock(), FixedClock(datetime(2026, 1, 1, tzinfo=UTC))]

    for clock in clocks:
        assert isinstance(clock.today(), date)
