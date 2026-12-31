"""Numba-accelerated executor for Part52 timing-leverage studies.

Implements a scalar-state Numba kernel that replicates the Part52 pipeline's
behavioral semantics: compound drawdown tracking, FFR-based interest accrual,
loan draw/repay, cash-first consumption, and LTV enforcement.

The executor groups eligible Part52 contexts by the parameters that drive the
kernel (see ``_part52_group_key``), splits each group into identity-prefix
clusters so derived horizons only reuse a trajectory whose snapshots are the
very same objects, precomputes growth factors keyed by dataset identity and
per-cohort monthly rates / equity prices, and runs the Part52 kernel per unique
horizon.  Interest accrual uses a per-month FFR schedule when present and the
fixed scalar ``interest_rate`` otherwise.  Ineligible contexts raise
``UnsupportedConfigurationError`` rather than delegating to the reference
Decimal engine, so the numerical conventions are never silently mixed.
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.policies import ConstantAllocationPolicy, WithdrawalFrequency
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.errors import UnsupportedConfigurationError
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


def is_part52_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the Part 52 Numba executor.

    Eligibility requires:
    - ConstantAllocationPolicy (constant equity/bond target weights)
    - Part52WithdrawalPolicy (timing-leverage withdrawal) with monthly
      frequency
    - horizon_months >= 1
    - Dataset covers full horizon
    - Exactly 2 holdings (one equity, one bond)
    - All held asset classes in dataset
    - An interest-rate source covering the full horizon: either an FFR
      schedule at least ``horizon_months`` long, or a fixed scalar
      ``interest_rate`` (the schedule-less fixed-rate / pre-1928 path).
    - expense_ratio is supported (additive fee embedded in growth factors)
    """
    if context.external_cash_flow_schedule is not None or context.loans:
        return False
    if not isinstance(context.allocation_policy, ConstantAllocationPolicy):
        return False
    if context.allocation_policy.allocations is not None:
        # Explicit N-asset allocations are only supported by the fixed-real
        # fixed-real path; Part52 uses the generic fixed-real path.
        return False
    if not isinstance(context.withdrawal_policy, Part52WithdrawalPolicy):
        return False
    if context.withdrawal_policy.frequency is not WithdrawalFrequency.MONTHLY:
        return False
    if context.debt_interest_rate_is_real and context.interest_rate_schedule is not None:
        return False
    return has_two_asset_coverage(context) and has_interest_rate_source(context)


def _part52_group_key(context: SimulationContext) -> tuple[object, ...]:
    """Derivation-group key for Part52 contexts.

    Includes every context field that the shared Part52 kernel path consumes,
    except:

    - ``horizon_months``: the derivation dimension.  Each horizon is simulated
      independently from the representative's growth factors/equity prices
      sliced to that horizon.
    - ``final_value_target`` and ``initial_wealth``: per-context *evaluation*
      dimensions.  They are consumed only by ``apply_fv_check``, which is
      applied per context after the shared path is computed, so they do not
      affect the shared trajectory.
    - ``interest_rate_schedule``: allowed to differ in length across horizons
      (it is a per-horizon prefix of the same FFR-aligned series), so it cannot
      be part of a horizon-independent key.  Its shared-prefix requirement is
      enforced during clustering by comparing the cached monthly-rate prefixes.
    - dataset identity, enforced separately by the identity-prefix guard.

    Sharing a group is only valid when all of the remaining fields agree,
    because the longest-horizon representative's parameters drive every derived
    horizon.
    """
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
    withdrawal = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    return (
        context.start_date,
        allocation.equity_allocation,
        context.expense_ratio,
        context.initial_portfolio,
        withdrawal.withdrawal_rate,
        withdrawal.borrow_pct,
        withdrawal.drawdown_threshold,
        withdrawal.frequency,
        withdrawal.repays,
        withdrawal.on_track,
        context.interest_rate,
        context.debt_interest_rate_is_real,
        context.horizon_months if withdrawal.on_track is not None else None,
        context.ltv_limit,
        context.ltv_enforcement,
        context.ltv_is_failure,
    )


