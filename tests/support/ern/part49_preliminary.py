"""Part 49 Experiment A: preliminary leverage calculation.

Reproduces the analytical relationship behind the article's Table 01.  The
table reports an implied annual spending rate for a fixed real margin loan,
given an initial portfolio, a final portfolio target, and a final loan target.

The rule is the one that reproduces the charts of the article: each month draws
first, and the whole loan then pays an interest of ``r / 12``.  With ``i = r / 12``
and ``n`` months, a constant monthly draw ``d`` leaves a loan of

    d * (1 + i) * ((1 + i) ** n - 1) / i

and, at a zero real rate, of ``d * n``.  All 18 published cells are equal after
rounding to two decimals of a percentage point.

This module is an analytical reconstruction of published methodology.  It does
not execute a simulation and does not validate the current canonical dataset.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

_ONE = Decimal(1)
_MONTHS_PER_YEAR = 12


@dataclass(frozen=True)
class Part49PreliminaryLeverage:
    """Result of the Part 49 preliminary leverage calculation."""

    initial_capital: Decimal
    final_portfolio_target: Decimal
    final_loan_target: Decimal
    real_interest_rate: Decimal
    horizon_years: int
    annual_loan_draw: Decimal
    implied_spending_rate: Decimal


def calculate_preliminary_leverage(
    *,
    initial_capital: Decimal,
    final_portfolio_target: Decimal,
    final_loan_target: Decimal,
    real_interest_rate: Decimal,
    horizon_years: int,
) -> Part49PreliminaryLeverage:
    """Calculate the implied spending rate for a final margin loan target."""
    if initial_capital <= 0:
        raise ValueError("initial_capital must be positive")
    if final_portfolio_target <= 0:
        raise ValueError("final_portfolio_target must be positive")
    if final_loan_target < 0:
        raise ValueError("final_loan_target must be non-negative")
    if final_loan_target > final_portfolio_target:
        raise ValueError("final_loan_target cannot exceed final_portfolio_target")
    if real_interest_rate < 0:
        raise ValueError("real_interest_rate must be non-negative")
    if horizon_years <= 0:
        raise ValueError("horizon_years must be positive")

    if real_interest_rate == 0:
        annual_loan_draw = final_loan_target / horizon_years
    else:
        monthly_rate = real_interest_rate / _MONTHS_PER_YEAR
        growth = (_ONE + monthly_rate) ** (horizon_years * _MONTHS_PER_YEAR)
        loan_per_unit_drawn = (_ONE + monthly_rate) * (growth - _ONE) / monthly_rate
        annual_loan_draw = final_loan_target / loan_per_unit_drawn * _MONTHS_PER_YEAR

    return Part49PreliminaryLeverage(
        initial_capital=initial_capital,
        final_portfolio_target=final_portfolio_target,
        final_loan_target=final_loan_target,
        real_interest_rate=real_interest_rate,
        horizon_years=horizon_years,
        annual_loan_draw=annual_loan_draw,
        implied_spending_rate=annual_loan_draw / initial_capital,
    )
