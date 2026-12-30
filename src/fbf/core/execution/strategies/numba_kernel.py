"""Numba-accelerated scalar trajectory kernels and growth-factor helpers.

This module provides float64 Numba kernels for monthly retirement
trajectories and the helpers that materialize price series and compute
growth factors from them.  The kernels reproduce the independent Decimal
oracle's monthly pipeline using float64 arithmetic:

    V_{m+1} = (V_m - C_m) * g_m

with withdrawal before growth and growth applied only for ``m < horizon - 1``
unless the kernel's documented recurrence states otherwise.

Kernels cover fixed-real and net-cash-flow trajectories, constant
nominal withdrawals, escalating withdrawals, buy-and-hold drift, and the
Part 49 / Part 52 leverage trajectories.  Growth-factor helpers cover static
and time-varying (glidepath) equity weights.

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
    """Simulate one trajectory with constant nominal withdrawal (beginning-of-period).

    Implements ConstantWithdrawalPolicy: the withdrawal is a percentage of the
    current portfolio value, then growth is applied.

    Recurrence:
        V_0 = initial_value
        For m in 0..horizon-1:
            C_m = V_m * withdrawal_rate / 12
            If C_m > V_m: failure at month m
            V_m' = V_m - C_m = V_m * (1 - withdrawal_rate/12)
            If m < horizon - 1: V_{m+1} = V_m' * growth_factors[m]
        Final value = V_horizon (after last withdrawal, no growth)

    Parameters
    ----------
    growth_factors:
        Precomputed growth factors (length = horizon).  Only entries
        0..horizon-2 are used; the last entry is ignored.
    initial_value:
        Portfolio value at month 0.
    withdrawal_rate:
        Annual withdrawal rate (e.g., 0.04 for 4%). Monthly rate = withdrawal_rate/12.
    horizon:
        Number of months to simulate.

    Returns
    -------
    tuple of (final_value, success, failure_month, post_withdrawal_value)

    On depletion, final_value is 0.0. On success, failure_month is -1.
    """
    value = initial_value
    rate_monthly = withdrawal_rate / 12.0
    factor = 1.0 - rate_monthly

    for m in range(horizon):
        # Withdrawal scales with current portfolio value
        withdrawal_monthly = value * rate_monthly

        # Depletion check: withdrawal exceeds portfolio value
        if withdrawal_monthly > value:
            return 0.0, False, m, 0.0

        # Apply withdrawal
        value = value * factor
        if out_values is not None:
            out_values[m] = value

        # Apply growth (except for the last month)
        if m < horizon - 1:
            value *= growth_factors[m]

    return value, True, -1, value


@numba.njit(cache=True)
def _simulate_trajectory_escalating(
    growth_factors: NDArray[np.float64],
    initial_value: float,
    withdrawal_rate: float,
    escalation_rate: float,
    horizon: int,
    annual: bool,
    out_values: NDArray[np.float64] | None = None,
) -> tuple[float, bool, int, float]:
    """Simulate one trajectory with an annually escalating withdrawal schedule.

    Matches ``EscalatingWithdrawalPolicy``: the withdrawal is a fixed,
    value-independent amount derived from the *initial* value,

        C_year = initial_value * withdrawal_rate * (1 + escalation_rate) ** year

    where ``year = m // 12``.  With ``annual=True`` a single lump withdrawal is
    taken at each annual boundary (``m % 12 == 0``) and zero otherwise; with
    ``annual=False`` the annual amount is divided by twelve and taken every
    month.

    The recurrence follows the beginning-of-period convention used
    by the other Numba kernels::

        V_0 = initial_value
        C_m = schedule(m)
        if C_m > V_m: failure at month m
        V_{m+1} = (V_m - C_m) * growth_factors[m]     (growth only for m < horizon-1)

    Parameters
    ----------
    growth_factors:
        Precomputed growth factors (length = horizon).  Only entries
        ``0..horizon-2`` are used; the last entry is ignored.
    initial_value:
        Portfolio value at month 0 (the withdrawal base).
    withdrawal_rate:
        Initial annual withdrawal rate (e.g. ``0.035`` for 3.5%).
    escalation_rate:
        Annual escalation rate (e.g. ``0.02`` for 2%).
    horizon:
        Number of months to simulate.
    annual:
        ``True`` for one lump sum per year, ``False`` for monthly twelfth.

    Returns
    -------
    tuple of (final_value, success, failure_month, post_withdrawal_value)

    On depletion, final_value is 0.0.  On success, failure_month is -1.

    The timing rules encoded here (first annual lump at ``m = 0``, withdrawal
    before growth, no growth after the final withdrawal, and the depletion
    boundary) are intentional strategy semantics documented in
    ``docs/DESIGN.md`` ("Withdrawal Timing Semantics"), and pinned by the
    independent-recurrence and schedule-contract tests in
    ``tests/unit/strategies/test_numba_escalating.py``.
    """
    value = initial_value
    base_annual = initial_value * withdrawal_rate

    for m in range(horizon):
        year = m // 12
        escalated = base_annual * (1.0 + escalation_rate) ** year

        if annual and m % 12 != 0:
            withdrawal = 0.0
        elif annual:
            withdrawal = escalated
        else:
            withdrawal = escalated / 12.0

        if withdrawal > value:
            return 0.0, False, m, 0.0

        value -= withdrawal
        if out_values is not None:
            out_values[m] = value

        if m < horizon - 1:
            value *= growth_factors[m]

    return value, True, -1, value


@numba.njit(cache=True)
def _simulate_trajectory_buy_and_hold(
    equity_growth: NDArray[np.float64],
    bond_growth: NDArray[np.float64],
    initial_value: float,
    equity_weight: float,
    withdrawal_monthly: float,
    horizon: int,
    fee_annual: float = 0.0,
    out_values: NDArray[np.float64] | None = None,
    out_weights: NDArray[np.float64] | None = None,
) -> tuple[float, bool, int, float]:
    """Simulate one buy-and-hold trajectory with explicit unit/weight tracking.

    Buy-and-hold establishes the target equity/bond split once and never
    rebalances.  Withdrawals are funded by selling both holdings pro rata,
    which preserves the weights immediately before the withdrawal; between
    withdrawals the weights drift with the asset-specific returns::

        V_0 = initial_value,  w_0 = equity_weight
        fee_m = fee_annual / 12
        for m in 0 .. horizon-1:
            if withdrawal_monthly > V_m: failure at month m
            V_m <- V_m - withdrawal_monthly          (pro rata: w unchanged)
            if m < horizon - 1:
                g_e = equity_growth[m], g_b = bond_growth[m]
                G   = w_m * g_e + (1 - w_m) * g_b
                w_{m+1} = w_m * g_e / G
                V_{m+1} = V_m * (G - fee_m)

    The fee follows the additive convention: the monthly expense is
    subtracted from the blended gross return *after* the withdrawal.  Weight
    drift uses the gross blended return because the portfolio-level fee does
    not change the relative asset holdings.  The recurrence follows the same
    beginning-of-period convention as the other Numba kernels (withdrawal
    before growth, growth only for ``m < horizon - 1``); the target allocation
    is applied once before the first growth period.

    Parameters
    ----------
    equity_growth:
        Per-asset monthly equity growth factors ``P_{m+1} / P_m`` (length =
        horizon).  Only entries ``0..horizon-2`` are used.
    bond_growth:
        Per-asset monthly bond growth factors (length = horizon).
    initial_value:
        Portfolio value at month 0 (the withdrawal base).
    equity_weight:
        Target equity allocation applied once at the start (0.0-1.0).
    withdrawal_monthly:
        Constant monthly withdrawal amount.
    horizon:
        Number of months to simulate.
    fee_annual:
        Annual expense ratio applied as ``fee_annual / 12`` each growth period.
        ``0.0`` reproduces the fee-free recurrence exactly.

    Returns
    -------
    tuple of (final_value, success, failure_month, post_withdrawal_value)

    On depletion, final_value is 0.0.  On success, failure_month is -1.
    """
    value = initial_value
    weight = equity_weight
    fee_monthly = fee_annual / 12.0

    for m in range(horizon):
        if withdrawal_monthly > value:
            return 0.0, False, m, 0.0

        value -= withdrawal_monthly
        if out_values is not None:
            out_values[m] = value
        if out_weights is not None:
            out_weights[m] = weight

        if m < horizon - 1:
            ge = equity_growth[m]
            gb = bond_growth[m]
            blended = weight * ge + (1.0 - weight) * gb
            if blended != 0.0:
                weight = weight * ge / blended
            value *= blended - fee_monthly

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

    for m in range(horizon):
        # --- Interest accrual ---
        # Interest on PRIOR balance only (before new draw).
        if Y > 0.0:
            interest = Y * monthly_rates[m]
            Y += interest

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
            # Cash-first consumption, then portfolio sale.
            cash_consumed = min(draw, withdrawal_monthly)
            portfolio_sale = withdrawal_monthly - cash_consumed

            if portfolio_sale > 0.0:
                V -= portfolio_sale
                if V < 0.0:
                    V = 0.0

            # --- Loan repayment ---
            # Repayment = min(Y, C): at most one monthly budget.
            # The portfolio pays C for consumption AND the repayment.
            if repays and is_repay and Y > 0.0:
                repayment = withdrawal_monthly
                if repayment > Y:
                    repayment = Y
                V -= repayment
                if V < 0.0:
                    V = 0.0
                Y -= repayment

        # Post-withdrawal loan / gross portfolio, or 1.01 when no portfolio is
        # left.  Record it before any optional LTV liquidation so the
        # observed feasibility metric is not hidden by enforcement.
        lp = Y / V if V > 0.0 else 1.01
        if lp > max_lp:
            max_lp = lp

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
                        # A satisfiable margin-call liquidation is terminal.
                        V -= liq
                        Y -= liq
                        if out_metrics is not None:
                            out_metrics[0] = min_nw
                            out_metrics[1] = max_lp
                            out_metrics[2] = V - Y
                            out_metrics[3] = 0.0
                        return V, False, m, Y, _PART52_MARGIN_CALL_TERMINAL

        # --- Failure detection ---
        if V <= 0.0:
            if out_metrics is not None:
                out_metrics[0] = min_nw
                out_metrics[1] = max_lp
                out_metrics[2] = V - Y
                out_metrics[3] = 0.0
            return 0.0, False, m, Y, _PART52_DEPLETED

        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y
        if out_repay is not None:
            out_repay[m] = is_repay
        if out_draw is not None:
            out_draw[m] = draw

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

        is_terminal = m == horizon - 1
        if not is_terminal:
            # --- Loan draw: fixed monthly draw ---
            Y += loan_draw

            # --- Withdrawal execution: cash-first, then portfolio ---
            V -= portfolio_withdrawal
            if V < 0.0:
                V = 0.0

        # --- LTV evaluation ---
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
                        # Satisfiable liquidation is terminal.
                        V -= liq
                        Y -= liq
                        return V, False, m, Y, _PART52_MARGIN_CALL_TERMINAL

        # --- Failure detection ---
        if V <= 0.0:
            return 0.0, False, m, Y, _PART52_DEPLETED

        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y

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

        is_terminal = m == horizon - 1
        if not is_terminal:
            # --- Loan draw: fixed monthly draw ---
            Y += loan_draw

            # --- Withdrawal execution: pro-rata sale preserves the weights.
            V -= portfolio_withdrawal
            if V < 0.0:
                V = 0.0

        # --- LTV evaluation ---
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
                        # Satisfiable liquidation is terminal.
                        V -= liq
                        Y -= liq
                        return V, False, m, Y, _PART52_MARGIN_CALL_TERMINAL

        # --- Failure detection ---
        if V <= 0.0:
            return 0.0, False, m, Y, _PART52_DEPLETED

        if out_values is not None:
            out_values[m] = V
        if out_loan is not None:
            out_loan[m] = Y
        if out_weights is not None:
            out_weights[m] = w

        # --- Growth: per-asset blend, weights drift endogenously ---
        if m < horizon - 1:
            ge = equity_growth[m]
            gb = bond_growth[m]
            blended = w * ge + (1.0 - w) * gb
            if blended != 0.0:
                w = w * ge / blended
            V *= blended - fee_monthly

    return V, True, -1, Y, _PART52_SUCCESS
