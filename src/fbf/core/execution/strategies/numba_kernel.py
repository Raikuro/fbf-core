"""Numba-accelerated scalar trajectory kernels and growth-factor helpers.

This module provides float64 Numba kernels for monthly retirement
trajectories and the helpers that materialize price series and compute
growth factors from them.  The kernels reproduce the independent Decimal
oracle's monthly pipeline using float64 arithmetic:

    V_{m+1} = (V_m - C_m) * g_m

with withdrawal before growth in every period, including the last one.

``_simulate_spending`` runs every study whose portfolio pays for spending:
fixed-real withdrawals with or without external flows, constant percentage
withdrawals, buy and hold, and the loans of Parts 49 and 52.  ``_simulate_loans``
runs the loans taken at the start and invested.  Growth-factor helpers cover
static and time-varying (glidepath) equity weights.

The engine fails at month ``m`` when the portfolio cannot cover the
withdrawal; on depletion the remaining value is 0, matching the Decimal
oracle.  The exact-boundary case (value == withdrawal) is not depleted.

Limitations
-----------
- Float64 precision (~1e-15 per step) — not bit-exact with the independent
  Decimal oracle.
- Fees enter as an additive monthly deduction from growth; there are no
  transaction costs or taxes.
"""

from __future__ import annotations

import numba
import numpy as np
from numpy.typing import NDArray


def _compute_growth_factors_numpy(
    weights_float: NDArray[np.float64],
    prices_float: NDArray[np.float64],
    horizon: int,
    fee_annual: float = 0.0,
) -> NDArray[np.float64]:
    """Compute growth factors using vectorized NumPy operations (with fee embedded).

    Parameters
    ----------
    weights_float:
        Float64 array of target allocation weights, shape (n_assets,).
    prices_float:
        Float64 array of price series, shape (n_assets, n_prices).
    horizon:
        Number of months to simulate.
    fee_annual:
        Annual fee (e.g., 0.0005 for 0.05%). Applied monthly as fee_annual/12.

    Returns
    -------
    NDArray of float64 growth factors, length = horizon.
    """
    n_prices = prices_float.shape[1]
    n_growth = min(horizon, n_prices - 1)

    ratios = prices_float[:, 1:] / prices_float[:, :-1]
    # Not np.dot: OpenBLAS has other code for each processor, and with some of them the last digit
    # of a month depends on the length of the series. A batch must give the same as the whole study.
    growth = np.zeros(ratios.shape[1], dtype=np.float64)
    for weight, ratio in zip(weights_float, ratios, strict=True):
        growth += weight * ratio

    growth_factors = np.ones(horizon, dtype=np.float64)
    fee_monthly = fee_annual / 12.0
    growth_factors[:n_growth] = growth[:n_growth] - fee_monthly

    return growth_factors


@numba.njit(cache=True)
def compute_growth_factors_varying_weights_batch(
    equity_weights: NDArray[np.float64],
    equity_prices: NDArray[np.float64],
    bond_prices: NDArray[np.float64],
    horizon: int,
    fee_annual: float = 0.0,
) -> NDArray[np.float64]:
    """Batched version: compute growth factors for multiple sequences at once (with fee embedded).

    Parameters
    ----------
    equity_weights:
        2D array of shape (batch, horizon) with equity weights per month.
    equity_prices:
        2D array of shape (batch, n_prices) with equity index levels.
    bond_prices:
        2D array of shape (batch, n_prices) with bond index levels.
    horizon:
        Number of months to simulate.
    fee_annual:
        Annual fee (e.g., 0.0005 for 0.05%). Applied monthly as fee_annual/12.

    Returns
    -------
    2D array of shape (batch, horizon) with growth factors for each sequence.
    """
    batch_size, n_prices = equity_prices.shape
    n_growth = min(horizon, n_prices - 1)

    # Compute returns for all sequences at once
    equity_returns = equity_prices[:, 1:] / equity_prices[:, :-1]  # (batch, n_prices-1)
    bond_returns = bond_prices[:, 1:] / bond_prices[:, :-1]  # (batch, n_prices-1)

    # Equity weights for the growth months
    weights = equity_weights[:, :n_growth]  # (batch, n_growth)

    # Vectorized computation
    eq_ret = equity_returns[:, :n_growth]  # (batch, n_growth)
    bd_ret = bond_returns[:, :n_growth]    # (batch, n_growth)

    fee_monthly = fee_annual / 12.0

    growth_factors = np.ones((batch_size, horizon), dtype=np.float64)
    growth_factors[:, :n_growth] = weights * eq_ret + (1.0 - weights) * bd_ret - fee_monthly

    return growth_factors


