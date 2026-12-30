"""Numba-accelerated scalar trajectory kernels and growth-factor helpers.

This module provides float64 Numba kernels for monthly retirement
trajectories and the helpers that materialize price series and compute
growth factors from them.  The kernels reproduce the independent Decimal
oracle's monthly pipeline using float64 arithmetic:

    V_{m+1} = (V_m - C_m) * g_m

with withdrawal before growth in every period, including the last one.

Kernels cover fixed-real and net-cash-flow trajectories, constant
nominal withdrawals, buy-and-hold drift, and the Part 49 / Part 52 leverage
trajectories.  Growth-factor helpers cover static and time-varying
(glidepath) equity weights.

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

from decimal import Decimal

import numba
import numpy as np
from numpy.typing import NDArray


@numba.njit(cache=True)
def _simulate_trajectory_fixed_real(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal: float,
    horizon: int,
    out_values: NDArray[np.float64] | None = None,
    withdrawal_interval: int = 1,
) -> tuple[float, bool, int, float]:
    """Simulate one trajectory with the withdrawal-first recurrence::

        P(t) = (P(t-1) - W(t)) * (1 + R(t))    for t = 1 .. horizon

    The withdrawal precedes the growth in every period, and the return of the
    final period is compounded (the trajectory is reported at the *end* of the
    final month).  ``growth_factors[m]`` is ``1 + R(t)`` for the ``m``-th
    (0-based) period and is applied *after* the withdrawal, so all ``horizon``
    entries are used.  This matches the canonical ERN oracle.

    ``W(t)`` is ``withdrawal`` in periods ``m % withdrawal_interval == 0``
    (including period 0) and zero otherwise.  The default interval of one
    withdraws every month; twelve withdraws once a year.

    Depletion semantics match the Decimal oracle: when the portfolio value is
    insufficient to cover a due withdrawal, the remaining value is 0 (all
    holdings are sold).  The exact-boundary case (value == withdrawal) is NOT
    depleted — the withdrawal succeeds with remaining value 0.

    Parameters
    ----------
    growth_factors:
        Precomputed growth factors (length >= horizon), fee already embedded.
    initial_value:
        Portfolio value at the pre-retirement snapshot.
    withdrawal:
        Constant real withdrawal amount per due period.
    horizon:
        Number of withdrawal / growth periods.
    out_values:
        Optional destination for the value path (length ``horizon + 1``).
    withdrawal_interval:
        Number of periods between withdrawals (1 monthly, 12 annual).

    Returns
    -------
    tuple of (final_value, success, failure_month, post_withdrawal_value)

    On depletion, final_value is 0.0.  On success, failure_month is -1.
    """
    value = initial_value
    if out_values is not None:
        out_values[0] = value

    for m in range(horizon):
        due = withdrawal if m % withdrawal_interval == 0 else 0.0
        if value < due:
            return 0.0, False, m, 0.0

        value -= due
        value *= growth_factors[m]
        if out_values is not None:
            out_values[m + 1] = value

    return value, True, -1, value


@numba.njit(cache=True)
def _simulate_trajectory_fixed_real_net_flows(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal: float,
    flow_start_period: int,
    flow_end_period: int,
    external_monthly: float,
    horizon: int,
    out_values: NDArray[np.float64] | None = None,
    withdrawal_interval: int = 1,
) -> tuple[float, bool, int, float]:
    """Simulate the withdrawal-first recurrence with a signed external cash flow.

    The base withdrawal due in period ``m`` is ``withdrawal`` when
    ``m % withdrawal_interval == 0`` and zero otherwise.  During the external
    interval the net cash flow is ``N = due - external_monthly``.  A positive
    ``N`` is a net withdrawal; a negative ``N`` is a net contribution.  The
    signed amount is applied before growth, and it is never clamped.  Depletion
    occurs only when a positive ``N`` exceeds the available portfolio value.
    """
    value = initial_value
    if out_values is not None:
        out_values[0] = value

    for m in range(horizon):
        external = external_monthly if flow_start_period <= m < flow_end_period else 0.0
        due = withdrawal if m % withdrawal_interval == 0 else 0.0
        net_cash_flow = due - external

        if net_cash_flow > value:
            return 0.0, False, m, 0.0

        value -= net_cash_flow
        value *= growth_factors[m]
        if out_values is not None:
            out_values[m + 1] = value

    return value, True, -1, value


@numba.njit(cache=True)
def _simulate_trajectory_constant_nominal(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal_rate: float,
    horizon: int,
    out_values: NDArray[np.float64] | None = None,
) -> tuple[float, bool, int, float]:
    """Simulate one trajectory with withdrawals proportional to current value.

    Implements ``ConstantWithdrawalPolicy`` with one set of timing rules::

        V_0 = initial_value
        for m in 0 .. horizon-1:
            C_m = V_m * withdrawal_rate / 12
            if C_m > V_m: failure at period m
            V_{m+1} = (V_m - C_m) * growth_factors[m]

    The withdrawal precedes growth in every period, including the last one.
    ``out_values`` has length ``horizon + 1``: row 0 is the initial value and
    each later row is the value after that period's growth and before the next
    withdrawal.

    Parameters
    ----------
    growth_factors:
        Precomputed growth factors (length >= horizon).
    initial_value:
        Portfolio value at the initial row.
    withdrawal_rate:
        Annual withdrawal rate (e.g., 0.04 for 4%). Monthly rate is one
        twelfth of this value.
    horizon:
        Number of withdrawal / growth periods.
    out_values:
        Optional destination for the value path (length ``horizon + 1``).

    Returns
    -------
    tuple of (final_value, success, failure_month, final_value)

    On depletion, final_value is 0.0. On success, failure_month is -1.
    """
    value = initial_value
    rate_monthly = withdrawal_rate / 12.0
    if out_values is not None:
        out_values[0] = value

    for m in range(horizon):
        withdrawal = value * rate_monthly
        if withdrawal > value:
            return 0.0, False, m, 0.0

        value -= withdrawal
        value *= growth_factors[m]
        if out_values is not None:
            out_values[m + 1] = value

    return value, True, -1, value


@numba.njit(cache=True)
def _simulate_trajectory_buy_and_hold(
    equity_growth: NDArray[np.float64],
    bond_growth: NDArray[np.float64],
    initial_value: float,
    equity_weight: float,
    withdrawal: float,
    horizon: int,
    fee_annual: float = 0.0,
    out_values: NDArray[np.float64] | None = None,
    out_weights: NDArray[np.float64] | None = None,
    withdrawal_interval: int = 1,
) -> tuple[float, bool, int, float]:
    """Simulate one buy-and-hold trajectory with explicit unit/weight tracking.

    Buy-and-hold establishes the target equity/bond split once and never
    rebalances.  Withdrawals are funded by selling both holdings pro rata,
    which preserves the weights immediately before the withdrawal; between
    withdrawals the weights drift with the asset-specific returns::

        V_0 = initial_value,  w_0 = equity_weight
        fee_m = fee_annual / 12
        for m in 0 .. horizon-1:
            due = withdrawal if m % withdrawal_interval == 0 else 0
            if due > V_m: failure at period m
            g_e = equity_growth[m], g_b = bond_growth[m]
            G   = w_m * g_e + (1 - w_m) * g_b
            V_{m+1} = (V_m - due) * (G - fee_m)
            w_{m+1} = w_m * g_e / G

    Every period withdraws before growth and grows, including the final
    period.  The fee follows the additive convention: the monthly expense is
    subtracted from the blended gross return after the withdrawal.  Weight
    drift uses the gross blended return because the portfolio-level fee does
    not change the relative asset holdings.

    Parameters
    ----------
    equity_growth:
        Per-asset monthly equity growth factors ``P_{m+1} / P_m`` (length >=
        horizon).
    bond_growth:
        Per-asset monthly bond growth factors (length >= horizon).
    initial_value:
        Portfolio value at the initial row.
    equity_weight:
        Target equity allocation applied once at the start (0.0-1.0).
    withdrawal:
        Constant withdrawal amount per due period.
    horizon:
        Number of withdrawal / growth periods.
    fee_annual:
        Annual expense ratio applied as ``fee_annual / 12`` each period.
        ``0.0`` reproduces the fee-free recurrence exactly.
    out_values:
        Optional destination for the value path (length ``horizon + 1``).
    out_weights:
        Optional destination for the equity weight path (length
        ``horizon + 1``).
    withdrawal_interval:
        Number of periods between withdrawals (1 monthly, 12 annual).

    Returns
    -------
    tuple of (final_value, success, failure_month, final_value)

    On depletion, final_value is 0.0. On success, failure_month is -1.
    """
    value = initial_value
    weight = equity_weight
    fee_monthly = fee_annual / 12.0
    if out_values is not None:
        out_values[0] = value
    if out_weights is not None:
        out_weights[0] = weight

    for m in range(horizon):
        due = withdrawal if m % withdrawal_interval == 0 else 0.0
        if due > value:
            return 0.0, False, m, 0.0

        value -= due
        ge = equity_growth[m]
        gb = bond_growth[m]
        blended = weight * ge + (1.0 - weight) * gb
        if blended != 0.0:
            weight = weight * ge / blended
        value *= blended - fee_monthly
        if out_values is not None:
            out_values[m + 1] = value
        if out_weights is not None:
            out_weights[m + 1] = weight

    return value, True, -1, value


def _materialize_price_float(
    asset_classes: tuple[object, ...],
    price_series: dict[object, tuple[Decimal, ...]],
) -> NDArray[np.float64]:
    """Convert Decimal price series to a float64 array.

    This is the dataset-level materialization: prices depend only on the
    market trajectory, not on allocation weights.  Cache by
    ``(start_date, n_prices)``.

    Returns
    -------
    NDArray of float64, shape ``(n_assets, n_prices)``.
    """
    n_assets = len(asset_classes)
    n_prices = len(price_series[asset_classes[0]])

    prices_float = np.empty((n_assets, n_prices), dtype=np.float64)

    for j, asset_class in enumerate(asset_classes):
        series = price_series[asset_class]
        for m in range(n_prices):
            prices_float[j, m] = float(series[m])

    return prices_float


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
# Part52 Numba kernel
# ---------------------------------------------------------------------------

# Failure-reason codes returned by ``_simulate_part52`` (plain ints for
# ``numba.njit`` compatibility).  They let the executor reproduce the legacy
# pipeline / independent oracle terminal failure states instead of collapsing
# every failure to "depleted".
_PART52_SUCCESS = 0
_PART52_DEPLETED = 1
_PART52_MARGIN_CALL_TERMINAL = 3


@numba.njit(cache=True)
def _simulate_part52(
    growth_factors: NDArray[np.float64],
    monthly_rates: NDArray[np.float64],
    equity_prices: NDArray[np.float64],
    initial_value: float,
    withdrawal_monthly: float,
    threshold: float,
    borrow_pct: float,
    ltv_limit: float,
    horizon: int,
    ltv_enforcement: bool = True,
    out_values: NDArray[np.float64] | None = None,
    out_loan: NDArray[np.float64] | None = None,
    out_repay: NDArray[np.bool_] | None = None,
    out_draw: NDArray[np.float64] | None = None,
    out_metrics: NDArray[np.float64] | None = None,
    repays: bool = True,
    on_track_enabled: bool = False,
    on_track_portfolio_return: float = 0.04,
    on_track_loan_rate: float = 0.01,
    on_track_final_value_target: float = 0.25,
    out_ltv: NDArray[np.float64] | None = None,
    ltv_is_failure: bool = True,
) -> tuple[float, bool, int, float, int]:
    """Simulate one Part52 trajectory using the scalar recurrence.

    The recurrence follows the author's calculation for the article:
    compound real total-return drawdown, FFR-based interest accrual, loan
    draw/repay, cash-first consumption, and optional LTV enforcement.

    The final loop iteration is the terminal valuation point.  A path
    of 361 valuation months has 360 withdrawals, and its last month has only
    growth and interest.  Therefore the kernel accrues interest and
    records the terminal valuation at ``m == horizon - 1``, but performs no
    draw, withdrawal, or repayment there.

    Repayment is at most one monthly budget: the portfolio pays
    ``C + min(Y, C)`` and the loan ``Y`` falls by ``min(Y, C)``.  Reducing the
    loan without the corresponding portfolio outflow would contradict the author's
    balances.

    Parameters
    ----------
    growth_factors:
        Precomputed growth factors g_m = sum_j w_j * P_{j,m} / P_{j,m-1}.
        Length = horizon.  Entry m is used for the transition from month m to m+1.
    monthly_rates:
        Precomputed CPI-adjusted real monthly interest rates.
        Length = horizon.  Entry m is the rate for month m.
    equity_prices:
        Equity index levels P_{equity,m} for m = 0..horizon.
        Length = horizon + 1.
    initial_value:
        Portfolio value at month 0.
    withdrawal_monthly:
        Constant real monthly withdrawal C.
    threshold:
        Drawdown threshold (positive, e.g. 0.20).
    borrow_pct:
        Borrowing percentage (e.g. 0.4108).
    ltv_limit:
        Loan-to-value limit (e.g. 0.50).
    horizon:
        Number of valuation months.  Withdrawals occur in months
        ``0..horizon-2``; the last month is terminal.
    ltv_enforcement:
        When True, enforce LTV limit with forced liquidation and fail on
        unsatisfiable margin calls.  When False, observe LTV only (ERN
        canonical replication mode).

    Returns
    -------
    tuple of (final_value, success, failure_month, final_loan_balance, reason)

    ``reason`` is one of the ``_PART52_*`` codes.  On depletion, final_value is
    0.  On a terminal margin-call liquidation, final_value is the
    post-liquidation portfolio value and reason is
    ``_PART52_MARGIN_CALL_TERMINAL``.  On
    success, reason is ``_PART52_SUCCESS`` and failure_month is -1.

    ``out_metrics``, when provided, receives:
        [0] minimum beginning-of-month net worth
        [1] maximum post-withdrawal loan/gross-portfolio ratio
        [2] final net worth
        [3] 1.0 on gross survival, 0.0 otherwise
    """
    # --- Initial state (month 0) ---
    V = initial_value
    Y = 0.0
    cDD = 0.0
    eq_prev = equity_prices[0]
    min_nw = 1e300
    max_lp = 0.0
    if out_repay is not None:
        out_repay[0] = False
    if out_draw is not None:
        out_draw[0] = 0.0

    for m in range(horizon):
        # --- Interest accrual ---
        # Interest on PRIOR balance only (before new draw).
        if Y > 0.0:
            interest = Y * monthly_rates[m]
            Y += interest

        # Beginning-of-month balances are recorded before this month's flows.
        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y

        # Beginning-of-month net worth (portfolio minus loan), before the
        # cash-flow decision.
        nw_pre = V - Y
        if nw_pre < min_nw:
            min_nw = nw_pre

        # The final row is a terminal valuation, not a withdrawal month.
        is_terminal = m == horizon - 1
        draw = 0.0
        is_repay = False

        if not is_terminal:
            # --- Loan draw ---
            # BORROW condition: compound_dd <= -threshold
            # REPAY condition: compound_dd == 0 and loan_balance > 0
            on_track = False
            if on_track_enabled:
                n_remaining = horizon - 1 - m
                rp = (1.0 + on_track_portfolio_return) ** (1.0 / 12.0) - 1.0
                rl = (1.0 + on_track_loan_rate) ** (1.0 / 12.0) - 1.0
                portfolio_factor = (1.0 + rp) ** n_remaining
                if rp == 0.0:
                    spending_projection = withdrawal_monthly * n_remaining
                else:
                    spending_projection = (
                        withdrawal_monthly * (1.0 + rp)
                        * (portfolio_factor - 1.0) / rp
                    )
                projected = (
                    V * portfolio_factor - spending_projection
                    - Y * (1.0 + rl) ** n_remaining
                )
                on_track = projected > on_track_final_value_target * initial_value
            if (on_track_enabled and not on_track) or (
                not on_track_enabled and cDD <= -threshold
            ):
                draw = withdrawal_monthly * borrow_pct
            elif (on_track_enabled and on_track and Y > 0.0) or (
                not on_track_enabled and repays and cDD == 0.0 and Y > 0.0
            ):
                is_repay = True

            # Add draw to loan and cash balances
            if draw > 0.0:
                Y += draw

            # --- Withdrawal execution ---
            # Cash-first consumption, then portfolio sale.  A sale or
            # repayment that exceeds the portfolio cannot be paid.
            cash_consumed = min(draw, withdrawal_monthly)
            portfolio_sale = withdrawal_monthly - cash_consumed

            if portfolio_sale > V:
                if out_metrics is not None:
                    out_metrics[0] = min_nw
                    out_metrics[1] = max(max_lp, 1.01)
                    out_metrics[2] = -Y
                    out_metrics[3] = 0.0
                return 0.0, False, m + 1, Y, _PART52_DEPLETED

            if portfolio_sale > 0.0:
                V -= portfolio_sale

            # --- Loan repayment ---
            # Repayment = min(Y, C): at most one monthly budget.
            # The portfolio pays C for consumption AND the repayment.
            if repays and is_repay and Y > 0.0:
                repayment = withdrawal_monthly
                if repayment > Y:
                    repayment = Y
                if repayment > V:
                    if out_metrics is not None:
                        out_metrics[0] = min_nw
                        out_metrics[1] = max(max_lp, 1.01)
                        out_metrics[2] = -Y
                        out_metrics[3] = 0.0
                    return 0.0, False, m + 1, Y, _PART52_DEPLETED
                V -= repayment
                Y -= repayment

            if out_repay is not None:
                out_repay[m + 1] = is_repay
            if out_draw is not None:
                out_draw[m + 1] = draw

        # Post-withdrawal loan / gross portfolio, or 1.01 when no portfolio is
        # left to cover a loan.  Record it before any optional LTV liquidation so the
        # observed feasibility metric is not hidden by enforcement.
        lp = Y / V if V > 0.0 else (1.01 if Y > 0.0 else 0.0)
        if lp > max_lp:
            max_lp = lp
        if out_ltv is not None:
            out_ltv[m] = lp

        # --- LTV evaluation ---
        # The portfolio is valued at dataset[m]: it includes the growth of the
        # previous iteration and this month's withdrawal, but not gf[m], which
        # belongs to the next month.
        if ltv_enforcement and Y > 0.0 and V > 0.0:
            ltv = Y / V
            if ltv > ltv_limit:
                # At a 100% limit, any breach is unsatisfiable.
                if ltv_limit >= 1.0:
                    # Unsatisfiable: sell entire portfolio; the depleted
                    # portfolio is classified by the failure check below.
                    Y -= V
                    V = 0.0
                else:
                    # Margin call: liquidate to restore LTV to the limit.
                    liq = (Y - ltv_limit * V) / (1.0 - ltv_limit)
                    if liq > V:
                        Y -= V
                        V = 0.0
                    else:
                        V -= liq
                        Y -= liq
                        if ltv_is_failure:
                            # A satisfiable margin-call liquidation is terminal.
                            if out_metrics is not None:
                                out_metrics[0] = min_nw
                                out_metrics[1] = max_lp
                                out_metrics[2] = V - Y
                                out_metrics[3] = 0.0
                            return (
                                V,
                                False,
                                min(m + 1, horizon - 1),
                                Y,
                                _PART52_MARGIN_CALL_TERMINAL,
                            )

        # --- Failure detection ---
        # A zero portfolio without debt is a successful exact-boundary
        # payment; the next due withdrawal will fail.  With debt it is a
        # failure, as D023 requires.
        if V == 0.0 and Y > 0.0:
            if out_metrics is not None:
                out_metrics[0] = min_nw
                out_metrics[1] = max_lp
                out_metrics[2] = -Y
                out_metrics[3] = 0.0
            return 0.0, False, min(m + 1, horizon - 1), Y, _PART52_DEPLETED

        # --- Growth (implicit in price change) ---
        # Applied AFTER LTV evaluation.  gf[m] is the growth from
        # dataset[m] to dataset[m+1].
        # At the terminal month there is no next period; the value is already
        # the terminal portfolio.
        if m < horizon - 1:
            V *= growth_factors[m]

            # --- Compound drawdown for the next month ---
            # cDD = min(0, (1 + prev_cDD) * eq_curr / eq_prev - 1)
            eq_curr = equity_prices[m + 1] if m + 1 < len(equity_prices) else eq_prev
            if eq_prev > 0.0:
                raw = (1.0 + cDD) * (eq_curr / eq_prev) - 1.0
                cDD = min(0.0, raw)
            else:
                cDD = 0.0
            eq_prev = eq_curr

    final_nw = V - Y
    if final_nw < min_nw:
        min_nw = final_nw
    lp = Y / V if V > 0.0 else 1.01
    if lp > max_lp:
        max_lp = lp
    if out_metrics is not None:
        out_metrics[0] = min_nw
        out_metrics[1] = max_lp
        out_metrics[2] = final_nw
        out_metrics[3] = 1.0

    return V, True, -1, Y, _PART52_SUCCESS


@numba.njit(cache=True)
def _simulate_part49(
    growth_factors: NDArray[np.float64],
    monthly_rates: NDArray[np.float64],
    initial_value: float,
    portfolio_withdrawal: float,
    loan_draw: float,
    ltv_limit: float,
    horizon: int,
    ltv_enforcement: bool = True,
    out_values: NDArray[np.float64] | None = None,
    out_loan: NDArray[np.float64] | None = None,
    out_ltv: NDArray[np.float64] | None = None,
    ltv_is_failure: bool = True,
) -> tuple[float, bool, int, float, int]:
    """Simulate one Part 49 leverage trajectory using the scalar recurrence.

    Part 49 differs from Part 52 in its debt mechanics: the loan draw is a fixed
    monthly amount derived from initial wealth (``initial_wealth ×
    loan_draw_rate / 12``) rather than a drawdown-triggered decision, there is no
    compound-drawdown tracking, and there is no ATH-triggered repayment.

    Recurrence per month ``m``:
    1. Accrue interest on the prior loan balance: ``Y += Y · r_m``.
    2. Except in the last month, draw the fixed loan amount:
       ``Y += loan_draw``.
    3. Except in the last month, consume the draw from cash first, then sell
       ``portfolio_withdrawal`` of the portfolio: ``V -= portfolio_withdrawal``.
    4. LTV evaluation / enforcement.
    5. Failure detection.
    6. Apply the market growth factor to the remaining portfolio. Cached growth
       factors already subtract the monthly expense ratio.

    ``monthly_rates`` is precomputed by the executor and already reflects the
    ``debt_interest_rate_is_real`` convention (CPI bypass or CPI adjustment).

    Returns
    -------
    tuple of (final_value, success, failure_month, final_loan_balance, reason)

    ``reason`` uses the same ``_PART52_*`` codes as the Part 52 kernel.  On
    depletion, final_value is 0; on a terminal margin-call liquidation,
    final_value is the post-liquidation portfolio value.
    """
    V = initial_value
    Y = 0.0

    for m in range(horizon):
        # --- Interest accrual: prior balance only ---
        if Y > 0.0:
            Y += Y * monthly_rates[m]

        # Beginning-of-month balances are recorded before this month's flows.
        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y

        is_terminal = m == horizon - 1
        if not is_terminal:
            # --- Loan draw: fixed monthly draw ---
            Y += loan_draw

            # --- Withdrawal execution: cash-first, then portfolio ---
            if portfolio_withdrawal > V:
                return 0.0, False, m + 1, Y, _PART52_DEPLETED
            V -= portfolio_withdrawal

        # --- LTV evaluation ---
        lp = Y / V if V > 0.0 else (1.01 if Y > 0.0 else 0.0)
        if out_ltv is not None:
            out_ltv[m] = lp
        if ltv_enforcement and Y > 0.0 and V > 0.0:
            ltv = Y / V
            if ltv > ltv_limit:
                if ltv_limit >= 1.0:
                    # Unsatisfiable: sell entire portfolio; the depleted
                    # portfolio is classified by the failure check below.
                    Y -= V
                    V = 0.0
                else:
                    # Margin call: liquidate to restore LTV to the limit.
                    liq = (Y - ltv_limit * V) / (1.0 - ltv_limit)
                    if liq > V:
                        Y -= V
                        V = 0.0
                    else:
                        V -= liq
                        Y -= liq
                        if ltv_is_failure:
                            # Satisfiable liquidation is terminal.
                            return (
                                V,
                                False,
                                min(m + 1, horizon - 1),
                                Y,
                                _PART52_MARGIN_CALL_TERMINAL,
                            )

        # --- Failure detection ---
        # A zero portfolio without debt is a successful exact-boundary
        # payment; with debt it is a failure (D023).
        if V == 0.0 and Y > 0.0:
            return 0.0, False, min(m + 1, horizon - 1), Y, _PART52_DEPLETED

        # --- Growth (implicit in price change) ---
        if m < horizon - 1:
            V *= growth_factors[m]

    return V, True, -1, Y, _PART52_SUCCESS


@numba.njit(cache=True)
def _simulate_part49_buy_and_hold(
    equity_growth: NDArray[np.float64],
    bond_growth: NDArray[np.float64],
    monthly_rates: NDArray[np.float64],
    initial_value: float,
    equity_weight: float,
    portfolio_withdrawal: float,
    loan_draw: float,
    ltv_limit: float,
    horizon: int,
    ltv_enforcement: bool = True,
    out_values: NDArray[np.float64] | None = None,
    out_loan: NDArray[np.float64] | None = None,
    out_weights: NDArray[np.float64] | None = None,
    fee_monthly: float = 0.0,
    out_ltv: NDArray[np.float64] | None = None,
    ltv_is_failure: bool = True,
) -> tuple[float, bool, int, float, int]:
    """Simulate one leveraged buy-and-hold trajectory (Part 49 debt + drift).

    Combines the Part 49 fixed-draw debt recurrence (:func:`_simulate_part49`)
    with the buy-and-hold unit-tracking growth of
    :func:`_simulate_trajectory_buy_and_hold`: the target equity/bond split is
    established once and never rebalanced, so between withdrawals the weights
    drift with the asset-specific returns while the portfolio still carries the
    fixed Part 49 loan.

    Recurrence per month ``m``:
    1. Accrue interest on the prior loan balance: ``Y += Y · r_m``.
    2. Except in the last month, draw the fixed loan amount:
       ``Y += loan_draw``.
    3. Except in the last month, sell ``portfolio_withdrawal`` pro rata
       (weights preserved).
    4. LTV evaluation / enforcement.
    5. Failure detection.
    6. Apply the per-asset blend to the remaining portfolio, updating the
       drifting equity weight: ``G = w·ge + (1-w)·gb``, ``w = w·ge/G``,
       ``V *= G - fee_monthly`` (only for ``m < horizon - 1``). The fee does
       not change the asset weights, which drift using gross ``G``.

    ``monthly_rates`` is precomputed by the executor and already reflects the
    ``debt_interest_rate_is_real`` convention (CPI bypass or CPI adjustment).

    Returns
    -------
    tuple of (final_value, success, failure_month, final_loan_balance, reason)

    ``reason`` uses the same ``_PART52_*`` codes as the Part 49/52 kernels.  On
    depletion, final_value is 0; on a terminal margin-call liquidation,
    final_value is the post-liquidation portfolio value.
    """
    V = initial_value
    Y = 0.0
    w = equity_weight

    for m in range(horizon):
        # --- Interest accrual: prior balance only ---
        if Y > 0.0:
            Y += Y * monthly_rates[m]

        # Beginning-of-month balances are recorded before this month's flows.
        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y
        if out_weights is not None:
            out_weights[m] = w

        is_terminal = m == horizon - 1
        if not is_terminal:
            # --- Loan draw: fixed monthly draw ---
            Y += loan_draw

            # --- Withdrawal execution: pro-rata sale preserves the weights.
            if portfolio_withdrawal > V:
                return 0.0, False, m + 1, Y, _PART52_DEPLETED
            V -= portfolio_withdrawal

        # --- LTV evaluation ---
        lp = Y / V if V > 0.0 else (1.01 if Y > 0.0 else 0.0)
        if out_ltv is not None:
            out_ltv[m] = lp
        if ltv_enforcement and Y > 0.0 and V > 0.0:
            ltv = Y / V
            if ltv > ltv_limit:
                if ltv_limit >= 1.0:
                    # Unsatisfiable: sell entire portfolio; the depleted
                    # portfolio is classified by the failure check below.
                    Y -= V
                    V = 0.0
                else:
                    # Margin call: liquidate to restore LTV to the limit.
                    liq = (Y - ltv_limit * V) / (1.0 - ltv_limit)
                    if liq > V:
                        Y -= V
                        V = 0.0
                    else:
                        V -= liq
                        Y -= liq
                        if ltv_is_failure:
                            # Satisfiable liquidation is terminal.
                            return (
                                V,
                                False,
                                min(m + 1, horizon - 1),
                                Y,
                                _PART52_MARGIN_CALL_TERMINAL,
                            )

        # --- Failure detection ---
        # A zero portfolio without debt is a successful exact-boundary
        # payment; with debt it is a failure (D023).
        if V == 0.0 and Y > 0.0:
            return 0.0, False, min(m + 1, horizon - 1), Y, _PART52_DEPLETED

        # --- Growth: per-asset blend, weights drift endogenously ---
        if m < horizon - 1:
            ge = equity_growth[m]
            gb = bond_growth[m]
            blended = w * ge + (1.0 - w) * gb
            if blended != 0.0:
                w = w * ge / blended
            V *= blended - fee_monthly

    return V, True, -1, Y, _PART52_SUCCESS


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
