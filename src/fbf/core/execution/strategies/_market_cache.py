"""Market arrays and growth-factor caches shared by Numba executors."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import cast

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.policies import ConstantAllocationPolicy, allocation_identity
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies.eligibility import (
    _dataset_token,
    _weights_by_class,
)

WeightIdentity = tuple[tuple[str, Decimal], ...]
GFKey = tuple[date, WeightIdentity, Decimal, int]
BHGrowth = tuple[NDArray[np.float64], NDArray[np.float64]]


def gf_cache_key(context: SimulationContext) -> GFKey:
    """Cache key for the growth factors of a constant allocation.

    Growth factors depend on the market trajectory, the allocation weights, and
    the additive fee embedded in each monthly factor.  The dataset token
    disambiguates contexts that share a start date but not a trajectory; the
    canonical, order-insensitive allocation identity keeps distinct allocations
    apart.  Withdrawals, wealth, horizon, and targets do not affect them.
    """
    allocation = cast(ConstantAllocationPolicy, context.allocation_policy)
    asset_classes = tuple(h.asset_class for h in context.initial_portfolio.holdings)
    return (
        context.start_date,
        allocation_identity(allocation, asset_classes),
        context.expense_ratio or Decimal(0),
        _dataset_token(context),
    )


@dataclass
class MarketCache:
    """Mutable market data cache scoped to one executor."""

    dataset_refs: dict[int, Dataset] = field(default_factory=dict)
    asset_classes: dict[int, tuple[AssetClass, ...]] = field(default_factory=dict)
    # The cohorts of a study share their snapshots, so each one is converted once.  The
    # keys are identities, which the retained datasets keep unique.
    price_rows: dict[tuple[AssetClass, ...], dict[int, tuple[float, ...]]] = field(
        default_factory=dict
    )
    prices: dict[int, NDArray[np.float64]] = field(default_factory=dict)
    static_growth: dict[GFKey, NDArray[np.float64]] = field(default_factory=dict)
    asset_growth: dict[int, BHGrowth] = field(default_factory=dict)

    def retain(self, contexts: Sequence[SimulationContext]) -> None:
        """Retain datasets so their identity tokens cannot be reused."""
        for context in contexts:
            dataset = context.dataset
            # Cache keys use dataset object identities. Strong references keep
            # those tokens unique for this cache's lifetime.
            self.dataset_refs[id(dataset)] = dataset

    def price_matrix(
        self, context: SimulationContext
    ) -> tuple[tuple[AssetClass, ...], NDArray[np.float64]]:
        """Return asset-class order and the corresponding float64 price matrix."""
        dataset_key = _dataset_token(context)
        prices = self.prices.get(dataset_key)
        if prices is None:
            asset_classes = tuple(
                holding.asset_class for holding in context.initial_portfolio.holdings
            )
            rows = self.price_rows.setdefault(asset_classes, {})
            month_prices = []
            for snapshot in context.dataset.snapshots:
                row = rows.get(id(snapshot))
                if row is None:
                    row = tuple(float(snapshot.index_levels[asset]) for asset in asset_classes)
                    rows[id(snapshot)] = row
                month_prices.append(row)
            prices = np.array(month_prices, dtype=np.float64).T.copy()
            self.asset_classes[dataset_key] = asset_classes
            self.prices[dataset_key] = prices
        return self.asset_classes[dataset_key], prices

    def ensure_static_growth(self, context: SimulationContext, months: int) -> bool:
        """Ensure static allocation growth factors exist; return whether cached."""
        key = gf_cache_key(context)
        cached = self.static_growth.get(key)
        if cached is not None and len(cached) >= months:
            return True
        from fbf.core.execution.strategies.numba_kernel import _compute_growth_factors_numpy

        asset_classes, prices = self.price_matrix(context)
        weights = _weights_by_class(context)
        weights_f = np.array([float(weights[asset]) for asset in asset_classes], dtype=np.float64)
        fee = float(context.expense_ratio or Decimal(0))
        self.static_growth[key] = _compute_growth_factors_numpy(weights_f, prices, months, fee)
        return False

    def equity_and_bond_prices(
        self, context: SimulationContext
    ) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
        """Return the equity and bond price rows of a two-asset context."""
        asset_classes, prices = self.price_matrix(context)
        ids = [asset.id for asset in asset_classes]
        return prices[ids.index("equity")], prices[ids.index("bond")]

    def buy_and_hold_growth(self, context: SimulationContext) -> BHGrowth:
        """Return the monthly ``P[m+1] / P[m]`` factors of equity and bond.

        Buy-and-hold weights drift with the returns, so no blended series can be
        precomputed.  The ratios depend only on the dataset and are shared across
        allocations, withdrawal rates, and horizons.
        """
        key = _dataset_token(context)
        growth = self.asset_growth.get(key)
        if growth is None:
            equity, bond = self.equity_and_bond_prices(context)
            growth = (equity[1:] / equity[:-1], bond[1:] / bond[:-1])
            self.asset_growth[key] = growth
        return growth
