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

from collections.abc import Callable
from dataclasses import dataclass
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
    _index_series,
    _weights_by_class,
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
    if context.external_cash_flow_schedule is not None:
        return False
    if not isinstance(context.allocation_policy, ConstantAllocationPolicy):
        return False
    if context.allocation_policy.allocations is not None:
        # Explicit N-asset allocations are only supported by the fixed-real
        # workbook path; Part52 uses the generic fixed-real workbook path.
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
      enforced by ``_monthly_rates_prefix_compatible`` during clustering.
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
        annual_rate = context.interest_rate or Decimal("0")
        return tuple(annual_rate / Decimal("12") for _ in range(horizon))

    rates: list[Decimal] = []
    for m in range(horizon):
        # Annual rate from the schedule, or the fixed scalar rate when the
        # schedule is absent or shorter than the horizon.
        if schedule is not None and m < len(schedule):
            annual_rate = schedule[m]
        else:
            annual_rate = context.interest_rate or Decimal("0")

        # CPI ratio
        snapshot_curr = context.dataset[m] if m < len(context.dataset) else None
        snapshot_prev = context.dataset[m - 1] if m > 0 and m - 1 < len(context.dataset) else None

        if snapshot_curr is None or snapshot_prev is None:
            rates.append(annual_rate / Decimal("12"))
            continue

        cpi_curr = snapshot_curr.inflation_cumulative
        cpi_prev = snapshot_prev.inflation_cumulative

        if cpi_curr == 0 or cpi_prev == 0:
            rates.append(annual_rate / Decimal("12"))
        else:
            cpi_ratio = cpi_prev / cpi_curr
            nominal_monthly = annual_rate / Decimal("12")
            real_monthly = (Decimal("1") + nominal_monthly) * cpi_ratio - Decimal("1")
            rates.append(real_monthly)

    return tuple(rates)


def _monthly_rates_prefix_compatible(
    candidate: SimulationContext, representative: SimulationContext
) -> bool:
    """Return True when two contexts can share a derived monthly-rate prefix.

    ``_compute_monthly_rates`` for a derived horizon is evaluated once from the
    cluster representative and reused by every member, so clustering two
    contexts is only valid when their consumed monthly-rate prefixes agree over
    the shorter horizon.  Datasets are already required to be object-identity
    prefixed by the caller, so the CPI component matches; this check therefore
    isolates the interest-rate schedule (and the static ``interest_rate``
    fallback beyond a schedule's length).

    The predicate is symmetric and cheap relative to a kernel run: it is only
    consulted once per (candidate, representative) pair while clustering.
    """
    horizon = min(candidate.horizon_months, representative.horizon_months)
    return _compute_monthly_rates(candidate, horizon) == _compute_monthly_rates(
        representative, horizon
    )


def _compute_growth_factors_for_part52(
    context: SimulationContext, horizon: int
) -> NDArray[np.float64]:
    """Compute growth factors for the cohort's equity allocation and trajectory.

    g_m = sum_j w_j * P_{j,m} / P_{j,m-1} - fee_annual/12
    """
    weights = _weights_by_class(context)
    series = _index_series(context)
    asset_classes = tuple(series.keys())

    # Build price array
    n_prices = min(horizon + 1, len(series[asset_classes[0]]))
    prices = np.empty((len(asset_classes), n_prices), dtype=np.float64)
    for j, ac in enumerate(asset_classes):
        for p in range(n_prices):
            prices[j, p] = float(series[ac][p])

    weights_arr = np.array([float(weights[ac]) for ac in asset_classes], dtype=np.float64)

    fee_annual = float(context.expense_ratio or Decimal("0"))
    fee_monthly = fee_annual / 12.0

    # Growth factors: g_m = sum_j w_j * P_{j,m+1} / P_{j,m} - fee_monthly
    n_growth = min(horizon, n_prices - 1)
    growth_factors = np.ones(horizon, dtype=np.float64)
    for m in range(n_growth):
        g = 0.0
        for j in range(len(asset_classes)):
            if prices[j, m] > 0.0:
                g += weights_arr[j] * prices[j, m + 1] / prices[j, m]
        growth_factors[m] = g - fee_monthly

    return growth_factors


