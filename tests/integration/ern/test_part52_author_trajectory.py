"""Compare every month of the Part 52 kernel with the author's own balances.

The author's numbers do not come from this project, so they show that the order of
interest, borrowing, withdrawal, repayment, and growth is right, which
``debt_recurrence_reference.py`` cannot show because it follows the kernel's order.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.errors import UnsupportedConfigurationError
from fbf.core.execution.pipeline.simulation import ExperimentDefinition
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies._debt_execution import (
    DebtExecutor,
    real_monthly_rates,
)
from fbf.core.execution.strategies.part52_numba_executor import (
    PART52,
)
from tests.support.ern.part52_author_data import author_context, read_rows

DOLLARS = 1e-5
RATIO = 1e-9


def _run(context: SimulationContext) -> list[tuple[float, float, float, bool]]:
    """Return each month: portfolio and loan before its flows, amount borrowed, and repayment.

    The flows of a month are in the next row of the timeline.  The last month has none.
    """
    run = DebtExecutor(PART52, materialize_timeline=True).execute(
        ExperimentDefinition(
            name="part52-author", description="", simulation_contexts=(context,)
        )
    )
    months = []
    rows = run.simulation_results[0].timeline.monthly_results
    for result, following in zip(rows, (*rows[1:], None), strict=True):
        debt = result.debt_snapshot
        decision = following.withdrawal_decision if following else None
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
    expected = read_rows("part52_author_1965_10_trajectory.csv")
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
        assert portfolio == pytest.approx(float(row["portfolio"]), abs=DOLLARS), month
        assert loan == pytest.approx(float(row["debt"]), abs=DOLLARS), month
        repaid = min(loan, float(row["consumption"])) if repays else 0.0
        spent = float(row["consumption"] or 0)
        portfolio_after = portfolio - (spent - draw) - repaid
        loan_after = loan + draw - repaid
        assert portfolio_after == pytest.approx(
            float(row["portfolio_after_withdrawal"]), abs=DOLLARS
        ), month
        assert loan_after == pytest.approx(
            float(row["debt_after_draw"]), abs=DOLLARS
        ), month
        assert loan_after / portfolio_after == pytest.approx(
            float(row["ltv"]), abs=RATIO
        ), month
        # The last row is only a valuation, without flows.
        assert (draw > 0) == (row["draw_flag"] == "1"), month
        assert repays == (row["repay_flag"] == "1"), month
    assert sum(draw > 0 for _, _, draw, _ in months) == 125
    assert sum(repays for *_, repays in months) == 47


def test_fixed_real_interest_rate_bypasses_cpi_adjustment() -> None:
    monthly = Decimal("1.015") ** (Decimal(1) / Decimal(12)) - Decimal(1)
    annual = Decimal(12) * monthly
    context = author_context(
        date(1965, 10, 1),
        withdrawal_rate=Decimal("0.04"),
        borrow_pct=Decimal("0.25"),
        drawdown_threshold=Decimal(0),
        spread=Decimal(0),
        interest_rate=annual,
        debt_interest_rate_is_real=True,
    )
    assert real_monthly_rates(context, 3) == (monthly, monthly, monthly)
    scheduled = replace(
        context, interest_rate_schedule=(Decimal("0.02"),) * context.horizon_months
    )
    with pytest.raises(UnsupportedConfigurationError, match="without an interest rate schedule"):
        DebtExecutor(PART52).execute(
            ExperimentDefinition(
                name="part52-real-schedule",
                description="",
                simulation_contexts=(scheduled,),
            )
        )


def test_on_track_horizons_do_not_share_a_trajectory() -> None:
    base = author_context(
        date(1965, 10, 1),
        withdrawal_rate=Decimal("0.04"),
        borrow_pct=Decimal("0.25"),
        drawdown_threshold=Decimal(0),
        spread=Decimal("0.005"),
        on_track=OnTrackRule(),
    )
    short = replace(base, horizon_months=24)
    long = replace(base, horizon_months=36)

    def run(*contexts: SimulationContext) -> tuple[tuple[object, ...], ...]:
        result = DebtExecutor(PART52).execute(
            ExperimentDefinition(
                name="part52-horizons", description="", simulation_contexts=contexts
            )
        )
        return tuple(
            (
                item.statistics.success,
                item.statistics.final_wealth,
                item.statistics.failure_month,
                item.statistics.failure_state,
            )
            for item in result.simulation_results
        )

    together = run(short, long)
    assert together == (*run(short), *run(long))


@pytest.mark.parametrize("first_withdrawal", [date(1965, 10, 1), date(1929, 8, 1)])
@pytest.mark.parametrize(
    ("spread", "column"),
    [
        ("0.005", "loan_0_5_over_ffr"),
        ("0.0125", "loan_1_25_over_ffr"),
        ("0.0275", "loan_2_75_over_ffr"),
        ("real", "loan_1_5_real"),
    ],
)
def test_borrowing_every_month_matches_every_month(
    first_withdrawal: date, spread: str, column: str
) -> None:
    expected = read_rows(
        f"part52_author_{first_withdrawal:%Y_%m}_monthly.csv"
    )
    months = _run(
        author_context(
            first_withdrawal,
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.25"),
            drawdown_threshold=Decimal(0),
            spread=Decimal(0) if spread == "real" else Decimal(spread),
            interest_rate=(
                Decimal(12) * (Decimal("1.015") ** (Decimal(1) / Decimal(12)) - 1)
                if spread == "real"
                else None
            ),
            debt_interest_rate_is_real=spread == "real",
        )
    )

    # Both balances are before the flows of the month.
    assert len(months) == len(expected) == 361
    for row, (portfolio, loan, _, _) in zip(expected, months, strict=True):
        assert portfolio == pytest.approx(float(row["portfolio"]), abs=DOLLARS)
        assert loan == pytest.approx(float(row[column]), abs=DOLLARS)
