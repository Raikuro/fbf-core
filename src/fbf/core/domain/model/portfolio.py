"""Portfolio model objects for the Engine domain.

Contains portfolio holdings definitions.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from ..validation import validate_non_negative_decimal
from .asset import AssetClass


@dataclass(frozen=True)
class AssetHolding:
    """Immutable ownership position for a specific AssetClass."""

    asset_class: AssetClass
    units: Decimal

    def __post_init__(self) -> None:
        validate_non_negative_decimal(self.units, field="AssetHolding.units")


@dataclass(frozen=True)
class Portfolio:
    """Immutable portfolio snapshot representing asset ownership."""

    holdings: Sequence[AssetHolding]

    def __post_init__(self) -> None:
        holdings = tuple(self.holdings)
        object.__setattr__(self, "holdings", holdings)
        if any(holding.units < Decimal("0") for holding in holdings):
            raise ValueError("AssetHolding units must not be negative")
