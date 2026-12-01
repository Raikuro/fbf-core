"""Tests for the public optimize_study_swr wrapper."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast
from unittest.mock import MagicMock, patch

import pytest

from fbf.core.optimization import optimize_study_swr
from fbf.core.optimization.swr_optimizer import EvaluationOutcome, OptimizerOutcome


class _StubEvaluator:
    def evaluate(self, candidate: Any) -> EvaluationOutcome:
        return EvaluationOutcome(success=True, provenance={"candidate": str(candidate)})


@patch("fbf.core.optimization.SWROptimizer")
def test_forwards_supported_arguments(mock_optimizer_cls: MagicMock) -> None:
    evaluator = _StubEvaluator()
    expected = OptimizerOutcome(
        candidate_value=Decimal("0.04"),
        provenance={"source": "stub"},
        diagnostic="stub",
    )
    mock_optimizer_cls.return_value.optimize.return_value = expected

    result = optimize_study_swr(
        evaluator,
        domain_min=Decimal("0.02"),
        domain_max=Decimal("0.06"),
        precision=Decimal("0.001"),
    )

    assert result is expected
    mock_optimizer_cls.return_value.optimize.assert_called_once_with(
        evaluator=evaluator,
        domain_min=Decimal("0.02"),
        domain_max=Decimal("0.06"),
        precision=Decimal("0.001"),
    )


@patch("fbf.core.optimization.SWROptimizer")
def test_uses_default_search_bounds(mock_optimizer_cls: MagicMock) -> None:
    evaluator = _StubEvaluator()
    expected = OptimizerOutcome(
        candidate_value=Decimal("0.05"),
        provenance={},
        diagnostic="stub",
    )
    mock_optimizer_cls.return_value.optimize.return_value = expected

    result = optimize_study_swr(evaluator)

    assert result is expected
    mock_optimizer_cls.return_value.optimize.assert_called_once_with(
        evaluator=evaluator,
        domain_min=Decimal("0.01"),
        domain_max=Decimal("0.10"),
        precision=Decimal("0.0001"),
    )


def test_rejects_unknown_keyword_argument() -> None:
    wrapper = cast(Any, optimize_study_swr)

    with pytest.raises(
        TypeError, match="unexpected keyword argument 'max_iterations'"
    ):
        wrapper(_StubEvaluator(), max_iterations=10)
