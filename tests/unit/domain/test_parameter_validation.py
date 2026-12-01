"""Tests for shared decimal parameter validators."""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_non_negative_decimal_sequence,
    validate_unit_interval_decimal,
    validate_unit_interval_decimal_sequence,
)


@pytest.mark.parametrize(
    "value",
    [Decimal("0"), Decimal("0.04"), Decimal("1"), Decimal("6.0")],
)
def test_non_negative_accepts_finite_non_negative_values(value: Decimal) -> None:
    assert validate_non_negative_decimal(value, field="rate") == value


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-0.01"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("-sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_non_negative_rejects_invalid_values(value: Decimal) -> None:
    with pytest.raises(
        ValueError,
        match=r"rate must be non-negative and finite",
    ):
        validate_non_negative_decimal(value, field="rate")


def test_non_negative_rejects_non_decimal() -> None:
    with pytest.raises(TypeError, match="rate must be a Decimal"):
        validate_non_negative_decimal(0.04, field="rate")  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [Decimal("0"), Decimal("0.20"), Decimal("1")])
def test_unit_interval_accepts_inclusive_boundaries(value: Decimal) -> None:
    assert validate_unit_interval_decimal(value, field="threshold") == value


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-0.01"),
        Decimal("1.01"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("-sNaN"),
        Decimal("Infinity"),
    ],
)
def test_unit_interval_rejects_out_of_range_values(value: Decimal) -> None:
    with pytest.raises(
        ValueError,
        match=r"threshold must be a finite decimal within \[0, 1\]",
    ):
        validate_unit_interval_decimal(value, field="threshold")


def test_unit_interval_exclusive_upper_bound_rejects_one() -> None:
    with pytest.raises(
        ValueError,
        match=r"ltv must be a finite decimal within \[0, 1\)",
    ):
        validate_unit_interval_decimal(
            Decimal("1"), field="ltv", upper_inclusive=False
        )


def test_sequences_report_entry_index() -> None:
    with pytest.raises(
        ValueError,
        match=r"rates\[1\] must be non-negative and finite",
    ):
        validate_non_negative_decimal_sequence(
            (Decimal("0.01"), Decimal("-0.01")), field="rates"
        )


def test_unit_interval_sequences_report_entry_index() -> None:
    with pytest.raises(
        ValueError,
        match=r"thresholds\[1\] must be a finite decimal within \[0, 1\]",
    ):
        validate_unit_interval_decimal_sequence(
            (Decimal("0.20"), Decimal("1.01")), field="thresholds"
        )
