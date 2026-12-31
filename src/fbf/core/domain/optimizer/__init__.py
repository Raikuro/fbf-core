"""Domain optimizer package.

Contains strategy comparison abstractions for safe withdrawal rate analysis.
"""

from .strategy_comparator import StrategyComparator
from .types import (
    EvaluationError,
    EvaluationResult,
    Evaluator,
    InvalidInputError,
    MetricAggregation,
    MetricDefinition,
    MetricDirection,
    RankingRule,
    StrategyComparisonReport,
)

__all__ = [
    "EvaluationError",
    "EvaluationResult",
    "Evaluator",
    "InvalidInputError",
    "MetricAggregation",
    "MetricDefinition",
    "MetricDirection",
    "RankingRule",
    "StrategyComparator",
    "StrategyComparisonReport",
]
