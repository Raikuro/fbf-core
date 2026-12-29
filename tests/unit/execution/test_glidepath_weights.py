"""Shared glidepath equity-weight sequence tests."""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from typing import overload

import pytest

from fbf.core.domain.model.allocation import AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.concrete import FixedRealWithdrawalPolicy
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy, GlidepathCadence
from fbf.core.execution._glidepath import (
    active_glidepath_underwater_flags,
    equity_weight_sequence,
)
from fbf.core.execution.deterministic import DeterministicTrajectory, _target_equity_weights

_EQUITY = AssetClass(id="equity", name="", description="")
_BOND = AssetClass(id="bond", name="", description="")


def _dataset(prices: list[str], cpi: list[str]) -> Dataset:
    return Dataset(
        snapshots=[
            MarketSnapshot(
                date=date(2000 + i // 12, i % 12 + 1, 1),
                index_levels={_EQUITY: Decimal(price), _BOND: Decimal("50")},
                inflation=Decimal("0"),
                inflation_cumulative=Decimal(level),
                is_ath=False,
                is_underwater=True,
                running_ath=Decimal("1000"),
            )
            for i, (price, level) in enumerate(zip(prices, cpi, strict=True))
        ],
        frequency="monthly",
    )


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


def test_active_flags_use_nominal_peak_since_first_snapshot() -> None:
    # Real price falls, but rising CPI keeps the nominal index at a new peak.
    dataset = _dataset(["100", "110", "105"], ["1", "1", "1.1"])
    flags = active_glidepath_underwater_flags(dataset, 3)
    assert flags == [False, False, False]

    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "active"
    )
    assert equity_weight_sequence(policy, flags, 3) == [
        Decimal("0.40"), Decimal("0.40"), Decimal("0.40")
    ]


def test_active_flags_start_peak_at_cohort_snapshot() -> None:
    # The historical peak is above this slice, but only a decline from the
    # slice's own 95 nominal peak advances it.
    dataset = _dataset(["90", "95", "94.999"], ["1", "1", "1"])
    flags = active_glidepath_underwater_flags(dataset, 3)
    assert flags == [False, False, True]
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "active"
    )
    assert equity_weight_sequence(policy, flags, 3) == [
        Decimal("0.40"), Decimal("0.40"), Decimal("0.50")
    ]


def test_deterministic_target_weights_match_nominal_active_sequence() -> None:
    dataset = _dataset(["100", "110", "105"], ["1", "1", "1.1"])
    policy = GlidepathAllocationPolicy(
        Decimal("0.40"), Decimal("0.90"), Decimal("0.10"), "active"
    )
    trajectory = DeterministicTrajectory(
        name="nominal-active",
        initial_wealth=Money(Decimal("100"), Currency.EUR),
        initial_allocation=AllocationTarget(
            {_EQUITY: Decimal("0.5"), _BOND: Decimal("0.5")}
        ),
        dataset=dataset,
        allocation_policy=policy,
        withdrawal_policy=FixedRealWithdrawalPolicy(Decimal("0")),
        horizon_months=3,
    )
    assert _target_equity_weights(trajectory) == (
        Decimal("0.40"), Decimal("0.40"), Decimal("0.40")
    )


def test_deflation_creates_a_fall_of_the_nominal_index() -> None:
    dataset = _dataset(["100", "101", "102"], ["1", "0.98", "1"])
    assert active_glidepath_underwater_flags(dataset, 3) == [False, True, False]


def test_rounding_of_an_equal_nominal_level_is_not_a_fall() -> None:
    dataset = _dataset(["100", "99.99999999999", "99.9999"], ["1", "1", "1"])
    assert active_glidepath_underwater_flags(dataset, 3) == [False, False, True]


def test_active_flags_without_cpi_use_the_index_levels() -> None:
    dataset = _dataset(["100", "90"], ["0", "0"])
    assert active_glidepath_underwater_flags(dataset, 2) == [False, True]


@pytest.mark.parametrize(
    ("cpi", "month"), [(["0", "1"], "2000-01-01"), (["1", "-1"], "2000-02-01")]
)
def test_active_flags_reject_partial_cpi(cpi: list[str], month: str) -> None:
    with pytest.raises(ValueError, match=month):
        active_glidepath_underwater_flags(_dataset(["100", "90"], cpi), 2)
