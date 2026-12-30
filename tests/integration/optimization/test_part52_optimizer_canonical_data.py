"""Canonical-data regression test for Part 52 optimization."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.optimization import optimize_part52

WEALTH = Money(Decimal("1000000"), Currency.EUR)


def test_accepts_a_fixed_loan_rate_and_rejects_an_unknown_month() -> None:
    def run(month: date) -> object:
        return optimize_part52(
            data_dir="data/inputs/ern",
            initial_wealth=WEALTH,
            first_withdrawal=month,
            drawdown_threshold=Decimal("0.20"),
            debt_interest_rate=Decimal("0.03"),
        )

    assert run(date(1965, 10, 1)) is not None
    with pytest.raises(ValueError):
        run(date(1700, 1, 1))
