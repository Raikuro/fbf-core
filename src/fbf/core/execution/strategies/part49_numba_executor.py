"""The family of the Part 49 leverage studies, for ``DebtExecutor``.

A fixed monthly loan draw, derived from the initial portfolio value
(``loan_draw_rate``), adds to the withdrawal.  The equity/bond split is either
rebalanced every month (``ConstantAllocationPolicy``) or set once and left to drift
(``BuyAndHoldAllocationPolicy``).

Eligible contexts are grouped by the parameters that drive the recurrence (see
``_part49_group_key``).
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.policies import BuyAndHoldAllocationPolicy, ConstantAllocationPolicy
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies._debt_execution import (
    DebtFamily,
    initial_value,
    ltv_limit,
    real_monthly_rates,
    simulated_debt_path,
)
from fbf.core.execution.strategies._market_cache import MarketCache, gf_cache_key
from fbf.core.execution.strategies._numba_results import SimulatedPath
from fbf.core.execution.strategies.eligibility import (
    _dataset_token,
    has_interest_rate_source,
    has_two_asset_coverage,
)


def is_part49_context(context: SimulationContext) -> bool:
    """Return True when *context* uses the Part 49 leverage withdrawal policy."""
    return isinstance(context.withdrawal_policy, Part49WithdrawalPolicy)


def is_part49_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can run as a Part 49 study.

    Eligibility requires:
    - ConstantAllocationPolicy or BuyAndHoldAllocationPolicy
    - Part49WithdrawalPolicy with MONTHLY frequency
    - horizon_months >= 1
    - Dataset covers the full horizon
    - Exactly 2 holdings (one equity, one bond)
    - All held asset classes in dataset
    - An interest-rate source covering the full horizon: either a schedule at
      least ``horizon_months`` long, or a fixed scalar ``interest_rate``.
    """
    if context.external_cash_flow_schedule is not None or context.loans:
        return False
    allocation = context.allocation_policy
    if isinstance(allocation, ConstantAllocationPolicy):
        if allocation.allocations is not None:
            # Explicit N-asset allocations are only supported by the fixed-real path.
            return False
    elif not isinstance(allocation, BuyAndHoldAllocationPolicy):
        return False
    if not isinstance(context.withdrawal_policy, Part49WithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        # ANNUAL is not modelled for Part 49.
        return False
    return has_two_asset_coverage(context) and has_interest_rate_source(context)


def _part49_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Derivation-group key for Part 49 contexts.

    Includes every context field that drives the shared Part 49 trajectory:
    allocation, withdrawal/loan-draw rates, frequency, the real-interest flag,
    the scalar interest rate, LTV settings, and the initial portfolio (the
    withdrawal base).  ``horizon_months`` is the derivation dimension, while
    ``initial_wealth`` and ``final_value_target`` are per-context evaluation
    dimensions consumed only by the final-value check, so they are excluded.
    ``interest_rate_schedule`` is validated separately during clustering.
    """
    allocation = cast(
        ConstantAllocationPolicy | BuyAndHoldAllocationPolicy, context.allocation_policy
    )
    withdrawal = cast(Part49WithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        isinstance(allocation, BuyAndHoldAllocationPolicy),
        allocation.equity_allocation,
        context.expense_ratio,
        context.initial_portfolio,
        withdrawal.withdrawal_rate,
        withdrawal.frequency,
        context.loan_draw_rate,
        context.debt_interest_rate_is_real,
        context.interest_rate,
        context.ltv_limit,
        context.ltv_enforcement,
        context.ltv_is_failure,
    )


def _unsupported_message(context: SimulationContext) -> str:
    return (
        "A Part 49 study received an unsupported configuration "
        f"(cohort={context.cohort!r}, "
        f"start_date={context.start_date.isoformat()!r}). "
        "Part 49 Numba execution requires a ConstantAllocationPolicy "
        "without explicit allocations or a BuyAndHoldAllocationPolicy, "
        "a MONTHLY Part49WithdrawalPolicy, a two-asset "
        "(equity + bond) portfolio covered by the dataset, and an "
        "interest-rate source covering the horizon (an FFR schedule "
        "at least horizon_months long, or a fixed scalar "
        "interest_rate)."
    )


def _ensure_growth(market: MarketCache, context: SimulationContext, months: int) -> bool:
    """Cache the growth factors; buy-and-hold needs those of each asset."""
    if not isinstance(context.allocation_policy, BuyAndHoldAllocationPolicy):
        return market.ensure_static_growth(context, months)
    cached = _dataset_token(context) in market.asset_growth
    market.buy_and_hold_growth(context)
    return cached


def _simulate(
    market: MarketCache,
    context: SimulationContext,
    horizon: int,
    rates: NDArray[np.float64],
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the kernel for one horizon."""
    from fbf.core.execution.strategies.numba_kernel import _simulate_spending

    withdrawal = cast(Part49WithdrawalPolicy, context.withdrawal_policy)
    v0 = initial_value(context)
    portfolio_withdrawal = v0 * float(withdrawal.withdrawal_rate) / 12.0
    loan_draw = v0 * float(context.loan_draw_rate or Decimal(0)) / 12.0
    values = np.empty(horizon, dtype=np.float64)
    loan_balances = np.empty(horizon, dtype=np.float64)
    ltv_after = np.empty(horizon, dtype=np.float64)
    loan_draws = np.zeros(horizon, dtype=np.float64)
    loan_draws[1:] = loan_draw
    allocation = context.allocation_policy
    buy_and_hold = weights = None
    if isinstance(allocation, BuyAndHoldAllocationPolicy):
        growth, bond_growth = market.buy_and_hold_growth(context)
        buy_and_hold = (
            bond_growth,
            float(allocation.equity_allocation),
            float(context.expense_ratio or Decimal(0)) / 12.0,
        )
        if materialize_timeline:
            weights = np.empty(horizon, dtype=np.float64)
    else:
        growth = market.static_growth[gf_cache_key(context)]
    output = _simulate_spending(
        growth,
        buy_and_hold,
        v0,
        portfolio_withdrawal,
        1,  # withdrawal_interval
        None,  # withdrawal_share
        None,  # external_flow
        horizon,
        values,
        weights,
        (rates, loan_draw, loan_balances),
        (ltv_limit(context), context.ltv_enforcement, context.ltv_is_failure, ltv_after),
        None, None, None,  # triggers, on_track, out_loan_flows
    )
    return simulated_debt_path(
        output,
        values,
        loan_balances,
        Decimal(str(portfolio_withdrawal + loan_draw)),
        loan_draw_amount=Decimal(str(loan_draw)),
        loan_draws=loan_draws,
        max_ltv=ltv_limit(context),
        ltv_after=ltv_after,
        actual_equity_weights=weights,
        ltv_is_failure=context.ltv_is_failure,
    )


PART49 = DebtFamily(
    prefix="part49",
    is_eligible=is_part49_eligible,
    unsupported_message=_unsupported_message,
    group_key=_part49_group_key,
    monthly_rates=real_monthly_rates,
    ensure_growth=_ensure_growth,
    simulate=_simulate,
)
