"""The three conditions of the article of Part 52, from the monthly results of a run."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.pipeline.simulation import ExperimentDefinition, MonthlyResult
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies._debt_execution import (
    DebtExecutor,
)
from fbf.core.execution.strategies.part52_numba_executor import (
    PART52,
)

MIN_NET_WORTH = Decimal(1000)
FINAL_NET_WORTH = Decimal(250000)
MAX_LOAN_TO_PORTFOLIO = Decimal("0.5")
_MONEY_TOLERANCE = Decimal(1)
_RATIO_TOLERANCE = Decimal("0.000001")
# The ratio of a month that ends with a loan, or with a failure, and no portfolio.
_NO_PORTFOLIO = Decimal("1.01")


@dataclass(frozen=True)
class Part52Conditions:
    """What the article requires of one cohort.

    The lowest net worth is that of the beginning of each month, and the largest loan to
    portfolio that after the flows of each month, both with the terminal month.
    """

    survived: bool
    final_portfolio_value: Decimal
    final_loan_balance: Decimal
    min_net_worth: Decimal
    final_net_worth: Decimal
    max_loan_to_portfolio: Decimal
    withdrawal_months: int

    def meets_the_article(self) -> bool:
        """Survival and the three conditions, with $1 and 0.000001 of tolerance."""
        return (
            self.survived
            and self.min_net_worth >= MIN_NET_WORTH - _MONEY_TOLERANCE
            and self.final_net_worth >= FINAL_NET_WORTH - _MONEY_TOLERANCE
            and self.max_loan_to_portfolio <= MAX_LOAN_TO_PORTFOLIO + _RATIO_TOLERANCE
        )


def _balances(row: MonthlyResult) -> tuple[Decimal, Decimal]:
    """Return the portfolio and the loan at the beginning of the month of *row*."""
    portfolio = sum(
        (
            holding.units * row.market_snapshot.index_levels[holding.asset_class]
            for holding in row.portfolio.holdings
        ),
        Decimal(0),
    )
    debt = row.debt_snapshot
    return portfolio, debt.loan_balance if debt is not None else Decimal(0)


def part52_conditions(context: SimulationContext) -> Part52Conditions:
    """Run *context* and measure it.

    A portfolio that runs out has no row for the flows of its last month, so its final
    loan and net worth do not include what that month borrowed.
    """
    # A forced sale would change the balances between a row and the next one.
    assert not context.ltv_enforcement
    policy = context.withdrawal_policy
    assert isinstance(policy, Part52WithdrawalPolicy)
    run = DebtExecutor(PART52, materialize_timeline=True).execute(
        ExperimentDefinition(
            name="part52-conditions", description="", simulation_contexts=(context,)
        )
    )
    result = run.simulation_results[0]
    rows = result.timeline.monthly_results
    ran_out = len(rows) < context.horizon_months

    net_worths = []
    ratios = []
    for month, row in enumerate(rows):
        portfolio, loan = _balances(row)
        net_worths.append(portfolio - loan)
        if month + 1 < len(rows):
            # The next row holds the flows of this month.
            flows = rows[month + 1].withdrawal_decision
            assert flows is not None
            budget = flows.nominal_amount.amount
            loan += flows.loan_draw_amount
            portfolio -= budget - min(flows.loan_draw_amount, budget)
            if policy.repays and flows.is_repayment:
                repayment = min(budget, loan)
                portfolio -= repayment
                loan -= repayment
        if portfolio > 0:
            ratios.append(loan / portfolio)
        else:
            ratios.append(_NO_PORTFOLIO if loan > 0 else Decimal(0))

    portfolio, loan = _balances(rows[-1])
    if ran_out or portfolio <= 0:
        ratios.append(_NO_PORTFOLIO)
    return Part52Conditions(
        survived=result.statistics.success,
        final_portfolio_value=result.statistics.final_wealth.amount,
        final_loan_balance=loan,
        min_net_worth=min(net_worths),
        final_net_worth=-loan if ran_out else portfolio - loan,
        max_loan_to_portfolio=max(ratios),
        withdrawal_months=min(len(rows), context.horizon_months - 1),
    )
