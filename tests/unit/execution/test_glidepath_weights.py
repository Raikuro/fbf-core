"""Shared glidepath equity-weight sequence tests."""

from collections.abc import Sequence
from decimal import Decimal
from typing import overload

from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy, GlidepathCadence
from fbf.core.execution._glidepath import equity_weight_sequence


class _ReadCount(Sequence[bool]):
    def __init__(self, values: Sequence[bool]) -> None:
        self.values = values
        self.reads = 0

    @overload
    def __getitem__(self, index: int) -> bool: ...

    @overload
    def __getitem__(self, index: slice) -> Sequence[bool]: ...

    def __getitem__(self, index: int | slice) -> bool | Sequence[bool]:
        if isinstance(index, slice):
            return self.values[index]
        self.reads += 1
        return self.values[index]

    def __len__(self) -> int:
        return len(self.values)


def test_passive_advances_each_month() -> None:
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "passive"
    )
    assert equity_weight_sequence(policy, (), 4) == [
        Decimal("0.40"), Decimal("0.50"), Decimal("0.60"), Decimal("0.70")
    ]


def test_active_advances_including_current_underwater_month() -> None:
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "active"
    )
    assert equity_weight_sequence(policy, [False, True, False, True], 4) == [
        Decimal("0.40"), Decimal("0.50"), Decimal("0.50"), Decimal("0.60")
    ]


def test_annual_advances_at_month_boundaries() -> None:
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "passive",
        cadence=GlidepathCadence.ANNUAL,
    )
    weights = equity_weight_sequence(policy, (), 25)
    assert weights == [
        *([Decimal("0.40")] * 12), *([Decimal("0.50")] * 12), Decimal("0.60")
    ]


def test_weights_cap_at_end_equity() -> None:
    policy = GlidepathAllocationPolicy(
        Decimal("0.70"), Decimal("0.80"), Decimal("0.10"), "passive"
    )
    assert equity_weight_sequence(policy, (), 4) == [
        Decimal("0.70"), Decimal("0.80"), Decimal("0.80"), Decimal("0.80")
    ]


def test_active_reads_underwater_flags_at_most_horizon_times() -> None:
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.01"), "active"
    )
    flags = _ReadCount([True, False, True, False])
    equity_weight_sequence(policy, flags, 4)
    assert flags.reads <= 4
