"""Tests for EscalatingWithdrawalPolicy.

Verifies the generic currency-agnostic withdrawal policy with annual
escalation through the production deterministic executor, covering multiple
years, frequency variants, and currency preservation.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.escalating_withdrawal import EscalatingWithdrawalPolicy
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from tests.support.deterministic import execute_withdrawal


class TestEscalatingWithdrawalPolicyInit:
    """Tests for EscalatingWithdrawalPolicy construction."""

    def test_valid_construction_defaults(self) -> None:
        policy = EscalatingWithdrawalPolicy(withdrawal_rate=Decimal("0.035"))
        assert policy.withdrawal_rate == Decimal("0.035")
        assert policy.escalation_rate == Decimal("0.02")
        assert policy.frequency == WithdrawalFrequency.ANNUAL

    def test_valid_construction_custom_escalation(self) -> None:
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            escalation_rate=Decimal("0.03"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        assert policy.withdrawal_rate == Decimal("0.04")
        assert policy.escalation_rate == Decimal("0.03")
        assert policy.frequency == WithdrawalFrequency.MONTHLY

    def test_negative_withdrawal_rate_raises(self) -> None:
        with pytest.raises(ValueError, match="withdrawal_rate must be non-negative"):
            EscalatingWithdrawalPolicy(withdrawal_rate=Decimal("-0.01"))

    def test_negative_escalation_rate_raises(self) -> None:
        with pytest.raises(ValueError, match="escalation_rate must be non-negative"):
            EscalatingWithdrawalPolicy(
                withdrawal_rate=Decimal("0.035"), escalation_rate=Decimal("-0.01")
            )

    @pytest.mark.parametrize(
        "value",
        [
            Decimal("-0.01"),
            Decimal("NaN"),
            Decimal("sNaN"),
            Decimal("-sNaN"),
            Decimal("Infinity"),
            Decimal("-Infinity"),
        ],
    )
    def test_invalid_escalation_rate_raises(self, value: Decimal) -> None:
        with pytest.raises(
            ValueError,
            match="escalation_rate must be non-negative and finite",
        ):
            EscalatingWithdrawalPolicy(
                withdrawal_rate=Decimal("0.035"), escalation_rate=value
            )


class TestEscalatingWithdrawalPolicyAnnual:
    """Tests for ANNUAL frequency (Experiment E default)."""

    def test_year_1_withdrawal(self) -> None:
        """Year 1 (period_index 0): 3.5% of $1M = $35,000."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        assert decision.nominal_amount == Money(Decimal("35000"), Currency.EUR)
        assert decision.real_amount == Money(Decimal("35000"), Currency.EUR)

    def test_year_2_withdrawal(self) -> None:
        """Year 2 (period_index 12): 3.5% * 1.02 = 3.57% of $1M = $35,700."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=13)
        decision = result.checkpoints[12].withdrawal_decision
        assert decision is not None

        assert decision.nominal_amount == Money(Decimal("35700"), Currency.EUR)

    def test_year_3_withdrawal(self) -> None:
        """Year 3 (period_index 24): 3.5% * 1.02^2 = 3.6414% of $1M = $36,414."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=25)
        decision = result.checkpoints[24].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000000") * Decimal("0.035") * (Decimal("1.02") ** 2)
        assert decision.nominal_amount == Money(expected, Currency.EUR)

    def test_year_10_withdrawal(self) -> None:
        """Year 10 (period_index 108): matches published $41,828.24."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=109)
        decision = result.checkpoints[108].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000000") * Decimal("0.035") * (Decimal("1.02") ** 9)
        # Published value: $41,828.24
        assert decision.nominal_amount == Money(expected, Currency.EUR)

    def test_non_annual_boundary_returns_zero(self) -> None:
        """Non-annual-boundary periods (period_index % 12 != 0) return zero."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=26)
        for pi in [1, 2, 11, 13, 23, 25]:
            decision = result.checkpoints[pi].withdrawal_decision
            assert decision is not None
            assert decision.nominal_amount == Money(Decimal("0"), Currency.EUR)

    def test_total_10_years_matches_published(self) -> None:
        """Sum of 10 annual withdrawals matches published $383,240 (within rounding)."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=120)

        total = Decimal("0")
        for year in range(10):
            decision = result.checkpoints[year * 12].withdrawal_decision
            assert decision is not None
            total += decision.nominal_amount.amount

        # Published total: $383,240. The exact formula produces ~383,240.23;
        # compare at the article's displayed whole-dollar precision.
        assert abs(total - Decimal("383240")) < Decimal("1.0")


class TestEscalatingWithdrawalPolicyMonthly:
    """Tests for MONTHLY frequency."""

    def test_monthly_divides_annual_by_12(self) -> None:
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("35000") / Decimal("12")
        assert decision.nominal_amount.amount == expected

    def test_monthly_escalation_at_annual_boundaries(self) -> None:
        """Monthly amount escalates at annual boundaries."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(policy, horizon_months=13)

        dec0 = result.checkpoints[0].withdrawal_decision
        dec11 = result.checkpoints[11].withdrawal_decision
        dec12 = result.checkpoints[12].withdrawal_decision
        assert dec0 is not None
        assert dec11 is not None
        assert dec12 is not None

        # Month 11 (still year 1): same amount as month 0.
        assert dec11.nominal_amount.amount == dec0.nominal_amount.amount

        # Month 12 (year 2): escalated.
        expected = Decimal("35000") * Decimal("1.02") / Decimal("12")
        assert dec12.nominal_amount.amount == expected


class TestEscalatingWithdrawalPolicyCurrency:
    """Tests for currency-agnostic behavior."""

    def test_eur_currency(self) -> None:
        policy = EscalatingWithdrawalPolicy(withdrawal_rate=Decimal("0.035"))
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None
        assert decision.nominal_amount.currency == Currency.EUR
        assert decision.real_amount.currency == Currency.EUR

    def test_different_initial_wealth_amount(self) -> None:
        """Withdrawal scales with initial wealth."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            escalation_rate=Decimal("0.02"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("500000"), horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None
        assert decision.nominal_amount == Money(Decimal("20000"), Currency.EUR)

    def test_zero_initial_wealth(self) -> None:
        """Zero initial wealth produces zero withdrawal."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.035"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, initial_wealth=Decimal("0"), horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None
        assert decision.nominal_amount == Money(Decimal("0"), Currency.EUR)


class TestEscalatingWithdrawalPolicyEdgeCases:
    """Edge case tests."""

    def test_zero_escalation_rate(self) -> None:
        """Zero escalation means constant withdrawal."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            escalation_rate=Decimal("0"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=49)

        for year in range(5):
            decision = result.checkpoints[year * 12].withdrawal_decision
            assert decision is not None
            assert decision.nominal_amount == Money(Decimal("40000"), Currency.EUR)

    def test_withdrawal_rate_one(self) -> None:
        """100% withdrawal rate (extreme but valid)."""
        policy = EscalatingWithdrawalPolicy(
            withdrawal_rate=Decimal("1"),
            escalation_rate=Decimal("0"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(policy, horizon_months=1)
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None
        assert decision.nominal_amount == Money(Decimal("1000000"), Currency.EUR)
