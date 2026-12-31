"""Withdrawal rates of a study and comparative strategy analytics."""

from __future__ import annotations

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
from fbf.core.optimization.rate_grid import HighestRate, highest_withdrawal_rates

__all__ = [
    "EvaluationResult",
    "GroupingDimension",
    "HighestRate",
    "MetricAggregation",
    "MetricDefinition",
    "MetricDirection",
    "RankingRule",
    "StrategyComparator",
    "StrategyComparisonReport",
    "highest_withdrawal_rates",
]
