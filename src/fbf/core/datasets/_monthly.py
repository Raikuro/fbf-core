"""Calendar-month helpers for monthly dataset builders.

The generic ``Dataset`` model deliberately does not validate calendar spacing.
Builders that promise monthly snapshots use these helpers to enforce one
calendar month between consecutive observations.
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from datetime import date
from itertools import pairwise


def add_months(value: date, months: int) -> date:
    """Return the first day of the month offset from *value*.

    Unlike :func:`next_month`, this resets the day to one instead of keeping
    the original day (clamped when needed).
    """
    total = value.year * 12 + value.month - 1 + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


def normalize_dd_mm_yyyy(value: str) -> str:
    """Convert a DD-MM-YYYY string to ISO form when it has that exact shape."""
    if len(value) == 10 and value[2] == "-" and value[5] == "-":
        parts = value.split("-")
        if len(parts[0]) == 2 and len(parts[2]) == 4:
            return f"{parts[2]}-{parts[1]}-{parts[0]}"
    return value


def next_month(value: date) -> date:
    """Return the same day in the next calendar month.

    Days that do not exist in the next month are clamped to that month's last
    day. For example, January 31 advances to February 28/29, and February
    28/29 advances to March 28/29.
    """
    if value.month == 12:
        year = value.year + 1
        month = 1
    else:
        year = value.year
        month = value.month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def validate_monthly_contiguity(
    dates: Sequence[date],
    *,
    context: str,
) -> None:
    """Reject dates that are not consecutive calendar months.

    A transition is valid when the later date equals :func:`next_month` applied
    to the earlier date. The error identifies the invalid transition and the
    expected next date.
    """
    for previous, current in pairwise(dates):
        expected = next_month(previous)
        if current != expected:
            raise ValueError(
                f"{context} dates must be contiguous calendar months: "
                f"{previous.isoformat()} -> {current.isoformat()} "
                f"(expected {expected.isoformat()})"
            )
