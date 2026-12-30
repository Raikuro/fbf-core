"""Benchmark helpers — synthetic domain object factories.

These are independent of the P4.1 integration helpers and are
optimised for performance benchmark setup.
"""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution.pipeline.simulation import (
    SimulationResult,
    SimulationStatistics,
    SimulationTimeline,
)


def make_simulation_result(
    final_wealth: str = "500000.00",
    success: bool = True,
    failure_month: int | None = None,
    months_simulated: int = 120,
) -> SimulationResult:
    """Create a deterministic synthetic simulation result."""
    return SimulationResult(
        timeline=SimulationTimeline(monthly_results=()),
        statistics=SimulationStatistics(
            final_wealth=Money(Decimal(final_wealth), Currency.EUR),
            max_drawdown=0.05,
            success=success,
            failure_month=failure_month,
            failure_state=None,
            months_simulated=months_simulated,
            execution_time_seconds=0.01,
        ),
    )
