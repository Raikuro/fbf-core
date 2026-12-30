"""Variable-rate investment loans and reference-rate eligibility."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import ConstantAllocationPolicy, FixedRealWithdrawalPolicy
from fbf.core.execution import UnsupportedConfigurationError
from fbf.core.execution.pipeline.simulation import ExperimentDefinition, SimulationResult
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.loans_numba_executor import (
    LoansNumbaExecutor,
    is_loans_eligible,
)
from fbf.core.study.builder import build_initial_portfolio

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")
_OWN = Decimal("1000000")
_ONE = Decimal("1")
_ZERO = Decimal("0")


def _loan(
    *,
    amount: str = "0.2",
    rate: str | None = "0.03",
    repayment: LoanRepayment = LoanRepayment.AT_END,
    term_years: int | None = None,
    review_months: int | None = None,
) -> InvestmentLoan:
    variable = None
    interest: Decimal | None = Decimal(rate) if rate is not None else None
    if rate is None:
        variable = VariableRate(
            reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("0.01")
        )
    return InvestmentLoan(
        amount=Decimal(amount),
        interest_rate=interest,
        variable_rate=variable,
        repayment=repayment,
        term_years=term_years,
        review_months=review_months,
        ltv_enforcement=False,
        ltv_is_failure=False,
    )


def _dataset(rows: int = 49) -> Dataset:
    equity = Decimal("100")
    bond = Decimal("100")
    cpi = Decimal("50")
    snapshots = []
    for month in range(rows):
        snapshots.append(
            MarketSnapshot(
                date=date(1970 + month // 12, month % 12 + 1, 1),
                index_levels={_EQ: equity, _BD: bond},
                inflation=_ZERO,
                inflation_cumulative=cpi,
                is_ath=True,
                is_underwater=False,
                running_ath=equity,
            )
        )
        equity *= Decimal("1.01")
        bond *= Decimal("1.002")
        cpi *= Decimal("1.002")
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _context(
    *,
    loans: tuple[InvestmentLoan, ...],
    reference_rates: tuple[Decimal, ...] | None,
    rows: int = 48,
) -> SimulationContext:
    dataset = _dataset(rows)
    wealth = Money(_OWN, Currency.EUR)
    return SimulationContext(
        experiment_name="loans",
        cohort="loans",
        start_date=dataset[0].date,
        horizon_months=rows,
        initial_wealth=wealth,
        initial_portfolio=build_initial_portfolio(wealth, dataset),
        dataset=dataset,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_policy=FixedRealWithdrawalPolicy(Decimal("0")),
        expense_ratio=_ZERO,
        loans=loans,
        reference_rates=reference_rates,
    )


def _run(*contexts: SimulationContext) -> list[SimulationResult]:
    run = LoansNumbaExecutor(materialize_timeline=True).execute(
        ExperimentDefinition(
            name="loans", description="loans", simulation_contexts=contexts
        )
    )
    return list(run.simulation_results)


def _debt(result: SimulationResult) -> list[float]:
    values = []
    for row in result.timeline.monthly_results:
        assert row.debt_snapshot is not None
        values.append(float(row.debt_snapshot.loan_balance))
    return values


@pytest.mark.parametrize(
    ("repayment", "term_years", "review_months"),
    [
        (LoanRepayment.AT_END, None, None),
        (LoanRepayment.INSTALMENTS, 3, 12),
    ],
)
def test_constant_reference_gives_the_fixed_figures(
    repayment: LoanRepayment, term_years: int | None, review_months: int | None
) -> None:
    fixed = _loan(
        rate="0.03", repayment=repayment, term_years=term_years
    )
    variable = replace(
        _loan(
            rate=None,
            repayment=repayment,
            term_years=term_years,
            review_months=review_months,
        ),
        variable_rate=VariableRate(
            reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("0.02")
        ),
    )
    references = tuple(Decimal("0.01") for _ in range(48))
    fixed_result, variable_result = _run(
        _context(loans=(fixed,), reference_rates=None),
        _context(loans=(variable,), reference_rates=references),
    )
    assert _debt(variable_result) == _debt(fixed_result)
    assert variable_result.statistics == fixed_result.statistics


def test_different_reference_rates_do_not_share_a_trajectory() -> None:
    loan = _loan(rate=None)
    rows = 48
    low = tuple(Decimal("0.01") for _ in range(rows))
    high = tuple(Decimal("0.10") for _ in range(rows))
    context = _context(loans=(loan,), reference_rates=low, rows=rows)
    low_result, high_result = _run(
        context,
        # The same data and the same loan, so only the rates tell them apart.
        replace(context, reference_rates=high),
    )
    expected_low = 200_000 * (1 + Decimal("0.02") / 12)
    expected_high = 200_000 * (1 + Decimal("0.11") / 12)
    low_price = _dataset(rows)[1].inflation_cumulative / _dataset(rows)[0].inflation_cumulative
    assert _debt(low_result)[1] == pytest.approx(float(expected_low / low_price))
    assert _debt(high_result)[1] == pytest.approx(float(expected_high / low_price))
    assert _debt(low_result)[1] != _debt(high_result)[1]


def test_a_fixed_loan_in_the_same_run_does_not_change_a_variable_one() -> None:
    variable = _context(loans=(_loan(rate=None),), reference_rates=(Decimal("0.05"),) * 48)
    fixed = replace(variable, loans=(_loan(),))
    assert _debt(_run(fixed, variable)[1]) == _debt(_run(variable)[0])


def test_missing_or_short_reference_rates_are_refused() -> None:
    loan = _loan(rate=None)
    context = _context(loans=(loan,), reference_rates=None)
    assert not is_loans_eligible(context)
    with pytest.raises(UnsupportedConfigurationError):
        LoansNumbaExecutor().execute(
            ExperimentDefinition(
                name="loans", description="loans", simulation_contexts=(context,)
            )
        )

    short = replace(
        context, reference_rates=tuple(Decimal("0.03") for _ in range(47))
    )
    assert not is_loans_eligible(short)
    full = replace(
        short, reference_rates=tuple(Decimal("0.03") for _ in range(48))
    )
    assert is_loans_eligible(full)
