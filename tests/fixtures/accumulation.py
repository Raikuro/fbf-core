"""Shared fixtures for Part 42 accumulation tests.

Provides small domain objects used across accumulation integration tests.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio

# Canonical asset classes matching the codebase convention.
EQUITY = AssetClass(id="equity", name="", description="")
BOND = AssetClass(id="bond", name="", description="")


def _snapshot(
    d: date,
    equity_price: Decimal,
    bond_price: Decimal,
) -> MarketSnapshot:
    """Build a minimal MarketSnapshot for testing."""
    return MarketSnapshot(
        date=d,
        index_levels={EQUITY: equity_price, BOND: bond_price},
        inflation=Decimal("0"),
        inflation_cumulative=Decimal("0"),
        is_ath=True,
        is_underwater=False,
        running_ath=equity_price,
    )


# ---------------------------------------------------------------------------
# Known-answer portfolio: 100 equity units, 200 bond units
# ---------------------------------------------------------------------------

KNOWN_PORTFOLIO = Portfolio(
    holdings=(
        AssetHolding(asset_class=EQUITY, units=Decimal("100")),
        AssetHolding(asset_class=BOND, units=Decimal("200")),
    )
)

# 75/25 target allocation weights (matching Part 42 study configuration)
TARGET_WEIGHTS = {EQUITY: Decimal("0.75"), BOND: Decimal("0.25")}

# Standard contribution amount (constant real, matching S3.1 semantic contract)
CONTRIBUTION = Money(Decimal("5000"), Currency.EUR)
