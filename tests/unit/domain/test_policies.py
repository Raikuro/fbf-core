"""Tests for shared CLI policy implementations.

Verifies ConstantAllocationPolicy target resolution, ConstantWithdrawalPolicy
through the production deterministic executor, and policy parameter validation.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.policies import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    resolve_target_weights,
)
from tests.support.deterministic import execute_withdrawal

_EQUITY = AssetClass(id="equity", name="", description="")
_BOND = AssetClass(id="bond", name="", description="")


def _resolved_weights(policy: ConstantAllocationPolicy) -> dict[AssetClass, Decimal]:
    weights = resolve_target_weights(policy, (_EQUITY, _BOND))
    return dict(zip((_EQUITY, _BOND), weights, strict=True))


class TestConstantAllocationPolicy:
    def test_equity_075(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("0.75"))
        assert _resolved_weights(policy) == {
            _EQUITY: Decimal("0.75"),
            _BOND: Decimal("0.25"),
        }

    def test_equity_100(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("1.0"))
        assert _resolved_weights(policy) == {
            _EQUITY: Decimal("1.0"),
            _BOND: Decimal("0.0"),
        }

    def test_equity_000(self) -> None:
        policy = ConstantAllocationPolicy(equity_allocation=Decimal("0.0"))
        assert _resolved_weights(policy) == {
            _EQUITY: Decimal("0.0"),
            _BOND: Decimal("1.0"),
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
            weights = _resolved_weights(policy)
            total = sum(weights.values())
            assert total == Decimal("1.0"), f"Weights sum to {total} for ratio={ratio}"


class TestConstantWithdrawalPolicy:
    def test_nominal_rate(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000000") * Decimal("0.04") / Decimal("12")
        assert abs(decision.nominal_amount.amount - expected) <= Decimal("1e-9")
        assert decision.real_amount.amount == decision.nominal_amount.amount

    def test_zero_rate(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0"))
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        assert decision.nominal_amount.amount == Decimal("0")
        assert decision.real_amount.amount == Decimal("0")

    def test_nominal_rate_uses_decimal_amount_type(self) -> None:
        rate = Decimal("0.0715")
        policy = ConstantWithdrawalPolicy(withdrawal_rate=rate)
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000000") * rate / Decimal("12")
        assert abs(decision.nominal_amount.amount - expected) <= Decimal("1e-9")
        assert isinstance(decision.nominal_amount.amount, Decimal)

    def test_works_with_real_context(self) -> None:
        policy = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        result = execute_withdrawal(policy, initial_wealth=Decimal("500000"), horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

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
