"""Unit tests for the Part 52 outward-rounded interval arithmetic."""

from __future__ import annotations

from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_UP,
    ROUND_UP,
    Decimal,
    localcontext,
)
from fractions import Fraction
from typing import Protocol

import pytest

from tests.support.ern import part52_workbook_interval as interval_arithmetic
from tests.support.ern.part52_workbook_interval import (
    ROOT_MAX_PRECISION_DIGITS,
    ROOT_PRECISION_DIGITS,
    DecimalInterval,
    IntervalContainmentError,
    IntervalDivisionByZeroError,
    IntervalPrecisionExhaustionError,
    IntervalRootError,
    UnsupportedIntervalInputError,
    monthly_rate_interval,
    twelfth_root_interval,
)

_ONE = Decimal("1")


class _CacheInfoView(Protocol):
    hits: int
    misses: int
    currsize: int


class _CachedIntervalFunction(Protocol):
    def __call__(self, value: DecimalInterval) -> DecimalInterval: ...

    def cache_info(self) -> _CacheInfoView: ...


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


def _assert_twelfth_root_sound(root: DecimalInterval, target: Fraction) -> None:
    assert root.lower <= root.upper
    assert root.lower.is_finite()
    assert root.upper.is_finite()
    assert _ratio(root.lower) ** 12 <= target <= _ratio(root.upper) ** 12


def test_twelfth_root_extreme_finite_magnitudes_are_scaled_and_contained() -> None:
    for growth_text in ("1e-1000", "1e-50", "1e-20", "1e50", "1e53", "1e1000"):
        growth = Decimal(growth_text)
        root = twelfth_root_interval(DecimalInterval.point(growth))
        _assert_twelfth_root_sound(root, _ratio(growth))

        lower = _ratio(root.lower)
        upper = _ratio(root.upper)
        assert upper > lower
        assert (upper - lower) / upper <= Fraction(
            1,
            10 ** (ROOT_PRECISION_DIGITS - 1),
        )


def test_twelfth_root_scaling_boundaries_are_contained() -> None:
    for growth_text in (
        "1e-37",
        "1e-36",
        "1e-35",
        "1e-13",
        "1e-12",
        "1e-11",
        "9.999999999999999999999999999e-12",
        "1e11",
        "9.999999999999999999999999999e11",
        "1e12",
        "1e13",
        "1e49",
        "1e50",
        "1e51",
        "1e52",
        "1e53",
        "1e54",
        "1e999",
        "1e1000",
        "1e1001",
    ):
        growth = Decimal(growth_text)
        root = twelfth_root_interval(DecimalInterval.point(growth))
        _assert_twelfth_root_sound(root, _ratio(growth))


def test_twelfth_root_endpoints_are_exact_scaled_decimal_conversions() -> None:
    for growth_text in ("0.5", "1e-1000", "1e50", "1e53", "1e1000"):
        growth = Decimal(growth_text)
        root = twelfth_root_interval(DecimalInterval.point(growth))
        scale_exponent = (
            growth.adjusted() // 12 - (ROOT_PRECISION_DIGITS - 1)
        )

        assert root.lower.as_tuple().exponent == scale_exponent
        assert root.upper.as_tuple().exponent == scale_exponent
        assert len(root.lower.as_tuple().digits) == ROOT_PRECISION_DIGITS
        assert ROOT_PRECISION_DIGITS <= len(root.upper.as_tuple().digits) <= (
            ROOT_PRECISION_DIGITS + 1
        )


def test_twelfth_root_matches_independent_high_precision_reference() -> None:
    with localcontext() as context:
        context.prec = 120
        twelfth_power = Decimal(1) / Decimal(12)
        for growth_text in ("0.5", "2", "1e-1000", "1e50", "1e53", "1e1000"):
            growth = Decimal(growth_text)
            root = twelfth_root_interval(DecimalInterval.point(growth))
            reference = _ratio(growth ** twelfth_power)
            tolerance = abs(reference) * Fraction(1, 10**90)

            assert _ratio(root.lower) <= reference + tolerance
            assert reference - tolerance <= _ratio(root.upper)


