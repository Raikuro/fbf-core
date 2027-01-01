"""The value of the portfolio of a month and its share of equity."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fbf.core.domain.model.allocation import Allocation
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.execution import MonthlyResult

_BOND = AssetClass(id="bond", name="Bond", description="")
_EQUITY = AssetClass(id="equity", name="Equity", description="")
_GOLD = AssetClass(id="gold", name="Gold", description="")


def _month(units: dict[AssetClass, str], allocation: Allocation | None) -> MonthlyResult:
    snapshot = MarketSnapshot(
        date=date(2000, 1, 1),
        index_levels={asset: Decimal(1) for asset in units},
        inflation=Decimal(0),
        inflation_cumulative=Decimal(0),
        is_ath=True,
        is_underwater=False,
        running_ath=Decimal(1),
        cape=None,
    )
    return MonthlyResult(
        date=snapshot.date,
        period_index=0,
        market_snapshot=snapshot,
        portfolio=Portfolio(
            tuple(AssetHolding(asset, Decimal(number)) for asset, number in units.items())
        ),
        allocation=allocation,
        allocation_target=None,
        withdrawal_decision=None,
        drawdown=None,
    )


def test_portfolio_value_adds_in_the_order_of_the_holdings() -> None:
    # With 28 digits, each 5 is lost after the large value, and their sum of 10 is not.
    large_first = _month({_EQUITY: "1E28", _BOND: "5", _GOLD: "5"}, None)
    large_last = _month({_BOND: "5", _GOLD: "5", _EQUITY: "1E28"}, None)

    assert str(large_first.portfolio_value) == "1.000000000000000000000000000E+28"
    assert str(large_last.portfolio_value) == "1.000000000000000000000000001E+28"


def test_equity_weight_is_that_of_the_allocation() -> None:
    allocation = Allocation({_BOND: Decimal("0.4"), _EQUITY: Decimal("0.6")})

    assert _month({_EQUITY: "1"}, allocation).equity_weight == Decimal("0.6")


def test_equity_weight_is_none_without_equity() -> None:
    assert _month({_EQUITY: "1"}, None).equity_weight is None
    assert _month({_BOND: "1"}, Allocation({_BOND: Decimal(1)})).equity_weight is None
