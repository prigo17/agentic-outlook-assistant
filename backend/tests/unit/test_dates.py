"""Tests for deterministic time-phrase normalization."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from src.app.services.clock import FixedClock
from src.app.services.dates import MAX_RELATIVE_DAYS, normalize_when

# Friday 2026-11-06 in Sydney.
FRI = date(2026, 11, 6)
# Monday 2026-11-09 and Sunday 2026-11-08, for week-boundary cases.
MON = date(2026, 11, 9)
SUN = date(2026, 11, 8)


# ---- ISO dates --------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-11-20", date(2026, 11, 20)),
        ("2028-02-29", date(2028, 2, 29)),  # leap day in a leap year
        ("2026-01-01", date(2026, 1, 1)),
        ("2026-12-31", date(2026, 12, 31)),
        ("  2026-11-20  ", date(2026, 11, 20)),
        ("2026-11-20.", date(2026, 11, 20)),
    ],
)
def test_iso_dates_are_accepted(raw: str, expected: date) -> None:
    assert normalize_when(raw, FRI) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "2026-02-29",  # not a leap year
        "2026-13-01",  # month out of range
        "2026-00-10",
        "2026-04-31",  # 30-day month
        "2026-11-00",
        "0000-01-01",  # below date.min
        "2026-1-5",  # not zero-padded
        "20261105",
        "2026/11/05",
        "11-05-2026",
        "2026-11-05T10:00",
    ],
)
def test_impossible_or_non_iso_dates_return_none(raw: str) -> None:
    assert normalize_when(raw, FRI) is None


# ---- Today and tomorrow -----------------------------------------------------


def test_today_returns_the_injected_date() -> None:
    assert normalize_when("today", FRI) == FRI


def test_tomorrow_is_one_day_after_today() -> None:
    assert normalize_when("tomorrow", FRI) == date(2026, 11, 7)


def test_tomorrow_crosses_month_and_year_boundaries() -> None:
    assert normalize_when("tomorrow", date(2026, 12, 31)) == date(2027, 1, 1)
    assert normalize_when("tomorrow", date(2028, 2, 28)) == date(2028, 2, 29)
    assert normalize_when("tomorrow", date(2027, 2, 28)) == date(2027, 3, 1)


# ---- Next weekday -----------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("next monday", date(2026, 11, 9)),
        ("next tuesday", date(2026, 11, 10)),
        ("next wednesday", date(2026, 11, 11)),
        ("next thursday", date(2026, 11, 12)),
        ("next friday", date(2026, 11, 13)),  # today is Friday: strictly after
        ("next saturday", date(2026, 11, 7)),
        ("next sunday", date(2026, 11, 8)),
    ],
)
def test_next_weekday_is_first_occurrence_strictly_after_today(raw: str, expected: date) -> None:
    assert normalize_when(raw, FRI) == expected


def test_next_weekday_on_same_weekday_skips_a_full_week() -> None:
    assert normalize_when("next monday", MON) == date(2026, 11, 16)


def test_next_weekday_wraps_across_year_end() -> None:
    # Thursday 31 Dec 2026 -> next Monday is 4 Jan 2027.
    assert normalize_when("next monday", date(2026, 12, 31)) == date(2027, 1, 4)


# ---- Next week --------------------------------------------------------------


def test_next_week_from_friday_is_following_monday() -> None:
    assert normalize_when("next week", FRI) == date(2026, 11, 9)


def test_next_week_from_monday_is_the_monday_seven_days_later() -> None:
    assert normalize_when("next week", MON) == date(2026, 11, 16)


def test_next_week_from_sunday_is_the_following_day() -> None:
    # Sunday ends the Monday-start week; the next week starts tomorrow.
    assert normalize_when("next week", SUN) == date(2026, 11, 9)


def test_next_week_crosses_year_end() -> None:
    assert normalize_when("next week", date(2026, 12, 31)) == date(2027, 1, 4)


# ---- In N days --------------------------------------------------------------


@pytest.mark.parametrize("count", [1, 2, 7, 30, 89, 90])
def test_in_n_days_accepts_one_through_ninety(count: int) -> None:
    assert normalize_when(f"in {count} days", FRI) == date.fromordinal(FRI.toordinal() + count)


def test_in_n_days_boundary_ninety_is_last_supported_offset() -> None:
    assert MAX_RELATIVE_DAYS == 90
    assert normalize_when("in 90 days", FRI) == date(2027, 2, 4)


@pytest.mark.parametrize("raw", ["in 0 days", "in 91 days", "in 100 days", "in 999 days"])
def test_in_n_days_outside_range_returns_none(raw: str) -> None:
    assert normalize_when(raw, FRI) is None


@pytest.mark.parametrize("raw", ["in 05 days", "in -3 days", "in 3.5 days", "in +3 days", "in three days"])
def test_in_n_days_rejects_malformed_counts(raw: str) -> None:
    assert normalize_when(raw, FRI) is None


def test_in_n_days_crosses_leap_day() -> None:
    assert normalize_when("in 1 days", date(2028, 2, 28)) == date(2028, 2, 29)


# ---- Matching rules ---------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("TODAY", date(2026, 11, 6)),
        ("Today", date(2026, 11, 6)),
        ("  today  ", date(2026, 11, 6)),
        ("today.", date(2026, 11, 6)),
        ("today!", date(2026, 11, 6)),
        ("today?", date(2026, 11, 6)),
        ("Tomorrow", date(2026, 11, 7)),
        ("NEXT FRIDAY", date(2026, 11, 13)),
        ("Next  Week", date(2026, 11, 9)),
        ("In 3 Days.", date(2026, 11, 9)),
    ],
)
def test_matching_is_case_insensitive_and_ignores_edge_noise(raw: str, expected: date) -> None:
    assert normalize_when(raw, FRI) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "later",
        "soon",
        "next month",
        "next year",
        "next fortnight",
        "next funday",
        "this friday",
        "on friday",
        "end of week",
        "day after tomorrow",
        "yesterday",
        "last friday",
        "in a week",
        "in 1 day",  # singular is not in the supported form
        "todays",
        "tomorrow morning",
        "next week please",
        "2026-11-20 10:00",
        "Nov 20",
        "20 November",
        "",
        "   ",
        ".",
    ],
)
def test_unsupported_or_ambiguous_phrases_return_none(raw: str) -> None:
    assert normalize_when(raw, FRI) is None


@pytest.mark.parametrize("raw", [None, 20261120, 1.5, date(2026, 11, 20), b"today", ["today"]])
def test_non_string_input_returns_none(raw: object) -> None:
    assert normalize_when(raw, FRI) is None  # type: ignore[arg-type]


# ---- Clock injection --------------------------------------------------------


def test_module_does_not_read_the_system_clock() -> None:
    import inspect

    import src.app.services.dates as dates_module

    source = inspect.getsource(dates_module)
    assert "now(" not in source
    assert "today()" not in source
    assert "import datetime" not in source


def test_fixed_clock_sydney_boundary_drives_relative_dates() -> None:
    # 14:00 UTC on 6 Nov is 01:00 on 7 Nov in Sydney (AEDT, UTC+11).
    clock = FixedClock(datetime(2026, 11, 6, 14, 0, tzinfo=UTC))
    today = clock.today()
    assert today == date(2026, 11, 7)
    assert normalize_when("today", today) == date(2026, 11, 7)
    assert normalize_when("tomorrow", today) == date(2026, 11, 8)
    assert normalize_when("next friday", today) == date(2026, 11, 13)


def test_fixed_clock_before_sydney_midnight_keeps_previous_day() -> None:
    clock = FixedClock(datetime(2026, 11, 6, 12, 59, tzinfo=UTC))  # 23:59 Sydney, 6 Nov
    assert clock.today() == date(2026, 11, 6)
    assert normalize_when("tomorrow", clock.today()) == date(2026, 11, 7)
