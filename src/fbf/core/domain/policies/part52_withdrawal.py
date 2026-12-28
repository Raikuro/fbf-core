"""Part 52 timing-leverage withdrawal policy parameters.

Implements the parameter carrier for the ERN Part 52 (Timing Leverage in
Retirement) withdrawal semantics. The canonical trajectory is implemented by
the Part 52 Numba kernel:

- Borrow when compound real total-return drawdown >= threshold (every eligible
  month, regardless of existing loan balance)
- Repay at fresh index ATH (loan_balance > 0)
- Normal withdrawal when neither condition is met
"""

from __future__ import annotations

from decimal import Decimal

from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_unit_interval_decimal,
)


def validate_borrow_pct(value: Decimal, *, field: str = "borrow_pct") -> Decimal:
    """Validate the Part 52 loan-funded budget fraction.

    ``borrow_pct`` is the fraction of the monthly spending budget funded by
    the margin loan.  The canonical workbook constrains it to ``[0, 1]``;
    values outside that interval imply unmodelled residual cash or negative
    borrowing.
    """
    if not isinstance(value, Decimal):
        raise TypeError(f"{field} must be a Decimal, got {type(value).__name__}")
    if not value.is_finite() or value < Decimal("0") or value > Decimal("1"):
        raise ValueError(
            f"{field} must be a finite decimal within [0, 1], got {value}"
        )
    return value


class Part52WithdrawalPolicy(WithdrawalPolicy):
    """Withdrawal policy parameters for Part 52 timing-leverage studies.

    In ``MONTHLY`` mode the budget is ``initial_wealth × rate / 12``; in
    ``ANNUAL`` mode it is ``initial_wealth × rate``. The canonical Part 52
    trajectory, including ``B22=1`` repayment (``C + MIN(loan, C)``), is
    implemented by ``_simulate_part52``.

    Parameters
    ----------
    withdrawal_rate:
        Annual portfolio withdrawal rate (e.g. ``Decimal("0.0391")`` for 3.91%).
    borrow_pct:
        Fraction of the budget funded by the margin loan
        (e.g. ``Decimal("0.4108")`` for 41.08%).
    drawdown_threshold:
        Index drawdown below which borrowing is activated
        (e.g. ``Decimal("0.20")`` for 20%).
    frequency:
        Withdrawal cadence. ``MONTHLY`` (default) divides the annual rate
        by 12. ``ANNUAL`` uses the full annual rate once per year.
    """

    def __init__(
        self,
        withdrawal_rate: Decimal,
        borrow_pct: Decimal,
        drawdown_threshold: Decimal,
        *,
        frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    ) -> None:
        super().__init__(frequency=frequency)
        self.withdrawal_rate = validate_non_negative_decimal(
            withdrawal_rate, field="withdrawal_rate"
        )
        self.borrow_pct = validate_borrow_pct(borrow_pct)
        self.drawdown_threshold = validate_unit_interval_decimal(
            drawdown_threshold, field="drawdown_threshold"
        )
