"""Tests for shared CLI policy implementations.

Verifies that ConstantAllocationPolicy and ConstantWithdrawalPolicy
produce correct decisions for nominal and edge-case inputs.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.domain.model.allocation import Allocation, AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.decision_context import DecisionContext
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
)


def _make_dataset() -> Dataset:
    asset = AssetClass(id="acwi", name="ACWI", description="")
    snap = MarketSnapshot(
        date=date(2020, 1, 1),
        index_levels={asset: Decimal("100")},
        inflation=Decimal("0"),
        inflation_cumulative=Decimal("0"),
        is_ath=True,
        is_underwater=False,
        running_ath=Decimal("100"),
    )
    return Dataset(snapshots=(snap,), frequency="monthly")


def _make_portfolio(total: Decimal) -> Portfolio:
    asset = AssetClass(id="acwi", name="ACWI", description="")
    return Portfolio(holdings=(AssetHolding(asset_class=asset, units=total),))


def _make_context(portfolio: Portfolio) -> DecisionContext:
    asset = AssetClass(id="acwi", name="ACWI", description="")
    snapshot = MarketSnapshot(
        date=date(2020, 1, 1),
        index_levels={asset: Decimal("1")},
        inflation=Decimal("0"),
        inflation_cumulative=Decimal("0"),
        is_ath=True,
        is_underwater=False,
        running_ath=Decimal("100"),
    )
    dummy_asset = AssetClass(id="dummy", name="Dummy", description="")
    dummy_alloc = Allocation(weights={dummy_asset: Decimal("1")})
    dummy_target = AllocationTarget(weights={dummy_asset: Decimal("1")})
    return DecisionContext(
        date=date(2020, 1, 1),
        period_index=0,
        simulation_context=object(),
        portfolio=portfolio,
        current_allocation=dummy_alloc,
        target_allocation=dummy_target,
        market_snapshot=snapshot,
        dataset=_make_dataset(),
    )


class TestConstantAllocationPolicy:
    def test_equity_075(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("0.75"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision.allocation_target.weights == {
            equity: Decimal("0.75"),
            bond: Decimal("0.25"),
        }

    def test_equity_100(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("1.0"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision.allocation_target.weights == {
            equity: Decimal("1.0"),
            bond: Decimal("0.0"),
        }

    def test_equity_000(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("0.0"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision.allocation_target.weights == {
            equity: Decimal("0.0"),
            bond: Decimal("1.0"),
        }

    def test_weights_sum_to_one(self) -> None:
        for ratio in [
            Decimal("0.0"),
            Decimal("0.25"),
            Decimal("0.5"),
            Decimal("0.75"),
            Decimal("1.0"),
        ]:
            policy = ConstantAllocationPolicy(equity_allocation=ratio)
            ctx = _make_context(_make_portfolio(Decimal("1000000")))
            decision = policy.decide(ctx)
            total = sum(decision.allocation_target.weights.values())
            assert total == Decimal("1.0"), f"Weights sum to {total} for ratio={ratio}"


class TestConstantWithdrawalPolicy:
    def test_nominal_rate(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        portfolio = _make_portfolio(Decimal("1000000"))
        ctx = _make_context(portfolio)
        decision = policy.decide(ctx)

        expected = Decimal("1000000") * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected
        assert decision.real_amount.amount == expected

    def test_zero_rate(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0"))
        portfolio = _make_portfolio(Decimal("1000000"))
        ctx = _make_context(portfolio)
        decision = policy.decide(ctx)

        assert decision.nominal_amount.amount == Decimal("0")
        assert decision.real_amount.amount == Decimal("0")

    def test_preserves_decimal_precision(self) -> None:
        rate = Decimal("0.0715")
        policy = ConstantWithdrawalPolicy(withdrawal_rate=rate)
        portfolio = _make_portfolio(Decimal("1000000"))
        ctx = _make_context(portfolio)
        decision = policy.decide(ctx)

        expected = Decimal("1000000") * rate / Decimal("12")
        assert decision.nominal_amount.amount == expected
        assert isinstance(decision.nominal_amount.amount, Decimal)

    def test_works_with_real_context(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        portfolio = _make_portfolio(Decimal("500000"))
        ctx = _make_context(portfolio)
        decision = policy.decide(ctx)

        assert decision.nominal_amount.amount > Decimal("0")
        assert decision.reason == "ConstantWithdrawalPolicy"


class TestBuyAndHoldAllocationPolicy:
    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("1.01"),
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("-sNaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
    )
    def test_invalid_equity_allocation_rejected(self, value: Decimal) -> None:
        with pytest.raises(
            ValueError,
            match=r"equity_allocation must be a finite decimal within \[0, 1\]",
        ):
            BuyAndHoldAllocationPolicy(equity_allocation=value)

    def test_equity_075_returns_same_target(self) -> None:
        policy = BuyAndHoldAllocationPolicy(equity_allocation=Decimal("0.75"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))

        # First call
        decision1 = policy.decide(ctx)
        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision1.allocation_target.weights == {
            equity: Decimal("0.75"),
            bond: Decimal("0.25"),
        }
        assert decision1.reason == "BuyAndHoldAllocationPolicy"

        # Second call should return the same cached target
        decision2 = policy.decide(ctx)
        assert decision2.allocation_target is decision1.allocation_target

    def test_equity_100(self) -> None:
        policy = BuyAndHoldAllocationPolicy(equity_allocation=Decimal("1.0"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision.allocation_target.weights == {
            equity: Decimal("1.0"),
            bond: Decimal("0.0"),
        }

    def test_equity_000(self) -> None:
        policy = BuyAndHoldAllocationPolicy(equity_allocation=Decimal("0.0"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        equity = AssetClass(id="equity", name="", description="")
        bond = AssetClass(id="bond", name="", description="")

        assert decision.allocation_target.weights == {
            equity: Decimal("0.0"),
            bond: Decimal("1.0"),
        }

    def test_weights_sum_to_one(self) -> None:
        for ratio in [
            Decimal("0.0"),
            Decimal("0.25"),
            Decimal("0.5"),
            Decimal("0.75"),
            Decimal("1.0"),
        ]:
            policy = BuyAndHoldAllocationPolicy(equity_allocation=ratio)
            ctx = _make_context(_make_portfolio(Decimal("1000000")))
            decision = policy.decide(ctx)
            total = sum(decision.allocation_target.weights.values())
            assert total == Decimal("1.0"), f"Weights sum to {total} for ratio={ratio}"

    def test_cached_target_persists_across_contexts(self) -> None:
        """Verify the cached target is reused even with different contexts."""
        policy = BuyAndHoldAllocationPolicy(equity_allocation=Decimal("0.60"))
        ctx1 = _make_context(_make_portfolio(Decimal("1000000")))
        ctx2 = _make_context(_make_portfolio(Decimal("2000000")))

        decision1 = policy.decide(ctx1)
        decision2 = policy.decide(ctx2)

        # Same target object should be returned
        assert decision2.allocation_target is decision1.allocation_target

    def test_cached_target_is_deeply_immutable(self) -> None:
        policy = BuyAndHoldAllocationPolicy(equity_allocation=Decimal("0.60"))
        ctx = _make_context(_make_portfolio(Decimal("1000000")))
        decision = policy.decide(ctx)

        mutable_weights: Any = decision.allocation_target.weights
        with pytest.raises(TypeError):
            mutable_weights[AssetClass(id="equity", name="", description="")] = (
                Decimal("0.10")
            )

        assert decision.allocation_target[
            AssetClass(id="equity", name="", description="")
        ] == Decimal("0.60")


class TestWithdrawalRateValidation:
    @pytest.mark.parametrize(
        "policy_type",
        [ConstantWithdrawalPolicy, FixedRealWithdrawalPolicy],
    )
    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("NaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
    )
    def test_rejects_invalid_withdrawal_rate(
        self,
        policy_type: type[ConstantWithdrawalPolicy] | type[FixedRealWithdrawalPolicy],
        value: Decimal,
    ) -> None:
        with pytest.raises(
            ValueError,
            match="withdrawal_rate must be non-negative and finite",
        ):
            policy_type(withdrawal_rate=value)

    @pytest.mark.parametrize(
        "policy_type",
        [ConstantWithdrawalPolicy, FixedRealWithdrawalPolicy],
    )
    def test_accepts_withdrawal_rate_above_one(
        self,
        policy_type: type[ConstantWithdrawalPolicy] | type[FixedRealWithdrawalPolicy],
    ) -> None:
        policy = policy_type(withdrawal_rate=Decimal("6.0"))
        assert policy.withdrawal_rate == Decimal("6.0")
