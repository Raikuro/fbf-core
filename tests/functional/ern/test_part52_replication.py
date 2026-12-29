"""Every scenario of the author for Part 52, run for all cohorts with our data.

``tests/integration/ern/test_part52_optimizer.py`` compares the published rates.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.execution import ExecutionOptions, _extract_simulation_contexts, execute_study_plan
from fbf.core.execution.strategies.part52_numba_executor import evaluate_part52_feasibility
from fbf.core.study import StudyConfiguration, build_study_plan

DATA_DIR = "data/inputs/ern"
FIXTURE = Path("tests/fixtures/ern/part52_author_scenarios.json")
INITIAL = Money(Decimal("1000000"), Currency.EUR)
EXPECTED_UNITS = 1739
MIN_NET_WORTH = Decimal("1000")
FINAL_NET_WORTH = Decimal("250000")
MAX_LTV = Decimal("0.5")
# Largest differences in dollars (portfolio and loan, net worth) and in loan to portfolio. The
# author's index of 1965 to 1968 is not ours, which moves the month of some repayments.
TOLERANCES = {
    "1965": (Decimal("3400"), Decimal("750"), Decimal("0.005")),
    "1929": (Decimal("0.1"), Decimal("0.1"), Decimal("0.000001")),
}
# Cohorts that survive with the optimum of one of them. The article only looks at that one.
SURVIVORS = {
    "1965_no_loan": 1739,
    "1929_no_loan": 1739,
    "1965_fixed_4pct_loan_1pct": 1707,
    "1929_fixed_4pct_loan_1pct": 1707,
    "1929_no_timing": 1650,
    "1929_20pct_trigger_no_repayment": 1649,
    "1929_20pct_trigger": 1641,
    "1929_25pct_trigger": 1636,
    "1929_30pct_trigger": 1614,
    "1929_35pct_trigger": 1527,
    "1929_on_track_trigger": 1705,
}


@dataclass(frozen=True, slots=True)
class ScenarioSummary:
    scenario_id: str
    successful_units: int
    total_units: int
    final_portfolio: Decimal
    final_loan: Decimal
    min_net_worth: Decimal
    max_loan_to_portfolio: Decimal


def _scenarios() -> list[dict[str, Any]]:
    document = cast(
        dict[str, Any], json.loads(FIXTURE.read_text(encoding="utf-8"))
    )
    return cast(list[dict[str, Any]], document["scenarios"])


def _configuration(row: dict[str, Any]) -> StudyConfiguration:
    threshold = row["drawdown_threshold"]
    return StudyConfiguration(
        name=row["id"],
        description="Part 52 author scenario",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="Part52WithdrawalPolicy",
        withdrawal_policy_values=(Decimal(row["withdrawal_rate"]),),
        horizon_years=(30,),
        cohort_horizon_years=60,
        debt_borrow_pct=Decimal(row["borrow_pct"]),
        debt_drawdown_threshold=(Decimal(threshold) if threshold is not None else None),
        debt_repays=row["repays"],
        debt_on_track=OnTrackRule() if threshold is None else None,
        ffr_spread=Decimal(row["spread"]),
        debt_ltv_enforcement=False,
        expense_ratio=Decimal("0.0005"),
    )


def _run(row: dict[str, Any]) -> ScenarioSummary:
    built = build_study_plan(_configuration(row), DATA_DIR, INITIAL)
    contexts = _extract_simulation_contexts(built.plan)
    anchor = next(
        context
        for context in contexts
        if context.start_date == date.fromisoformat(row["first_withdrawal"])
    )
    metrics = evaluate_part52_feasibility(
        anchor,
        min_net_worth_target=MIN_NET_WORTH,
        final_net_worth_target=FINAL_NET_WORTH,
        max_loan_to_portfolio_limit=MAX_LTV,
    )
    executed = execute_study_plan(
        built, options=ExecutionOptions(summary_only=True)
    )
    results = executed.experiment_result.simulation_results
    summary = ScenarioSummary(
        scenario_id=row["id"],
        successful_units=sum(result.statistics.success for result in results),
        total_units=len(results),
        final_portfolio=metrics.final_portfolio_value,
        final_loan=metrics.final_loan_balance,
        min_net_worth=metrics.min_net_worth,
        max_loan_to_portfolio=metrics.max_loan_to_portfolio,
    )
    return summary


def _no_loan(cohort: str, withdrawal_rate: str) -> dict[str, Any]:
    return {
        "id": f"{cohort[:4]}_no_loan",
        "first_withdrawal": cohort,
        "withdrawal_rate": withdrawal_rate,
        "borrow_pct": "0",
        "drawdown_threshold": "0",
        "repays": False,
        "spread": "0.005",
    }


NO_LOAN = [_no_loan("1965-10-01", "0.0358"), _no_loan("1929-08-01", "0.0361")]


@pytest.mark.ern_e2e
@pytest.mark.parametrize("row", [*_scenarios(), *NO_LOAN], ids=lambda row: str(row["id"]))
def test_scenario_with_all_cohorts(row: dict[str, Any]) -> None:
    """The balances of the author for the cohort of the article, and the survivors of all."""
    summary = _run(row)
    assert summary.total_units == EXPECTED_UNITS
    assert summary.successful_units == SURVIVORS.get(row["id"], EXPECTED_UNITS)
    if row in NO_LOAN:
        return
    balance, net_worth, ratio = TOLERANCES[row["id"][:4]]
    assert abs(summary.final_portfolio - Decimal(row["final_portfolio"])) < balance
    assert abs(summary.final_loan - Decimal(row["final_loan"])) < balance
    assert abs(summary.min_net_worth - Decimal(row["min_net_worth"])) < net_worth
    assert abs(summary.max_loan_to_portfolio - Decimal(row["max_ltv"])) < ratio
