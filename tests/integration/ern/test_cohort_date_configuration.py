"""Integration coverage for explicit cohort-date configuration."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.study import StudyConfiguration, build_study_plan
from fbf.core.study.builder import build_cohort_specs


def _config(*, start_date: date | None = None, end_date: date | None = None) -> StudyConfiguration:
    return StudyConfiguration(
        name="cohort-date-integration",
        description="",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=(Decimal("0.04"),),
        horizon_years=(30,),
        cohort_horizon_years=60,
        cohort_start_date=start_date,
        cohort_end_date=end_date,
        expense_ratio=Decimal("0.0005"),
    )


def test_default_production_cohort_universe_remains_1739() -> None:
    built = build_study_plan(
        _config(),
        "data/inputs/ern",
        Money(Decimal("1000000"), Currency.EUR),
    )

    assert len(built.cohorts) == 1739
    assert built.cohorts[0].start_date == date(1871, 1, 31)
    assert built.cohorts[-1].start_date == date(2015, 11, 1)
    assert len(built.plan.units) == 1739


def test_explicit_range_selects_1925_through_1990_cohorts() -> None:
    built = build_study_plan(
        _config(start_date=date(1925, 1, 1), end_date=date(1990, 12, 1)),
        "data/inputs/ern",
        Money(Decimal("1000000"), Currency.EUR),
    )

    assert len(built.cohorts) == 792
    assert built.cohorts[0].start_date == date(1925, 1, 1)
    assert built.cohorts[-1].start_date == date(1990, 12, 1)
    assert len(built.plan.units) == 792


def _synthetic_dataset(count: int) -> Dataset:
    equity = AssetClass(id="equity", name="", description="")
    snapshots = tuple(
        MarketSnapshot(
            date=date(2000 + (index // 12), index % 12 + 1, 1),
            index_levels={equity: Decimal("1")},
            inflation=Decimal("0"),
            inflation_cumulative=Decimal("0"),
            is_ath=True,
            is_underwater=False,
            running_ath=Decimal("1"),
        )
        for index in range(count)
    )
    return Dataset(snapshots=snapshots, frequency="monthly")


def test_default_and_partial_bounds_use_ern_window_on_small_dataset() -> None:
    dataset = _synthetic_dataset(8)
    expected = tuple(snapshot.date for snapshot in dataset.snapshots[:5])

    assert tuple(cohort.start_date for cohort in build_cohort_specs(dataset, 3)) == expected
    assert tuple(
        cohort.start_date
        for cohort in build_cohort_specs(dataset, 3, start_date=dataset.snapshots[2].date)
    ) == expected[2:]
    assert tuple(
        cohort.start_date
        for cohort in build_cohort_specs(dataset, 3, end_date=dataset.snapshots[3].date)
    ) == expected[:4]
    assert tuple(
        cohort.start_date
        for cohort in build_cohort_specs(
            dataset,
            3,
            start_date=dataset.snapshots[2].date,
            end_date=dataset.snapshots[6].date,
        )
    ) == tuple(snapshot.date for snapshot in dataset.snapshots[2:6])


def test_default_cohort_window_returns_empty_when_dataset_is_too_short() -> None:
    assert build_cohort_specs(_synthetic_dataset(3), 3) == ()