def test_twelfth_root_precision_budget_exhaustion_is_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twelfth_root_interval.cache_clear()
    monkeypatch.setattr(
        interval_arithmetic,
        "ROOT_PRECISION_DIGITS",
        ROOT_MAX_PRECISION_DIGITS + 1,
    )
    try:
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeds resource limit",
        ) as exc_info:
            twelfth_root_interval(DecimalInterval.point(Decimal("2")))
    finally:
        twelfth_root_interval.cache_clear()

    assert isinstance(exc_info.value, IntervalRootError)
    assert not isinstance(exc_info.value, IntervalContainmentError)


def test_root_input_digit_budget_exhaustion_is_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 3)
    try:
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit",
        ):
            twelfth_root_interval(DecimalInterval.point(Decimal("1234")))
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit",
        ):
            monthly_rate_interval(Decimal("0.1234"))
    finally:
        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()


def test_twelfth_root_unsupported_inputs_are_not_root_resource_errors() -> None:
    for bad_value in (Decimal("0"), Decimal("-0.1")):
        with pytest.raises(
            UnsupportedIntervalInputError,
            match="strictly positive",
        ) as exc_info:
            twelfth_root_interval(DecimalInterval.point(bad_value))
        assert isinstance(exc_info.value, ValueError)
        assert not isinstance(exc_info.value, IntervalRootError)

    with pytest.raises(
        UnsupportedIntervalInputError,
        match="finite",
    ):
        twelfth_root_interval(DecimalInterval.point(Decimal("Infinity")))
    with pytest.raises(
        UnsupportedIntervalInputError,
        match="at least -1",
    ):
        monthly_rate_interval(Decimal("-1.0001"))


