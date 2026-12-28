"""Domain optimizer package.

Contains strategy comparison abstractions for safe withdrawal rate analysis.
"""

from .strategy_comparator import StrategyComparator
from .types import (
    EvaluationError,
    EvaluationResult,
    Evaluator,
    InvalidInputError,
    MetricDefinition,
    MetricDirection,
    RankingRule,
    StrategyComparisonReport,
)

__all__ = [
    "EvaluationResult",
    "Evaluator",
    "InvalidInputError",
    "EvaluationError",
    "MetricDefinition",
    "MetricDirection",
    "RankingRule",
    "StrategyComparisonReport",
    "StrategyComparator",
]
