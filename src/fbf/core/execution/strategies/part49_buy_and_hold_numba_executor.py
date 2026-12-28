"""Numba-accelerated executor for leveraged buy-and-hold (Part 49) studies.

Combines two capabilities:

* buy-and-hold allocation — the target equity/bond split is established once
  and never rebalanced, so weights drift with the asset-specific returns; and
* the Part 49 debt recurrence — a fixed monthly loan draw derived from the
  initial portfolio value (``loan_draw_rate``), interest on the prior balance,
  and the ``ltv_limit`` / ``ltv_enforcement`` rules.

The executor is selected by :func:`is_part49_buy_and_hold_eligible`;
buy-and-hold configurations that are *not* eligible are rejected rather than
simulated by a rebalancing or legacy reference pipeline.

Interest accrual honours ``SimulationContext.debt_interest_rate_is_real`` so the
Numba path matches the legacy ``InterestAccrualStep`` exactly: when the flag is
set the annual rate is applied as ``annual/12`` with no CPI adjustment,
otherwise the CPI-adjusted real rate is used.

The kernel consumes precomputed monthly rates and per-asset growth factors, so
this executor groups eligible contexts by the parameters that drive the
recurrence (see ``_part49_buy_and_hold_group_key``), splits each group into
identity-prefix clusters, caches growth factors by dataset identity, and runs
one kernel per unique horizon.  Ineligible contexts raise
``UnsupportedConfigurationError`` rather than silently delegating to the
reference Decimal engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import numpy as np

from fbf.core.domain.policies import BuyAndHoldAllocationPolicy
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    ExperimentRun,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.strategies._debt_execution import (
    DebtFamily,
    execute_debt_study,
    initial_value,
    ltv_limit,
    simulated_debt_path,
)
from fbf.core.execution.strategies._market_cache import MarketCache
from fbf.core.execution.strategies._numba_results import NumbaReport, SimulatedPath
from fbf.core.execution.strategies.eligibility import (
    _dataset_token,
    has_interest_rate_source,
    has_two_asset_coverage,
)
from fbf.core.execution.strategies.part49_numba_executor import (
    _compute_part49_monthly_rates,
    _part49_rates_prefix_compatible,
)


def is_part49_buy_and_hold_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the leveraged buy-and-hold Numba executor.

    Eligibility requires:
    - BuyAndHoldAllocationPolicy (no periodic equity/bond rebalancing)
    - Part49WithdrawalPolicy with MONTHLY frequency
    - ``expense_ratio`` absent or zero (the legacy buy-and-hold fee applies a
      timing correction on a stale base without a periodic rebalance; non-zero
      fees are rejected rather than approximated by this executor)
    - horizon_months >= 1
    - Dataset covers the full horizon
    - Exactly 2 holdings (one equity, one bond) covered by the dataset
    - An interest-rate source covering the full horizon: either a schedule at
      least ``horizon_months`` long, or a fixed scalar ``interest_rate``.
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, BuyAndHoldAllocationPolicy):
        return False
    if not isinstance(context.withdrawal_policy, Part49WithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        # ANNUAL is not modelled by the Part 49 kernel (see module docstring).
        return False
    if context.expense_ratio is not None and context.expense_ratio != 0:
        return False
    return has_two_asset_coverage(context) and has_interest_rate_source(context)


def _part49_buy_and_hold_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Derivation-group key for leveraged buy-and-hold contexts.

    Includes every context field that drives the shared trajectory: the drift
    base (``initial_portfolio``), the equity allocation, withdrawal/loan-draw
    rates, frequency, the real-interest flag, the scalar interest rate, and the
    LTV settings.  ``horizon_months`` is the derivation dimension, while
    ``initial_wealth`` and ``final_value_target`` are per-context evaluation
    dimensions consumed only by the final-value check, so they are excluded.
    ``interest_rate_schedule`` is validated separately during clustering.
    """
    allocation = cast(BuyAndHoldAllocationPolicy, context.allocation_policy)
    withdrawal = cast(Part49WithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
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
    )