def test_twelfth_root_containment_failure_is_distinct(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twelfth_root_interval.cache_clear()
    monkeypatch.setattr(
        interval_arithmetic,
        "_scaled_integer_decimal",
        lambda _integer, exponent: Decimal((0, (0,), exponent)),
    )
    try:
        with pytest.raises(
            IntervalContainmentError,
            match="strictly positive",
        ) as exc_info:
            twelfth_root_interval(DecimalInterval.point(Decimal("2")))
    finally:
        twelfth_root_interval.cache_clear()

    assert isinstance(exc_info.value, IntervalRootError)
    assert not isinstance(exc_info.value, IntervalPrecisionExhaustionError)


def test_twelfth_root_is_independent_of_process_decimal_context() -> None:
    inputs = ("1e-1000", "0.5", "1e50", "1e53", "1e1000")
    baseline = {
        growth_text: twelfth_root_interval(
            DecimalInterval.point(Decimal(growth_text))
        )
        for growth_text in inputs
    }
    baseline_rate = monthly_rate_interval(Decimal("1e53"))

    for precision, rounding in ((5, ROUND_UP), (7, ROUND_DOWN), (12, ROUND_UP)):
        with localcontext() as context:
            context.prec = precision
            context.rounding = rounding
            twelfth_root_interval.cache_clear()
            monthly_rate_interval.cache_clear()
            for growth_text in inputs:
                assert (
                    twelfth_root_interval(DecimalInterval.point(Decimal(growth_text)))
                    == baseline[growth_text]
                )
            assert monthly_rate_interval(Decimal("1e53")) == baseline_rate

    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()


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
        Decimal("-0.9999999999999999999999999999"),
        Decimal("-0.999"),
        Decimal("-0.5"),
        Decimal("-1"),
        Decimal("0"),
        Decimal("1e-1000"),
        Decimal("0.01"),
        Decimal("0.015"),
        Decimal("0.05"),
        Decimal("1"),
        Decimal("1e10"),
        Decimal("1e50"),
        Decimal("1e53"),
        Decimal("1e1000"),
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


def test_twelfth_root_perfect_twelfth_power_boundaries() -> None:
    for growth_text, expected_root in (
        ("1e-24", Decimal("0.01")),
        ("1e12", Decimal("10")),
        ("4096", Decimal("2")),
        ("4095.999999999999999999999999999", Decimal("2")),
        ("4096.000000000000000000000000001", Decimal("2")),
    ):
        growth = Decimal(growth_text)
        root = twelfth_root_interval(DecimalInterval.point(growth))
        _assert_twelfth_root_sound(root, _ratio(growth))
        assert root.lower <= expected_root <= root.upper

    below = twelfth_root_interval(
        DecimalInterval.point(Decimal("4095.999999999999999999999999999"))
    )
    above = twelfth_root_interval(
        DecimalInterval.point(Decimal("4096.000000000000000000000000001"))
    )
    exact = twelfth_root_interval(DecimalInterval.point(Decimal("4096")))

    assert below.lower < Decimal("2")
    assert above.upper > Decimal("2")
    assert exact.lower == Decimal("2")
    assert exact.upper > Decimal("2")


def test_twelfth_root_extreme_non_degenerate_intervals() -> None:
    for lower_text, upper_text in (
        ("1e50", "1e53"),
        ("1e-1000", "1e1000"),
        ("9.999999999999999999999999999e11", "1.000000000000000000000000001e12"),
    ):
        growth = DecimalInterval(Decimal(lower_text), Decimal(upper_text))
        root = twelfth_root_interval(growth)
        assert root.lower.is_finite()
        assert root.upper.is_finite()
        assert _ratio(root.lower) ** 12 <= _ratio(growth.lower)
        assert _ratio(root.upper) ** 12 >= _ratio(growth.upper)


def test_monthly_rate_boundaries_near_negative_one() -> None:
    for annual_rate in (
        Decimal("-0." + "9" * 27),
        Decimal("-0." + "9" * 29),
        Decimal("-0." + "9" * 50),
        Decimal("-0." + "9" * 500),
    ):
        rate = monthly_rate_interval(annual_rate)
        target_growth = Fraction(1) + _ratio(annual_rate)
        lower_growth = _ratio(rate.lower) + 1
        upper_growth = _ratio(rate.upper) + 1

        assert rate.lower <= rate.upper
        assert rate.lower.is_finite()
        assert rate.upper.is_finite()
        assert lower_growth**12 <= target_growth <= upper_growth**12


def test_monthly_rate_interval_encloses_weighted_annual_interval() -> None:
    annual_rate = (
        DecimalInterval.point(Decimal("0.333333"))
        * DecimalInterval.point(Decimal("0.05"))
        + DecimalInterval.point(Decimal("0.666667"))
        * DecimalInterval.point(Decimal("0.01"))
    )
    exact_annual = (
        _ratio(Decimal("0.333333")) * _ratio(Decimal("0.05"))
        + _ratio(Decimal("0.666667")) * _ratio(Decimal("0.01"))
    )

    assert _ratio(annual_rate.lower) <= exact_annual <= _ratio(annual_rate.upper)

    monthly = monthly_rate_interval(annual_rate)
    lower_growth = _ratio(monthly.lower) + 1
    upper_growth = _ratio(monthly.upper) + 1
    assert lower_growth**12 <= 1 + exact_annual <= upper_growth**12

    with localcontext() as context:
        context.prec = 160
        annual_decimal = Decimal(exact_annual.numerator) / Decimal(exact_annual.denominator)
        reference = (
            (Decimal(1) + annual_decimal) ** (Decimal(1) / Decimal(12)) - Decimal(1)
        )
    assert monthly.lower <= reference <= monthly.upper


def test_weighted_af35_interval_rounds_outward_when_products_are_inexact() -> None:
    b7 = Decimal("0.333333333333333333333333333333")
    ae31 = Decimal("0.050000000000000000000000000001")
    b8 = Decimal("0.666666666666666666666666666667")
    ae32 = Decimal("0.010000000000000000000000000003")
    annual_rate = (
        DecimalInterval.point(b7) * DecimalInterval.point(ae31)
        + DecimalInterval.point(b8) * DecimalInterval.point(ae32)
    )
    exact_annual = _ratio(b7) * _ratio(ae31) + _ratio(b8) * _ratio(ae32)

    assert _ratio(annual_rate.lower) < exact_annual < _ratio(annual_rate.upper)

    monthly = monthly_rate_interval(annual_rate)
    lower_growth = _ratio(monthly.lower) + 1
    upper_growth = _ratio(monthly.upper) + 1
    assert lower_growth**12 <= 1 + exact_annual <= upper_growth**12


def test_monthly_rate_interval_transforms_non_degenerate_interval() -> None:
    annual_rate = DecimalInterval(
        Decimal("0.02333333333333333333333333331"),
        Decimal("0.02333333333333333333333333339"),
    )
    baseline = monthly_rate_interval(annual_rate)
    assert baseline.lower < baseline.upper

    for precision, rounding in (
        (2, ROUND_DOWN),
        (2, ROUND_UP),
        (5, ROUND_FLOOR),
        (9, ROUND_HALF_UP),
        (120, ROUND_CEILING),
    ):
        with localcontext() as context:
            context.prec = precision
            context.rounding = rounding
            twelfth_root_interval.cache_clear()
            monthly_rate_interval.cache_clear()
            result = monthly_rate_interval(annual_rate)

        assert result == baseline
        assert (_ratio(result.lower) + 1) ** 12 <= 1 + _ratio(annual_rate.lower)
        assert (_ratio(result.upper) + 1) ** 12 >= 1 + _ratio(annual_rate.upper)

    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()


def test_monthly_rate_interval_handles_negative_one_interval_boundary() -> None:
    assert monthly_rate_interval(
        DecimalInterval(Decimal("-1"), Decimal("-1"))
    ) == DecimalInterval.point(Decimal("-1"))

    boundary = monthly_rate_interval(DecimalInterval(Decimal("-1"), Decimal("0.05")))
    assert boundary.lower == Decimal("-1")
    assert (_ratio(boundary.upper) + 1) ** 12 >= _ratio(Decimal("1.05"))

    with pytest.raises(UnsupportedIntervalInputError, match="at least -1"):
        monthly_rate_interval(DecimalInterval(Decimal("-1.0001"), Decimal("0.05")))


@pytest.mark.parametrize(
    ("within_limit", "over_limit"),
    (
        (Decimal("0.015"), Decimal("0.015000")),
        (
            DecimalInterval.point(Decimal("0.015")),
            DecimalInterval.point(Decimal("0.015000")),
        ),
    ),
    ids=("decimal", "interval"),
)
def test_monthly_rate_interval_validates_representation_before_cache_lookup(
    monkeypatch: pytest.MonkeyPatch,
    within_limit: Decimal | DecimalInterval,
    over_limit: Decimal | DecimalInterval,
) -> None:
    monthly_rate_interval.cache_clear()
    twelfth_root_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 4)
    try:
        baseline = monthly_rate_interval(within_limit)
        assert (
            monthly_rate_interval.cache_info().hits,
            monthly_rate_interval.cache_info().misses,
        ) == (0, 1)
        assert monthly_rate_interval(within_limit) == baseline
        warmed = monthly_rate_interval.cache_info()
        assert (warmed.hits, warmed.misses) == (1, 1)

        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit of 4",
        ):
            monthly_rate_interval(over_limit)
        rejected = monthly_rate_interval.cache_info()
        assert (rejected.hits, rejected.misses) == (1, 1)
        assert monthly_rate_interval(within_limit) == baseline
        assert (
            monthly_rate_interval.cache_info().hits,
            monthly_rate_interval.cache_info().misses,
        ) == (2, 1)
        assert baseline.lower < baseline.upper
        target_growth = Fraction(1) + _ratio(Decimal("0.015"))
        assert (_ratio(baseline.lower) + 1) ** 12 <= target_growth
        assert target_growth <= (_ratio(baseline.upper) + 1) ** 12

        monthly_rate_interval.cache_clear()
        twelfth_root_interval.cache_clear()
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit of 4",
        ):
            monthly_rate_interval(over_limit)
        cold = monthly_rate_interval.cache_info()
        assert (cold.hits, cold.misses) == (0, 0)

        monthly_rate_interval.cache_clear()
        twelfth_root_interval.cache_clear()
        uncached = monthly_rate_interval(within_limit)
        assert uncached == baseline
        assert monthly_rate_interval(within_limit) == baseline
        valid = monthly_rate_interval.cache_info()
        assert (valid.hits, valid.misses) == (1, 1)
        assert (_ratio(uncached.lower) + 1) ** 12 <= target_growth
        assert target_growth <= (_ratio(uncached.upper) + 1) ** 12
    finally:
        monthly_rate_interval.cache_clear()
        twelfth_root_interval.cache_clear()


