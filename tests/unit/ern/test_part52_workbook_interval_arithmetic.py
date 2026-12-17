"""Unit tests for the Part 52 outward-rounded interval arithmetic."""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_UP, Decimal, localcontext
from fractions import Fraction

import pytest

from tests.support.ern import part52_workbook_interval as interval_arithmetic
from tests.support.ern.part52_workbook_interval import (
    ROOT_MAX_ITERATIONS,
    ROOT_TOLERANCE,
    DecimalInterval,
    IntervalDivisionByZeroError,
    monthly_rate_interval,
    twelfth_root_interval,
)

_ONE = Decimal("1")


def _ratio(value: Decimal) -> Fraction:
    numerator, denominator = value.as_integer_ratio()
    return Fraction(numerator, denominator)


def _assert_contains_exact(interval: DecimalInterval, expected: Fraction) -> None:
    assert _ratio(interval.lower) <= expected <= _ratio(interval.upper)


def _product_bounds(
    left: DecimalInterval,
    right: DecimalInterval,
) -> tuple[Fraction, Fraction]:
    products = [
        _ratio(a) * _ratio(b)
        for a in (left.lower, left.upper)
        for b in (right.lower, right.upper)
    ]
    return min(products), max(products)


def _quotient_bounds(
    left: DecimalInterval,
    right: DecimalInterval,
) -> tuple[Fraction, Fraction]:
    quotients = [
        _ratio(a) / _ratio(b)
        for a in (left.lower, left.upper)
        for b in (right.lower, right.upper)
    ]
    return min(quotients), max(quotients)


def test_interval_validation_and_point_construction() -> None:
    interval = DecimalInterval.point(Decimal("1.5"))
    assert interval.lower == interval.upper == Decimal("1.5")
    assert interval.contains(Decimal("1.5"))
    assert not interval.contains(Decimal("1.5001"))
    assert interval.width == Decimal("0")

    with pytest.raises(ValueError, match="exceeds upper endpoint"):
        DecimalInterval(Decimal("2"), Decimal("1"))

    for non_finite in (
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ):
        with pytest.raises(ValueError, match="finite"):
            DecimalInterval.point(non_finite)


def test_addition_uses_outward_rounding() -> None:
    left = DecimalInterval(
        Decimal("1.234567890123456789012345678901"),
        Decimal("2.345678901234567890123456789012"),
    )
    right = DecimalInterval(
        Decimal("3.456789012345678901234567890123"),
        Decimal("4.567890123456789012345678901234"),
    )

    result = left + right
    exact_lower = _ratio(left.lower) + _ratio(right.lower)
    exact_upper = _ratio(left.upper) + _ratio(right.upper)

    assert _ratio(result.lower) <= exact_lower
    assert _ratio(result.upper) >= exact_upper
    assert _ratio(result.lower) < exact_lower
    assert _ratio(result.upper) > exact_upper


def test_subtraction_uses_outward_rounding() -> None:
    left = DecimalInterval(
        Decimal("-1.234567890123456789012345678901"),
        Decimal("2.345678901234567890123456789012"),
    )
    right = DecimalInterval(
        Decimal("0.345678901234567890123456789012"),
        Decimal("4.567890123456789012345678901234"),
    )

    result = left - right
    exact_lower = _ratio(left.lower) - _ratio(right.upper)
    exact_upper = _ratio(left.upper) - _ratio(right.lower)

    assert _ratio(result.lower) <= exact_lower
    assert _ratio(result.upper) >= exact_upper


def test_multiplication_handles_mixed_signs_and_rounds_outward() -> None:
    cases = (
        (
            DecimalInterval(Decimal("-2"), Decimal("3")),
            DecimalInterval(Decimal("4"), Decimal("5")),
        ),
        (
            DecimalInterval(Decimal("-2"), Decimal("3")),
            DecimalInterval(Decimal("-5"), Decimal("-4")),
        ),
        (
            DecimalInterval(Decimal("-2"), Decimal("3")),
            DecimalInterval(Decimal("-4"), Decimal("5")),
        ),
    )

    for left, right in cases:
        result = left * right
        exact_lower, exact_upper = _product_bounds(left, right)
        assert _ratio(result.lower) <= exact_lower
        assert _ratio(result.upper) >= exact_upper


def test_division_handles_positive_and_negative_denominators() -> None:
    numerator = DecimalInterval(Decimal("-1.2"), Decimal("2.3"))
    for denominator in (
        DecimalInterval(Decimal("0.3"), Decimal("0.7")),
        DecimalInterval(Decimal("-0.7"), Decimal("-0.3")),
    ):
        result = numerator / denominator
        exact_lower, exact_upper = _quotient_bounds(numerator, denominator)
        assert _ratio(result.lower) <= exact_lower
        assert _ratio(result.upper) >= exact_upper


