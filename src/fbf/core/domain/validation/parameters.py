"""Shared validators for decimal financial parameters."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

_ZERO = Decimal("0")
_ONE = Decimal("1")
_MINUS_ONE = Decimal("-1")


def _require_decimal(value: Decimal, *, field: str) -> None:
    if not isinstance(value, Decimal):
        raise TypeError(f"{field} must be a Decimal, got {type(value).__name__}")


def validate_non_negative_decimal(value: Decimal, *, field: str) -> Decimal:
    """Return *value* when it is a finite, non-negative ``Decimal``."""
    _require_decimal(value, field=field)
    if not value.is_finite() or value < _ZERO:
        raise ValueError(f"{field} must be non-negative and finite, got {value}")
    return value


def validate_decimal_greater_than_minus_one(
    value: Decimal, *, field: str
) -> Decimal:
    """Return *value* when it is finite and greater than ``-1``."""
    _require_decimal(value, field=field)
    if not value.is_finite() or value <= _MINUS_ONE:
        raise ValueError(
            f"{field} must be finite and greater than -1, got {value}"
        )
    return value


def validate_unit_interval_decimal(
    value: Decimal,
    *,
    field: str,
    upper_inclusive: bool = True,
) -> Decimal:
    """Return *value* when it is finite and within ``[0, 1]`` or ``[0, 1)``."""
    _require_decimal(value, field=field)
    interval = "[0, 1]" if upper_inclusive else "[0, 1)"
    if not value.is_finite():
        raise ValueError(
            f"{field} must be a finite decimal within {interval}, got {value}"
        )
    upper_violation = value > _ONE if upper_inclusive else value >= _ONE
    if value < _ZERO or upper_violation:
        raise ValueError(
            f"{field} must be a finite decimal within {interval}, got {value}"
        )
    return value


def validate_non_negative_decimal_sequence(
    values: Iterable[Decimal],
    *,
    field: str,
) -> None:
    """Validate every entry with :func:`validate_non_negative_decimal`."""
    for index, value in enumerate(values):
        validate_non_negative_decimal(value, field=f"{field}[{index}]")


def validate_decimal_greater_than_minus_one_sequence(
    values: Iterable[Decimal],
    *,
    field: str,
) -> None:
    """Validate every entry with :func:`validate_decimal_greater_than_minus_one`."""
    for index, value in enumerate(values):
        validate_decimal_greater_than_minus_one(value, field=f"{field}[{index}]")


def validate_unit_interval_decimal_sequence(
    values: Iterable[Decimal],
    *,
    field: str,
) -> None:
    """Validate every entry with :func:`validate_unit_interval_decimal`."""
    for index, value in enumerate(values):
        validate_unit_interval_decimal(value, field=f"{field}[{index}]")
