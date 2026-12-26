"""Unit tests for sound Part 52 interval branch and LTV reasoning."""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

from tests.support.ern import (
    part52_workbook_formula as formula,
    part52_workbook_interval_evaluator as evaluator,
)
from tests.support.ern.part52_workbook_interval import DecimalInterval

D = Decimal


def _point(value: str) -> DecimalInterval:
    return DecimalInterval.point(D(value))


def test_ltv_positive_portfolio_uses_sound_divisible_enclosure() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("1"), D("2")),
        DecimalInterval(D("3"), D("4")),
    )

    assert bounds.interval is not None
    assert bounds.reason is None
    assert bounds.lower == bounds.interval.lower
    assert bounds.upper == bounds.interval.upper
    assert Fraction(bounds.interval.lower) <= Fraction(1, 4)
    assert Fraction(bounds.interval.upper) >= Fraction(2, 3)


def test_ltv_nonpositive_portfolio_returns_exact_floor_fallback() -> None:
    bounds = evaluator._ltv_bounds(
        _point("1000000000"),
        DecimalInterval(D("-2"), D("0")),
    )

    assert bounds.interval == _point("1.01")
    assert bounds.lower == D("1.01")
    assert bounds.upper == D("1.01")
    assert bounds.reason is None


def test_ltv_zero_crossing_with_zero_debt_has_finite_one_sided_bounds() -> None:
    bounds = evaluator._ltv_bounds(
        _point("0"),
        DecimalInterval(D("-1"), D("2")),
    )

    assert bounds.interval == DecimalInterval(D("0"), D("1.01"))
    assert bounds.lower == D("0")
    assert bounds.upper == D("1.01")
    assert bounds.reason is None


def test_ltv_zero_crossing_with_negative_debt_is_upper_bounded_by_floor() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("-3"), D("-2")),
        DecimalInterval(D("-1"), D("2")),
    )

    assert bounds.interval is None
    assert bounds.lower is None
    assert bounds.upper == D("1.01")
    assert bounds.reason is not None


def test_ltv_zero_crossing_with_positive_debt_has_sound_lower_bound() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("1"), D("2")),
        DecimalInterval(D("-1"), D("4")),
    )

    assert bounds.interval is None
    assert bounds.lower is not None
    assert Fraction(bounds.lower) <= Fraction(1, 4)
    assert bounds.upper is None
    assert bounds.reason is not None


def test_ltv_zero_crossing_debt_starting_at_zero_is_not_lower_bounded() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("0"), D("2")),
        DecimalInterval(D("-1"), D("4")),
    )

    assert bounds.interval is None
    assert bounds.lower == D("0")
    assert bounds.upper is None


def test_ltv_zero_crossing_with_sign_crossing_debt_has_no_one_sided_bounds() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("-1"), D("2")),
        DecimalInterval(D("-1"), D("4")),
    )

    assert bounds.interval is None
    assert bounds.lower is None
    assert bounds.upper is None
    assert bounds.reason is not None


def test_ltv_near_zero_positive_denominator_keeps_large_finite_enclosure() -> None:
    bounds = evaluator._ltv_bounds(
        _point("1"),
        DecimalInterval(D("1e-30"), D("2e-30")),
    )

    assert bounds.interval is not None
    assert bounds.reason is None
    assert bounds.lower is not None
    assert bounds.upper is not None
    assert Fraction(bounds.lower) <= Fraction(1, 2) * 10**30
    assert Fraction(bounds.upper) >= 10**30


def test_ltv_division_overflow_is_unresolved_not_replaced_by_finite_value() -> None:
    bounds = evaluator._ltv_bounds(
        _point("1e999999"),
        _point("1e-999999"),
    )

    assert bounds.interval is None
    assert bounds.lower is None
    assert bounds.upper is None
    assert bounds.reason is not None
    assert "maximum LTV division" in bounds.reason