def _unsupported_message(context: SimulationContext) -> str:
    return (
        "Part49BuyAndHoldNumbaExecutor received an unsupported "
        f"configuration (cohort={context.cohort!r}, "
        f"start_date={context.start_date.isoformat()!r}). "
        "Leveraged buy-and-hold Numba execution requires a "
        "BuyAndHoldAllocationPolicy, a MONTHLY Part49WithdrawalPolicy, "
        "no expense ratio, a two-asset (equity + bond) portfolio "
        "covered by the dataset, and an interest-rate source covering "
        "the horizon (an FFR schedule at least horizon_months long, or "
        "a fixed scalar interest_rate)."
    )


def _ensure_growth(market: MarketCache, context: SimulationContext, months: int) -> bool:
    """Cache the per-asset growth factors, which cover the whole dataset."""
    cached = _dataset_token(context) in market.asset_growth
    market.buy_and_hold_growth(context)
    return cached


def _simulate(
    market: MarketCache,
    context: SimulationContext,
    horizon: int,
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the leveraged buy-and-hold kernel for one horizon."""
    from fbf.core.execution.strategies.numba_kernel import (
        _simulate_part49_buy_and_hold,
    )

    allocation = cast(BuyAndHoldAllocationPolicy, context.allocation_policy)
    withdrawal = cast(Part49WithdrawalPolicy, context.withdrawal_policy)
    v0 = initial_value(context)
    portfolio_withdrawal = v0 * float(withdrawal.withdrawal_rate) / 12.0
    loan_draw = v0 * float(context.loan_draw_rate or Decimal("0")) / 12.0
    rates = _compute_part49_monthly_rates(context, horizon)
    values = np.empty(horizon, dtype=np.float64)
    loan_balances = np.empty(horizon, dtype=np.float64)
    weights = np.empty(horizon, dtype=np.float64) if materialize_timeline else None
    equity_growth, bond_growth = market.buy_and_hold_growth(context)
    output = _simulate_part49_buy_and_hold(
        equity_growth[:horizon],
        bond_growth[:horizon],
        np.array([float(rate) for rate in rates], dtype=np.float64),
        v0,
        float(allocation.equity_allocation),
        portfolio_withdrawal,
        loan_draw,
        ltv_limit(context),
        horizon,
        context.ltv_enforcement,
        values,
        loan_balances,
        weights,
    )
    return simulated_debt_path(
        output,
        values,
        loan_balances,
        Decimal(str(portfolio_withdrawal + loan_draw)),
        loan_draw_amount=Decimal(str(loan_draw)),
        actual_equity_weights=weights,
    )


_FAMILY = DebtFamily(
    prefix="part49_bh",
    is_eligible=is_part49_buy_and_hold_eligible,
    unsupported_message=_unsupported_message,
    group_key=_part49_buy_and_hold_group_key,
    rates_compatible=_part49_rates_prefix_compatible,
    ensure_growth=_ensure_growth,
    simulate=_simulate,
)


class Part49BuyAndHoldNumbaExecutor(SimulationExecutor):
    """Numba-accelerated executor for leveraged buy-and-hold (Part 49) studies.

    Groups eligible contexts by trajectory key, precomputes per-asset growth
    factors and per-cohort monthly rates (honouring the real-rate flag), and runs
    the leveraged buy-and-hold scalar kernel.  Ineligible configurations raise
    ``UnsupportedConfigurationError``.

    Advertises ``processes_whole_definition = True`` so progress wrappers pass
    the full definition through unchanged.
    """

    processes_whole_definition = True

    def __init__(
        self,
        profiler: Profiler | None = None,
        materialize_timeline: bool = False,
    ) -> None:
        self._profiler = profiler or NoOpProfiler()
        self._materialize_timeline = materialize_timeline
        self._last_report: NumbaReport | None = None
        self._market = MarketCache()

    @property
    def report(self) -> NumbaReport | None:
        return self._last_report

    def execute(self, definition: EngineExperimentDefinition) -> ExperimentRun:
        run, self._last_report = execute_debt_study(
            _FAMILY, definition, self._market, self._profiler, self._materialize_timeline
        )
        return run
