"""The production optimizer finds the optimized values of Part 52 by itself."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.execution.pipeline.simulation import ExperimentDefinition
from fbf.core.execution.strategies.part52_numba_executor import (
    Part52NumbaExecutor,
    evaluate_part52_feasibility,
)
from fbf.core.optimization import optimize_part52
from fbf.core.optimization.part52_optimizer import optimize_part52_context
from tests.support.ern.part52_author_data import author_context, optimized_scenarios

SCENARIOS = optimized_scenarios()
_TWO_DECIMALS_OF_PERCENT = Decimal("0.0001")

each_scenario = pytest.mark.parametrize(
    "scenario", SCENARIOS, ids=[row["id"] for row in SCENARIOS]
)


def test_all_supported_scenarios_are_compared() -> None:
    assert len(SCENARIOS) == 16


def _threshold(scenario: dict[str, Any]) -> Decimal | None:
    value = scenario["drawdown_threshold"]
    return Decimal(value) if value is not None else None


def _on_track(scenario: dict[str, Any]) -> OnTrackRule | None:
    return OnTrackRule() if scenario["drawdown_threshold"] is None else None


def _check_on_track_optimum(scenario: dict[str, Any], ours: Decimal) -> None:
    """The author's solver stops at a pair that is valid, but not the best one.

    With this rule, the largest rate is not a smooth function of the borrowed share.
    """
    expected = {"1965-10-01": "0.03830", "1929-08-01": "0.04555"}
    assert ours > Decimal(scenario["withdrawal_rate"])
    assert abs(ours - Decimal(expected[scenario["first_withdrawal"]])) < Decimal("0.00001")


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
        drawdown_threshold=_threshold(scenario),
        ffr_spread=Decimal(scenario["spread"]),
        repays=scenario["repays"],
        on_track=_on_track(scenario),
    )

    assert optimum is not None
    assert optimum.metrics.feasible
    if scenario["drawdown_threshold"] is None:
        _check_on_track_optimum(scenario, optimum.withdrawal_rate)
        return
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
            drawdown_threshold=_threshold(scenario) or Decimal("0"),
            spread=Decimal(scenario["spread"]),
            repays=scenario["repays"],
            on_track=_on_track(scenario),
        )
    )

    assert optimum is not None
    assert optimum.metrics.feasible
    if scenario["drawdown_threshold"] is None:
        _check_on_track_optimum(scenario, optimum.withdrawal_rate)
        return
    assert abs(optimum.withdrawal_rate - Decimal(scenario["withdrawal_rate"])) <= Decimal(
        "1e-6"
    )
    assert abs(optimum.borrow_pct - Decimal(scenario["borrow_pct"])) <= Decimal("1e-5")


@pytest.mark.parametrize(
    "scenario",
    [row for row in SCENARIOS if row["drawdown_threshold"] is None],
    ids=[row["id"] for row in SCENARIOS if row["drawdown_threshold"] is None],
)
def test_author_on_track_pair_remains_valid_and_matches_trajectory(
    scenario: dict[str, Any],
) -> None:
    context = author_context(
        date.fromisoformat(scenario["first_withdrawal"]),
        withdrawal_rate=Decimal(scenario["withdrawal_rate"]),
        borrow_pct=Decimal(scenario["borrow_pct"]),
        drawdown_threshold=Decimal("0"),
        spread=Decimal(scenario["spread"]),
        on_track=OnTrackRule(),
    )
    metrics = evaluate_part52_feasibility(
        context,
        final_net_worth_target=Decimal("249999"),
        max_loan_to_portfolio_limit=Decimal("0.500001"),
    )
    assert metrics.feasible
    assert abs(metrics.final_portfolio_value - Decimal(scenario["final_portfolio"])) < Decimal("1")
    assert abs(metrics.final_loan_balance - Decimal(scenario["final_loan"])) < Decimal("1")
    assert abs(metrics.min_net_worth - Decimal(scenario["min_net_worth"])) < Decimal("1")
    assert abs(
        metrics.max_loan_to_portfolio - Decimal(scenario["max_ltv"])
    ) < Decimal("1e-6")

    run = Part52NumbaExecutor(materialize_timeline=True).execute(
        ExperimentDefinition(
            name="part52-author-on-track", description="", simulation_contexts=(context,)
        )
    )
    timeline = run.simulation_results[0].timeline.monthly_results
    draws = sum(
        result.withdrawal_decision is not None
        and result.withdrawal_decision.loan_draw_amount > 0
        for result in timeline
    )
    repayments = sum(
        result.withdrawal_decision is not None
        and result.withdrawal_decision.is_repayment
        for result in timeline
    )
    assert draws == scenario["draw_months"]
    assert repayments == scenario["repayment_months"]
