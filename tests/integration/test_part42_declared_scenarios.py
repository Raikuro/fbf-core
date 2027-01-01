"""The ten Part 42 scenarios are normal studies that can be stored and repeated."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from fbf.core.datasets import load_canonical_dataset
from fbf.core.domain.model.dataset import Dataset
from fbf.core.execution import ExecutionOptions, execute_study_plan
from fbf.core.study.builder import build_study_plan
from fbf.core.study.definition import StudyDefinition
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.ern.part42_recurrence import simulate_part42_cohort
from tests.support.ern.part42_scenarios import (
    INITIAL_WEALTH,
    PENSION,
    PENSION_START_YEAR,
    SCENARIOS,
    Scenario,
    study_configuration,
)

RATE = Decimal("0.04")


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    return load_canonical_dataset(CANONICAL_DATA_DIR)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda scenario: scenario.id)
def test_declared_scenario_matches_the_independent_calculation(
    dataset: Dataset, scenario: Scenario
) -> None:
    config = study_configuration(
        scenario, (RATE,), start_date=date(1920, 1, 1), end_date=date(1920, 3, 1)
    )
    definition = StudyDefinition(config, INITIAL_WEALTH)
    # Build from the stored text, so the scenario is proved to be repeatable.
    restored = StudyDefinition.from_text(definition.to_text())
    assert restored == definition

    built = build_study_plan(
        restored.config, str(CANONICAL_DATA_DIR), INITIAL_WEALTH, dataset=dataset
    )
    results = execute_study_plan(built, ExecutionOptions(summary_only=True)).results

    assert len(results) == 3
    dates = [snapshot.date for snapshot in dataset.snapshots]
    for unit, result in zip(built.plan.units, results, strict=True):
        expected = simulate_part42_cohort(
            dataset,
            cohort_index=dates.index(unit.cohort.start_date),
            total_horizon_months=scenario.horizon_years * 12,
            omy_months=scenario.omy_months,
            contribution_monthly=scenario.contribution,
            initial_wealth=INITIAL_WEALTH.amount,
            withdrawal_rate=RATE,
            equity_weight=Decimal("0.75"),
            bond_weight=Decimal("0.25"),
            final_value_target=scenario.final_value_target,
            social_security=scenario.pension,
            ss_start_year=PENSION_START_YEAR,
            ss_monthly_amount=PENSION,
            expense_ratio=Decimal("0.0005"),
        )
        statistics = result.statistics
        assert statistics is not None
        assert statistics.success is expected.success
        assert statistics.failure_month == expected.failure_month
        assert abs(statistics.final_wealth.amount - expected.final_wealth) < Decimal("0.01")
