"""Parameter validation tests for Part52WithdrawalPolicy.

Canonical Part 52 behavior is covered through the production Part 52 Numba
executor in the execution and integration test suites.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy


class TestBorrowPctValidation:
    """Borrow% is a finite fraction of the budget within [0, 1]."""

    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("1.01"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
    )
    def test_rejects_non_finite_or_out_of_range_values(self, value: Decimal) -> None:
        with pytest.raises(
            ValueError,
            match=r"borrow_pct must be a finite decimal within \[0, 1\]",
        ):
            Part52WithdrawalPolicy(
                withdrawal_rate=Decimal("0.04"),
                borrow_pct=value,
                drawdown_threshold=Decimal("0.20"),
            )

    @pytest.mark.parametrize("value", [Decimal("0"), Decimal("1")])
    def test_accepts_inclusive_boundaries(self, value: Decimal) -> None:
        policy = Part52WithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=value,
            drawdown_threshold=Decimal("0.20"),
        )
        assert policy.borrow_pct == value

    def test_rejects_non_decimal_values(self) -> None:
        with pytest.raises(TypeError, match="borrow_pct must be a Decimal"):
            Part52WithdrawalPolicy(
                withdrawal_rate=Decimal("0.04"),
                borrow_pct=0.25,  # type: ignore[arg-type]
                drawdown_threshold=Decimal("0.20"),
            )


class TestPart52RateAndThresholdValidation:
    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
    )
    def test_rejects_invalid_withdrawal_rate(self, value: Decimal) -> None:
        with pytest.raises(
            ValueError,
            match="withdrawal_rate must be non-negative and finite",
        ):
            Part52WithdrawalPolicy(
                withdrawal_rate=value,
                borrow_pct=Decimal("0.25"),
                drawdown_threshold=Decimal("0.20"),
            )

    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("1.01"),
            Decimal("NaN"),
            Decimal("Infinity"),
        ],
    )
    def test_rejects_invalid_drawdown_threshold(self, value: Decimal) -> None:
        with pytest.raises(
            ValueError,
            match=r"drawdown_threshold must be a finite decimal within \[0, 1\]",
        ):
            Part52WithdrawalPolicy(
                withdrawal_rate=Decimal("0.04"),
                borrow_pct=Decimal("0.25"),
                drawdown_threshold=value,
            )

    def test_accepts_withdrawal_rate_above_one(self) -> None:
        policy = Part52WithdrawalPolicy(
            withdrawal_rate=Decimal("6.0"),
            borrow_pct=Decimal("0.25"),
            drawdown_threshold=Decimal("0.20"),
        )
        assert policy.withdrawal_rate == Decimal("6.0")
