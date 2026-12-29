"""Tests of the Part 52 optimizer on small synthetic markets."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import ConstantAllocationPolicy
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.errors import UnsupportedConfigurationError
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.part52_numba_executor import (
    evaluate_part52_feasibility,
)
from fbf.core.optimization import optimize_part52
from fbf.core.optimization.part52_optimizer import optimize_part52_context

EQUITY = AssetClass(id="equity", name="", description="")
BOND = AssetClass(id="bond", name="", description="")
WEALTH = Money(Decimal("1000000"), Currency.EUR)
# A fall, a recovery to a new high, and a second fall that ends above the start.
FALL_AND_RECOVERY = (100, 70, 60, 65, 80, 105, 120, 90, 80, 100, 125, 130, 140)


def _context(equity_path: tuple[int, ...], threshold: str = "0.20") -> SimulationContext:
    snapshots = tuple(
        MarketSnapshot(
            date=date(1965 + month // 12, month % 12 + 1, 1),
            index_levels={EQUITY: Decimal(level), BOND: Decimal("100")},
            inflation=Decimal("0"),
            inflation_cumulative=Decimal("1"),
            is_ath=level == max(equity_path[: month + 1]),
            is_underwater=level < max(equity_path[: month + 1]),
            running_ath=Decimal(max(equity_path[: month + 1])),
        )
        for month, level in enumerate(equity_path)
    )
    return SimulationContext(
        experiment_name="part52-optimizer",
        cohort="1965-01",
        start_date=date(1965, 1, 1),
        horizon_months=len(equity_path),
        initial_wealth=WEALTH,
        initial_portfolio=Portfolio(
            holdings=(
                AssetHolding(asset_class=EQUITY, units=Decimal("7500")),
                AssetHolding(asset_class=BOND, units=Decimal("2500")),
            )
        ),
        dataset=Dataset(snapshots=snapshots, frequency="monthly"),
        allocation_policy=ConstantAllocationPolicy(equity_allocation=Decimal("0.75")),
        withdrawal_policy=Part52WithdrawalPolicy(
            Decimal("0.03"), Decimal("0.5"), Decimal(threshold)
        ),
        interest_rate=Decimal("0.03"),
        ltv_enforcement=False,
    )


def _is_feasible(context: SimulationContext, rate: Decimal, share: Decimal) -> bool:
    policy = Part52WithdrawalPolicy(rate, share, Decimal("0.20"))
    return evaluate_part52_feasibility(replace(context, withdrawal_policy=policy)).feasible


def test_flat_market_never_borrows() -> None:
    """Four withdrawals can take $750,000 of the $1,000,000: 12 * 0.75 / 4."""
    optimum = optimize_part52_context(_context((100,) * 5))

    assert optimum is not None
    assert optimum.borrow_pct == 0
    assert abs(optimum.withdrawal_rate - Decimal("2.25")) <= Decimal("2e-8")
    assert optimum.metrics.feasible


def test_no_higher_rate_is_feasible_at_any_share() -> None:
    context = _context(FALL_AND_RECOVERY)
    optimum = optimize_part52_context(context)

    assert optimum is not None
    assert optimum.borrow_pct > 0
    assert _is_feasible(context, optimum.withdrawal_rate, optimum.borrow_pct)
    higher = optimum.withdrawal_rate + Decimal("1e-6")
    assert not _is_feasible(context, higher, optimum.borrow_pct)
    for step in range(201):
        assert not _is_feasible(context, higher, Decimal(step) / 200)


def test_conditions_change_the_optimum() -> None:
    context = _context(FALL_AND_RECOVERY)
    base = optimize_part52_context(context)
    higher_target = optimize_part52_context(
        context, final_net_worth_target=Decimal("500000")
    )
    lower_loan = optimize_part52_context(
        context, max_loan_to_portfolio_limit=Decimal("0.05")
    )
    higher_floor = optimize_part52_context(
        context, min_net_worth_target=Decimal("600000")
    )

    assert base and higher_target and lower_loan and higher_floor
    for stricter in (higher_target, lower_loan, higher_floor):
        assert stricter.withdrawal_rate < base.withdrawal_rate
        assert stricter.metrics.feasible


def test_ltv_enforcement_of_the_context_is_ignored() -> None:
    context = _context(FALL_AND_RECOVERY)
    enforced = replace(context, ltv_enforcement=True, ltv_limit=Decimal("0.01"))

    assert optimize_part52_context(enforced) == optimize_part52_context(context)


def test_returns_none_when_the_target_is_out_of_reach() -> None:
    assert (
        optimize_part52_context(
            _context((100,) * 5), final_net_worth_target=Decimal("1000001")
        )
        is None
    )


@pytest.mark.parametrize(
    "field",
    ["min_net_worth_target", "final_net_worth_target", "max_loan_to_portfolio_limit"],
)
@pytest.mark.parametrize("value", [Decimal("NaN"), Decimal("-1")])
def test_rejects_an_invalid_condition(field: str, value: Decimal) -> None:
    conditions = {field: value}
    with pytest.raises(ValueError, match=field):
        optimize_part52_context(_context((100,) * 5), **conditions)


def test_rejects_a_context_that_is_not_part52() -> None:
    context = replace(_context((100,) * 5), interest_rate=None)
    with pytest.raises(UnsupportedConfigurationError):
        optimize_part52_context(context)


@pytest.mark.parametrize("rate", [None, Decimal("0.01")])
def test_needs_exactly_one_loan_rate(rate: Decimal | None) -> None:
    with pytest.raises(ValueError, match="exactly one"):
        optimize_part52(
            data_dir="data/inputs/ern",
            initial_wealth=WEALTH,
            first_withdrawal=date(1965, 10, 1),
            drawdown_threshold=Decimal("0.20"),
            ffr_spread=rate,
            debt_interest_rate=rate,
        )


def test_accepts_a_fixed_loan_rate_and_rejects_an_unknown_month() -> None:
    def run(month: date) -> object:
        return optimize_part52(
            data_dir="data/inputs/ern",
            initial_wealth=WEALTH,
            first_withdrawal=month,
            drawdown_threshold=Decimal("0.20"),
            debt_interest_rate=Decimal("0.03"),
        )

    assert run(date(1965, 10, 1)) is not None
    with pytest.raises(ValueError):
        run(date(1700, 1, 1))
