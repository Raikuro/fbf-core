"""Independent Decimal recurrences for Part 49 and Part 52 debt trajectories.

These helpers deliberately do not import the production executors or the Numba
kernel. They model the monthly ordering with exact Decimal arithmetic so tests
can validate the production path without using the legacy pipeline as an oracle.
Part 49 applies an optional additive annual fee to monthly portfolio growth.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, localcontext

_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True)
class DebtReferenceResult:
    """Outcome of an independent monthly debt recurrence."""

    final_value: Decimal
    success: bool
    failure_month: int | None
    failure_state: str | None
    final_loan: Decimal
    months_simulated: int
    min_net_worth: Decimal | None = None
    final_net_worth: Decimal | None = None
    max_loan_to_portfolio: Decimal | None = None
    withdrawal_months: int | None = None


def compute_monthly_rates(
    cpi_cumulative: Sequence[Decimal],
    horizon: int,
    *,
    annual_rate_schedule: Sequence[Decimal] | None,
    fixed_annual_rate: Decimal | None,
    real_rate: bool,
) -> tuple[Decimal, ...]:
    """Compute the monthly debt interest rates consumed by the recurrences.

    ``real_rate=True`` applies ``annual / 12`` directly (the Part 49
    ``debt_interest_rate_is_real`` bypass).  Otherwise the rate is CPI-adjusted
    as ``(1 + annual / 12) * CPI[m-1] / CPI[m] - 1``, falling back to
    ``annual / 12`` when either CPI level is zero or when no prior level exists.
    """
    rates: list[Decimal] = []
    for month in range(horizon):
        if annual_rate_schedule is not None and month < len(annual_rate_schedule):
            annual_rate = annual_rate_schedule[month]
        else:
            annual_rate = fixed_annual_rate or _ZERO

        monthly_rate = annual_rate / Decimal("12")
        if real_rate or month == 0:
            rates.append(monthly_rate)
            continue

        cpi_curr = cpi_cumulative[month] if month < len(cpi_cumulative) else _ZERO
        cpi_prev = cpi_cumulative[month - 1] if month - 1 < len(cpi_cumulative) else _ZERO
        if cpi_curr == 0 or cpi_prev == 0:
            rates.append(monthly_rate)
        else:
            rates.append((_ONE + monthly_rate) * cpi_prev / cpi_curr - _ONE)
    return tuple(rates)


def _growth_factors(
    equity_prices: Sequence[Decimal],
    bond_prices: Sequence[Decimal],
    equity_weight: Decimal,
    horizon: int,
    expense_ratio: Decimal = _ZERO,
) -> tuple[Decimal, ...]:
    factors: list[Decimal] = []
    for month in range(horizon):
        equity_growth = equity_prices[month + 1] / equity_prices[month]
        bond_growth = bond_prices[month + 1] / bond_prices[month]
        weighted_growth = (
            equity_weight * equity_growth + (_ONE - equity_weight) * bond_growth
        )
        factors.append(weighted_growth - expense_ratio / Decimal("12"))
    return tuple(factors)


def _apply_final_value_target(
    final_value: Decimal,
    *,
    success: bool,
    failure_month: int | None,
    failure_state: str | None,
    final_loan: Decimal,
    months_simulated: int,
    final_value_target: Decimal | None,
    initial_wealth: Decimal | None,
    min_net_worth: Decimal | None = None,
    final_net_worth: Decimal | None = None,
    max_loan_to_portfolio: Decimal | None = None,
    withdrawal_months: int | None = None,
) -> DebtReferenceResult:
    if success and final_value_target is not None:
        if initial_wealth is None:
            raise ValueError("initial_wealth is required with final_value_target")
        success = final_value >= final_value_target * initial_wealth
    return DebtReferenceResult(
        final_value=final_value,
        success=success,
        failure_month=failure_month,
        failure_state=failure_state,
        final_loan=final_loan,
        months_simulated=months_simulated,
        min_net_worth=min_net_worth,
        final_net_worth=final_net_worth,
        max_loan_to_portfolio=max_loan_to_portfolio,
        withdrawal_months=withdrawal_months,
    )


def simulate_part49_reference(
    equity_prices: Sequence[Decimal],
    bond_prices: Sequence[Decimal],
    *,
    initial_value: Decimal,
    equity_weight: Decimal,
    withdrawal_rate: Decimal,
    loan_draw_rate: Decimal,
    monthly_rates: Sequence[Decimal],
    ltv_limit: Decimal,
    ltv_enforcement: bool,
    horizon: int,
    expense_ratio: Decimal = _ZERO,
    final_value_target: Decimal | None = None,
    initial_wealth: Decimal | None = None,
) -> DebtReferenceResult:
    """Run the Part 49 fixed-draw, monthly-rebalanced debt recurrence.

    Ordering per month: interest on the prior loan balance, fixed loan draw,
    portfolio withdrawal, LTV enforcement, failure detection, then market
    growth.  A period-``m`` failure reports month ``m + 1``.  Paying exactly
    the available portfolio without debt succeeds; with debt a zero portfolio
    fails.
    """
    with localcontext() as context:
        context.prec = 50

        portfolio_withdrawal = initial_value * withdrawal_rate / Decimal("12")
        loan_draw = initial_value * loan_draw_rate / Decimal("12")
        growth_factors = _growth_factors(
            equity_prices, bond_prices, equity_weight, horizon, expense_ratio
        )

        value = initial_value
        loan = _ZERO
        ltv_failure_month: int | None = None

        for month in range(horizon):
            if loan > 0:
                loan += loan * monthly_rates[month]
            is_terminal = month == horizon - 1
            failed_month = min(month + 1, horizon - 1)
            if not is_terminal:
                loan += loan_draw
                if portfolio_withdrawal > value:
                    return DebtReferenceResult(
                        final_value=_ZERO,
                        success=False,
                        failure_month=(
                            ltv_failure_month
                            if ltv_failure_month is not None
                            else failed_month
                        ),
                        failure_state=(
                            "ltv_exceeded"
                            if ltv_failure_month is not None
                            else "depleted"
                        ),
                        final_loan=loan,
                        months_simulated=failed_month,
                    )
                value -= portfolio_withdrawal

            if ltv_enforcement and loan > 0 and value > 0:
                ltv = loan / value
                if ltv > ltv_limit:
                    if ltv_limit >= _ONE:
                        loan -= value
                        value = _ZERO
                    else:
                        liquidation = (loan - ltv_limit * value) / (_ONE - ltv_limit)
                        if liquidation > value:
                            loan -= value
                            value = _ZERO
                        else:
                            value -= liquidation
                            loan -= liquidation
                            return DebtReferenceResult(
                                final_value=value,
                                success=False,
                                failure_month=(
                                    ltv_failure_month
                                    if ltv_failure_month is not None
                                    else failed_month
                                ),
                                failure_state=(
                                    "ltv_exceeded"
                                    if ltv_failure_month is not None
                                    else "margin_call_terminal"
                                ),
                                final_loan=loan,
                                months_simulated=failed_month,
                            )

            if value == 0 and loan > 0:
                return DebtReferenceResult(
                    final_value=_ZERO,
                    success=False,
                    failure_month=(
                        ltv_failure_month if ltv_failure_month is not None else failed_month
                    ),
                    failure_state=(
                        "ltv_exceeded" if ltv_failure_month is not None else "depleted"
                    ),
                    final_loan=loan,
                    months_simulated=failed_month,
                )

            if loan > ltv_limit * value and ltv_failure_month is None:
                ltv_failure_month = failed_month

            if month < horizon - 1:
                value *= growth_factors[month]

        return _apply_final_value_target(
            value,
            success=ltv_failure_month is None,
            failure_month=ltv_failure_month,
            failure_state="ltv_exceeded" if ltv_failure_month is not None else None,
            final_loan=loan,
            months_simulated=horizon,
            final_value_target=final_value_target,
            initial_wealth=initial_wealth,
        )


def simulate_part52_reference(
    equity_prices: Sequence[Decimal],
    bond_prices: Sequence[Decimal],
    *,
    initial_value: Decimal,
    equity_weight: Decimal,
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
    drawdown_threshold: Decimal,
    monthly_rates: Sequence[Decimal],
    ltv_limit: Decimal,
    ltv_enforcement: bool,
    horizon: int,
    final_value_target: Decimal | None = None,
    initial_wealth: Decimal | None = None,
) -> DebtReferenceResult:
    """Run the Part 52 timing-leverage debt recurrence.

    The recurrence tracks the portfolio value, loan balance, compound
    drawdown, and previous draw/repay amount.  Borrowing is triggered when the
    compound drawdown is at or below ``-drawdown_threshold``; repayment is
    triggered at a fresh ATH (compound drawdown exactly zero) while a loan is
    outstanding.  A period-``m`` failure reports month ``m + 1``.
    """
    with localcontext() as context:
        context.prec = 50

        budget = initial_value * withdrawal_rate / Decimal("12")
        growth_factors = _growth_factors(
            equity_prices, bond_prices, equity_weight, horizon
        )

        value = initial_value
        loan = _ZERO
        compound_drawdown = _ZERO
        previous_equity = equity_prices[0]
        min_net_worth = value - loan
        max_loan_to_portfolio = _ZERO
        ltv_failure_month: int | None = None

        for month in range(horizon):
            if loan > 0:
                loan += loan * monthly_rates[month]

            # S32 uses beginning-of-month net worth. Failure returns below
            # must not fold in the post-withdrawal value.
            nw_pre = value - loan
            if nw_pre < min_net_worth:
                min_net_worth = nw_pre

            is_terminal = month == horizon - 1
            failed_month = min(month + 1, horizon - 1)
            draw = _ZERO
            is_repayment = False

            if not is_terminal:
                if compound_drawdown <= -drawdown_threshold:
                    draw = budget * borrow_pct
                elif compound_drawdown == 0 and loan > 0:
                    is_repayment = True

                if draw > 0:
                    loan += draw

                cash_consumed = draw if draw < budget else budget
                portfolio_sale = budget - cash_consumed
                if portfolio_sale > value:
                    return DebtReferenceResult(
                        final_value=_ZERO,
                        success=False,
                        failure_month=(
                            ltv_failure_month
                            if ltv_failure_month is not None
                            else failed_month
                        ),
                        failure_state=(
                            "ltv_exceeded"
                            if ltv_failure_month is not None
                            else "depleted"
                        ),
                        final_loan=loan,
                        months_simulated=failed_month,
                        min_net_worth=min_net_worth,
                        final_net_worth=-loan,
                        max_loan_to_portfolio=max(max_loan_to_portfolio, Decimal("1.01")),
                        withdrawal_months=failed_month,
                    )
                if portfolio_sale > 0:
                    value -= portfolio_sale

                if is_repayment and loan > 0:
                    # Repayment of at most one budget: portfolio pays C + MIN(loan,C).
                    repayment = budget if budget < loan else loan
                    if repayment > value:
                        return DebtReferenceResult(
                            final_value=_ZERO,
                            success=False,
                            failure_month=(
                                ltv_failure_month
                                if ltv_failure_month is not None
                                else failed_month
                            ),
                            failure_state=(
                                "ltv_exceeded"
                                if ltv_failure_month is not None
                                else "depleted"
                            ),
                            final_loan=loan,
                            months_simulated=failed_month,
                            min_net_worth=min_net_worth,
                            final_net_worth=-loan,
                            max_loan_to_portfolio=max(
                                max_loan_to_portfolio, Decimal("1.01")
                            ),
                            withdrawal_months=failed_month,
                        )
                    value -= repayment
                    loan -= repayment

            loan_to_portfolio = loan / value if value > 0 else (
                Decimal("1.01") if loan > 0 else _ZERO
            )
            if loan_to_portfolio > max_loan_to_portfolio:
                max_loan_to_portfolio = loan_to_portfolio

            if ltv_enforcement and loan > 0 and value > 0:
                ltv = loan / value
                if ltv > ltv_limit:
                    if ltv_limit >= _ONE:
                        loan -= value
                        value = _ZERO
                    else:
                        liquidation = (loan - ltv_limit * value) / (_ONE - ltv_limit)
                        if liquidation > value:
                            loan -= value
                            value = _ZERO
                        else:
                            value -= liquidation
                            loan -= liquidation
                            return DebtReferenceResult(
                                final_value=value,
                                success=False,
                                failure_month=(
                                    ltv_failure_month
                                    if ltv_failure_month is not None
                                    else failed_month
                                ),
                                failure_state=(
                                    "ltv_exceeded"
                                    if ltv_failure_month is not None
                                    else "margin_call_terminal"
                                ),
                                final_loan=loan,
                                months_simulated=failed_month,
                                min_net_worth=min_net_worth,
                                final_net_worth=value - loan,
                                max_loan_to_portfolio=max_loan_to_portfolio,
                                withdrawal_months=failed_month,
                            )

            if value == 0 and loan > 0:
                return DebtReferenceResult(
                    final_value=_ZERO,
                    success=False,
                    failure_month=(
                        ltv_failure_month if ltv_failure_month is not None else failed_month
                    ),
                    failure_state=(
                        "ltv_exceeded" if ltv_failure_month is not None else "depleted"
                    ),
                    final_loan=loan,
                    months_simulated=failed_month,
                    min_net_worth=min_net_worth,
                    final_net_worth=-loan,
                    max_loan_to_portfolio=max_loan_to_portfolio,
                    withdrawal_months=failed_month,
                )

            if loan > ltv_limit * value and ltv_failure_month is None:
                ltv_failure_month = failed_month

            if month < horizon - 1:
                value *= growth_factors[month]

                equity_curr = (
                    equity_prices[month + 1]
                    if month + 1 < len(equity_prices)
                    else previous_equity
                )
                if previous_equity > 0:
                    raw_drawdown = (
                        (_ONE + compound_drawdown) * equity_curr / previous_equity - _ONE
                    )
                    compound_drawdown = raw_drawdown if raw_drawdown < 0 else _ZERO
                else:
                    compound_drawdown = _ZERO
                previous_equity = equity_curr

        final_net_worth = value - loan
        if final_net_worth < min_net_worth:
            min_net_worth = final_net_worth
        return _apply_final_value_target(
            value,
            success=ltv_failure_month is None,
            failure_month=ltv_failure_month,
            failure_state="ltv_exceeded" if ltv_failure_month is not None else None,
            final_loan=loan,
            months_simulated=horizon,
            final_value_target=final_value_target,
            initial_wealth=initial_wealth,
            min_net_worth=min_net_worth,
            final_net_worth=final_net_worth,
            max_loan_to_portfolio=max_loan_to_portfolio,
            withdrawal_months=horizon - 1,
        )


__all__ = [
    "DebtReferenceResult",
    "compute_monthly_rates",
    "simulate_part49_reference",
    "simulate_part52_reference",
]
