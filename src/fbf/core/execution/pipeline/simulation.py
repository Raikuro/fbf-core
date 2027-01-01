"""Execution model objects for the Engine application.

Contains application-layer simulation results and experiment definitions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from fbf.core.domain.model.allocation import Allocation
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Money
from fbf.core.domain.model.portfolio import Portfolio
from fbf.core.domain.policies.decisions import WithdrawalDecision
from fbf.core.execution.pipeline.simulation_context import SimulationContext


@dataclass(frozen=True)
class MonthlyResult:
    """Immutable snapshot of the completed state at the end of one month."""

    date: date
    period_index: int
    market_snapshot: MarketSnapshot
    portfolio: Portfolio
    allocation: Allocation | None
    allocation_target: Allocation | None
    withdrawal_decision: WithdrawalDecision | None
    drawdown: float | None
    debt_snapshot: DebtSnapshot | None = None
    is_repayment: bool = False
    # Signed net portfolio cash flow for the transition ending at this
    # snapshot (positive withdrawal, negative contribution).  ``None`` when no
    # external cash-flow schedule was applied.
    net_cash_flow: Money | None = None

    @property
    def portfolio_value(self) -> Decimal:
        """Value of the portfolio at the prices of the month, without any debt."""
        return self.portfolio.value(self.market_snapshot.index_levels)

    @property
    def equity_weight(self) -> Decimal | None:
        """Share of equity in the allocation, or ``None`` if there is none."""
        if self.allocation is None:
            return None
        for asset_class, weight in self.allocation.weights.items():
            if asset_class.id == "equity":
                return weight
        return None


@dataclass(frozen=True)
class DebtSnapshot:
    """Immutable snapshot of debt state for observability.

    This is a derived snapshot computed at the end of each period.
    It provides a read-only view of the debt state for diagnostics.
    """

    loan_balance: Decimal
    cash_balance: Decimal
    ltv: Decimal
    net_worth: Decimal
    ltv_enforcement: bool = True
    is_repayment: bool = False


@dataclass(frozen=True)
class SimulationTimeline:
    """Immutable history of all MonthlyResult records."""

    monthly_results: Sequence[MonthlyResult]


@dataclass(frozen=True)
class SimulationStatistics:
    """Derived metrics for a completed Simulation.

    ``failure_month`` is the first failure month and can precede
    ``months_simulated`` when an LTV breach is observed without enforcement.
    ``final_loan`` is the debt that the final-value check subtracts from ``final_wealth``.
    """

    final_wealth: Money
    max_drawdown: float | None
    success: bool
    failure_month: int | None
    failure_state: str | None
    months_simulated: int
    final_loan: Decimal = Decimal(0)
    execution_time_seconds: float = field(default=0.0, compare=False)


@dataclass(frozen=True)
class SimulationResult:
    """Final result produced by a completed Simulation."""

    timeline: SimulationTimeline
    statistics: SimulationStatistics


@dataclass(frozen=True)
class ExperimentDefinition:
    """Immutable, ordered request for a scientific experiment."""

    name: str
    description: str
    simulation_contexts: tuple[SimulationContext, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("ExperimentDefinition.name must be non-empty")
        if self.description is None:
            raise ValueError("ExperimentDefinition.description is required")
        if not isinstance(self.simulation_contexts, tuple):
            raise TypeError("ExperimentDefinition.simulation_contexts must be a tuple")
        if any(
            not isinstance(context, SimulationContext)
            for context in self.simulation_contexts
        ):
            raise ValueError(
                "ExperimentDefinition.simulation_contexts must contain SimulationContext values"
            )
        if len({id(context) for context in self.simulation_contexts}) != len(
            self.simulation_contexts
        ):
            raise ValueError(
                "ExperimentDefinition.simulation_contexts must not contain duplicates"
            )


@dataclass(frozen=True)
class ExperimentRun:
    """Immutable aggregate result of a completed ExperimentDefinition."""

    definition: ExperimentDefinition
    simulation_results: tuple[SimulationResult, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.definition, ExperimentDefinition):
            raise TypeError("ExperimentRun.definition must be an ExperimentDefinition")
        if not isinstance(self.simulation_results, tuple):
            raise TypeError("ExperimentRun.simulation_results must be a tuple")
        if len(self.simulation_results) != len(self.definition.simulation_contexts):
            raise ValueError(
                "ExperimentRun.simulation_results must match the definition context count"
            )
        if any(not isinstance(result, SimulationResult) for result in self.simulation_results):
            raise TypeError(
                "ExperimentRun.simulation_results must contain SimulationResult values"
            )
