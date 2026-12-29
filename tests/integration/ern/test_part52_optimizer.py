"""The production optimizer finds the optimized values of Part 52 by itself."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.optimization import optimize_part52
from fbf.core.optimization.part52_optimizer import optimize_part52_context
from tests.support.ern.part52_author_data import author_context, optimized_scenarios

SCENARIOS = optimized_scenarios()
_TWO_DECIMALS_OF_PERCENT = Decimal("0.0001")

each_scenario = pytest.mark.parametrize(
    "scenario", SCENARIOS, ids=[row["id"] for row in SCENARIOS]
)


def test_all_supported_scenarios_are_compared() -> None:
    assert len(SCENARIOS) == 12


@each_scenario
def test_published_values_with_canonical_data(scenario: dict[str, Any]) -> None:
    """The rates equal the two decimals of the article.

    The author's equity returns for 1965 differ from the canonical ones in some months, so
    the shares are not identical.
    """
    optimum = optimize_part52(
        data_dir="data/inputs/ern",
        initial_wealth=Money(Decimal("1000000"), Currency.EUR),
        first_withdrawal=date.fromisoformat(scenario["first_withdrawal"]),
        drawdown_threshold=Decimal(scenario["drawdown_threshold"]),
        ffr_spread=Decimal(scenario["spread"]),
    )

    assert optimum is not None
    assert optimum.metrics.feasible
    published = Decimal(scenario["withdrawal_rate"]).quantize(_TWO_DECIMALS_OF_PERCENT)
    assert optimum.withdrawal_rate.quantize(_TWO_DECIMALS_OF_PERCENT) == published
    tolerance = (
        Decimal("0.004")
        if scenario["id"] == "1965_25pct_trigger_spread_2.75"
        else Decimal("0.0002")
    )
    assert abs(optimum.borrow_pct - Decimal(scenario["borrow_pct"])) <= tolerance


@each_scenario
def test_author_values_with_author_data(scenario: dict[str, Any]) -> None:
    """With the author's market data, both values are the author's."""
    optimum = optimize_part52_context(
        author_context(
            date.fromisoformat(scenario["first_withdrawal"]),
            withdrawal_rate=Decimal("0"),
            borrow_pct=Decimal("0"),
            drawdown_threshold=Decimal(scenario["drawdown_threshold"]),
            spread=Decimal(scenario["spread"]),
        )
    )

    assert optimum is not None
    assert optimum.metrics.feasible
    assert abs(optimum.withdrawal_rate - Decimal(scenario["withdrawal_rate"])) <= Decimal(
        "1e-6"
    )
    assert abs(optimum.borrow_pct - Decimal(scenario["borrow_pct"])) <= Decimal("1e-5")