def test_twelfth_root_interval_validates_representation_before_cache_lookup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 4)
    try:
        within_limit = DecimalInterval.point(Decimal("1.015"))
        over_limit = DecimalInterval.point(Decimal("1.015000"))
        baseline = twelfth_root_interval(within_limit)
        assert (
            twelfth_root_interval.cache_info().hits,
            twelfth_root_interval.cache_info().misses,
        ) == (0, 1)
        assert twelfth_root_interval(within_limit) == baseline
        warmed = twelfth_root_interval.cache_info()
        assert (warmed.hits, warmed.misses) == (1, 1)

        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit of 4",
        ):
            twelfth_root_interval(over_limit)
        rejected = twelfth_root_interval.cache_info()
        assert (rejected.hits, rejected.misses) == (1, 1)
        assert twelfth_root_interval(within_limit) == baseline
        assert (
            twelfth_root_interval.cache_info().hits,
            twelfth_root_interval.cache_info().misses,
        ) == (2, 1)
        assert baseline.lower < baseline.upper
        target_growth = Fraction("1.015")
        assert _ratio(baseline.lower) ** 12 <= target_growth
        assert target_growth <= _ratio(baseline.upper) ** 12

        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeding the resource limit of 4",
        ):
            twelfth_root_interval(over_limit)
        cold = twelfth_root_interval.cache_info()
        assert (cold.hits, cold.misses) == (0, 0)

        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()
        uncached = twelfth_root_interval(within_limit)
        assert uncached == baseline
        assert twelfth_root_interval(within_limit) == baseline
        valid = twelfth_root_interval.cache_info()
        assert (valid.hits, valid.misses) == (1, 1)
        assert _ratio(uncached.lower) ** 12 <= target_growth
        assert target_growth <= _ratio(uncached.upper) ** 12
    finally:
        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()