# ---------------------------------------------------------------------------
# Spending kernel
# ---------------------------------------------------------------------------

# Reasons returned by ``_simulate_spending``, as plain integers for Numba.
_SPENDING_SUCCESS = 0
_SPENDING_DEPLETED = 1
_SPENDING_MARGIN_CALL_TERMINAL = 3


@numba.njit(cache=True)
def _sell_to_ltv_limit(
    value: float, loan: float, ltv_limit: float
) -> tuple[float, float, bool]:
    """Return the portfolio and the loan after the forced sale, and whether it was enough.

    When no sale can restore the limit, the whole portfolio goes to the loan.  At a limit
    of 100 % that is always the case.
    """
    if ltv_limit < 1.0:
        sale = (loan - ltv_limit * value) / (1.0 - ltv_limit)
        if sale <= value:
            return value - sale, loan - sale, True
    return 0.0, loan - value, False


@numba.njit(cache=True)
def _projected_net_worth(
    value: float,
    loan: float,
    withdrawal: float,
    months: int,
    monthly_return: float,
    monthly_loan_rate: float,
) -> float:
    """Return the net worth after *months* withdrawals, with constant rates."""
    growth = (1.0 + monthly_return) ** months
    if monthly_return == 0.0:
        spending = withdrawal * months
    else:
        spending = withdrawal * (1.0 + monthly_return) * (growth - 1.0) / monthly_return
    return value * growth - spending - loan * (1.0 + monthly_loan_rate) ** months


