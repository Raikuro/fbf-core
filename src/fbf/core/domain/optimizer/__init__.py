"""Domain optimizer package.

Contains strategy comparison abstractions for safe withdrawal rate analysis.
"""

from .strategy_comparator import StrategyComparator
from .types import (
    EvaluationResult,
    InvalidInputError,
    MetricAggregation,
    MetricDefinition,
    MetricDirection,
    RankingRule,
    StrategyComparisonReport,
)

__all__ = [
    "EvaluationResult",
    "InvalidInputError",
    "MetricAggregation",
    "MetricDefinition",
    "MetricDirection",
    "RankingRule",
    "StrategyComparator",
    "StrategyComparisonReport",
]