@pytest.mark.parametrize(
    "function",
    (twelfth_root_interval, monthly_rate_interval),
    ids=("twelfth-root", "monthly-rate"),
)
def test_interval_upper_endpoint_over_limit_is_rejected_before_cache_lookup(
    monkeypatch: pytest.MonkeyPatch,
    function: _CachedIntervalFunction,
) -> None:
    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 4)
    try:
        valid = DecimalInterval(Decimal("1.015"), Decimal("1.020"))
        over_limit_upper = DecimalInterval(Decimal("1.015"), Decimal("1.0200"))
        assert len(valid.lower.as_tuple().digits) == 4
        assert len(valid.upper.as_tuple().digits) == 4
        assert len(over_limit_upper.lower.as_tuple().digits) == 4
        assert len(over_limit_upper.upper.as_tuple().digits) == 5

        baseline = function(valid)
        function_before = function.cache_info()
        root_before = twelfth_root_interval.cache_info()
        assert function_before.misses == 1
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="coefficient has 5 digits, exceeding the resource limit of 4",
        ):
            function(over_limit_upper)
        function_after = function.cache_info()
        root_after = twelfth_root_interval.cache_info()
        assert (
            function_after.hits,
            function_after.misses,
            function_after.currsize,
        ) == (
            function_before.hits,
            function_before.misses,
            function_before.currsize,
        )
        assert (
            root_after.hits,
            root_after.misses,
            root_after.currsize,
        ) == (
            root_before.hits,
            root_before.misses,
            root_before.currsize,
        )
        assert function(valid) == baseline
    finally:
        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()


