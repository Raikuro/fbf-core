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

from dataclasses import dataclass
from decimal import Decimal

from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.withdrawal_policy import WithdrawalPolicy
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_unit_interval_decimal,
)


@dataclass(frozen=True, slots=True)
class OnTrackRule:
    """Borrow while a projection to the end of the horizon misses a target.

    The projection grows the portfolio at ``portfolio_return`` and the loan at ``loan_rate``,
    both real, annual, and compounded monthly, and pays every remaining withdrawal from the
    portfolio. The portfolio is on track when what is left is above ``final_value_target``
    of the initial wealth. Then it pays the withdrawals and repays the loan.
    """

    portfolio_return: Decimal = Decimal("0.04")
    loan_rate: Decimal = Decimal("0.01")
    final_value_target: Decimal = Decimal("0.25")

    def __post_init__(self) -> None:
        fields = (
            ("portfolio_return", self.portfolio_return),
            ("loan_rate", self.loan_rate),
            ("final_value_target", self.final_value_target),
        )
        for field, value in fields:
            if not isinstance(value, Decimal):
                raise TypeError(f"{field} must be a Decimal")
            if not value.is_finite():
                raise ValueError(f"{field} must be finite")
        if self.portfolio_return <= Decimal("-1"):
            raise ValueError("portfolio_return must be greater than -1")
        if self.loan_rate <= Decimal("-1"):
            raise ValueError("loan_rate must be greater than -1")
        validate_non_negative_decimal(self.final_value_target, field="final_value_target")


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
        repays: bool = True,
        on_track: OnTrackRule | None = None,
    ) -> None:
        super().__init__(frequency=frequency)
        self.withdrawal_rate = validate_non_negative_decimal(
            withdrawal_rate, field="withdrawal_rate"
        )
        self.borrow_pct = validate_borrow_pct(borrow_pct)
        self.drawdown_threshold = validate_unit_interval_decimal(
            drawdown_threshold, field="drawdown_threshold"
        )
        if not isinstance(repays, bool):
            raise TypeError("repays must be a boolean")
        if on_track is not None and not isinstance(on_track, OnTrackRule):
            raise TypeError("on_track must be an OnTrackRule or None")
        if on_track is not None and (self.drawdown_threshold != 0 or not repays):
            raise ValueError("on_track requires drawdown_threshold=0 and repays=True")
        self.repays = repays
        self.on_track = on_track
