"""Numba-accelerated executor for Part 49 leverage studies.

Mirrors :mod:`fbf.core.execution.strategies.part52_numba_executor` but drives
the Part 49 debt recurrence: a fixed monthly loan draw derived from initial
wealth (``loan_draw_rate``), no compound-drawdown tracking, and no ATH-triggered
repayment.

Interest accrual honours ``SimulationContext.debt_interest_rate_is_real`` so
the Numba path matches the legacy ``InterestAccrualStep`` exactly: when the flag
is set the annual rate is applied as ``annual/12`` with no CPI adjustment,
otherwise the CPI-adjusted real rate is used.

The kernel consumes only precomputed monthly rates and weighted portfolio growth
factors, so this executor groups eligible contexts by the parameters that drive
the recurrence (see ``_part49_group_key``), splits each group into identity-prefix
clusters, caches growth factors by dataset identity, and runs one kernel per
unique horizon.  Ineligible contexts raise ``UnsupportedConfigurationError``
rather than silently delegating to the reference Decimal engine.
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import numpy as np

from fbf.core.domain.policies import ConstantAllocationPolicy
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
from fbf.core.execution.strategies._market_cache import MarketCache, gf_cache_key
from fbf.core.execution.strategies._numba_results import NumbaReport, SimulatedPath
from fbf.core.execution.strategies.eligibility import (
    has_interest_rate_source,
    has_two_asset_coverage,
)
from fbf.core.execution.strategies.part52_numba_executor import _compute_monthly_rates


def is_part49_context(context: SimulationContext) -> bool:
    """Return True when *context* uses the Part 49 leverage withdrawal policy."""
    return isinstance(context.withdrawal_policy, Part49WithdrawalPolicy)


def is_part49_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the Part 49 Numba executor.

    Eligibility requires:
    - ConstantAllocationPolicy (constant equity/bond target weights)
    - Part49WithdrawalPolicy with MONTHLY frequency
    - ``expense_ratio`` absent or zero (the legacy Part 49 fee applies a
      timing-corrected deduction that the additive growth-factor convention does
      not reproduce; non-zero fees are rejected rather than approximated)
    - horizon_months >= 1
    - Dataset covers the full horizon
    - Exactly 2 holdings (one equity, one bond)
    - All held asset classes in dataset
    - An interest-rate source covering the full horizon: either a schedule at
      least ``horizon_months`` long, or a fixed scalar ``interest_rate``.
    """
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, ConstantAllocationPolicy):
        return False
    if context.allocation_policy.allocations is not None:
        # Explicit N-asset allocations are only supported by the fixed-real
        # workbook path; Part 49 uses the generic fixed-real workbook path.
        return False
    if not isinstance(context.withdrawal_policy, Part49WithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        # ANNUAL is not modelled by the Part 49 kernel (see module docstring).
        return False
    if context.expense_ratio is not None and context.expense_ratio != 0:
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
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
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


def _compute_part49_monthly_rates(
    context: SimulationContext, horizon: int
) -> tuple[Decimal, ...]:
    """Precompute real monthly interest rates, honouring the real-rate flag.

    When ``debt_interest_rate_is_real`` is True the annual rate is applied as
    ``annual_rate / 12`` with no CPI adjustment, matching
    ``InterestAccrualStep``.  Otherwise the CPI-adjusted real rate from
    ``_compute_monthly_rates`` is used unchanged.
    """
    if context.debt_interest_rate_is_real:
        schedule = context.interest_rate_schedule
        rates: list[Decimal] = []
        for m in range(horizon):
            if schedule is not None and m < len(schedule):
                annual_rate = schedule[m]
            else:
                annual_rate = context.interest_rate or Decimal("0")
            rates.append(annual_rate / Decimal("12"))
        return tuple(rates)
    return _compute_monthly_rates(context, horizon)


def _part49_rates_prefix_compatible(
    candidate: SimulationContext, representative: SimulationContext
) -> bool:
    """Return True when two contexts can share a derived monthly-rate prefix.

    Mirrors ``_monthly_rates_prefix_compatible`` but uses the Part 49 rate
    convention (including the real-rate flag).  Datasets are already required to
    be object-identity prefixed by the caller, so this isolates the interest-rate
    schedule and the real-rate flag.
    """
    horizon = min(candidate.horizon_months, representative.horizon_months)
    return _compute_part49_monthly_rates(
        candidate, horizon
    ) == _compute_part49_monthly_rates(representative, horizon)


def _unsupported_message(context: SimulationContext) -> str:
    return (
        "Part49NumbaExecutor received an unsupported configuration "
        f"(cohort={context.cohort!r}, "
        f"start_date={context.start_date.isoformat()!r}). "
        "Part 49 Numba execution requires a ConstantAllocationPolicy "
        "without explicit allocations, a MONTHLY "
        "Part49WithdrawalPolicy, no expense ratio, a two-asset "
        "(equity + bond) portfolio covered by the dataset, and an "
        "interest-rate source covering the horizon (an FFR schedule "
        "at least horizon_months long, or a fixed scalar "
        "interest_rate)."
    )


def _simulate(
    market: MarketCache,
    context: SimulationContext,
    horizon: int,
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the Part 49 kernel for one horizon."""
    from fbf.core.execution.strategies.numba_kernel import _simulate_part49

    withdrawal = cast(Part49WithdrawalPolicy, context.withdrawal_policy)
    v0 = initial_value(context)
    portfolio_withdrawal = v0 * float(withdrawal.withdrawal_rate) / 12.0
    loan_draw = v0 * float(context.loan_draw_rate or Decimal("0")) / 12.0
    rates = _compute_part49_monthly_rates(context, horizon)
    values = np.empty(horizon, dtype=np.float64)
    loan_balances = np.empty(horizon, dtype=np.float64)
    output = _simulate_part49(
        market.static_growth[gf_cache_key(context)][:horizon],
        np.array([float(rate) for rate in rates], dtype=np.float64),
        v0,
        portfolio_withdrawal,
        loan_draw,
        ltv_limit(context),
        horizon,
        context.ltv_enforcement,
        values,
        loan_balances,
    )
    return simulated_debt_path(
        output,
        values,
        loan_balances,
        Decimal(str(portfolio_withdrawal + loan_draw)),
        loan_draw_amount=Decimal(str(loan_draw)),
    )


_FAMILY = DebtFamily(
    prefix="part49",
    is_eligible=is_part49_eligible,
    unsupported_message=_unsupported_message,
    group_key=_part49_group_key,
    rates_compatible=_part49_rates_prefix_compatible,
    ensure_growth=MarketCache.ensure_static_growth,
    simulate=_simulate,
)


class Part49NumbaExecutor(SimulationExecutor):
    """Numba-accelerated executor for Part 49 leverage studies.

    Groups eligible Part 49 contexts by trajectory key, precomputes growth
    factors and per-cohort monthly rates (honouring the real-rate flag), and runs
    the Part 49 scalar kernel.  Ineligible configurations raise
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
