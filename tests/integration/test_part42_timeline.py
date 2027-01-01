"""Fixed-horizon timeline of a study with one more year of work and a pension."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.datasets._monthly import add_months
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import (
    ExecutionOptions,
    UnsupportedConfigurationError,
    execute_study_plan,
)
from fbf.core.execution.executor import ResearchExecutor
from fbf.core.execution.strategies.numba_executor import NumbaSimulationExecutor
from fbf.core.study.builder import BuiltStudy, build_study_plan
from fbf.core.study.plan import ResearchPlan
from tests.fixtures.accumulation import _snapshot
from tests.support.ern.part42_scenarios import (
    INITIAL_WEALTH,
    Scenario,
    study_configuration,
)


def _dataset(num_snapshots: int, equity_growth: str = "1", bond_growth: str = "1") -> Dataset:
    equity = Decimal(100)
    bond = Decimal(100)
    snapshots = []
    for month in range(num_snapshots):
        snapshots.append(_snapshot(add_months(date(1871, 1, 1), month), equity, bond))
        equity *= Decimal(equity_growth)
        bond *= Decimal(bond_growth)
    return Dataset(snapshots=snapshots, frequency="monthly")


def _growing_dataset(num_snapshots: int) -> Dataset:
    return _dataset(num_snapshots, "1.006", "1.002")


def _scenario(
    horizon_years: int, omy_months: int, *, pension: bool = False
) -> Scenario:
    contribution = Decimal(5000) if omy_months else Decimal(0)
    return Scenario("test", horizon_years, omy_months, contribution, pension, Decimal(0))


def _build(dataset: Dataset, scenario: Scenario, last_cohort: date) -> BuiltStudy:
    config = study_configuration(scenario, end_date=last_cohort)
    return build_study_plan(config, "unused", INITIAL_WEALTH, dataset=dataset)


@pytest.mark.parametrize(
    ("horizon_years", "omy_months", "cohorts", "retirement_snapshots"),
    [(30, 12, 2099, 349), (30, 0, 2099, 361), (50, 24, 1859, 577)],
)
def test_study_counts_and_handoff(
    horizon_years: int, omy_months: int, cohorts: int, retirement_snapshots: int
) -> None:
    dataset = _dataset(2459)
    last = dataset[2459 - (horizon_years * 12 + 1)].date

    built = _build(dataset, _scenario(horizon_years, omy_months), last)

    assert len(built.cohorts) == cohorts
    unit = built.plan.units[0]
    assert unit.horizon_months == retirement_snapshots
    assert len(unit.dataset) == retirement_snapshots
    assert unit.dataset.snapshots[0].date == add_months(unit.cohort.start_date, omy_months)
    # Without extra work the base is the value of the initial portfolio.
    assert unit.withdrawal_base == (INITIAL_WEALTH if omy_months else None)
    if not omy_months:
        value = sum(
            holding.units * unit.dataset[0].index_levels[holding.asset_class]
            for holding in unit.initial_portfolio.holdings
        )
        assert value == INITIAL_WEALTH.amount


@pytest.mark.parametrize("omy_months", [0, 12, 24])
def test_30y_social_security_is_rejected(omy_months: int) -> None:
    dataset = _dataset(601)

    with pytest.raises(UnsupportedConfigurationError, match="Social Security"):
        _build(dataset, _scenario(30, omy_months, pension=True), dataset[0].date)


@pytest.mark.parametrize(
    ("omy_months", "expected_start", "expected_end", "expected_len"),
    [(0, 360, 600, 601), (12, 348, 588, 589), (24, 336, 576, 577)],
)
def test_social_security_materializes_240_payments(
    omy_months: int,
    expected_start: int,
    expected_end: int,
    expected_len: int,
) -> None:
    dataset = _growing_dataset(601)
    built = _build(dataset, _scenario(50, omy_months, pension=True), dataset[0].date)
    schedule = built.plan.units[0].external_cash_flow_schedule
    assert schedule is not None
    assert (schedule.start_period, schedule.end_period) == (expected_start, expected_end)
    assert schedule.horizon_transitions == expected_len - 1
    assert schedule.monthly_amount == Money(Decimal(3000), Currency.EUR)

    result = execute_study_plan(built, ExecutionOptions(materialize_timeline=True))
    assert result.results[0].statistics is not None
    assert result.results[0].statistics.success
    timeline = result.results[0].timeline.monthly_results

    assert len(timeline) == expected_len
    assert timeline[0].net_cash_flow == Money(Decimal(0), Currency.EUR)
    base = timeline[1].net_cash_flow
    assert base is not None
    payment_indices = [
        index
        for index in range(1, len(timeline))
        if (flow := timeline[index].net_cash_flow) is not None
        and abs(flow.amount - (base.amount - Decimal(3000))) < Decimal("0.01")
    ]
    assert len(payment_indices) == 240
    assert payment_indices[0] == expected_start + 1
    assert payment_indices[-1] == expected_end


def test_plan_unit_without_explicit_horizon_uses_experiment_horizon() -> None:
    dataset = _growing_dataset(601)
    built = _build(dataset, _scenario(50, 0, pension=True), dataset[0].date)
    explicit_unit = built.plan.units[0]
    fallback_unit = replace(explicit_unit, horizon_months=None)
    fallback_plan = ResearchPlan(
        experiment_definition=built.plan.experiment_definition,
        units=(fallback_unit,),
    )

    result = ResearchExecutor(
        NumbaSimulationExecutor(materialize_timeline=True)
    ).execute(fallback_plan)
    timeline = result.results[0].timeline.monthly_results

    assert len(timeline) == built.plan.experiment_definition.horizon_months == 601
    assert timeline[360].net_cash_flow is not None
    assert timeline[361].net_cash_flow is not None
    assert (
        timeline[360].net_cash_flow.amount - timeline[361].net_cash_flow.amount
        == Decimal(3000)
    )
