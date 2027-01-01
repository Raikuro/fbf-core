"""Tests for calendar-month dataset builder helpers."""

from __future__ import annotations

from datetime import date

import pytest

from fbf.core.datasets._monthly import add_months, normalize_dd_mm_yyyy
from tests.support.ern.prescribed import next_month, validate_monthly_contiguity


def test_normalize_dd_mm_yyyy() -> None:
    assert normalize_dd_mm_yyyy("31-12-2020") == "2020-12-31"
    assert normalize_dd_mm_yyyy("2020-12-31") == "2020-12-31"


def test_next_month_preserves_ordinary_day() -> None:
    assert next_month(date(2023, 1, 15)) == date(2023, 2, 15)


def test_next_month_clamps_to_shorter_month_end() -> None:
    assert next_month(date(2023, 1, 31)) == date(2023, 2, 28)


def test_next_month_clamps_to_leap_year_february() -> None:
    assert next_month(date(2024, 1, 31)) == date(2024, 2, 29)


def test_next_month_preserves_leap_day_into_march() -> None:
    assert next_month(date(2024, 2, 29)) == date(2024, 3, 29)


def test_validate_accepts_consecutive_ordinary_months() -> None:
    validate_monthly_contiguity(
        [date(2023, 1, 15), date(2023, 2, 15), date(2023, 3, 15)],
        context="Test dataset",
    )


def test_validate_accepts_month_end_transitions() -> None:
    validate_monthly_contiguity(
        [date(2023, 1, 31), date(2023, 2, 28), date(2023, 3, 28)],
        context="Test dataset",
    )


def test_validate_accepts_leap_year_month_end_transitions() -> None:
    validate_monthly_contiguity(
        [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 29)],
        context="Test dataset",
    )


def test_validate_rejects_missing_month() -> None:
    with pytest.raises(ValueError, match=r"2023-01-31 -> 2023-03-31"):
        validate_monthly_contiguity(
            [date(2023, 1, 31), date(2023, 3, 31)],
            context="Test dataset",
        )


def test_validate_rejects_gap_spanning_multiple_months() -> None:
    with pytest.raises(ValueError, match=r"2023-01-15 -> 2023-04-15"):
        validate_monthly_contiguity(
            [date(2023, 1, 15), date(2023, 4, 15)],
            context="Test dataset",
        )


def test_validate_error_identifies_expected_next_date() -> None:
    with pytest.raises(ValueError, match=r"expected 2023-02-28"):
        validate_monthly_contiguity(
            [date(2023, 1, 31), date(2023, 3, 31)],
            context="Test dataset",
        )


def test_add_months_resets_day_and_handles_year_boundaries() -> None:
    assert add_months(date(2023, 12, 31), 1) == date(2024, 1, 1)
    assert add_months(date(2024, 1, 31), -1) == date(2023, 12, 1)
    assert add_months(date(2024, 1, 31), 13) == date(2025, 2, 1)