def _extract_equity_prices(
    context: SimulationContext, horizon: int
) -> NDArray[np.float64]:
    """Extract equity index levels for compound drawdown computation."""
    prices = np.ones(horizon + 1, dtype=np.float64)
    for m in range(min(horizon + 1, len(context.dataset))):
        snapshot = context.dataset[m]
        for ac in snapshot.index_levels:
            if ac.id == "equity":
                prices[m] = float(snapshot.index_levels[ac])
                break
    return prices


@dataclass(frozen=True)
class Part52FeasibilityMetrics:
    """Workbook-aligned fixed-parameter feasibility metrics for one Part 52 unit.

    The three financial conditions mirror ``Timing-Leverage-Calc.xlsx``
    ``Calc``:

    - ``S32 = MIN(U40:U400)`` with ``U = S - T`` (beginning-of-month net worth)
    - ``S33 = S400 - T400`` (terminal net worth)
    - ``B29 = MAX(AB40:AB400)`` with ``AB = Y/Z`` (post-withdrawal loan / gross
      portfolio)

    ``gross_survival`` is the existing production success predicate and is
    deliberately separate from ``feasible``.

    ``withdrawal_months`` counts executed withdrawals. A successful or
    terminal-failure trajectory reports ``horizon - 1``; a non-terminal failure
    includes that month's executed withdrawal.
    """

    gross_survival: bool
    final_portfolio_value: Decimal
    final_loan_balance: Decimal
    min_net_worth: Decimal
    final_net_worth: Decimal
    max_loan_to_portfolio: Decimal
    min_net_worth_target: Decimal
    final_net_worth_target: Decimal
    max_loan_to_portfolio_limit: Decimal
    min_net_worth_ok: bool
    final_net_worth_ok: bool
    max_loan_to_portfolio_ok: bool
    feasible: bool
    withdrawal_months: int


def prepare_part52_metrics(
    context: SimulationContext,
) -> tuple[
    Decimal,
    Callable[
        [float, float],
        tuple[tuple[float, bool, int, float, int], NDArray[np.float64]],
    ],
]:
    """Return the initial portfolio value and a function that runs the kernel.

    The function takes the monthly withdrawal and the share of borrowing, and returns the
    kernel output and its ``out_metrics``.  The market inputs are prepared only once, so
    a search can call it many times.
    """
    if not is_part52_eligible(context):
        raise UnsupportedConfigurationError(_unsupported_message(context))
    if context.horizon_months is None:
        raise ValueError("Part 52 context must declare horizon_months")

    from fbf.core.execution.strategies.numba_kernel import _simulate_part52

    policy = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    first = context.dataset[0]
    initial_value = sum(
        (
            holding.units * first.index_levels[holding.asset_class]
            for holding in context.initial_portfolio.holdings
        ),
        Decimal("0"),
    )
    horizon = context.horizon_months
    growth = _compute_growth_factors_for_part52(context, horizon)
    rates = np.array(
        [float(rate) for rate in _compute_monthly_rates(context, horizon)],
        dtype=np.float64,
    )
    prices = _extract_equity_prices(context, horizon)

    def simulate(
        monthly_withdrawal: float, borrow_pct: float
    ) -> tuple[tuple[float, bool, int, float, int], NDArray[np.float64]]:
        metrics = np.zeros(4, dtype=np.float64)
        output = _simulate_part52(
            growth,
            rates,
            prices,
            float(initial_value),
            monthly_withdrawal,
            float(policy.drawdown_threshold),
            borrow_pct,
            ltv_limit(context),
            horizon,
            context.ltv_enforcement,
            out_metrics=metrics,
            repays=policy.repays,
            on_track_enabled=policy.on_track is not None,
            on_track_portfolio_return=(
                float(policy.on_track.portfolio_return)
                if policy.on_track is not None
                else 0.04
            ),
            on_track_loan_rate=(
                float(policy.on_track.loan_rate) if policy.on_track is not None else 0.01
            ),
            on_track_final_value_target=(
                float(policy.on_track.final_value_target)
                if policy.on_track is not None
                else 0.25
            ),
        )
        return output, metrics

    return initial_value, simulate


