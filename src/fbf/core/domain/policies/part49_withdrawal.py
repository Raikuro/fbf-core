"""Part 49 leverage-aware withdrawal policy.

Implements the ERN Part 49 (Using Leverage in Retirement) withdrawal semantics:
total_spending = portfolio_withdrawal + loan_draw. Both are fixed fractions of
initial_wealth, computed once at cohort start.

The ``loan_draw_rate`` is read from ``SimulationContext.loan_draw_rate``. When
``loan_draw_rate`` is ``None`` or zero, the policy behaves identically to
``FixedRealWithdrawalPolicy`` (no leverage).
"""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import validate_non_negative_decimal


class Part49WithdrawalPolicy(WithdrawalPolicy):
    """Withdrawal policy parameters for Part 49 leverage studies.

    Parameters
    ----------
    withdrawal_rate:
        Annual portfolio withdrawal rate (e.g. ``Decimal("0.04")`` for 4%).
    frequency:
        Withdrawal cadence. ``MONTHLY`` (default) divides the annual rate
        by 12. ``ANNUAL`` uses the full annual rate once per year.
    """

    def __init__(
        self,
        withdrawal_rate: Decimal,
        *,
        frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    ) -> None:
        super().__init__(frequency=frequency)
        self.withdrawal_rate = validate_non_negative_decimal(
            withdrawal_rate, field="withdrawal_rate"
        )
