"""The values of a month are those that Core gives: the service calculates none."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from unittest.mock import Mock

from fbf.core.execution import MonthlyResult

from fbf.api.trajectories import _month


def test_wealth_and_equity_weight_are_those_of_core() -> None:
    month = Mock(spec=MonthlyResult)
    month.date = date(2000, 1, 1)
    month.portfolio_value = Decimal("123.45")
    month.equity_weight = Decimal("0.6")
    month.withdrawal_decision = None
    month.debt_snapshot = None
    month.drawdown = None

    answer = _month(month)

    assert answer["wealth"] == "123.45"
    assert answer["equity_weight"] == "0.6"