def evaluate_part52_feasibility(
    context: SimulationContext,
    *,
    min_net_worth_target: Decimal = Decimal("1000"),
    final_net_worth_target: Decimal | None = None,
    max_loan_to_portfolio_limit: Decimal = Decimal("0.5"),
) -> Part52FeasibilityMetrics:
    """Evaluate the workbook's fixed-parameter feasibility conditions.

    This function runs the production Part 52 kernel for *context* and reports
    the three workbook metrics independently.  ``optimize_part52`` searches for the best
    parameters.

    ``final_net_worth_target`` defaults to 25% of the initial portfolio, the
    workbook's ``B5*B6`` final-value target.  The caller may override it.
    """
    initial_value, simulate = prepare_part52_metrics(context)
    withdrawal = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    horizon = context.horizon_months
    (final_value, success, failure_month, final_loan, _), metrics = simulate(
        float(initial_value * withdrawal.withdrawal_rate / Decimal("12")),
        float(withdrawal.borrow_pct),
    )

    target = (
        final_net_worth_target
        if final_net_worth_target is not None
        else initial_value * Decimal("0.25")
    )
    min_nw = Decimal(str(float(metrics[0])))
    final_nw = Decimal(str(float(metrics[2])))
    max_lp = Decimal(str(float(metrics[1])))
    min_ok = min_nw >= min_net_worth_target
    final_ok = final_nw >= target
    lp_ok = max_lp <= max_loan_to_portfolio_limit
    gross_survival = bool(success)
    feasible = gross_survival and min_ok and final_ok and lp_ok
    if success or failure_month == horizon - 1:
        withdrawal_months = max(horizon - 1, 0)
    else:
        withdrawal_months = max(failure_month + 1, 0)

    return Part52FeasibilityMetrics(
        gross_survival=gross_survival,
        final_portfolio_value=Decimal(str(final_value)),
        final_loan_balance=Decimal(str(final_loan)),
        min_net_worth=min_nw,
        final_net_worth=final_nw,
        max_loan_to_portfolio=max_lp,
        min_net_worth_target=min_net_worth_target,
        final_net_worth_target=target,
        max_loan_to_portfolio_limit=max_loan_to_portfolio_limit,
        min_net_worth_ok=min_ok,
        final_net_worth_ok=final_ok,
        max_loan_to_portfolio_ok=lp_ok,
        feasible=feasible,
        withdrawal_months=withdrawal_months,
    )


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
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the Part 52 kernel for one horizon."""
    from fbf.core.execution.strategies.numba_kernel import _simulate_part52

    policy = cast(Part52WithdrawalPolicy, context.withdrawal_policy)
    v0 = initial_value(context)
    withdrawal = v0 * float(policy.withdrawal_rate) / 12.0
    rates = _compute_monthly_rates(context, horizon)
    values = np.empty(horizon, dtype=np.float64)
    loan_balances = np.empty(horizon, dtype=np.float64)
    repayments = np.empty(horizon, dtype=np.bool_) if materialize_timeline else None
    loan_draws = np.empty(horizon, dtype=np.float64) if materialize_timeline else None
    output = _simulate_part52(
        market.static_growth[gf_cache_key(context)][:horizon],
        np.array([float(rate) for rate in rates], dtype=np.float64),
        _extract_equity_prices(context, horizon),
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
        None,
        policy.repays,
        policy.on_track is not None,
        float(policy.on_track.portfolio_return) if policy.on_track is not None else 0.04,
        float(policy.on_track.loan_rate) if policy.on_track is not None else 0.01,
        float(policy.on_track.final_value_target) if policy.on_track is not None else 0.25,
    )
    # The workbook's final row is a terminal valuation: it applies growth and
    # interest but takes no withdrawal.
    return simulated_debt_path(
        output,
        values,
        loan_balances,
        Decimal(str(withdrawal)),
        max_ltv=ltv_limit(context),
        final_month_withdrawal=False,
        loan_draws=loan_draws,
        is_repayments=repayments,
    )


_FAMILY = DebtFamily(
    prefix="part52",
    is_eligible=is_part52_eligible,
    unsupported_message=_unsupported_message,
    group_key=_part52_group_key,
    rates_compatible=_monthly_rates_prefix_compatible,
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