@pytest.mark.parametrize(
    "denominator",
    (
        DecimalInterval(Decimal("0"), Decimal("0")),
        DecimalInterval(Decimal("-1"), Decimal("1")),
        DecimalInterval(Decimal("0"), Decimal("1")),
        DecimalInterval(Decimal("-1"), Decimal("0")),
    ),
)
def test_division_by_interval_containing_zero_raises(denominator: DecimalInterval) -> None:
    with pytest.raises(IntervalDivisionByZeroError, match="contains zero"):
        DecimalInterval.point(_ONE) / denominator


def test_near_zero_denominator_produces_a_sound_finite_enclosure() -> None:
    numerator = DecimalInterval(Decimal("1e-30"), Decimal("2e-30"))
    denominator = DecimalInterval(Decimal("1e-30"), Decimal("2e-30"))

    result = numerator / denominator

    assert result.lower <= Decimal("0.5") <= result.upper
    assert result.lower <= Decimal("2") <= result.upper
    assert result.lower <= Decimal("1") <= result.upper


def test_min_max_and_hull() -> None:
    left = DecimalInterval(Decimal("-2"), Decimal("3"))
    right = DecimalInterval(Decimal("0"), Decimal("1"))

    minimum = left.min(right)
    maximum = left.max(right)

    assert minimum.lower == Decimal("-2")
    assert minimum.upper == Decimal("1")
    assert maximum.lower == Decimal("0")
    assert maximum.upper == Decimal("3")
    assert left.hull(right) == DecimalInterval(Decimal("-2"), Decimal("3"))


def test_integer_powers_enforce_bounds() -> None:
    crossing = DecimalInterval(Decimal("-2"), Decimal("3"))

    assert crossing.pow_int(2) == DecimalInterval(Decimal("0"), Decimal("9"))
    assert crossing.pow_int(3) == DecimalInterval(Decimal("-8"), Decimal("27"))
    assert crossing**2 == crossing.pow_int(2)
    assert DecimalInterval(Decimal("-3"), Decimal("-2")).pow_int(2) == DecimalInterval(
        Decimal("4"),
        Decimal("9"),
    )
    assert DecimalInterval(Decimal("-3"), Decimal("-2")).pow_int(3) == DecimalInterval(
        Decimal("-27"),
        Decimal("-8"),
    )
    assert DecimalInterval.point(Decimal("0")).pow_int(0) == DecimalInterval.point(_ONE)


def test_negative_integer_powers_and_zero_base_are_handled() -> None:
    reciprocal = DecimalInterval(Decimal("2"), Decimal("4")).pow_int(-2)
    assert reciprocal.lower <= Decimal("0.0625") <= reciprocal.upper
    assert reciprocal.lower <= Decimal("0.25") <= reciprocal.upper

    negative = DecimalInterval(Decimal("-2"), Decimal("-1")).pow_int(-1)
    assert negative.lower <= Decimal("-1") <= negative.upper
    assert negative.lower <= Decimal("-0.5") <= negative.upper

    with pytest.raises(IntervalDivisionByZeroError, match="contains zero"):
        DecimalInterval(Decimal("-1"), Decimal("1")).pow_int(-1)


def test_negative_high_precision_interval_powers_are_sound() -> None:
    interval = DecimalInterval(
        Decimal("-2.0000000000000000000000000001"),
        Decimal("-1.9999999999999999999999999999"),
    )
    lower = _ratio(interval.lower)
    upper = _ratio(interval.upper)
    midpoint = (lower + upper) / 2

    for exponent in (1, 2, 3, -1, -2, -3):
        result = interval.pow_int(exponent)
        exact_endpoints = (lower**exponent, upper**exponent)
        exact_midpoint = midpoint**exponent

        assert _ratio(result.lower) <= min(exact_endpoints)
        assert _ratio(result.upper) >= max(exact_endpoints)
        assert _ratio(result.lower) <= exact_midpoint <= _ratio(result.upper)


def test_high_precision_negative_point_powers_are_sound() -> None:
    value = Decimal("-1.234567890123456789012345678901")
    interval = DecimalInterval.point(value)

    for exponent in (1, 2, 3, -1, -2, -3):
        result = interval.pow_int(exponent)
        _assert_contains_exact(result, _ratio(value) ** exponent)


def test_negative_base_powers_ignore_changed_process_decimal_context() -> None:
    interval = DecimalInterval(
        Decimal("-2.0000000000000000000000000001"),
        Decimal("-1.9999999999999999999999999999"),
    )
    exponents = (1, 2, 3, -1, -2, -3)
    baseline = {exponent: interval.pow_int(exponent) for exponent in exponents}
    lower = _ratio(interval.lower)
    upper = _ratio(interval.upper)

    for precision, rounding in ((5, ROUND_UP), (7, ROUND_DOWN), (10, ROUND_UP)):
        with localcontext() as context:
            context.prec = precision
            context.rounding = rounding
            for exponent in exponents:
                result = interval.pow_int(exponent)
                exact_endpoints = (lower**exponent, upper**exponent)

                assert result == baseline[exponent]
                assert _ratio(result.lower) <= min(exact_endpoints)
                assert _ratio(result.upper) >= max(exact_endpoints)


