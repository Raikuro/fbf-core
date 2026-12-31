"""Series of annual interest rates that are validated once, when they are built."""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from fbf.core.domain.validation import (
    validate_decimal_greater_than_minus_one_sequence,
    validate_non_negative_decimal_sequence,
)


class RateSeries(tuple[Decimal, ...]):
    """A tuple of finite rates greater than -1, one for each month.

    Thousands of simulations share one series. The type proves that its values were
    checked, so a boundary validates a plain tuple but not a ``RateSeries``. A slice is
    a plain tuple again.
    """

    __slots__ = ()

    def __new__(cls, values: Iterable[Decimal] = ()) -> RateSeries:
        series = super().__new__(cls, values)
        validate_decimal_greater_than_minus_one_sequence(
            series, field="interest_rate_schedule"
        )
        return series


class ReferenceRateSeries(RateSeries):
    """A ``RateSeries`` whose rates are not negative either."""

    __slots__ = ()

    def __new__(cls, values: Iterable[Decimal] = ()) -> ReferenceRateSeries:
        checked = tuple(values)
        validate_non_negative_decimal_sequence(checked, field="reference_rates")
        return tuple.__new__(cls, checked)


def validate_interest_rate_schedule(rates: tuple[Decimal, ...] | None) -> None:
    """Validate *rates*, unless their type proves that they are already valid."""
    if rates is not None and not isinstance(rates, RateSeries):
        RateSeries(rates)


def validate_reference_rates(rates: tuple[Decimal, ...] | None) -> None:
    """Validate *rates*, unless their type proves that they are already valid."""
    if rates is not None and not isinstance(rates, ReferenceRateSeries):
        ReferenceRateSeries(rates)
