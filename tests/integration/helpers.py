"""Dataset factories shared by integration tests."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot

# ---------------------------------------------------------------------------
# Shared test asset
# ---------------------------------------------------------------------------

_HELPER_ASSET = AssetClass(
    id="acwi", name="ACWI", description="Global equities"
)


# ---------------------------------------------------------------------------
# Dataset factories
# ---------------------------------------------------------------------------


def make_snapshot(d: date) -> MarketSnapshot:
    return MarketSnapshot(
        date=d,
        index_levels={_HELPER_ASSET: Decimal("100.00")},
        inflation=Decimal("0.00"),
        inflation_cumulative=Decimal("0.00"),
        is_ath=True,
        is_underwater=False,
        running_ath=Decimal("100.00"),
    )


def make_dataset(num_months: int = 500, start_year: int = 1871) -> Dataset:
    snapshots = []
    year = start_year
    month = 1
    for _ in range(num_months):
        snapshots.append(make_snapshot(date(year, month, 1)))
        month += 1
        if month > 12:
            month = 1
            year += 1
    return Dataset(snapshots=snapshots, frequency="monthly")
