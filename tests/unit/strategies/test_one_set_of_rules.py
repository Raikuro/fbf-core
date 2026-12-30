"""Every policy counts the months in the same way (ARCHITECTURE.md, 12.2).

Each case is one in which all the policies must agree: 100 % equity, so rebalancing does
nothing, and no loan.  ``ConstantWithdrawalPolicy`` pays other amounts, so it is only in the
test of the rows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import (
    AllocationPolicy,
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    EscalatingWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    WithdrawalPolicy,
)
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import ExperimentDefinition, SimulationResult
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies import numba_executor
from fbf.core.execution.strategies.numba_executor import NumbaSimulationExecutor
from fbf.core.execution.strategies.part49_buy_and_hold_numba_executor import (
    Part49BuyAndHoldNumbaExecutor,
)
from fbf.core.execution.strategies.part49_numba_executor import Part49NumbaExecutor
from fbf.core.execution.strategies.part52_numba_executor import Part52NumbaExecutor
from fbf.core.study.builder import build_initial_portfolio

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")
_WEALTH = Money(Decimal("1000000"), Currency.EUR)
_ONE = Decimal("1")
_NO_LOAN: dict[str, Any] = {"interest_rate": Decimal("0"), "ltv_limit": _ONE}


@dataclass(frozen=True)
class _Policy:
    allocation: AllocationPolicy
    withdrawal: type[WithdrawalPolicy]
    executor: type[SimulationExecutor] = NumbaSimulationExecutor
    parameters: dict[str, Any] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)


_CONSTANT = ConstantAllocationPolicy(_ONE)
_HOLD = BuyAndHoldAllocationPolicy(_ONE)
_GLIDEPATH = GlidepathAllocationPolicy(_ONE, _ONE, Decimal("0"), "passive")
_SAME_AMOUNT = {
    "constant": _Policy(_CONSTANT, FixedRealWithdrawalPolicy),
    "glidepath": _Policy(_GLIDEPATH, FixedRealWithdrawalPolicy),
    "buy-and-hold": _Policy(_HOLD, FixedRealWithdrawalPolicy),
    "part49": _Policy(
        _CONSTANT,
        Part49WithdrawalPolicy,
        Part49NumbaExecutor,
        context={"loan_draw_rate": Decimal("0"), **_NO_LOAN},
    ),
    "part49-buy-and-hold": _Policy(
        _HOLD,
        Part49WithdrawalPolicy,
        Part49BuyAndHoldNumbaExecutor,
        context={"loan_draw_rate": Decimal("0"), **_NO_LOAN},
    ),
    "part52": _Policy(
        _CONSTANT,
        Part52WithdrawalPolicy,
        Part52NumbaExecutor,
        parameters={"borrow_pct": Decimal("0"), "drawdown_threshold": Decimal("0.2")},
        context=_NO_LOAN,
    ),
}
_ALL = {**_SAME_AMOUNT, "constant-nominal": _Policy(_CONSTANT, ConstantWithdrawalPolicy)}


@dataclass(frozen=True)
class _Case:
    rate: Decimal
    rows: int
    fee: Decimal
    moving: bool
    success: bool
    failure_month: int | None


_CASES = {
    "moving-market": _Case(Decimal("0.12"), 25, Decimal("0.012"), True, True, None),
    # 50,000 a month: the last of 20 payments leaves 0.
    "ends-with-0": _Case(Decimal("0.6"), 21, Decimal("0"), False, True, None),
    "0-and-one-more-month": _Case(Decimal("0.6"), 22, Decimal("0"), False, False, 21),
    # 55,000 a month: 18 payments, and 10,000 are left for the next one.
    "falls-short": _Case(Decimal("0.66"), 37, Decimal("0"), False, False, 19),
    "falls-short-at-the-end": _Case(Decimal("0.66"), 20, Decimal("0"), False, False, 19),
    "first-month": _Case(Decimal("13"), 5, Decimal("0"), False, False, 1),
}


def _growth(month: int, moving: bool) -> Decimal:
    if not moving:
        return _ONE
    return Decimal("0.97") if month % 5 == 2 else Decimal("1.01")


def _run(policy: _Policy, case: _Case) -> SimulationResult:
    price = Decimal("100")
    snapshots = []
    for month in range(case.rows):
        snapshots.append(
            MarketSnapshot(
                date=date(1990 + month // 12, month % 12 + 1, 1),
                index_levels={_EQ: price, _BD: Decimal("100")},
                inflation=Decimal("0"),
                inflation_cumulative=Decimal("0"),
                is_ath=True,
                is_underwater=False,
                running_ath=price,
            )
        )
        price *= _growth(month, case.moving)
    dataset = Dataset(snapshots=tuple(snapshots), frequency="monthly")
    context = SimulationContext(
        experiment_name="rules",
        cohort="rules",
        start_date=dataset[0].date,
        horizon_months=case.rows,
        initial_wealth=_WEALTH,
        initial_portfolio=build_initial_portfolio(_WEALTH, dataset),
        dataset=dataset,
        allocation_policy=policy.allocation,
        withdrawal_policy=policy.withdrawal(
            **{"withdrawal_rate": case.rate, **policy.parameters}
        ),
        expense_ratio=case.fee,
        **policy.context,
    )
    executor: Any = policy.executor
    run = executor(materialize_timeline=True).execute(
        ExperimentDefinition(name="rules", description="rules", simulation_contexts=(context,))
    )
    result: SimulationResult = run.simulation_results[0]
    return result


def _rows(result: SimulationResult) -> tuple[list[float], list[float]]:
    """Return the value and the withdrawal of each row of the timeline."""
    values, withdrawals = [], []
    for month in result.timeline.monthly_results:
        levels = month.market_snapshot.index_levels
        values.append(
            sum(float(h.units * levels[h.asset_class]) for h in month.portfolio.holdings)
        )
        assert month.withdrawal_decision is not None
        withdrawals.append(float(month.withdrawal_decision.nominal_amount.amount))
    return values, withdrawals


@pytest.mark.parametrize("case", _CASES.values(), ids=_CASES)
@pytest.mark.parametrize("policy", _SAME_AMOUNT.values(), ids=_SAME_AMOUNT)
def test_policies_agree(policy: _Policy, case: _Case) -> None:
    amount = 1_000_000 * float(case.rate) / 12
    value = 1_000_000.0
    values = [value]
    index = peak = 1.0
    drawdown = 0.0
    for month in range((case.failure_month or case.rows) - 1):
        growth = float(_growth(month, case.moving)) - float(case.fee) / 12
        value = (value - amount) * growth
        values.append(value)
        index *= growth
        peak = max(peak, index)
        drawdown = max(drawdown, 1 - index / peak)

    result = _run(policy, case)

    statistics = result.statistics
    assert statistics.success is case.success
    assert statistics.failure_month == case.failure_month
    assert statistics.failure_state == (None if case.success else "depleted")
    assert statistics.months_simulated == len(values)
    assert float(statistics.final_wealth.amount) == pytest.approx(
        value if case.success else 0.0, abs=1e-6
    )
    if len(values) > 1:
        assert statistics.max_drawdown == pytest.approx(drawdown, abs=1e-12)
    actual_values, actual_withdrawals = _rows(result)
    assert actual_values == pytest.approx(values, abs=1e-6)
    assert actual_withdrawals == pytest.approx([0.0] + [amount] * (len(values) - 1))


@pytest.mark.parametrize("policy", _ALL.values(), ids=_ALL)
def test_each_row_follows_from_the_one_before(policy: _Policy) -> None:
    case = _CASES["moving-market"]

    result = _run(policy, case)

    values, withdrawals = _rows(result)
    assert len(values) == case.rows
    assert values[0] == pytest.approx(1_000_000.0)
    assert withdrawals[0] == 0.0
    assert sum(amount > 0 for amount in withdrawals) == case.rows - 1
    for month in range(case.rows - 1):
        growth = float(_growth(month, case.moving)) - float(case.fee) / 12
        assert values[month + 1] == pytest.approx(
            (values[month] - withdrawals[month + 1]) * growth, abs=1e-6
        )
        if policy.withdrawal is ConstantWithdrawalPolicy:
            assert withdrawals[month + 1] == pytest.approx(
                values[month] * float(case.rate) / 12
            )
    assert float(result.statistics.final_wealth.amount) == pytest.approx(values[-1])


def test_no_policy_is_missing_here() -> None:
    """A new policy or family must be added to the tables above."""

    def defined_in_core(base: type) -> set[type]:
        subclasses: list[type] = base.__subclasses__()
        return {item for item in subclasses if item.__module__.startswith("fbf.core")}

    # Only the deterministic engine runs EscalatingWithdrawalPolicy, with its own rules.
    assert defined_in_core(WithdrawalPolicy) - {EscalatingWithdrawalPolicy} == {
        policy.withdrawal for policy in _ALL.values()
    }
    assert defined_in_core(AllocationPolicy) == {
        type(policy.allocation) for policy in _ALL.values()
    }
    assert {family.name for family in numba_executor._FAMILIES} == {
        name for name, policy in _ALL.items() if policy.executor is NumbaSimulationExecutor
    }
