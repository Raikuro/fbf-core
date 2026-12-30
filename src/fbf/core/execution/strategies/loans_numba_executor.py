"""Numba-accelerated executor for studies with investment loans."""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.policies import (
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
    WithdrawalFrequency,
    allocation_identity,
)
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    ExperimentRun,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler, Profiler
from fbf.core.execution.strategies._debt_execution import DebtFamily, execute_debt_study
from fbf.core.execution.strategies._market_cache import MarketCache, gf_cache_key
from fbf.core.execution.strategies._numba_results import NumbaReport, SimulatedPath
from fbf.core.execution.strategies.drawdown import FlowTiming
from fbf.core.execution.strategies.eligibility import (
    _initial_portfolio_value,
    is_constant_allocation_eligible,
)


def is_loans_eligible(context: SimulationContext) -> bool:
    """Return True when *context* can use the loans Numba executor."""
    if not context.loans:
        return False
    if any(loan.variable_rate is not None for loan in context.loans) and (
        context.reference_rates is None
        or len(context.reference_rates) < context.horizon_months
    ):
        return False
    if not is_constant_allocation_eligible(context):
        return False
    return not (
        context.external_cash_flow_schedule is not None
        or context.interest_rate is not None
        or context.interest_rate_schedule is not None
        or context.loan_draw_rate is not None
        or context.ltv_limit is not None
        or context.withdrawal_base is not None
        or context.debt_interest_rate_is_real
    )


def _loans_group_key(context: SimulationContext) -> tuple[object, ...]:
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
    withdrawal = cast(FixedRealWithdrawalPolicy, context.withdrawal_policy)
    asset_classes = tuple(
        holding.asset_class for holding in context.initial_portfolio.holdings
    )
    return (
        context.start_date,
        allocation_identity(allocation, asset_classes),
        context.expense_ratio or Decimal("0"),
        context.initial_portfolio,
        withdrawal.withdrawal_rate,
        withdrawal.frequency,
        context.loans,
    )


def _loan_monthly_rates(
    context: SimulationContext, horizon: int
) -> tuple[tuple[Decimal, Decimal], ...]:
    """Return ``(inflation factor, reference rate)`` of each month.

    The inflation factor is ``CPI[m-1] / CPI[m]``, or 1 without a price level.
    """
    references = context.reference_rates or (Decimal("0"),) * horizon
    rates: list[tuple[Decimal, Decimal]] = []
    for m in range(horizon):
        if m == 0:
            factor = Decimal("1")
        else:
            current = context.dataset[m].inflation_cumulative
            previous = context.dataset[m - 1].inflation_cumulative
            factor = (
                Decimal("1") if current == 0 or previous == 0 else previous / current
            )
        rates.append((factor, references[m]))
    return tuple(rates)


def _unsupported_message(context: SimulationContext) -> str:
    return (
        "LoansNumbaExecutor received an unsupported configuration "
        f"(cohort={context.cohort!r}, "
        f"start_date={context.start_date.isoformat()!r}). "
        "Loans execution requires a ConstantAllocationPolicy, a "
        "FixedRealWithdrawalPolicy, one or more declared loans, reference "
        "rates covering the horizon when a loan is variable, and no "
        "interest rate, interest-rate schedule, loan draw rate, LTV limit, "
        "withdrawal base, or external cash-flow schedule."
    )


def _simulate(
    market: MarketCache,
    context: SimulationContext,
    horizon: int,
    rates: NDArray[np.float64],
    materialize_timeline: bool,
) -> SimulatedPath:
    """Run the kernel for one horizon.  ``rates`` holds inflation factors and references."""
    from fbf.core.execution.strategies.numba_kernel import (
        _LOANS_DEBT_NOT_COVERED,
        _LOANS_DEPLETED,
        _LOANS_LTV_EXCEEDED,
        _LOANS_MARGIN_CALL_TERMINAL,
        _LOANS_SUCCESS,
        _simulate_loans,
    )

    policy = cast(FixedRealWithdrawalPolicy, context.withdrawal_policy)
    interval = 12 if policy.frequency is WithdrawalFrequency.ANNUAL else 1
    own = float(_initial_portfolio_value(context))
    withdrawal = own * float(policy.withdrawal_rate) * interval / 12.0
    loans = context.loans
    monthly_rates = np.zeros((len(loans), horizon), dtype=np.float64)
    months_elapsed = np.arange(horizon)
    for index, loan in enumerate(loans):
        if loan.variable_rate is None:
            assert loan.interest_rate is not None
            monthly_rates[index] = float(loan.interest_rate) / 12.0
            continue
        # An instalment loan keeps the rate of the first month after its last review.
        # Month 0 has no interest, so its rate is not used.
        review = loan.review_months or 1
        first = np.maximum((months_elapsed - 1) // review * review + 1, 0)
        monthly_rates[index] = (
            rates[np.minimum(first, horizon - 1), 1] + float(loan.variable_rate.spread)
        ) / 12.0
    values = np.empty(horizon, dtype=np.float64)
    debt = np.empty(horizon, dtype=np.float64)
    net_worth, failure_month, reason, months = _simulate_loans(
        market.static_growth[gf_cache_key(context)][:horizon],
        rates[:, 0],
        own,
        np.array([float(loan.amount) for loan in loans], dtype=np.float64),
        monthly_rates,
        np.array([loan.interest_rate_is_real for loan in loans], dtype=np.bool_),
        np.array([(loan.term_years or 0) * 12 for loan in loans], dtype=np.int64),
        np.array([loan.ltv_enforcement for loan in loans], dtype=np.bool_),
        np.array([loan.ltv_is_failure for loan in loans], dtype=np.bool_),
        np.array([float(loan.ltv_limit or 1) for loan in loans], dtype=np.float64),
        withdrawal,
        interval,
        horizon,
        values,
        debt,
    )
    flows = np.zeros(months, dtype=np.float64)
    flows[1::interval] = -withdrawal
    withdrawal_amounts = [Decimal("0")] * months
    withdrawal_amounts[1::interval] = [Decimal(str(withdrawal))] * len(
        range(1, months, interval)
    )
    return SimulatedPath(
        values=values,
        final_value=net_worth,
        failure_month=None if reason == _LOANS_SUCCESS else failure_month,
        failure_state={
            _LOANS_SUCCESS: None,
            _LOANS_DEPLETED: "depleted",
            _LOANS_LTV_EXCEEDED: "ltv_exceeded",
            _LOANS_MARGIN_CALL_TERMINAL: "margin_call_terminal",
            _LOANS_DEBT_NOT_COVERED: "debt_not_covered",
        }[reason],
        months_simulated=months,
        withdrawal_amounts=withdrawal_amounts,
        flows=flows,
        flow_timing=FlowTiming.BEGINNING,
        loan_balances=debt,
    )


_FAMILY = DebtFamily(
    prefix="loans",
    is_eligible=is_loans_eligible,
    unsupported_message=_unsupported_message,
    group_key=_loans_group_key,
    monthly_rates=_loan_monthly_rates,
    ensure_growth=MarketCache.ensure_static_growth,
    simulate=_simulate,
)


class LoansNumbaExecutor(SimulationExecutor):
    """Numba executor for investment loans."""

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
            _FAMILY,
            definition,
            self._market,
            self._profiler,
            self._materialize_timeline,
        )
        return run
