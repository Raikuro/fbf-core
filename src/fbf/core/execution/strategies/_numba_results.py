"""Shared result models and assembly for Numba strategy executors."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution.pipeline.simulation import (
    SimulationResult,
    SimulationStatistics,
    SimulationTimeline,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.drawdown import FlowTiming
from fbf.core.execution.strategies.drawdown_adapter import (
    DrawdownResult,
    compute_optional_drawdown,
)
from fbf.core.execution.strategies.trajectory import build_simulation_timeline


@dataclass(frozen=True)
class NumbaReport:
    """Execution report for one Numba executor run."""

    logical_units: int
    groups: int
    longest_path_evaluations: int
    derived_results: int
    independent_evaluations: int
    month_work: int
    gf_cache_hits: int
    gf_cache_misses: int


@dataclass(frozen=True)
class SimulatedPath:
    """One simulated trajectory, before any per-context evaluation.

    ``values`` may be longer than ``months_simulated``; every other sequence
    covers at least that many months. A set ``failure_month`` marks the first
    failure month and does not necessarily mark where path calculation stopped.
    ``flows`` are the external flows of each month for the drawdown, positive for
    a contribution.  They hold the same amounts as ``net_cash_flows``, or as
    ``withdrawal_amounts`` without it, which only the timeline reads: converting
    those ``Decimal`` amounts one by one costs more than the drawdown itself.
    """

    values: NDArray[np.float64]
    final_value: float
    failure_month: int | None
    failure_state: str | None
    months_simulated: int
    withdrawal_amounts: Sequence[Decimal]
    flows: NDArray[np.float64]
    flow_timing: FlowTiming
    final_loan: float = 0.0
    net_cash_flows: Sequence[Money | None] | None = None
    loan_balances: NDArray[np.float64] | None = None
    loan_draw_amount: Decimal = Decimal("0")
    loan_draw_amounts: Sequence[Decimal] | None = None
    is_repayments: NDArray[np.bool_] | None = None
    actual_equity_weights: NDArray[np.float64] | None = None
    target_equity_weights: Sequence[Decimal] | None = None


def contexts_by_horizon(
    contexts: Sequence[SimulationContext],
) -> dict[int, list[SimulationContext]]:
    """Group contexts by horizon while preserving first-seen order."""
    grouped: dict[int, list[SimulationContext]] = {}
    for context in contexts:
        grouped.setdefault(context.horizon_months, []).append(context)
    return grouped


def money(value: float) -> Money:
    """Convert a kernel float to euro money using its decimal string form."""
    return Money(Decimal(str(value)), Currency.EUR)


def apply_fv_check(
    result: SimulationResult,
    context: SimulationContext,
    *,
    final_loan: float = 0.0,
) -> SimulationResult:
    """Return *result* with the final-value success criterion applied.

    A final-value target miss is an evaluation-criterion failure, not an
    operational terminal failure: only ``success`` is flipped, while
    ``failure_month`` and ``failure_state`` remain those of the underlying
    result (``None`` for a trajectory that survived to the horizon).
    """
    if context.final_value_target is None:
        return result
    survived = result.statistics.success
    if survived:
        threshold = context.final_value_target * context.initial_wealth.amount
        net_worth = result.statistics.final_wealth.amount - Decimal(
            str(final_loan)
        )
        if net_worth < threshold:
            survived = False
    if survived == result.statistics.success:
        return result
    statistics = SimulationStatistics(
        final_wealth=result.statistics.final_wealth,
        max_drawdown=result.statistics.max_drawdown,
        success=survived,
        failure_month=result.statistics.failure_month,
        failure_state=result.statistics.failure_state,
        months_simulated=result.statistics.months_simulated,
        execution_time_seconds=result.statistics.execution_time_seconds,
    )
    return SimulationResult(timeline=result.timeline, statistics=statistics)


def path_drawdown(path: SimulatedPath) -> DrawdownResult:
    """Compute the optional drawdown of the simulated months of *path*.

    Only ``months_simulated`` observations and flows are consumed, so a derived
    path may keep longer sequences.
    """
    months = path.months_simulated
    values = path.values
    net_worth = values[:months]
    if path.loan_balances is not None:
        net_worth = net_worth - path.loan_balances[:months]
    return compute_optional_drawdown(
        net_worth, path.flows[:months], flow_timing=path.flow_timing
    )


def derive_shorter_path(
    path: SimulatedPath, drawdown: DrawdownResult, horizon: int
) -> tuple[SimulatedPath, DrawdownResult]:
    """Derive the *horizon*-month prefix of *path* and its drawdown.

    A failure before *horizon* also happens at the same month in the shorter
    path, so the inputs are returned unchanged.  Otherwise the shorter path
    survives to *horizon* and its drawdown is the measured prefix of the longer
    one, unless that drawdown is unavailable or *horizon* has no interval.
    """
    if path.failure_month is not None and path.failure_month < horizon:
        return path, drawdown
    shorter = replace(
        path,
        values=path.values[:horizon],
        final_value=float(path.values[horizon - 1]),
        failure_month=None,
        failure_state=None,
        months_simulated=horizon,
    )
    if drawdown.path is None or horizon < 2:
        return shorter, path_drawdown(shorter)
    prefix = drawdown.path[:horizon]
    return shorter, DrawdownResult(
        months=horizon,
        path=prefix,
        max_drawdown=float(prefix.max()),
    )


def store_results(
    contexts: Sequence[SimulationContext],
    path: SimulatedPath,
    drawdown: DrawdownResult,
    *,
    materialize_timeline: bool,
    results: dict[int, SimulationResult],
) -> int:
    """Store the result of *path* for every context and count the distinct ones.

    The contexts share one trajectory group and horizon, so the timeline is
    built once and the already computed *drawdown* is reused.  Only the
    final-value check depends on the context, through ``initial_wealth`` and
    ``final_value_target``; contexts that agree in both share one result object.
    """
    timeline = None
    if materialize_timeline:
        context = contexts[0]
        timeline = build_simulation_timeline(
            context,
            path.values,
            n_months=path.months_simulated,
            withdrawal_reason=type(context.withdrawal_policy).__name__,
            withdrawal_amounts=path.withdrawal_amounts,
            net_cash_flows=path.net_cash_flows,
            loan_draw_amount=path.loan_draw_amount,
            loan_balances=path.loan_balances,
            loan_draw_amounts=path.loan_draw_amounts,
            is_repayments=path.is_repayments,
            actual_equity_weights=path.actual_equity_weights,
            target_equity_weights=path.target_equity_weights,
            drawdowns=drawdown.drawdowns,
        )
    base = SimulationResult(
        timeline=timeline or SimulationTimeline(monthly_results=()),
        statistics=SimulationStatistics(
            final_wealth=money(path.final_value),
            max_drawdown=drawdown.max_drawdown,
            success=path.failure_month is None,
            failure_month=path.failure_month,
            failure_state=path.failure_state,
            months_simulated=path.months_simulated,
            execution_time_seconds=0.0,
        ),
    )
    dedup: dict[tuple[object, object], SimulationResult] = {}
    for context in contexts:
        key = (context.initial_wealth, context.final_value_target)
        result = dedup.get(key)
        if result is None:
            result = apply_fv_check(
                base, context, final_loan=path.final_loan
            )
            dedup[key] = result
        results[id(context)] = result
    return len(dedup)
