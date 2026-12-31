"""SWR optimization and comparative strategy analytics."""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.optimizer.strategy_comparator import StrategyComparator
from fbf.core.domain.optimizer.types import (
    EvaluationResult,
    GroupingDimension,
    MetricAggregation,
    MetricDefinition,
    MetricDirection,
    RankingRule,
    StrategyComparisonReport,
)
from fbf.core.optimization.part52_optimizer import (
    Part52Optimum,
    optimize_part52,
)
from fbf.core.optimization.rate_grid import HighestRate, highest_withdrawal_rates
from fbf.core.optimization.swr_optimizer import (
    EvaluationOutcome,
    Evaluator,
    OptimizerOutcome,
    SWROptimizationResult,
    SWROptimizer,
)


def optimize_study_swr(
    evaluator: Evaluator,
    domain_min: Decimal = Decimal("0.01"),
    domain_max: Decimal = Decimal("0.10"),
    precision: Decimal = Decimal("0.0001"),
) -> SWROptimizationResult:
    """Solve for maximum Safe Withdrawal Rate satisfying target success rate.

    Parameters
    ----------
    evaluator:
        Evaluator used to test candidate withdrawal rates.
    domain_min:
        Lower bound of the withdrawal-rate search domain.
    domain_max:
        Upper bound of the withdrawal-rate search domain.
    precision:
        Required search precision.

    Raises
    ------
    TypeError:
        If an unsupported keyword argument is supplied.
    ValueError:
        If the domain or precision is invalid.
    """
    optimizer = SWROptimizer()
    return optimizer.optimize(
        evaluator=evaluator,
        domain_min=domain_min,
        domain_max=domain_max,
        precision=precision,
    )


__all__ = [
    "EvaluationOutcome",
    "EvaluationResult",
    "GroupingDimension",
    "HighestRate",
    "MetricAggregation",
    "MetricDefinition",
    "MetricDirection",
    "OptimizerOutcome",
    "Part52Optimum",
    "RankingRule",
    "SWROptimizationResult",
    "SWROptimizer",
    "StrategyComparator",
    "StrategyComparisonReport",
    "highest_withdrawal_rates",
    "optimize_part52",
    "optimize_study_swr",
]