@pytest.mark.parametrize(
    ("function", "exact_limit", "over_by_one"),
    (
        (
            twelfth_root_interval,
            DecimalInterval.point(Decimal("1.015")),
            DecimalInterval.point(Decimal("1.0150")),
        ),
        (
            monthly_rate_interval,
            DecimalInterval.point(Decimal("1.015")),
            DecimalInterval.point(Decimal("1.0150")),
        ),
    ),
    ids=("twelfth-root", "monthly-rate"),
)
def test_exact_digit_limit_is_accepted_and_one_over_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
    function: _CachedIntervalFunction,
    exact_limit: DecimalInterval,
    over_by_one: DecimalInterval,
) -> None:
    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 4)
    try:
        assert len(exact_limit.lower.as_tuple().digits) == 4
        assert len(over_by_one.lower.as_tuple().digits) == 5
        assert exact_limit == over_by_one

        baseline = function(exact_limit)
        assert function.cache_info().misses == 1
        rejected_before = function.cache_info()
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="coefficient has 5 digits, exceeding the resource limit of 4",
        ):
            function(over_by_one)
        rejected_after = function.cache_info()
        assert (
            rejected_after.hits,
            rejected_after.misses,
            rejected_after.currsize,
        ) == (
            rejected_before.hits,
            rejected_before.misses,
            rejected_before.currsize,
        )
        assert function(exact_limit) == baseline

        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="coefficient has 5 digits, exceeding the resource limit of 4",
        ):
            function(over_by_one)
        cold = function.cache_info()
        assert (cold.hits, cold.misses, cold.currsize) == (0, 0, 0)
    finally:
        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()


def test_monthly_decimal_exact_digit_limit_is_accepted_and_one_over_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    twelfth_root_interval.cache_clear()
    monthly_rate_interval.cache_clear()
    monkeypatch.setattr(interval_arithmetic, "ROOT_MAX_INPUT_DIGITS", 4)
    try:
        exact_limit = Decimal("1.015")
        over_by_one = Decimal("1.0150")
        assert len(exact_limit.as_tuple().digits) == 4
        assert len(over_by_one.as_tuple().digits) == 5
        assert exact_limit == over_by_one

        baseline = monthly_rate_interval(exact_limit)
        assert monthly_rate_interval.cache_info().misses == 1
        rejected_before = monthly_rate_interval.cache_info()
        root_before = twelfth_root_interval.cache_info()
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="coefficient has 5 digits, exceeding the resource limit of 4",
        ):
            monthly_rate_interval(over_by_one)
        rejected_after = monthly_rate_interval.cache_info()
        root_after = twelfth_root_interval.cache_info()
        assert (
            rejected_after.hits,
            rejected_after.misses,
            rejected_after.currsize,
        ) == (
            rejected_before.hits,
            rejected_before.misses,
            rejected_before.currsize,
        )
        assert (
            root_after.hits,
            root_after.misses,
            root_after.currsize,
        ) == (
            root_before.hits,
            root_before.misses,
            root_before.currsize,
        )
        assert monthly_rate_interval(exact_limit) == baseline
    finally:
        twelfth_root_interval.cache_clear()
        monthly_rate_interval.cache_clear()
