"""Calendar-month helpers for monthly dataset builders.

The generic ``Dataset`` model deliberately does not validate calendar spacing.
Builders that promise monthly snapshots use these helpers to enforce one
calendar month between consecutive observations.
"""

from __future__ import annotations

from datetime import date


def add_months(value: date, months: int) -> date:
    """Return the first day of the month offset from *value*."""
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