def test_ltv_crossing_division_overflow_is_unresolved_not_replaced() -> None:
    bounds = evaluator._ltv_bounds(
        DecimalInterval(D("1e999999"), D("2e999999")),
        DecimalInterval(D("-1"), D("1e-999999")),
    )

    assert bounds.interval is None
    assert bounds.lower is None
    assert bounds.upper is None
    assert bounds.reason is not None
    assert "maximum LTV division" in bounds.reason


def test_draw_flag_threshold_equality_and_crossing_are_conservative() -> None:
    assert evaluator._possible_draw_flags(_point("-0.1"), D("-0.1")) == (1,)
    assert evaluator._possible_draw_flags(_point("-0.0999999"), D("-0.1")) == (0,)
    assert evaluator._possible_draw_flags(
        DecimalInterval(D("-0.2"), D("0")),
        D("-0.1"),
    ) == (0, 1)


def test_repayment_flag_preserves_strict_debt_and_inclusive_threshold() -> None:
    assert evaluator._possible_repay_flags(_point("-0.1"), _point("0"), D("-0.1")) == (0,)
    assert evaluator._possible_repay_flags(_point("-0.1"), _point("1"), D("-0.1")) == (1,)
    assert evaluator._possible_repay_flags(
        DecimalInterval(D("-0.1"), D("0")),
        _point("1"),
        D("0"),
    ) == (0, 1)
    assert evaluator._possible_repay_flags(
        DecimalInterval(D("-0.1"), D("-0.0001")),
        _point("1"),
        D("0"),
    ) == (0,)


def test_solvency_branch_combinations_include_inclusive_draw_boundary() -> None:
    assert evaluator._branch_combinations_solvency(
        _point("100"),
        _point("1"),
        D("100"),
    ) == ((1, 0),)
    assert evaluator._branch_combinations_solvency(
        _point("101"),
        _point("1"),
        D("100"),
    ) == ((0, 1),)
    assert evaluator._branch_combinations_solvency(
        DecimalInterval(D("99"), D("101")),
        _point("1"),
        D("100"),
    ) == ((0, 1), (1, 0))


def test_pow_and_geometric_sum_matches_exact_integer_cases() -> None:
    base = _point("2")
    for exponent in (0, 1, 2, 3, 5, 10):
        power, geometric_sum = evaluator._pow_and_geometric_sum(base, exponent)
        assert power == DecimalInterval.point(D(2**exponent))
        assert geometric_sum == DecimalInterval.point(D(sum(2**index for index in range(exponent))))


def test_future_value_interval_is_division_free_across_zero_rate() -> None:
    payment = _point("10")
    present = _point("-1000")
    for rate_text in ("0", "0.01", "-0.05"):
        rate = D(rate_text)
        enclosure = evaluator._future_value_interval(
            DecimalInterval.point(rate),
            12,
            payment,
            present,
            payment_at_start=True,
        )
        expected = formula._future_value(
            rate,
            12,
            D("10"),
            D("-1000"),
            payment_at_start=True,
        )
        assert enclosure.contains(expected)

    crossing = evaluator._future_value_interval(
        DecimalInterval(D("-0.05"), D("0.05")),
        12,
        payment,
        present,
        payment_at_start=True,
    )
    for rate_text in ("-0.05", "0", "0.05"):
        expected = formula._future_value(
            D(rate_text),
            12,
            D("10"),
            D("-1000"),
            payment_at_start=True,
        )
        assert crossing.contains(expected)


def test_future_value_interval_handles_zero_growth_boundary() -> None:
    enclosure = evaluator._future_value_interval(
        _point("-1"),
        12,
        _point("10"),
        _point("-1000"),
        payment_at_start=True,
    )
    expected = formula._future_value(
        D("-1"),
        12,
        D("10"),
        D("-1000"),
        payment_at_start=True,
    )
    assert enclosure.contains(expected)

    zero_periods = evaluator._future_value_interval(
        _point("-1"),
        0,
        _point("10"),
        _point("-1000"),
        payment_at_start=True,
    )
    assert zero_periods == _point("1000")
