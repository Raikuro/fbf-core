from __future__ import annotations

import pickle
from decimal import Decimal
from types import MappingProxyType
from typing import Any

import pytest

from fbf.core.domain.model.allocation import Allocation, AllocationTarget
from fbf.core.domain.model.asset import AssetClass


@pytest.fixture
def asset_classes() -> list[AssetClass]:
    return [
        AssetClass(id="acwi", name="ACWI", description="Global equities"),
        AssetClass(id="bonds", name="Bonds", description="Government bonds"),
        AssetClass(id="cash", name="Cash", description="Money market"),
    ]


def test_allocation_sums_to_one(asset_classes: list[AssetClass]) -> None:
    allocation = Allocation(
        weights={
            asset_classes[0]: Decimal("0.60"),
            asset_classes[1]: Decimal("0.30"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    assert allocation[asset_classes[0]] == Decimal("0.60")
    assert allocation[asset_classes[1]] == Decimal("0.30")
    assert allocation[asset_classes[2]] == Decimal("0.10")


def test_allocation_rejects_negative_weights(asset_classes: list[AssetClass]) -> None:
    with pytest.raises(ValueError):
        Allocation(
            weights={
                asset_classes[0]: Decimal("0.60"),
                asset_classes[1]: Decimal("-0.10"),
                asset_classes[2]: Decimal("0.50"),
            }
        )


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-0.10"),
        Decimal("1.10"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("-sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_allocation_rejects_invalid_individual_weights(
    asset_classes: list[AssetClass], value: Decimal
) -> None:
    with pytest.raises(ValueError, match="Allocation weights"):
        Allocation(weights={asset_classes[0]: value})


@pytest.mark.parametrize(
    "value",
    [
        Decimal("-0.10"),
        Decimal("1.10"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("-sNaN"),
        Decimal("Infinity"),
        Decimal("-Infinity"),
    ],
)
def test_allocation_target_rejects_invalid_individual_weights(
    asset_classes: list[AssetClass], value: Decimal
) -> None:
    with pytest.raises(ValueError, match="AllocationTarget weights"):
        AllocationTarget(weights={asset_classes[0]: value})


def test_allocation_rejects_non_unit_total(asset_classes: list[AssetClass]) -> None:
    with pytest.raises(ValueError):
        Allocation(
            weights={
                asset_classes[0]: Decimal("0.50"),
                asset_classes[1]: Decimal("0.30"),
                asset_classes[2]: Decimal("0.10"),
            }
        )


def test_allocation_target_equivalence(asset_classes: list[AssetClass]) -> None:
    target = AllocationTarget(
        weights={
            asset_classes[0]: Decimal("0.70"),
            asset_classes[1]: Decimal("0.20"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    assert target[asset_classes[0]] == Decimal("0.70")
    assert target[asset_classes[1]] == Decimal("0.20")
    assert target[asset_classes[2]] == Decimal("0.10")


def test_allocation_copies_caller_weights(asset_classes: list[AssetClass]) -> None:
    source = {
        asset_classes[0]: Decimal("0.60"),
        asset_classes[1]: Decimal("0.30"),
        asset_classes[2]: Decimal("0.10"),
    }
    allocation = Allocation(weights=source)

    source[asset_classes[0]] = Decimal("0.00")
    source[asset_classes[1]] = Decimal("0.00")
    source[asset_classes[2]] = Decimal("1.00")

    assert allocation[asset_classes[0]] == Decimal("0.60")
    assert allocation[asset_classes[1]] == Decimal("0.30")
    assert allocation[asset_classes[2]] == Decimal("0.10")
    assert allocation.weights is not source


def test_allocation_weights_are_immutable(asset_classes: list[AssetClass]) -> None:
    allocation = Allocation(
        weights={
            asset_classes[0]: Decimal("0.60"),
            asset_classes[1]: Decimal("0.30"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    assert isinstance(allocation.weights, MappingProxyType)
    mutable_weights: Any = allocation.weights
    with pytest.raises(TypeError):
        mutable_weights[asset_classes[0]] = Decimal("0.10")


def test_allocation_target_copies_caller_weights(
    asset_classes: list[AssetClass],
) -> None:
    source = {
        asset_classes[0]: Decimal("0.70"),
        asset_classes[1]: Decimal("0.20"),
        asset_classes[2]: Decimal("0.10"),
    }
    target = AllocationTarget(weights=source)

    source[asset_classes[0]] = Decimal("0.00")
    source[asset_classes[1]] = Decimal("0.00")
    source[asset_classes[2]] = Decimal("1.00")

    assert target[asset_classes[0]] == Decimal("0.70")
    assert target[asset_classes[1]] == Decimal("0.20")
    assert target[asset_classes[2]] == Decimal("0.10")
    assert target.weights is not source


def test_allocation_target_weights_are_immutable(
    asset_classes: list[AssetClass],
) -> None:
    target = AllocationTarget(
        weights={
            asset_classes[0]: Decimal("0.70"),
            asset_classes[1]: Decimal("0.20"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    assert isinstance(target.weights, MappingProxyType)
    mutable_weights: Any = target.weights
    with pytest.raises(TypeError):
        mutable_weights[asset_classes[0]] = Decimal("0.10")


def test_allocation_round_trips_through_pickle(
    asset_classes: list[AssetClass],
) -> None:
    allocation = Allocation(
        weights={
            asset_classes[0]: Decimal("0.60"),
            asset_classes[1]: Decimal("0.30"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    restored = pickle.loads(pickle.dumps(allocation))

    assert restored == allocation
    assert isinstance(restored.weights, MappingProxyType)
    mutable_weights: Any = restored.weights
    with pytest.raises(TypeError):
        mutable_weights[asset_classes[0]] = Decimal("0.10")


def test_allocation_target_round_trips_through_pickle(
    asset_classes: list[AssetClass],
) -> None:
    target = AllocationTarget(
        weights={
            asset_classes[0]: Decimal("0.70"),
            asset_classes[1]: Decimal("0.20"),
            asset_classes[2]: Decimal("0.10"),
        }
    )

    restored = pickle.loads(pickle.dumps(target))

    assert restored == target
    assert isinstance(restored.weights, MappingProxyType)
    mutable_weights: Any = restored.weights
    with pytest.raises(TypeError):
        mutable_weights[asset_classes[0]] = Decimal("0.10")