@numba.njit(cache=True)
def _simulate_spending(
    growth_factors: NDArray[np.float64],
    buy_and_hold: tuple[NDArray[np.float64], float, float] | None,
    initial_value: float,
    withdrawal: float,
    withdrawal_interval: int,
    withdrawal_share: float | None,
    external_flow: tuple[float, int, int] | None,
    horizon: int,
    out_values: NDArray[np.float64],
    out_weights: NDArray[np.float64] | None,
    loan_terms: tuple[NDArray[np.float64], float, NDArray[np.float64]] | None,
    ltv_rule: tuple[float, bool, bool, NDArray[np.float64]] | None,
    triggers: tuple[NDArray[np.float64], float, bool] | None,
    on_track: tuple[float, float, float] | None,
    out_loan_flows: tuple[NDArray[np.float64], NDArray[np.bool_]] | None,
) -> tuple[float, bool, int, float, int]:
    """Simulate a portfolio that pays for spending, with or without a loan.

    ``horizon`` is the number of monthly rows.  Row 0 is before retirement and the last
    row is only a valuation, so there are ``horizon - 1`` withdrawals and months of
    growth.  Recurrence per month ``m``:

    1. Add the interest of the month to the loan, and record the row.
    2. Except in the last month, draw from the loan and pay the withdrawal.
    3. Part 52 only: repay the loan with at most one more ``withdrawal``.
    4. Check the LTV, with a forced sale if the study asks for it.
    5. Except in the last month, apply the growth.

    A payment equal to the portfolio leaves 0 and is not a failure without a loan (D023).

    Numba compiles one version for each combination of arguments that are ``None``, and
    leaves out the code that they do not need.  The number of arguments and how they are
    passed decide what a call costs, so pass all of them, and by position (D053).

    Parameters
    ----------
    growth_factors:
        Growth from month ``m`` to ``m + 1``, minus the fee.  With ``buy_and_hold``, that of
        equity only, without the fee.
    buy_and_hold:
        ``(bond_growth, equity_weight, fee_monthly)`` for a portfolio that never rebalances:
        the growth of bonds, the first weight of equity, which then drifts, and the fee,
        which does not change the weights.
    withdrawal, withdrawal_interval:
        What the portfolio pays, and how many months pass between payments, from month 0.
        With ``triggers`` it is the whole spending, a part of which the loan can pay.
    withdrawal_share:
        Share of the current value to withdraw each month, instead of ``withdrawal``.
    external_flow:
        ``(amount, start, end)``: money that comes in, or goes out if negative, in the
        months ``start <= m < end``.
    out_values, out_weights:
        Portfolio and equity weight of each row, before its flows.
    loan_terms:
        ``(monthly_rates, loan_draw, out_loan)``: the real interest rate of each month, what
        the loan pays each month that it borrows, which never enters the portfolio, and
        the loan of each row, before its flows.  It borrows every month without ``triggers``.
    ltv_rule:
        ``(ltv_limit, ltv_enforcement, ltv_is_failure, out_ltv)``, always with
        ``loan_terms``: the maximum LTV after the flows, whether passing it forces a sale,
        whether that sale ends the path, and the LTV of each month before a sale, which is
        1.01 for a loan without portfolio.  Without a forced sale the caller reads it.
    triggers:
        ``(equity_prices, drawdown_threshold, repays)`` of Part 52: borrow while the fall of
        the index from its highest level since month 0 is at least the threshold, and with
        ``repays``, repay when it is back at that level.
    on_track:
        ``(portfolio_return, loan_rate, final_value_target)``, all annual, always with
        ``triggers``, which it replaces: borrow only while the projection of
        ``OnTrackRule`` misses the target, and repay when it does not.
    out_loan_flows:
        ``(draws, repayments)``, always with ``triggers``: the draw of month ``m``, and
        whether it repaid, in row ``m + 1``.  Row 0 is not written.

    Returns
    -------
    tuple of (final_value, success, failure_month, final_loan, reason)

    A failure in month ``m`` has the failure month ``m + 1``, or the last row; success has
    -1.  ``reason`` is one of ``_SPENDING_*``.  The final value is 0 when the portfolio runs
    out, and what is left after the sale in a margin call.
    """
    value = initial_value
    weight = 0.0 if buy_and_hold is None else buy_and_hold[1]
    loan = 0.0
    loan_draw = 0.0 if loan_terms is None else loan_terms[1]
    drawdown = 0.0
    last = horizon - 1
    monthly_return = monthly_loan_rate = 0.0
    if on_track is not None:
        monthly_return = (1.0 + on_track[0]) ** (1.0 / 12.0) - 1.0
        monthly_loan_rate = (1.0 + on_track[1]) ** (1.0 / 12.0) - 1.0

    # Take an array out of its tuple next to its use, without a branch between both: otherwise
    # Numba counts its references every month, which makes a study of Part 49 3 % slower.
    for m in range(horizon):
        failure_month = min(m + 1, last)
        if loan_terms is not None:
            if loan > 0.0:
                monthly_rates = loan_terms[0]
                loan += loan * monthly_rates[m]
            out_loan = loan_terms[2]
            out_loan[m] = loan
        out_values[m] = value
        if out_weights is not None:
            out_weights[m] = weight

        if m < last:
            due = withdrawal if m % withdrawal_interval == 0 else 0.0
            if withdrawal_share is not None:
                due = value * withdrawal_share
            if external_flow is not None:
                amount, start, end = external_flow
                if start <= m < end:
                    due -= amount

            borrows = True
            repays_now = False
            if triggers is not None:
                _, drawdown_threshold, repays = triggers
                if on_track is not None:
                    projected = _projected_net_worth(
                        value, loan, withdrawal, last - m, monthly_return, monthly_loan_rate
                    )
                    borrows = projected <= on_track[2] * initial_value
                    repays_now = not borrows and loan > 0.0
                else:
                    borrows = drawdown <= -drawdown_threshold
                    repays_now = not borrows and repays and drawdown == 0.0 and loan > 0.0
                if borrows:
                    due -= min(loan_draw, withdrawal)
            if loan_terms is not None and borrows:
                loan += loan_draw
            if due > value:
                return 0.0, False, failure_month, loan, _SPENDING_DEPLETED
            value -= due
            if triggers is not None and repays_now:
                repayment = min(withdrawal, loan)
                if repayment > value:
                    return 0.0, False, failure_month, loan, _SPENDING_DEPLETED
                value -= repayment
                loan -= repayment
            if out_loan_flows is not None:
                draws, repayments = out_loan_flows
                draws[m + 1] = loan_draw if borrows else 0.0
                repayments[m + 1] = repays_now

        if ltv_rule is not None:
            ltv_limit, ltv_enforcement, ltv_is_failure, _ = ltv_rule
            ltv = loan / value if value > 0.0 else (1.01 if loan > 0.0 else 0.0)
            out_ltv = ltv_rule[3]
            out_ltv[m] = ltv
            if ltv_enforcement and ltv > ltv_limit:
                value, loan, is_enough = _sell_to_ltv_limit(value, loan, ltv_limit)
                if is_enough and ltv_is_failure:
                    return value, False, failure_month, loan, _SPENDING_MARGIN_CALL_TERMINAL
            if value == 0.0 and loan > 0.0:
                return 0.0, False, failure_month, loan, _SPENDING_DEPLETED

        if m < last:
            if buy_and_hold is None:
                value *= growth_factors[m]
            else:
                bond_growth, _, fee_monthly = buy_and_hold
                blended = weight * growth_factors[m] + (1.0 - weight) * bond_growth[m]
                if blended != 0.0:
                    weight = weight * growth_factors[m] / blended
                value *= blended - fee_monthly
            if triggers is not None:
                equity_prices = triggers[0]
                change = equity_prices[m + 1] / equity_prices[m]
                drawdown = min(0.0, (1.0 + drawdown) * change - 1.0)

    return value, True, -1, loan, _SPENDING_SUCCESS


