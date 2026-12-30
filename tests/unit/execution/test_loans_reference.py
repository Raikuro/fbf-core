"""Loans to invest against an independent calculation.

The reference does not follow the steps of the kernel.  It keeps each debt in the money of its
contract: nominal, unless its rate is real.  An instalment is calculated once, when the loan is
taken, and again only after a forced sale or a review of its variable rate.  The portfolio left
after a forced sale is searched by bisection.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date
from decimal import Decimal, localcontext
from types import SimpleNamespace
from typing import Any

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
from fbf.core.domain.policies import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
    Part49WithdrawalPolicy,
    WithdrawalFrequency,
)
from fbf.core.execution.pipeline.simulation import ExperimentDefinition, SimulationResult
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.loans_numba_executor import (
    LoansNumbaExecutor,
    is_loans_eligible,
)
from fbf.core.execution.strategies.numba_executor import (
    NumbaSimulationExecutor,
    is_numba_context_eligible,
)
from fbf.core.execution.strategies.part49_buy_and_hold_numba_executor import (
    is_part49_buy_and_hold_eligible,
)
from fbf.core.execution.strategies.part49_numba_executor import is_part49_eligible
from fbf.core.study.builder import build_initial_portfolio

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")
_OWN = Decimal("1000000")
_ONE = Decimal("1")
_ZERO = Decimal("0")


def _loan(amount: str, rate: str | None, **settings: Any) -> InvestmentLoan:
    values: dict[str, Any] = {
        "repayment": LoanRepayment.AT_END,
        "ltv_enforcement": False,
        "ltv_is_failure": False,
    }
    return InvestmentLoan(
        amount=Decimal(amount),
        interest_rate=None if rate is None else Decimal(rate),
        **(values | settings),
    )


def _limit(value: str, *, sale: bool, failure: bool) -> dict[str, Any]:
    return {"ltv_limit": Decimal(value), "ltv_enforcement": sale, "ltv_is_failure": failure}


def _variable(spread: str) -> dict[str, Any]:
    return {"variable_rate": VariableRate(ReferenceRate.FEDERAL_FUNDS, Decimal(spread))}


def _observed(month: int) -> Decimal:
    """Reference rate published in a month: it moves, with no period of 12 months."""
    return Decimal("0.02") + Decimal("0.004") * (month * month % 17)


def _instalments(years: int) -> dict[str, Any]:
    return {"repayment": LoanRepayment.INSTALMENTS, "term_years": years}


@dataclass(frozen=True)
class _Case:
    loans: tuple[InvestmentLoan, ...]
    success: bool
    state: str | None = None
    rows: int = 121
    equity: Decimal = Decimal("0.6")
    rate: Decimal = Decimal("0.04")
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY
    fee: Decimal = Decimal("0.0012")
    market: str = "moving"
    inflation: Decimal = Decimal("0.0025")
    target: Decimal | None = None


_MARGIN = _loan("0.2", "0.04", **_limit("0.18", sale=True, failure=False))
_MORTGAGE = _loan("0.3", "0.03", **_instalments(30))
_CASES = {
    "added-interest": _Case((_loan("0.5", "0.03"),), True),
    "added-interest-real-rate": _Case(
        (_loan("0.5", "0.02", interest_rate_is_real=True),), True
    ),
    "instalments": _Case((_MORTGAGE,), True),
    "instalments-real-rate": _Case(
        (replace(_MORTGAGE, interest_rate_is_real=True),), True
    ),
    "instalments-without-interest": _Case((_loan("0.3", "0", **_instalments(5)),), True),
    "instalments-end-before-the-study": _Case(
        (_loan("0.3", "0.05", **_instalments(5)),), True
    ),
    "instalments-end-with-the-study": _Case(
        (_loan("0.3", "0.05", **_instalments(10)),), True
    ),
    "variable": _Case((_loan("0.5", None, **_variable("0.01")),), True),
    "variable-instalments": _Case(
        (_loan("0.3", None, **_variable("0.01"), **_instalments(30), review_months=12),), True
    ),
    "variable-instalments-reviewed-each-month": _Case(
        (_loan("0.3", None, **_variable("0"), **_instalments(5), review_months=1),), True
    ),
    "variable-instalments-never-reviewed": _Case(
        (_loan("0.3", None, **_variable("0.01"), **_instalments(5), review_months=60),), True
    ),
    # The last review comes 4 months before the end of the loan.
    "variable-instalments-uneven-reviews": _Case(
        (_loan("0.3", None, **_variable("0.01"), **_instalments(5), review_months=7),), True
    ),
    "variable-and-fixed": _Case(
        (
            _MORTGAGE,
            _loan("0.2", None, **_variable("0.02"), **_limit("0.18", sale=True, failure=False)),
            _loan("0.2", None, **_variable("0"), **_instalments(8), review_months=6),
        ),
        True,
    ),
    "variable-without-inflation-data": _Case(
        (_loan("0.5", None, **_variable("0.01")),), True, inflation=_ZERO
    ),
    "negative-rate-at-end": _Case(
        (_loan("0.5", None, **_variable("-0.03")),), True
    ),
    "negative-rate-instalments-reviewed": _Case(
        (_loan("0.3", None, **_variable("-0.03"), **_instalments(10), review_months=6),), True
    ),
    "instalments-rate-near-zero-float": _Case(
        (
            _loan(
                "0.3",
                None,
                **_variable("-0.0200000000000001"),
                **_instalments(10),
                review_months=120,
            ),
        ),
        True,
    ),
    "sale-between-reviews": _Case(
        (
            _loan(
                "0.5",
                None,
                **_variable("0.01"),
                **_instalments(20),
                **_limit("0.35", sale=True, failure=False),
                review_months=9,
            ),
        ),
        True,
        market="crash",
        rate=Decimal("0.02"),
    ),
    "annual-withdrawals": _Case(
        (_MORTGAGE,), True, frequency=WithdrawalFrequency.ANNUAL
    ),
    "no-inflation-data": _Case((_MORTGAGE, _MARGIN), True, inflation=_ZERO),
    "both-types": _Case((_MORTGAGE, _MARGIN), True),
    "sells-and-goes-on": _Case(
        (_loan("0.5", "0.04", **_limit("0.35", sale=True, failure=False)),),
        True,
        market="crash",
        rate=Decimal("0.03"),
    ),
    "sale-lowers-the-instalment": _Case(
        (
            _loan("0.5", "0.04", **_instalments(20), **_limit("0.35", sale=True, failure=False)),
        ),
        True,
        market="crash",
        rate=Decimal("0.02"),
    ),
    "one-sale-causes-another": _Case(
        (
            _loan("0.4", "0.04", **_limit("0.3", sale=True, failure=False)),
            _loan("0.4", "0.04", **_limit("0.32", sale=True, failure=False)),
        ),
        True,
        market="crash",
        rate=Decimal("0.01"),
    ),
    "sells-and-runs-out": _Case(
        (_loan("0.5", "0.04", **_limit("0.35", sale=True, failure=False)),),
        False,
        "depleted",
        market="crash",
        rate=Decimal("0.12"),
    ),
    "sells-everything": _Case(
        (_loan("1.5", "0.04", **_limit("1", sale=True, failure=False)),),
        False,
        "depleted",
        market="crash",
        equity=_ONE,
    ),
    "limits-that-add-up-to-more-than-1": _Case(
        (
            _loan("1.3", "0.04", **_limit("0.4", sale=True, failure=False)),
            _loan("0.8", "0.04", **_limit("0.25", sale=True, failure=False)),
            _loan("0.5", "0.04", **_limit("0.5", sale=True, failure=False)),
        ),
        False,
        "depleted",
        market="crash",
        rate=Decimal("0.01"),
        equity=_ONE,
    ),
    "sale-is-a-failure": _Case(
        (_loan("0.5", "0.04", **_limit("0.35", sale=True, failure=True)),),
        False,
        "margin_call_terminal",
        market="crash",
    ),
    "breach-is-a-failure": _Case(
        (_loan("0.5", "0.04", **_limit("0.35", sale=False, failure=True)),),
        False,
        "ltv_exceeded",
        market="crash",
        rate=Decimal("0.02"),
    ),
    "a-sale-makes-another-loan-fail": _Case(
        (
            _loan("0.4", "0.04", **_limit("0.3", sale=True, failure=False)),
            _loan("0.4", "0.04", **_limit("0.32", sale=False, failure=True)),
        ),
        False,
        "ltv_exceeded",
        market="crash",
        rate=Decimal("0.01"),
    ),
    "debt-above-the-portfolio-recovers": _Case(
        (_loan("1.6", "0"),), True, market="recovery", equity=_ONE, rate=Decimal("0.005")
    ),
    "debt-not-covered": _Case(
        (_loan("1.5", "0.05"),),
        False,
        "debt_not_covered",
        market="crash",
        equity=_ONE,
        rows=40,
    ),
    "below-the-target": _Case((_loan("0.5", "0.03"),), False, target=Decimal("5")),
    "target-reached": _Case((_loan("0.5", "0.03"),), True, target=Decimal("0.5")),
    # 1,500,000 of portfolio pay exactly 3 withdrawals of 500,000.
    "exactly-0-left-with-debt": _Case(
        (_loan("0.5", "0"),),
        False,
        "depleted",
        rate=Decimal("6"),
        market="flat",
        inflation=_ZERO,
        fee=_ZERO,
        rows=4,
    ),
    "one-row": _Case((_MORTGAGE,), True, rows=1),
}


def _growth(month: int, market: str) -> tuple[Decimal, Decimal]:
    if market == "flat":
        return _ONE, _ONE
    bond = Decimal("1.002")
    if market == "moving":
        return (Decimal("0.96") if month % 7 == 3 else Decimal("1.012")), bond
    if market == "crash":
        return (Decimal("0.91") if 10 <= month < 17 else Decimal("1.008")), bond
    assert market == "recovery"
    return (Decimal("0.9") if 5 <= month < 12 else Decimal("1.02")), bond


def _dataset(case: _Case) -> Dataset:
    equity = bond = Decimal("100")
    cpi = Decimal("50")
    snapshots = []
    for month in range(case.rows):
        snapshots.append(
            MarketSnapshot(
                date=date(1970 + month // 12, month % 12 + 1, 1),
                index_levels={_EQ: equity, _BD: bond},
                inflation=_ZERO,
                inflation_cumulative=cpi if case.inflation else _ZERO,
                is_ath=True,
                is_underwater=False,
                running_ath=equity,
            )
        )
        up, up_bond = _growth(month, case.market)
        equity *= up
        bond *= up_bond
        cpi *= _ONE + case.inflation
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _run(case: _Case, *others: int, executor: Any = None) -> list[SimulationResult]:
    """Run the case, and also shorter horizons of the same data, in one call."""
    dataset = _dataset(case)
    own = Money(_OWN, Currency.EUR)
    context = SimulationContext(
        experiment_name="loans",
        cohort="loans",
        start_date=dataset[0].date,
        horizon_months=case.rows,
        initial_wealth=own,
        initial_portfolio=build_initial_portfolio(own, dataset),
        dataset=dataset,
        allocation_policy=ConstantAllocationPolicy(case.equity),
        withdrawal_policy=FixedRealWithdrawalPolicy(case.rate, frequency=case.frequency),
        expense_ratio=case.fee,
        final_value_target=case.target,
        loans=case.loans,
        # The interest of a month uses the rate published in the month before it.
        reference_rates=(
            tuple(_observed(max(month - 1, 0)) for month in range(case.rows))
            if any(loan.variable_rate is not None for loan in case.loans)
            else None
        ),
    )
    contexts = [context]
    for rows in others:
        shorter = Dataset(snapshots=dataset.snapshots[:rows], frequency="monthly")
        rates = context.reference_rates
        contexts.append(
            replace(
                context,
                horizon_months=rows,
                dataset=shorter,
                reference_rates=None if rates is None else rates[:rows],
            )
        )
    if executor is None:
        executor = LoansNumbaExecutor if case.loans else NumbaSimulationExecutor
    run = executor(materialize_timeline=True).execute(
        ExperimentDefinition(
            name="loans", description="loans", simulation_contexts=tuple(contexts)
        )
    )
    return list(run.simulation_results)


@dataclass
class _Debt:
    loan: InvestmentLoan
    owed: Decimal  # in the money of the contract
    instalment: Decimal = _ZERO
    rate: Decimal = _ZERO

    def review(self, month: int) -> None:
        """Take the rate published in *month*, and its instalment, for the next months."""
        variable = self.loan.variable_rate
        if variable is None:
            if month:
                return
            assert self.loan.interest_rate is not None
            self.rate = self.loan.interest_rate / 12
        else:
            if month % (self.loan.review_months or 1):
                return
            self.rate = (_observed(month) + variable.spread) / 12
        left = (self.loan.term_years or 0) * 12 - month
        if left > 0:
            self.set_instalment(left)

    def set_instalment(self, payments: int) -> None:
        """Set the constant payment whose present value is the debt."""
        present_value = sum(((_ONE + self.rate) ** -k for k in range(1, payments + 1)), _ZERO)
        self.instalment = self.owed / present_value


@dataclass
class _Expected:
    portfolio: list[Decimal] = field(default_factory=list)
    debt: list[Decimal] = field(default_factory=list)
    spending: list[Decimal] = field(default_factory=lambda: [_ZERO])
    state: str | None = None
    failure_month: int | None = None
    final_wealth: Decimal = _ZERO
    sales: int = 0


def _portfolio_after_sales(portfolio: Decimal, owed: list[tuple[Decimal, Decimal]]) -> Decimal:
    """Return the largest portfolio that covers what it lost to bring each loan to its limit."""

    def left(value: Decimal) -> Decimal:
        repaid = sum((max(_ZERO, debt - limit * value) for debt, limit in owed), _ZERO)
        return portfolio - repaid - value

    if left(portfolio) == 0:
        return portfolio
    # What is left is concave, so its highest value is at 0 or where a loan stops selling.
    # The solution is above that point: something is left below it and nothing above it.
    corners = [_ZERO, *(debt / limit for debt, limit in owed if debt / limit < portfolio)]
    low, high = max(corners, key=left), portfolio
    if left(low) <= 0:
        return _ZERO
    for _ in range(140):
        middle = (low + high) / 2
        if left(middle) > 0:
            low = middle
        else:
            high = middle
    return low


def _reference(case: _Case) -> _Expected:
    with localcontext() as precision:
        precision.prec = 60
        return _calculate(case)


def _calculate(case: _Case) -> _Expected:
    out = _Expected()
    borrowed = sum((loan.amount for loan in case.loans), _ZERO)
    portfolio = _OWN * (_ONE + borrowed)
    debts = [_Debt(loan, _OWN * loan.amount) for loan in case.loans]
    for debt in debts:
        debt.review(0)
    annual = case.frequency is WithdrawalFrequency.ANNUAL
    last = case.rows - 1

    def finish(state: str, month: int, wealth: Decimal) -> _Expected:
        if out.state is None:
            out.state, out.failure_month = state, month
        out.final_wealth = wealth
        return out

    deflator: dict[int, Decimal] = {}

    def real(debt: _Debt) -> Decimal:
        """Return what is owed in real money, at the prices of the current month."""
        return debt.owed / deflator[id(debt)]

    for month in range(case.rows):
        prices = (_ONE + case.inflation) ** month
        deflator = {
            id(debt): _ONE if debt.loan.interest_rate_is_real else prices for debt in debts
        }

        if month:
            for debt in debts:
                debt.owed += debt.owed * debt.rate
        out.portfolio.append(portfolio)
        out.debt.append(sum((real(debt) for debt in debts), _ZERO))

        if month < last:
            spending = _OWN * case.rate / (1 if annual else 12)
            if annual and month % 12:
                spending = _ZERO
            due = spending
            for debt in debts:
                years = debt.loan.term_years
                if years is not None and 1 <= month <= years * 12:
                    due += debt.instalment / deflator[id(debt)]
            if due > portfolio:
                return finish("depleted", month + 1, _ZERO)
            portfolio -= due
            for debt in debts:
                years = debt.loan.term_years
                if years is not None and 1 <= month <= years * 12:
                    debt.owed -= debt.instalment
                    if month == years * 12:
                        assert abs(debt.owed) < Decimal("1e-30")
                        debt.owed = _ZERO
            out.spending.append(spending)

        if month:
            for debt in debts:
                debt.review(month)
        failure_month = min(month + 1, last)
        sellers = [debt for debt in debts if debt.loan.ltv_enforcement]
        after = _portfolio_after_sales(
            portfolio, [(real(debt), debt.loan.ltv_limit or _ONE) for debt in sellers]
        )
        if after < portfolio:
            out.sales += 1
            called = False
            for debt in sellers:
                allowed = (debt.loan.ltv_limit or _ONE) * after
                if real(debt) > allowed:
                    called = called or debt.loan.ltv_is_failure
                    debt.owed = allowed * deflator[id(debt)]
                    if debt.loan.term_years is not None:
                        debt.set_instalment(debt.loan.term_years * 12 - month)
            portfolio = after
            if portfolio == 0:
                return finish("depleted", failure_month, _ZERO)
            if called:
                owed = sum((real(debt) for debt in debts), _ZERO)
                return finish("margin_call_terminal", failure_month, portfolio - owed)
        if portfolio == 0 and any(debt.owed for debt in debts):
            return finish("depleted", failure_month, _ZERO)
        for debt in debts:
            watched = debt.loan.ltv_is_failure and not debt.loan.ltv_enforcement
            if (
                watched
                and out.state is None
                and real(debt) > (debt.loan.ltv_limit or _ONE) * portfolio
            ):
                out.state, out.failure_month = "ltv_exceeded", failure_month
        if month < last:
            up, up_bond = _growth(month, case.market)
            blend = case.equity * up + (_ONE - case.equity) * up_bond
            portfolio *= blend - case.fee / 12

    wealth = portfolio - sum((real(debt) for debt in debts), _ZERO)
    if wealth < 0:
        return finish("debt_not_covered", last, wealth)
    out.final_wealth = wealth
    return out


def _check(result: SimulationResult, expected: _Expected, *, success: bool) -> None:
    statistics = result.statistics
    assert statistics.failure_state == expected.state
    assert statistics.failure_month == expected.failure_month
    assert statistics.success is success
    assert statistics.months_simulated == len(expected.portfolio)
    assert float(statistics.final_wealth.amount) == pytest.approx(
        float(expected.final_wealth), abs=1e-3
    )
    portfolio, debt, spending = [], [], []
    for row in result.timeline.monthly_results:
        levels = row.market_snapshot.index_levels
        portfolio.append(
            float(sum((h.units * levels[h.asset_class] for h in row.portfolio.holdings), _ZERO))
        )
        assert row.debt_snapshot is not None
        assert row.debt_snapshot.net_worth == pytest.approx(
            Decimal(str(portfolio[-1])) - row.debt_snapshot.loan_balance, abs=Decimal("1e-6")
        )
        debt.append(float(row.debt_snapshot.loan_balance))
        assert row.withdrawal_decision is not None
        spending.append(float(row.withdrawal_decision.nominal_amount.amount))
    assert portfolio == pytest.approx([float(v) for v in expected.portfolio], abs=1e-3)
    assert debt == pytest.approx([float(v) for v in expected.debt], abs=1e-3)
    # A path that a sale ends has no row for the spending of its last period.
    paid = expected.spending[: len(spending)]
    assert spending == pytest.approx([float(v) for v in paid], abs=1e-6)


@pytest.mark.parametrize("case", _CASES.values(), ids=_CASES)
def test_matches_the_reference(case: _Case) -> None:
    expected = _reference(case)
    # The case is what its name says.
    assert expected.state == case.state

    _check(_run(case)[0], expected, success=case.success)


def test_the_reference_finds_a_sale_when_the_debts_are_above_the_portfolio() -> None:
    # The first two loans sell: (2.59 - 1.3 - 0.8) / (1 - 0.4 - 0.2) = 1.225.
    owed = [("1.3", "0.4"), ("0.8", "0.2"), ("0.5", "0.5")]
    after = _portfolio_after_sales(
        Decimal("2.59"), [(Decimal(debt), Decimal(limit)) for debt, limit in owed]
    )
    assert float(after) == pytest.approx(1.225)


def test_the_cases_reach_what_they_test() -> None:
    assert _reference(_CASES["sells-and-goes-on"]).sales > 1
    recovery = _reference(_CASES["debt-above-the-portfolio-recovers"])
    assert any(
        debt > portfolio
        for portfolio, debt in zip(recovery.portfolio, recovery.debt, strict=True)
    )
    # The second loan passes its limit only because the first one forces a sale.
    for name in ("one-sale-causes-another", "a-sale-makes-another-loan-fail"):
        case = _CASES[name]
        first, second = case.loans
        first_never_sells = _loan("0.4", "0.04")
        alone = _reference(replace(case, loans=(first_never_sells, second)))
        assert (alone.sales, alone.state) == (0, None)
        no_limit = _reference(replace(case, loans=(first, first_never_sells)))
        both = _reference(case)
        assert (both.debt, both.state) != (no_limit.debt, no_limit.state)


@pytest.mark.parametrize(
    "name", ["both-types", "variable-and-fixed", "sells-and-goes-on", "breach-is-a-failure"]
)
def test_shorter_horizons_in_the_same_run(name: str) -> None:
    case = _CASES[name]
    horizons = (61, 13, 2)

    results = _run(case, *horizons)

    for rows, result in zip((case.rows, *horizons), results, strict=True):
        expected = _reference(replace(case, rows=rows))
        _check(result, expected, success=expected.state is None)


def test_drawdown_is_that_of_the_net_worth() -> None:
    """The return of the net worth in a month, before its withdrawal, moves the index."""
    case = _CASES["both-types"]
    expected = _reference(case)
    net = [v - d for v, d in zip(expected.portfolio, expected.debt, strict=True)]
    index = peak = _ONE
    drawdown = _ZERO
    for month in range(1, len(net)):
        index *= net[month] / (net[month - 1] - expected.spending[month])
        peak = max(peak, index)
        drawdown = max(drawdown, _ONE - index / peak)

    assert _run(case)[0].statistics.max_drawdown == pytest.approx(float(drawdown), abs=1e-9)


def test_a_loan_at_the_return_of_the_market_changes_nothing() -> None:
    """Money borrowed at what the portfolio earns leaves the net worth of the same study today."""
    case = replace(
        _CASES["added-interest"],
        loans=(_loan("0.5", "0.024", interest_rate_is_real=True),),
        equity=_ZERO,
        fee=_ZERO,
    )
    without = replace(case, loans=())

    leveraged, plain = _run(case)[0], _run(without)[0]

    assert float(leveraged.statistics.final_wealth.amount) == pytest.approx(
        float(plain.statistics.final_wealth.amount), abs=1e-3
    )
    assert leveraged.statistics.max_drawdown == pytest.approx(
        plain.statistics.max_drawdown, abs=1e-9
    )


def test_every_other_executor_refuses_loans() -> None:
    """An executor that ignored the loans would give the figures of another study."""
    seen: list[SimulationContext] = []

    class _Capture:
        def __init__(self, **_: Any) -> None:
            pass

        def execute(self, experiment: ExperimentDefinition) -> Any:
            seen.extend(experiment.simulation_contexts)
            return SimpleNamespace(simulation_results=())

    _run(_CASES["both-types"], executor=_Capture)
    context = seen[0]
    assert is_loans_eligible(context)
    assert not is_loans_eligible(replace(context, loans=()))
    assert is_numba_context_eligible(replace(context, loans=()))
    assert not is_numba_context_eligible(context)

    debt = replace(
        context,
        loan_draw_rate=Decimal("0.01"),
        interest_rate=Decimal("0.03"),
        withdrawal_policy=Part49WithdrawalPolicy(Decimal("0.03")),
    )
    assert is_part49_eligible(replace(debt, loans=()))
    assert not is_part49_eligible(debt)
    assert not is_loans_eligible(debt)
    drifting = replace(debt, allocation_policy=BuyAndHoldAllocationPolicy(Decimal("0.6")))
    assert is_part49_buy_and_hold_eligible(replace(drifting, loans=()))
    assert not is_part49_buy_and_hold_eligible(drifting)
