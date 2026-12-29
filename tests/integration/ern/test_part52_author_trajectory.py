"""Compare every month of the Part 52 kernel with the author's own balances.

The author's numbers do not come from this project, so they show that the order of
interest, borrowing, withdrawal, repayment, and growth is right, which
``debt_recurrence_reference.py`` cannot show because it follows the kernel's order.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from fbf.core.execution.pipeline.simulation import ExperimentDefinition
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.part52_numba_executor import Part52NumbaExecutor
from tests.support.ern.part52_author_data import author_context, read_rows

DOLLARS = 1e-5
RATIO = 1e-9


def _run(context: SimulationContext) -> list[tuple[float, float, float, bool]]:
    """Return portfolio and loan after the flows, amount borrowed, and repayment."""
    run = Part52NumbaExecutor(materialize_timeline=True).execute(
        ExperimentDefinition(
            name="part52-author", description="", simulation_contexts=(context,)
        )
    )
    months = []
    for result in run.simulation_results[0].timeline.monthly_results:
        debt = result.debt_snapshot
        decision = result.withdrawal_decision
        levels = result.market_snapshot.index_levels
        portfolio = sum(
            float(holding.units * levels[holding.asset_class])
            for holding in result.portfolio.holdings
        )
        months.append(
            (
                portfolio,
                float(debt.loan_balance) if debt else 0.0,
                float(decision.loan_draw_amount) if decision else 0.0,
                decision is not None and decision.is_repayment,
            )
        )
    return months


def test_trigger_and_repayment_match_every_month() -> None:
    expected = read_rows("part52_solver_workbook_1965_10_trajectory.csv")
    months = _run(
        author_context(
            date(1965, 10, 1),
            withdrawal_rate=Decimal("0.039083138465484564"),
            borrow_pct=Decimal("0.41077504950778576"),
            drawdown_threshold=Decimal("0.20"),
            spread=Decimal("0.005"),
        )
    )

    assert len(months) == len(expected) == 361
    for row, (portfolio, loan, draw, repays) in zip(expected, months, strict=True):
        month = row["date"]
        assert portfolio == pytest.approx(
            float(row["portfolio_after_withdrawal"]), abs=DOLLARS
        ), month
        assert loan == pytest.approx(float(row["debt_after_draw"]), abs=DOLLARS), month
        assert loan / portfolio == pytest.approx(float(row["ltv"]), abs=RATIO), month
        # The last row is only a valuation, without flows.
        assert (draw > 0) == (row["draw_flag"] == "1"), month
        assert repays == (row["repay_flag"] == "1"), month
    assert sum(draw > 0 for _, _, draw, _ in months) == 125
    assert sum(repays for *_, repays in months) == 47


@pytest.mark.parametrize("first_withdrawal", [date(1965, 10, 1), date(1929, 8, 1)])
@pytest.mark.parametrize(
    ("spread", "column"),
    [
        ("0.005", "loan_0_5_over_ffr"),
        ("0.0125", "loan_1_25_over_ffr"),
        ("0.0275", "loan_2_75_over_ffr"),
    ],
)
def test_borrowing_every_month_matches_every_month(
    first_withdrawal: date, spread: str, column: str
) -> None:
    expected = read_rows(
        f"part52_solver_workbook_{first_withdrawal:%Y_%m}_case_study.csv"
    )
    months = _run(
        author_context(
            first_withdrawal,
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.25"),
            drawdown_threshold=Decimal("0"),
            spread=Decimal(spread),
        )
    )

    # The author's balances are before the flows of the month; the kernel's are after
    # them: $2,500 sold and $833.33 borrowed. The last month has no flows.
    assert len(months) == len(expected) == 361
    for index, (row, (portfolio, loan, _, _)) in enumerate(
        zip(expected, months, strict=True)
    ):
        flows = index < len(months) - 1
        sold = 2500.0 if flows else 0.0
        borrowed = 2500.0 / 3 if flows else 0.0
        assert portfolio + sold == pytest.approx(float(row["portfolio"]), abs=DOLLARS)
        assert loan - borrowed == pytest.approx(float(row[column]), abs=DOLLARS)