# ---------------------------------------------------------------------------
# Loans to invest kernel
# ---------------------------------------------------------------------------

_LOANS_SUCCESS = 0
_LOANS_DEPLETED = 1
_LOANS_LTV_EXCEEDED = 2
_LOANS_MARGIN_CALL_TERMINAL = 3
_LOANS_DEBT_NOT_COVERED = 4


@numba.njit(cache=True)
def _portfolio_after_forced_sales(
    V: float,
    debts: NDArray[np.float64],
    limits: NDArray[np.float64],
    forces_sale: NDArray[np.bool_],
) -> float:
    """Return the portfolio left when every loan that forces a sale is back at its limit.

    Repaying the debts ``Y_l`` of the loans ``S`` leaves ``V2 = V - sum_S(Y_l - limit_l * V2)``.
    That sale can take another loan above its limit, which then joins ``S``.
    """
    sells = np.zeros(len(debts), dtype=np.bool_)
    after = V
    changed = True
    while changed:
        changed = False
        for loan in range(len(debts)):
            if forces_sale[loan] and not sells[loan] and debts[loan] > limits[loan] * after:
                sells[loan] = True
                changed = True
        if changed:
            left = V
            kept = 1.0
            for loan in range(len(debts)):
                if sells[loan]:
                    left -= debts[loan]
                    kept -= limits[loan]
            if left <= 0.0 or kept <= 0.0:
                return 0.0
            after = left / kept
    return after


