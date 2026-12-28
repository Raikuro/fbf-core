"""Withdrawal decision recorded for each simulated month."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from ..model.money import Money


@dataclass(frozen=True)
class WithdrawalDecision:
    """Amounts that the executors record in each ``MonthlyResult``.

    Contains the withdrawal and the optional loan draw.
    """

    reason: str
    nominal_amount: Money
    real_amount: Money
    loan_draw_amount: Decimal = Decimal("0")
    is_repayment: bool = False
    spending_budget: Decimal = Decimal("0")
