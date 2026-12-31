from __future__ import annotations

from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio


def test_portfolio_holding_units_are_stored() -> None:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")
    holdings = [AssetHolding(asset_class=asset, units=Decimal("100.00"))]

    portfolio = Portfolio(holdings=holdings)

    assert portfolio.holdings[0].units == Decimal("100.00")


def test_portfolio_rejects_negative_units() -> None:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")

    with pytest.raises(ValueError):
        Portfolio(holdings=[AssetHolding(asset_class=asset, units=Decimal("-100.00"))])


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
def test_asset_holding_rejects_invalid_units(value: Decimal) -> None:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")

    with pytest.raises(
        ValueError,
        match=r"AssetHolding.units must be non-negative and finite",
    ):
        AssetHolding(asset_class=asset, units=value)


def test_asset_holding_is_immutable() -> None:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")
    holding = AssetHolding(asset_class=asset, units=Decimal("100.00"))

    with pytest.raises(AttributeError):
        holding.units = Decimal("200.00")  # type: ignore[misc]


def test_portfolio_copies_caller_holdings() -> None:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")
    other_asset = AssetClass(id="bonds", name="Bonds", description="Government bonds")
    source = [AssetHolding(asset_class=asset, units=Decimal("100.00"))]

    portfolio = Portfolio(holdings=source)

    source[0] = AssetHolding(asset_class=asset, units=Decimal("200.00"))
    source.append(AssetHolding(asset_class=other_asset, units=Decimal("50.00")))

    assert isinstance(portfolio.holdings, tuple)
    assert len(portfolio.holdings) == 1
    assert portfolio.holdings[0].units == Decimal("100.00")