@numba.njit(cache=True)
def _simulate_loans(
    growth_factors: NDArray[np.float64],
    inflation_factors: NDArray[np.float64],
    own: float,
    amounts: NDArray[np.float64],
    monthly_rates: NDArray[np.float64],
    is_real: NDArray[np.bool_],
    term_months: NDArray[np.int64],
    forces_sale: NDArray[np.bool_],
    is_failure: NDArray[np.bool_],
    limits: NDArray[np.float64],
    withdrawal: float,
    withdrawal_interval: int,
    horizon: int,
    out_values: NDArray[np.float64],
    out_debt: NDArray[np.float64],
) -> tuple[float, int, int, int]:
    """Simulate a rebalanced portfolio bought with own money and loans.

    Every amount is real.  ``monthly_rates[loan, m]`` is the monthly rate of
    each loan in month ``m``.  Recurrence per month ``m``:
    1. Except in month 0, add the interest of each loan.  The real debt of a nominal
       rate also falls with ``inflation_factors[m] = CPI[m-1] / CPI[m]``.
    2. Except in the last month, pay the withdrawal and then, from month 1, the
       instalment of each loan with a term (``term_months > 0``).  Calculating it from
       the debt and the payments left gives a constant payment in the money of the loan.
    3. Force the sales that bring each loan back to its limit.  A loan counts alone.
    4. Look for the first loan above its limit that is a failure without a sale.
    5. Apply the growth factor, which already subtracts the fee.

    Returns
    -------
    tuple of (final_net_worth, failure_month, reason, months)

    ``failure_month`` is -1 on success.  The net worth is 0 when the portfolio runs out.
    """
    count = len(amounts)
    debts = own * amounts
    V = float(own + debts.sum())
    last = horizon - 1
    failure_month = -1
    reason = _LOANS_SUCCESS

    for m in range(horizon):
        if m > 0:
            for loan in range(count):
                debts[loan] *= 1.0 + monthly_rates[loan, m]
                if not is_real[loan]:
                    debts[loan] *= inflation_factors[m]
        out_values[m] = V
        out_debt[m] = debts.sum()
        month = min(m + 1, last)

        if m < last:
            due = withdrawal if m % withdrawal_interval == 0 else 0.0
            if due > V:
                return _loans_stop(0.0, month, _LOANS_DEPLETED, failure_month, reason, m)
            V -= due
            if m > 0:
                for loan in range(count):
                    payments = term_months[loan] - (m - 1)
                    if payments < 1 or debts[loan] == 0.0:
                        continue
                    rate = monthly_rates[loan, m]
                    if payments == 1:
                        due = debts[loan]
                    elif abs(rate) < 1e-12:
                        # A near-zero float sum (e.g. 0.06 - 0.02 - 0.04) would make the
                        # formula divide by zero or lose precision.
                        due = debts[loan] / payments
                    else:
                        # The debt already has the interest of this month.
                        before = debts[loan] / (1.0 + rate)
                        due = before * rate / (1.0 - (1.0 + rate) ** -payments)
                    if due > V:
                        return _loans_stop(
                            0.0, month, _LOANS_DEPLETED, failure_month, reason, m
                        )
                    V -= due
                    debts[loan] -= due

        after = _portfolio_after_forced_sales(V, debts, limits, forces_sale)
        if after < V:
            ends = False
            for loan in range(count):
                allowed = limits[loan] * after
                if forces_sale[loan] and debts[loan] > allowed:
                    debts[loan] = allowed
                    ends = ends or is_failure[loan]
            V = after
            if ends and V > 0.0:
                return _loans_stop(
                    V - debts.sum(),
                    month,
                    _LOANS_MARGIN_CALL_TERMINAL,
                    failure_month,
                    reason,
                    m,
                )
            if V == 0.0:
                return _loans_stop(0.0, month, _LOANS_DEPLETED, failure_month, reason, m)
        if V == 0.0 and debts.sum() > 0.0:
            return _loans_stop(0.0, month, _LOANS_DEPLETED, failure_month, reason, m)

        if reason == _LOANS_SUCCESS:
            for loan in range(count):
                if (
                    is_failure[loan]
                    and not forces_sale[loan]
                    and debts[loan] > limits[loan] * V
                ):
                    reason = _LOANS_LTV_EXCEEDED
                    failure_month = month
        if m < last:
            V *= growth_factors[m]

    net_worth = V - debts.sum()
    if reason == _LOANS_SUCCESS and net_worth < 0.0:
        return net_worth, last, _LOANS_DEBT_NOT_COVERED, horizon
    return net_worth, failure_month, reason, horizon


@numba.njit(cache=True)
def _loans_stop(
    net_worth: float,
    month: int,
    stop_reason: int,
    failure_month: int,
    reason: int,
    m: int,
) -> tuple[float, int, int, int]:
    """Return the result of a path that ends in month ``m``; an earlier failure wins."""
    if reason == _LOANS_SUCCESS:
        return net_worth, month, stop_reason, m + 1
    return net_worth, failure_month, reason, m + 1