def _compute_monthly_rates(
    context: SimulationContext, horizon: int
) -> tuple[Decimal, ...]:
    """Precompute CPI-adjusted real monthly interest rates for the cohort.

    Formula: r_m = (1 + annual_rate_m / 12) * (CPI_{m-1} / CPI_m) - 1

    For real-terms datasets (CPI=0), simplifies to annual_rate_m / 12.

    The annual rate for month *m* is the FFR schedule entry at *m* when a
    schedule covers that month, otherwise the fixed scalar ``interest_rate``.
    This keeps schedule-backed and schedule-less (fixed-rate / pre-1928) Part 52
    workloads on one accrual convention.
    """
    schedule = context.interest_rate_schedule
    if context.debt_interest_rate_is_real:
        if schedule is not None:
            raise UnsupportedConfigurationError(
                "Part 52 real interest rates do not support an interest rate schedule"
            )
        annual_rate = context.interest_rate or Decimal(0)
        return (annual_rate / Decimal(12),) * horizon

    # The fixed scalar rate applies when the schedule is absent or shorter than the horizon.
    annual_rates = (schedule or ())[:horizon]
    fixed = context.interest_rate or Decimal(0)
    annual_rates += (fixed,) * (horizon - len(annual_rates))

    months = Decimal(12)
    snapshots = context.dataset.snapshots
    rates: list[Decimal] = []
    cpi_prev = Decimal(0)
    for m, annual_rate in enumerate(annual_rates):
        nominal_monthly = annual_rate / months
        cpi_curr = snapshots[m].inflation_cumulative if m < len(snapshots) else Decimal(0)
        if cpi_curr and cpi_prev:
            rates.append((1 + nominal_monthly) * (cpi_prev / cpi_curr) - 1)
        else:
            rates.append(nominal_monthly)
        cpi_prev = cpi_curr

    return tuple(rates)


def _unsupported_message(context: SimulationContext) -> str:
    return (
        "Part52NumbaExecutor received an unsupported configuration "
        f"(cohort={context.cohort!r}, "
        f"start_date={context.start_date.isoformat()!r}). "
        "Part 52 Numba execution requires a ConstantAllocationPolicy "
        "without explicit allocations, a Part52WithdrawalPolicy, a "
        "two-asset (equity + bond) portfolio covered by the dataset, "
        "and an interest-rate source covering the horizon (an FFR "
        "schedule at least horizon_months long, or a fixed scalar "
        "interest_rate)."
    )


def _simulate(
    market: MarketCache,
    context: SimulationContext,
    horizon: int,
    rates: NDArray[np.float64],
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the Part 52 kernel for one horizon."""
    from fbf.core.execution.strategies.numba_kernel import _simulate_part52

    policy = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    v0 = initial_value(context)
    withdrawal = v0 * float(policy.withdrawal_rate) / 12.0
    values = np.empty(horizon, dtype=np.float64)
    loan_balances = np.empty(horizon, dtype=np.float64)
    ltv_after = np.empty(horizon, dtype=np.float64)
    repayments = np.empty(horizon, dtype=np.bool_) if materialize_timeline else None
    loan_draws = np.empty(horizon, dtype=np.float64) if materialize_timeline else None
    output = _simulate_part52(
        market.static_growth[gf_cache_key(context)][:horizon],
        rates,
        market.equity_and_bond_prices(context)[0][: horizon + 1],
        v0,
        withdrawal,
        float(policy.drawdown_threshold),
        float(policy.borrow_pct),
        ltv_limit(context),
        horizon,
        context.ltv_enforcement,
        values,
        loan_balances,
        repayments,
        loan_draws,
        policy.repays,
        policy.on_track is not None,
        float(policy.on_track.portfolio_return) if policy.on_track is not None else 0.04,
        float(policy.on_track.loan_rate) if policy.on_track is not None else 0.01,
        float(policy.on_track.final_value_target) if policy.on_track is not None else 0.25,
        ltv_after,
        context.ltv_is_failure,
    )
    return simulated_debt_path(
        output,
        values,
        loan_balances,
        Decimal(str(withdrawal)),
        max_ltv=ltv_limit(context),
        ltv_after=ltv_after,
        loan_draws=loan_draws,
        is_repayments=repayments,
        ltv_is_failure=context.ltv_is_failure,
    )


_FAMILY = DebtFamily(
    prefix="part52",
    is_eligible=is_part52_eligible,
    unsupported_message=_unsupported_message,
    group_key=_part52_group_key,
    monthly_rates=_compute_monthly_rates,
    ensure_growth=MarketCache.ensure_static_growth,
    simulate=_simulate,
)


class Part52NumbaExecutor(SimulationExecutor):
    """Numba-accelerated executor for Part52 timing-leverage studies.

    Groups eligible Part52 contexts by trajectory key, precomputes growth
    factors and per-cohort monthly rates, and runs the Part52 scalar kernel.
    Ineligible configurations raise ``UnsupportedConfigurationError``.

    Advertises ``processes_whole_definition = True`` so progress wrappers
    pass the full definition through unchanged.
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
