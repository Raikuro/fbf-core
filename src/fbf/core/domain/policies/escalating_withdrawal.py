"""Escalating withdrawal policy for deterministic case studies.

This module provides the EscalatingWithdrawalPolicy — a generic,
currency-agnostic withdrawal policy whose amount escalates annually at a
fixed rate. Production execution computes:

    initial_wealth * withdrawal_rate * (1 + escalation_rate) ** years_elapsed

where years_elapsed = period_index // 12 (annual boundaries at period_index % 12 == 0).
"""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import validate_non_negative_decimal

__all__ = ["EscalatingWithdrawalPolicy"]


class EscalatingWithdrawalPolicy(WithdrawalPolicy):
    """Withdrawal policy with annual escalation.

    Parameters
    ----------
    withdrawal_rate:
        Initial withdrawal rate as a Decimal fraction (e.g., Decimal("0.035") for 3.5%).
    escalation_rate:
        Annual escalation rate as a Decimal fraction (e.g., Decimal("0.02") for 2%).
        Defaults to 2% per year.
    frequency:
        Withdrawal cadence. ANNUAL produces one withdrawal per year at
        period_index % 12 == 0. MONTHLY divides the annual amount by 12.
        Defaults to ANNUAL for Experiment E compatibility.
    """

    def __init__(
        self,
        withdrawal_rate: Decimal,
        escalation_rate: Decimal = Decimal("0.02"),
        *,
        frequency: WithdrawalFrequency = WithdrawalFrequency.ANNUAL,
    ) -> None:
        super().__init__(frequency=frequency)
        self.withdrawal_rate = validate_non_negative_decimal(
            withdrawal_rate, field="withdrawal_rate"
        )
        self.escalation_rate = validate_non_negative_decimal(
            escalation_rate, field="escalation_rate"
        )
