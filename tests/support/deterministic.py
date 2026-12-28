"""Small production-execution helpers shared by domain policy tests."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from fbf.core.domain.model.allocation import AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.concrete import (
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.execution import DeterministicResult, DeterministicTrajectory
from fbf.core.execution.deterministic import execute_deterministic_trajectory

EQUITY = AssetClass(id="equity", name="", description="")
BOND = AssetClass(id="bond", name="", description="")


def flat_dataset(
    months: int,
    *,
    equity_price: Decimal = Decimal("100"),
    bond_price: Decimal = Decimal("100"),
) -> Dataset:
    start = date(2020, 1, 1)
    snapshots = tuple(
        MarketSnapshot(
            date=start + timedelta(days=30 * month),
            index_levels={EQUITY: equity_price, BOND: bond_price},
            inflation=Decimal("0"),
            inflation_cumulative=Decimal("0"),
            is_ath=True,
            is_underwater=False,
            running_ath=equity_price,
        )
        for month in range(months)
    )
    return Dataset(snapshots=snapshots, frequency="monthly")


def execute_withdrawal(
    policy: WithdrawalPolicy,
    *,
    initial_wealth: Decimal = Decimal("1000000"),
    horizon_months: int = 13,
    initial_equity: Decimal = Decimal("0.6"),
    withdrawal_base: Money | None = None,
    dataset: Dataset | None = None,
) -> DeterministicResult:
    return execute_deterministic_trajectory(
        DeterministicTrajectory(
            name="withdrawal-policy-test",
            initial_wealth=Money(initial_wealth, Currency.EUR),
            initial_allocation=AllocationTarget(
                weights={
                    EQUITY: initial_equity,
                    BOND: Decimal("1") - initial_equity,
                }
            ),
            dataset=dataset if dataset is not None else flat_dataset(horizon_months),
            allocation_policy=ConstantAllocationPolicy(
                equity_allocation=initial_equity
            ),
            withdrawal_policy=policy,
            horizon_months=horizon_months,
            withdrawal_base=withdrawal_base,
            expense_ratio=Decimal("0"),
        )
    )


def execute_allocation(
    policy: AllocationPolicy,
    *,
    dataset: Dataset | None = None,
    horizon_months: int | None = None,
    initial_equity: Decimal = Decimal("0.6"),
) -> DeterministicResult:
    if horizon_months is None:
        if dataset is None:
            raise ValueError("horizon_months is required without a dataset")
        horizon_months = len(dataset)
    if dataset is None:
        dataset = flat_dataset(horizon_months)
    return execute_deterministic_trajectory(
        DeterministicTrajectory(
            name="allocation-policy-test",
            initial_wealth=Money(Decimal("1000000"), Currency.EUR),
            initial_allocation=AllocationTarget(
                weights={
                    EQUITY: initial_equity,
                    BOND: Decimal("1") - initial_equity,
                }
            ),
            dataset=dataset,
            allocation_policy=policy,
            withdrawal_policy=FixedRealWithdrawalPolicy(
                Decimal("0"), frequency=WithdrawalFrequency.ANNUAL
            ),
            horizon_months=horizon_months,
            expense_ratio=Decimal("0"),
        )
    )


__all__ = [
    "BOND",
    "EQUITY",
    "execute_allocation",
    "execute_withdrawal",
    "flat_dataset",
]
