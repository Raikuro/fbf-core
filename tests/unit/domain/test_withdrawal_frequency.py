"""Tests for WithdrawalFrequency enum and frequency-aware withdrawal policies.

Covers:
- WithdrawalFrequency enum values
- Production deterministic paths for FixedReal and Constant frequencies
- Correct monthly and annual amounts
- Annual event timing (period_index % 12 == 0)
- Zero-amount months in annual mode
- YAML parsing of frequency
- Backward compatibility (default MONTHLY)
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.policies.concrete import (
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from tests.support.deterministic import execute_withdrawal, flat_dataset

# ---------------------------------------------------------------------------
# WithdrawalFrequency enum
# ---------------------------------------------------------------------------


class TestWithdrawalFrequency:
    def test_monthly_value(self) -> None:
        assert WithdrawalFrequency.MONTHLY.value == "monthly"

    def test_annual_value(self) -> None:
        assert WithdrawalFrequency.ANNUAL.value == "annual"

    def test_default_is_monthly(self) -> None:
        policy = FixedRealWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        assert policy.frequency is WithdrawalFrequency.MONTHLY


# ---------------------------------------------------------------------------
# FixedRealWithdrawalPolicy — frequency
# ---------------------------------------------------------------------------


class TestFixedRealWithdrawalFrequency:
    def test_monthly_amount(self) -> None:
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("100000"), horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("100000") * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected

    def test_annual_amount(self) -> None:
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("100000"), horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("100000") * Decimal("0.04")
        assert decision.nominal_amount.amount == expected

    def test_annual_zero_on_non_withdrawal_month(self) -> None:
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("100000"), horizon_months=2
        )
        decision = result.checkpoints[1].withdrawal_decision
        assert decision is not None

        assert decision.nominal_amount.amount == Decimal("0")
        assert decision.real_amount.amount == Decimal("0")

    def test_annual_withdrawal_on_month_12(self) -> None:
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("100000"), horizon_months=13
        )
        decision = result.checkpoints[12].withdrawal_decision
        assert decision is not None

        expected = Decimal("100000") * Decimal("0.04")
        assert decision.nominal_amount.amount == expected

    def test_annual_withdrawal_on_month_24(self) -> None:
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("100000"), horizon_months=25
        )
        decision = result.checkpoints[24].withdrawal_decision
        assert decision is not None

        expected = Decimal("100000") * Decimal("0.04")
        assert decision.nominal_amount.amount == expected


# ---------------------------------------------------------------------------
# FixedRealWithdrawalPolicy — withdrawal = initial_wealth * rate / 12
# ---------------------------------------------------------------------------


class TestFixedRealWithdrawalInvariant:
    """Withdrawal depends only on initial_wealth and rate, not on portfolio
    value, cohort start date, or market prices."""

    def test_monthly_withdrawal_equals_wealth_times_rate_over_12(self) -> None:
        initial_wealth = Decimal("100000")
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy, initial_wealth=initial_wealth, horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = initial_wealth * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected

    def test_portfolio_value_100x_wealth_does_not_affect_withdrawal(self) -> None:
        """High market prices do not change a withdrawal based on initial wealth."""
        initial_wealth = Decimal("1000000")
        dataset = flat_dataset(
            1, equity_price=Decimal("10000"), bond_price=Decimal("10000")
        )
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy,
            initial_wealth=initial_wealth,
            horizon_months=1,
            dataset=dataset,
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = initial_wealth * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected
        old_buggy = Decimal("100000000") * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount != old_buggy

    def test_different_market_prices_do_not_affect_withdrawal(self) -> None:
        """Withdrawal is independent of current market snapshot prices."""
        initial_wealth = Decimal("100000")
        dataset = flat_dataset(
            1, equity_price=Decimal("5000"), bond_price=Decimal("300")
        )
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy,
            initial_wealth=initial_wealth,
            horizon_months=1,
            dataset=dataset,
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = initial_wealth * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected

    def test_different_allocation_does_not_affect_withdrawal(self) -> None:
        """Withdrawal is independent of portfolio asset allocation."""
        initial_wealth = Decimal("100000")
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy,
            initial_wealth=initial_wealth,
            horizon_months=1,
            initial_equity=Decimal("1"),
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = initial_wealth * Decimal("0.04") / Decimal("12")
        assert decision.nominal_amount.amount == expected

    def test_annual_withdrawal_equals_wealth_times_rate(self) -> None:
        initial_wealth = Decimal("100000")
        policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=initial_wealth, horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = initial_wealth * Decimal("0.04")
        assert decision.nominal_amount.amount == expected


class TestConstantWithdrawalFrequency:
    def test_monthly_amount(self) -> None:
        policy = ConstantWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.MONTHLY,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("1000"), horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000") * Decimal("0.04") / Decimal("12")
        assert abs(decision.nominal_amount.amount - expected) <= Decimal("1e-9")

    def test_annual_amount(self) -> None:
        policy = ConstantWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("1000"), horizon_months=1
        )
        decision = result.checkpoints[0].withdrawal_decision
        assert decision is not None

        expected = Decimal("1000") * Decimal("0.04")
        assert abs(decision.nominal_amount.amount - expected) <= Decimal("1e-9")

    def test_annual_zero_on_non_withdrawal_month(self) -> None:
        policy = ConstantWithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            frequency=WithdrawalFrequency.ANNUAL,
        )
        result = execute_withdrawal(
            policy, initial_wealth=Decimal("1000"), horizon_months=4
        )
        decision = result.checkpoints[3].withdrawal_decision
        assert decision is not None

        assert decision.nominal_amount.amount == Decimal("0")


# ---------------------------------------------------------------------------
# YAML parsing of frequency
# ---------------------------------------------------------------------------


class TestYAMLFrequencyParsing:
    def test_missing_frequency_defaults_to_monthly(self) -> None:
        from fbf.core.study.builder import StudyConfiguration

        data = {
            "metadata": {"name": "test"},
            "dataset": {"identifier": "ern_sp500_real"},
            "allocation_policy": {
                "type": "ConstantAllocationPolicy",
                "equity_allocation": [0.75],
            },
            "withdrawal_policy": {
                "type": "FixedRealWithdrawalPolicy",
                "withdrawal_rate": [0.04],
            },
            "cohorts": {"horizon_years": [30]},
        }
        config = StudyConfiguration.from_yaml(data)
        assert config.withdrawal_policy_type == "FixedRealWithdrawalPolicy"
        assert config.withdrawal_frequency is WithdrawalFrequency.MONTHLY

    def test_annual_frequency_is_parsed(self) -> None:
        from fbf.core.study.builder import StudyConfiguration

        data = {
            "metadata": {"name": "test"},
            "dataset": {"identifier": "ern_sp500_real"},
            "allocation_policy": {
                "type": "ConstantAllocationPolicy",
                "equity_allocation": [0.75],
            },
            "withdrawal_policy": {
                "type": "FixedRealWithdrawalPolicy",
                "withdrawal_rate": [0.04],
                "frequency": "annual",
            },
            "cohorts": {"horizon_years": [30]},
        }
        config = StudyConfiguration.from_yaml(data)
        assert config.withdrawal_policy_type == "FixedRealWithdrawalPolicy"
        assert config.withdrawal_frequency is WithdrawalFrequency.ANNUAL

    def test_invalid_frequency_raises(self) -> None:
        from fbf.core.study.builder import StudyConfiguration

        data = {
            "metadata": {"name": "test"},
            "dataset": {"identifier": "ern_sp500_real"},
            "allocation_policy": {
                "type": "ConstantAllocationPolicy",
                "equity_allocation": [0.75],
            },
            "withdrawal_policy": {
                "type": "FixedRealWithdrawalPolicy",
                "withdrawal_rate": [0.04],
                "frequency": "weekly",
            },
            "cohorts": {"horizon_years": [30]},
        }
        with pytest.raises(ValueError, match="withdrawal_policy.frequency"):
            StudyConfiguration.from_yaml(data)


# ---------------------------------------------------------------------------
# Backward compatibility
# ---------------------------------------------------------------------------


class TestBackwardCompatibility:
    def test_all_policies_default_to_monthly(self) -> None:
        frp = FixedRealWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        cwp = ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        p49 = Part49WithdrawalPolicy(withdrawal_rate=Decimal("0.04"))
        p52 = Part52WithdrawalPolicy(
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.25"),
            drawdown_threshold=Decimal("0.20"),
        )
        assert frp.frequency is WithdrawalFrequency.MONTHLY
        assert cwp.frequency is WithdrawalFrequency.MONTHLY
        assert p49.frequency is WithdrawalFrequency.MONTHLY
        assert p52.frequency is WithdrawalFrequency.MONTHLY
