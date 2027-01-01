"""The Numba executor of the debt studies: Part 49, Part 52, and loans to invest."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np
from numpy.typing import NDArray

from fbf.core.errors import UnsupportedConfigurationError
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition,
    ExperimentRun,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.strategies._market_cache import MarketCache
from fbf.core.execution.strategies._numba_results import (
    SimulatedPath,
    contexts_by_horizon,
    path_drawdown,
    store_results,
)
from fbf.core.execution.strategies.drawdown import FlowTiming
from fbf.core.execution.strategies.eligibility import (
    _dataset_token,
    _initial_portfolio_value,
    _trajectory_clusters,
)


@dataclass(frozen=True)
class DebtFamily:
    """What distinguishes one debt study from another.

    ``prefix`` names the profiler phases and metrics.  ``monthly_rates`` computes
    the monthly rates for a full horizon.  ``ensure_growth`` returns whether the
    growth factors were already cached.  ``simulate`` runs the kernel for one
    horizon of the cluster representative with the rates slice it receives.
    """

    prefix: str
    is_eligible: Callable[[SimulationContext], bool]
    unsupported_message: Callable[[SimulationContext], str]
    group_key: Callable[[SimulationContext], tuple[object, ...]]
    monthly_rates: Callable[[SimulationContext, int], tuple[Any, ...]]
    ensure_growth: Callable[[MarketCache, SimulationContext, int], bool]
    simulate: Callable[
        [MarketCache, SimulationContext, int, NDArray[np.float64], bool],
        SimulatedPath,
    ]


def initial_value(context: SimulationContext) -> float:
    """Return the initial portfolio value: the withdrawal and loan-draw base."""
    return float(_initial_portfolio_value(context))


def ltv_limit(context: SimulationContext) -> float:
    """Return the loan-to-value limit, 1.0 when the context sets none."""
    return 1.0 if context.ltv_limit is None else float(context.ltv_limit)


def real_monthly_rates(context: SimulationContext, horizon: int) -> tuple[Decimal, ...]:
    """Return the real monthly interest rates of the loan of Parts 49 and 52.

    The annual rate of month *m* is the entry of the schedule at *m*, or else the
    fixed ``interest_rate``.  With ``debt_interest_rate_is_real`` the monthly rate
    is ``annual / 12``.  Otherwise it is
    ``(1 + annual / 12) * (CPI[m-1] / CPI[m]) - 1``, and ``annual / 12`` where
    there is no price level.
    """
    months = Decimal(12)
    schedule = (context.interest_rate_schedule or ())[:horizon]
    fixed = context.interest_rate or Decimal(0)
    missing = horizon - len(schedule)
    if context.debt_interest_rate_is_real:
        return tuple(rate / months for rate in schedule) + (fixed / months,) * missing

    snapshots = context.dataset.snapshots
    rates: list[Decimal] = []
    cpi_prev = Decimal(0)
    for m, annual_rate in enumerate(schedule + (fixed,) * missing):
        nominal_monthly = annual_rate / months
        cpi_curr = snapshots[m].inflation_cumulative if m < len(snapshots) else Decimal(0)
        if cpi_curr and cpi_prev:
            rates.append((1 + nominal_monthly) * (cpi_prev / cpi_curr) - 1)
        else:
            rates.append(nominal_monthly)
        cpi_prev = cpi_curr

    return tuple(rates)


def simulated_debt_path(
    kernel_output: tuple[float, bool, int, float, int],
    values: NDArray[np.float64],
    loan_balances: NDArray[np.float64],
    withdrawal: Decimal,
    *,
    max_ltv: float,
    ltv_after: NDArray[np.float64],
    loan_draw_amount: Decimal = Decimal(0),
    loan_draws: NDArray[np.float64] | None = None,
    is_repayments: NDArray[np.bool_] | None = None,
    actual_equity_weights: NDArray[np.float64] | None = None,
    ltv_is_failure: bool = True,
) -> SimulatedPath:
    """Interpret the output of a debt kernel under the unified timing rules.

    ``values`` and ``loan_balances`` hold beginning-of-period balances (before
    the row's flows).  ``withdrawal_amounts`` and ``flows`` follow the generic
    row convention: row 0 has no withdrawal, and each later row carries the
    prior period's withdrawal.  A period-``m`` failure reports month ``m + 1``.
    A failure in the last row, which is only a valuation, reports that row.
    ``ltv_after[m]`` is the LTV after the flows of period ``m``: a path whose LTV
    exceeds ``max_ltv`` fails at the first such month, but keeps the months and
    the final value that the kernel calculated.  Depletion reports a zero final
    value; a terminal margin-call liquidation reports the post-liquidation
    portfolio value.
    """
    from fbf.core.execution.strategies.numba_kernel import (
        _SPENDING_DEPLETED,
        _SPENDING_MARGIN_CALL_TERMINAL,
    )

    final_value, _, fail_month, final_loan, reason = kernel_output
    horizon = len(values)
    failed = fail_month > 0
    failure_state = None
    if failed:
        failure_state = {
            _SPENDING_DEPLETED: "depleted",
            _SPENDING_MARGIN_CALL_TERMINAL: "margin_call_terminal",
        }[reason]
        if reason != _SPENDING_MARGIN_CALL_TERMINAL:
            final_value = 0.0
        months = fail_month
        failure_month = fail_month
    else:
        months = horizon
        failure_month = None

    completed = fail_month - 1 if failed else horizon
    if ltv_is_failure:
        breaches = ltv_after[:completed] > max_ltv
        if breaches.any():
            failure_month = min(int(breaches.argmax()) + 1, horizon - 1)
            failure_state = "ltv_exceeded"
    if failure_state is None and final_value < final_loan:
        failure_state = "debt_not_covered"
        failure_month = horizon - 1

    withdrawal_amounts = [Decimal(0)] + [withdrawal] * (months - 1)
    flows = np.full(months, -float(withdrawal), dtype=np.float64)
    flows[0] = 0.0
    return SimulatedPath(
        values=values,
        final_value=final_value,
        failure_month=failure_month,
        failure_state=failure_state,
        months_simulated=months,
        withdrawal_amounts=withdrawal_amounts,
        flows=flows,
        flow_timing=FlowTiming.BEGINNING,
        final_loan=final_loan,
        loan_balances=loan_balances,
        loan_draw_amount=loan_draw_amount,
        loan_draws=loan_draws,
        is_repayments=is_repayments,
        actual_equity_weights=actual_equity_weights,
    )


class DebtExecutor(SimulationExecutor):
    """Numba executor of one debt study, which *family* describes."""

    def __init__(
        self,
        family: DebtFamily,
        profiler: Profiler | None = None,
        materialize_timeline: bool = False,
    ) -> None:
        self.family = family
        self._profiler = profiler or NoOpProfiler()
        self._materialize_timeline = materialize_timeline
        self._market = MarketCache()

    def execute(self, definition: ExperimentDefinition) -> ExperimentRun:
        """Execute *definition* with the kernel of the family.

        Contexts are grouped by the parameters that drive the trajectory and split
        into clusters whose datasets are identity prefixes of one another and whose
        monthly rates agree as floats, so every horizon can use the inputs of the
        cluster's longest member. Decimal-only differences below float resolution
        share a cluster because the kernel receives the same rates. Each cluster
        runs the kernel once per distinct horizon.

        An ineligible context raises ``UnsupportedConfigurationError``: a debt study
        never falls back to an engine with other fee or ordering conventions.
        """
        family = self.family
        market = self._market
        profiler = self._profiler
        materialize_timeline = self._materialize_timeline
        prefix = family.prefix
        contexts = definition.simulation_contexts
        market.retain(contexts)
        profiler.start(f"{prefix}_grouping")
        grouped: dict[tuple[object, ...], list[SimulationContext]] = {}
        for context in contexts:
            if not family.is_eligible(context):
                raise UnsupportedConfigurationError(family.unsupported_message(context))
            grouped.setdefault(family.group_key(context), []).append(context)
        profiler.stop(f"{prefix}_grouping")
        # The definition keeps every context alive for the whole call, so the
        # identity-based cache key cannot be reused by another object meanwhile.
        rates_cache: dict[
            tuple[int, int, Decimal | None, bool, int, int], NDArray[np.float64]
        ] = {}

        def rates_for(context: SimulationContext) -> NDArray[np.float64]:
            key = (
                _dataset_token(context),
                id(context.interest_rate_schedule),
                context.interest_rate,
                context.debt_interest_rate_is_real,
                context.horizon_months,
                id(context.reference_rates),
            )
            rates = rates_cache.get(key)
            if rates is None:
                rates = np.array(
                    family.monthly_rates(context, context.horizon_months),
                    dtype=np.float64,
                )
                rates_cache[key] = rates
            return rates

        def rates_compatible(
            candidate: SimulationContext, representative: SimulationContext
        ) -> bool:
            horizon = min(candidate.horizon_months, representative.horizon_months)
            return np.array_equal(
                rates_for(candidate)[:horizon],
                rates_for(representative)[:horizon],
            )

        memo: dict[tuple[int, int], bool] = {}
        clusters: list[list[SimulationContext]] = []
        for group in grouped.values():
            clusters.extend(_trajectory_clusters(group, memo, rates_compatible))

        profiler.start(f"{prefix}_growth_factors")
        hits = misses = 0
        for cluster in clusters:
            representative = cluster[0]
            months = max(context.horizon_months for context in cluster)
            if family.ensure_growth(market, representative, months):
                hits += 1
            else:
                misses += 1
        profiler.stop(f"{prefix}_growth_factors")

        profiler.start(f"{prefix}_kernel_execution")
        results: dict[int, SimulationResult] = {}
        derived = month_work = 0
        for cluster in clusters:
            representative = cluster[0]
            rates = rates_for(representative)
            for horizon, horizon_contexts in contexts_by_horizon(cluster).items():
                month_work += horizon
                path = family.simulate(
                    market,
                    representative,
                    horizon,
                    rates[:horizon],
                    materialize_timeline,
                )
                derived += store_results(
                    horizon_contexts,
                    path,
                    path_drawdown(path),
                    materialize_timeline=materialize_timeline,
                    results=results,
                )
        profiler.stop(f"{prefix}_kernel_execution")
        profiler.start(f"{prefix}_assembly")
        ordered = tuple(results[id(context)] for context in contexts)
        profiler.stop(f"{prefix}_assembly")
        profiler.record(f"{prefix}_groups", len(clusters))
        profiler.record(f"{prefix}_derived", derived)
        profiler.record(f"{prefix}_month_work", month_work)
        profiler.record(f"{prefix}_gf_cache_hits", hits)
        profiler.record(f"{prefix}_gf_cache_misses", misses)
        return ExperimentRun(definition=definition, simulation_results=ordered)
