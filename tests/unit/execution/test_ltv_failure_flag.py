"""The independent LTV sale/failure settings and net-worth targeting."""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution.pipeline.simulation import (
    SimulationResult,
    SimulationStatistics,
    SimulationTimeline,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies._debt_execution import simulated_debt_path
from fbf.core.execution.strategies._numba_results import SimulatedPath, apply_fv_check
from fbf.core.execution.strategies.numba_kernel import (
    _simulate_part49,
    _simulate_part49_buy_and_hold,
    _simulate_part52,
)


def _path(
    kernel: str, *, sale: bool, failure: bool, draw: float = 50.0, rows: int = 2
) -> SimulatedPath:
    """Run a loan for spending with a limit of 40% and markets and interest at 0.

    The portfolio is 100 and pays nothing itself, so only a forced sale changes it.
    """
    values, loans, ltv = np.empty(rows), np.empty(rows), np.empty(rows)
    ones, zeros = np.ones(rows), np.zeros(rows)
    if kernel == "part49":
        output = _simulate_part49(
            ones, zeros, 100.0, 0.0, draw, 0.4, rows, sale, values, loans, ltv, failure
        )
    elif kernel == "part49-buy-and-hold":
        output = _simulate_part49_buy_and_hold(
            ones, ones, zeros, 100.0, 0.6, 0.0, draw, 0.4, rows, sale, values, loans,
            out_ltv=ltv, ltv_is_failure=failure,
        )
    else:
        # A threshold of 0 borrows every month; 100% borrowed leaves nothing to sell.
        output = _simulate_part52(
            ones, zeros, ones, 100.0, draw, 0.0, 1.0, 0.4, rows, sale, values, loans,
            out_ltv=ltv, ltv_is_failure=failure,
        )
    return simulated_debt_path(
        output,
        values,
        loans,
        Decimal("0"),
        max_ltv=0.4,
        ltv_after=ltv,
        ltv_is_failure=failure,
    )


_KERNELS = ("part49", "part49-buy-and-hold", "part52")


@pytest.mark.parametrize("kernel", _KERNELS)
@pytest.mark.parametrize(
    ("sale", "failure", "state", "month", "final_value", "final_loan"),
    [
        (False, False, None, None, 100.0, 50.0),
        (False, True, "ltv_exceeded", 1, 100.0, 50.0),
        # Selling 50 / 3 leaves 250 / 3 and a debt of 100 / 3, which is 40%.
        (True, False, None, None, 250 / 3, 100 / 3),
        (True, True, "margin_call_terminal", 1, 250 / 3, 100 / 3),
    ],
)
def test_the_four_combinations_of_sale_and_failure(
    kernel: str,
    sale: bool,
    failure: bool,
    state: str | None,
    month: int | None,
    final_value: float,
    final_loan: float,
) -> None:
    path = _path(kernel, sale=sale, failure=failure)

    assert (path.failure_state, path.failure_month) == (state, month)
    assert path.final_value == pytest.approx(final_value)
    assert path.final_loan == pytest.approx(final_loan)


@pytest.mark.parametrize("kernel", _KERNELS)
def test_a_sale_that_is_no_failure_goes_on_until_nothing_is_left(kernel: str) -> None:
    # Month 0 sells 25 / 3 and leaves 275 / 3; month 1 sells 75 and leaves 50 / 3.
    goes_on = _path(kernel, sale=True, failure=False, draw=45.0, rows=3)
    assert goes_on.failure_state is None
    assert goes_on.values.tolist() == pytest.approx([100.0, 275 / 3, 50 / 3])
    assert goes_on.final_loan == pytest.approx(20 / 3)

    # Month 2 would need to sell 75 again, more than what is left.
    runs_out = _path(kernel, sale=True, failure=False, draw=45.0, rows=5)
    assert (runs_out.failure_state, runs_out.failure_month) == ("depleted", 3)
    assert runs_out.final_value == 0.0


@pytest.mark.parametrize("kernel", _KERNELS)
def test_without_sale_or_failure_only_the_debt_at_the_end_counts(kernel: str) -> None:
    path = _path(kernel, sale=False, failure=False, draw=60.0, rows=3)

    assert (path.failure_state, path.failure_month) == ("debt_not_covered", 2)
    assert (path.final_value, path.final_loan) == (100.0, 120.0)


def test_final_target_uses_portfolio_minus_loans() -> None:
    base = SimulationResult(
        timeline=SimulationTimeline(monthly_results=()),
        statistics=SimulationStatistics(
            final_wealth=Money(Decimal("100"), Currency.EUR),
            max_drawdown=0.0,
            success=True,
            failure_month=None,
            failure_state=None,
            months_simulated=2,
            execution_time_seconds=0.0,
        ),
    )
    context = cast(
        SimulationContext,
        SimpleNamespace(
            final_value_target=Decimal("0.5"),
            initial_wealth=Money(Decimal("100"), Currency.EUR),
        ),
    )
    assert apply_fv_check(base, context, final_loan=20.0).statistics.success is True
    failed = apply_fv_check(base, context, final_loan=80.0)
    assert failed.statistics.success is False
    assert failed.statistics.failure_month is None
    assert failed.statistics.failure_state is None
