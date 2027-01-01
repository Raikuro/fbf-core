"""The published pairs of rate and share of Part 52 meet the conditions of the article."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.execution._unit_context import translate_plan
from fbf.core.execution.pipeline.simulation import ExperimentDefinition
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies._debt_execution import (
    DebtExecutor,
)
from fbf.core.execution.strategies.part52_numba_executor import (
    PART52,
)
from fbf.core.study import StudyConfiguration, build_study_plan
from tests.support.ern.part52_author_data import author_context, optimized_scenarios
from tests.support.ern.part52_conditions import part52_conditions

SCENARIOS = optimized_scenarios()
# Steps of the withdrawal rate. Our pairs have fewer decimals than those of the author.
_AUTHOR_STEP = Decimal("0.000001")
_OUR_STEP = Decimal("0.0001")
# The pairs of "ours" in the methodology that our data keeps valid with their few decimals:
# first withdrawal, trigger (None is the test of whether it is on track), spread, rate, share.
CANONICAL_PAIRS = (
    ("1965-10-01", "0.20", "0.005", "0.039078", "0.4107"),
    ("1965-10-01", "0.35", "0.005", "0.037254", "1"),
    ("1965-10-01", "0.25", "0.0125", "0.038665", "0.4988"),
    ("1929-08-01", "0.20", "0.005", "0.046274", "0.4423"),
    ("1929-08-01", "0.30", "0.005", "0.047967", "0.6841"),
    ("1929-08-01", None, "0.005", "0.045549", "0.6779"),
)

# The largest rates without a loan that the article prints, by first withdrawal.
RATES_WITHOUT_LOAN = (("1965-10-01", "0.0358"), ("1929-08-01", "0.0361"))
_HALF_OF_THE_LAST_DECIMAL = Decimal("0.00005")


def _author(scenario: dict[str, Any], rate: Decimal) -> SimulationContext:
    threshold = scenario["drawdown_threshold"]
    return author_context(
        date.fromisoformat(scenario["first_withdrawal"]),
        withdrawal_rate=rate,
        borrow_pct=Decimal(scenario["borrow_pct"]),
        drawdown_threshold=Decimal(threshold or 0),
        spread=Decimal(scenario["spread"]),
        repays=scenario["repays"],
        on_track=OnTrackRule() if threshold is None else None,
    )


def _canonical(
    first_withdrawal: str, threshold: str | None, spread: str, rate: Decimal, share: str
) -> SimulationContext:
    configuration = StudyConfiguration(
        name="part52-pair",
        description="Part 52 pair of rate and share",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="Part52WithdrawalPolicy",
        withdrawal_policy_values=(rate,),
        horizon_years=(30,),
        cohort_horizon_years=60,
        debt_borrow_pct=Decimal(share),
        debt_drawdown_threshold=Decimal(threshold) if threshold is not None else None,
        debt_on_track=OnTrackRule() if threshold is None else None,
        ffr_spread=Decimal(spread),
        debt_ltv_enforcement=False,
        expense_ratio=Decimal("0.0005"),
    )
    built = build_study_plan(
        configuration, "data/inputs/ern", Money(Decimal(1000000), Currency.EUR)
    )
    return next(
        context
        for context in translate_plan(built.plan)
        if context.start_date == date.fromisoformat(first_withdrawal)
    )


def test_all_supported_scenarios_are_checked() -> None:
    assert len(SCENARIOS) == 16


@pytest.mark.parametrize("scenario", SCENARIOS, ids=[row["id"] for row in SCENARIOS])
def test_author_pair_is_valid_and_a_higher_rate_is_not(scenario: dict[str, Any]) -> None:
    """With the author's market data and his share of borrowing."""
    rate = Decimal(scenario["withdrawal_rate"])

    assert part52_conditions(_author(scenario, rate)).meets_the_article()
    assert not part52_conditions(_author(scenario, rate + _AUTHOR_STEP)).meets_the_article()


@pytest.mark.parametrize(
    "pair", CANONICAL_PAIRS, ids=[f"{p[0]}-{p[1]}-{p[2]}" for p in CANONICAL_PAIRS]
)
def test_our_pair_is_valid_with_canonical_data_and_a_higher_rate_is_not(
    pair: tuple[str, str | None, str, str, str],
) -> None:
    first_withdrawal, threshold, spread, rate, share = pair
    low, high = (
        part52_conditions(_canonical(first_withdrawal, threshold, spread, value, share))
        for value in (Decimal(rate), Decimal(rate) + _OUR_STEP)
    )

    assert low.meets_the_article()
    assert not high.meets_the_article()


@pytest.mark.parametrize("author_data", [True, False], ids=["author", "canonical"])
@pytest.mark.parametrize(("first_withdrawal", "published"), RATES_WITHOUT_LOAN)
def test_largest_rate_without_a_loan_rounds_to_the_published_one(
    first_withdrawal: str, published: str, author_data: bool
) -> None:
    """A rate that rounds to the published one is valid, and the first that rounds above is not."""

    def meets(rate: Decimal) -> bool:
        if author_data:
            context = author_context(
                date.fromisoformat(first_withdrawal),
                withdrawal_rate=rate,
                borrow_pct=Decimal(0),
                drawdown_threshold=None,
                spread=Decimal("0.005"),
            )
        else:
            context = _canonical(first_withdrawal, "0", "0.005", rate, "0")
        return part52_conditions(context).meets_the_article()

    assert meets(Decimal(published) - _HALF_OF_THE_LAST_DECIMAL)
    assert not meets(Decimal(published) + _HALF_OF_THE_LAST_DECIMAL)


@pytest.mark.parametrize(
    "scenario",
    [row for row in SCENARIOS if row["drawdown_threshold"] is None],
    ids=[row["id"] for row in SCENARIOS if row["drawdown_threshold"] is None],
)
def test_author_on_track_pair_remains_valid_and_matches_trajectory(
    scenario: dict[str, Any],
) -> None:
    context = _author(scenario, Decimal(scenario["withdrawal_rate"]))
    conditions = part52_conditions(context)
    assert conditions.meets_the_article()
    assert abs(conditions.final_portfolio_value - Decimal(scenario["final_portfolio"])) < Decimal(1)
    assert abs(conditions.final_loan_balance - Decimal(scenario["final_loan"])) < Decimal(1)
    assert abs(conditions.min_net_worth - Decimal(scenario["min_net_worth"])) < Decimal(1)
    assert abs(
        conditions.max_loan_to_portfolio - Decimal(scenario["max_ltv"])
    ) < Decimal("1e-6")

    run = DebtExecutor(PART52, materialize_timeline=True).execute(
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
