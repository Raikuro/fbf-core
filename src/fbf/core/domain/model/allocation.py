"""Allocation model objects for the Engine domain.

Contains allocation-related value objects and targets.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from ..validation import validate_unit_interval_decimal
from .asset import AssetClass


@dataclass(frozen=True)
class Allocation:
    """Immutable portfolio allocation representation.

    Construction takes a defensive copy of *weights* and exposes them through
    a read-only mapping, so the source mapping and the stored mapping cannot
    mutate each other.
    """

    weights: Mapping[AssetClass, Decimal]

    def __post_init__(self) -> None:
        weights = MappingProxyType(dict(self.weights))
        object.__setattr__(self, "weights", weights)
        for asset_class, value in weights.items():
            validate_unit_interval_decimal(
                value, field=f"Allocation weights[{asset_class.id!r}]"
            )
        total = sum(weights.values())
        if total != Decimal("1"):
            raise ValueError("Allocation weights must sum to 1.00")
        if any(value < Decimal("0") for value in weights.values()):
            raise ValueError("Allocation weights must not be negative")

    def __getitem__(self, asset_class: AssetClass) -> Decimal:
        return self.weights[asset_class]

    def __getstate__(self) -> dict[str, Any]:
        return {"weights": dict(self.weights)}

    def __setstate__(self, state: dict[str, Any]) -> None:
        type(self).__init__(self, **state)


@dataclass(frozen=True)
class AllocationTarget:
    """Immutable target allocation for a policy decision.

    Construction takes a defensive copy of *weights* and exposes them through
    a read-only mapping, so shared cached targets cannot be mutated indirectly.
    """

    weights: Mapping[AssetClass, Decimal]

    def __post_init__(self) -> None:
        weights = MappingProxyType(dict(self.weights))
        object.__setattr__(self, "weights", weights)
        for asset_class, value in weights.items():
            validate_unit_interval_decimal(
                value, field=f"AllocationTarget weights[{asset_class.id!r}]"
            )
        total = sum(weights.values())
        if total != Decimal("1"):
            raise ValueError("AllocationTarget weights must sum to 1.00")
        if any(value < Decimal("0") for value in weights.values()):
            raise ValueError("AllocationTarget weights must not be negative")

    def __getitem__(self, asset_class: AssetClass) -> Decimal:
        return self.weights[asset_class]

    def __getstate__(self) -> dict[str, Any]:
        return {"weights": dict(self.weights)}

    def __setstate__(self, state: dict[str, Any]) -> None:
        type(self).__init__(self, **state)