def test_twelfth_root_exact_fraction_containment() -> None:
    for growth_text in (
        "1e-20",
        "0.5",
        "0.9999999999999999999999999999",
        "1",
        "1.0000000000000000000000000001",
        "1.05",
        "2",
        "1e10",
    ):
        growth = Decimal(growth_text)
        root = twelfth_root_interval(DecimalInterval.point(growth))
        target = _ratio(growth)

        assert _ratio(root.lower) ** 12 <= target
        assert _ratio(root.upper) ** 12 >= target
        assert root.lower <= root.upper


def test_twelfth_root_non_degenerate_interval_exact_containment() -> None:
    for lower_text, upper_text in (
        (
            "0.9999999999999999999999999995",
            "1.0000000000000000000000000005",
        ),
        ("0.5", "2"),
        ("1e-20", "1e-19"),
        ("1e10", "1e11"),
    ):
        growth = DecimalInterval(Decimal(lower_text), Decimal(upper_text))
        root = twelfth_root_interval(growth)

        assert _ratio(root.lower) ** 12 <= _ratio(growth.lower)
        assert _ratio(root.upper) ** 12 >= _ratio(growth.upper)
        assert root.lower <= root.upper


def test_twelfth_root_domain_limit() -> None:
    supported_limit = Fraction(*ROOT_TOLERANCE.as_integer_ratio()) * (
        2 ** (ROOT_MAX_ITERATIONS - 1)
    )
    assert Fraction(10) ** 50 < supported_limit < Fraction(10) ** 54

    supported_growth = Decimal("1e50")
    root = twelfth_root_interval(DecimalInterval.point(supported_growth))
    target = _ratio(supported_growth)
    assert _ratio(root.lower) ** 12 <= target
    assert _ratio(root.upper) ** 12 >= target

    with pytest.raises(RuntimeError, match="failed to converge"):
        twelfth_root_interval(DecimalInterval.point(Decimal("1e54")))


def test_twelfth_root_domain_boundary_is_inclusive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_ITERATIONS", 2)
    monkeypatch.setattr(interval_arithmetic, "ROOT_TOLERANCE", Decimal("1"))
    monkeypatch.setattr(
        interval_arithmetic,
        "_ROOT_TOLERANCE_FRACTION",
        Fraction(1, 1),
    )
    twelfth_root_interval.cache_clear()
    try:
        boundary = Decimal("2")
        root = twelfth_root_interval(DecimalInterval.point(boundary))
        target = _ratio(boundary)
        assert _ratio(root.lower) ** 12 <= target <= _ratio(root.upper) ** 12

        with pytest.raises(RuntimeError, match="failed to converge"):
            twelfth_root_interval(
                DecimalInterval.point(
                    Decimal("2.0000000000000000000000000001")
                )
            )
    finally:
        twelfth_root_interval.cache_clear()


def test_twelfth_root_and_monthly_rate_enclosures() -> None:
    assert twelfth_root_interval(DecimalInterval.point(_ONE)) == DecimalInterval.point(_ONE)

    with pytest.raises(ValueError, match="strictly positive"):
        twelfth_root_interval(DecimalInterval.point(Decimal("0")))
    with pytest.raises(ValueError, match="strictly positive"):
        twelfth_root_interval(DecimalInterval(Decimal("-0.1"), Decimal("1")))
    with pytest.raises(ValueError, match="at least -1"):
        monthly_rate_interval(Decimal("-1.0001"))
    assert monthly_rate_interval(Decimal("-1")) == DecimalInterval.point(Decimal("-1"))

    for annual_rate in (
        Decimal("-0.999999999999999999999999999999"),
        Decimal("-0.999"),
        Decimal("-0.5"),
        Decimal("-1"),
        Decimal("0"),
        Decimal("0.01"),
        Decimal("0.015"),
        Decimal("0.05"),
        Decimal("1"),
        Decimal("1e10"),
    ):
        rate = monthly_rate_interval(annual_rate)
        target = Fraction(1) + _ratio(annual_rate)
        lower_growth = _ratio(rate.lower) + 1
        upper_growth = _ratio(rate.upper) + 1

        assert rate.lower <= rate.upper
        assert lower_growth**12 <= target <= upper_growth**12


def test_operations_enclose_sampled_values() -> None:
    left = DecimalInterval(Decimal("-1.5"), Decimal("2.5"))
    right = DecimalInterval(Decimal("0.25"), Decimal("0.75"))
    left_samples = (Decimal("-1.5"), Decimal("-0.5"), Decimal("0"), Decimal("1.25"), Decimal("2.5"))
    right_samples = (Decimal("0.25"), Decimal("0.5"), Decimal("0.75"))

    addition = left + right
    subtraction = left - right
    multiplication = left * right
    division = left / right
    minimum = left.min(right)
    maximum = left.max(right)

    for a in left_samples:
        for b in right_samples:
            assert addition.contains(a + b)
            assert subtraction.contains(a - b)
            assert multiplication.contains(a * b)
            assert division.contains(a / b)
            assert minimum.contains(min(a, b))
            assert maximum.contains(max(a, b))
