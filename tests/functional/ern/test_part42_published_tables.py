"""Part 42 production checks against the published article tables."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.datasets.ern import (
    InflationProjectionPolicy,
    ProjectionConfig,
    prepare_ern_dataset,
)
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.concrete import FixedRealWithdrawalPolicy
from fbf.core.execution import ExecutionOptions, execute_study_plan
from fbf.core.execution.result import ResearchExecutionResult
from fbf.core.research.part42_pipeline import (
    PART42_EXPENSE_RATIO,
    Part42ExperimentConfig,
    get_experiment_configs,
)
from fbf.core.research.part42_plan import build_part42_study_plan
from fbf.core.study.builder import StudyConfiguration
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.plan import PlannedSimulationUnit
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR

INITIAL_WEALTH = Decimal("2000000")
SCENARIO_IDS = (
    "A",
    "B",
    "C",
    "D",
    "E_delay",
    "E_contrib",
    "F_baseline",
    "F_delay",
    "F_contrib",
    "G_2yr",
)


def _published_tables() -> dict[str, Any]:
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    document: object = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("Published-table fixture must contain a JSON object")
    raw_tables = document.get("tables")
    if not isinstance(raw_tables, dict):
        raise ValueError("Published-table fixture is missing its tables object")
    tables: dict[str, Any] = {}
    for key, value in raw_tables.items():
        if not isinstance(key, str):
            raise ValueError("Published-table fixture keys must be strings")
        tables[key] = value
    return tables


def _article_dataset() -> Dataset:
    projection = ProjectionConfig(
        historical_data_cutoff=date(2020, 12, 1),
        phase_months=120,
        equity_annual=Decimal("0.035"),
        equity_annual_after=Decimal("0.05"),
        bond_annual=Decimal("0"),
        bond_annual_after=Decimal("0.015"),
        inflation=InflationProjectionPolicy(mode="zero"),
    )
    return prepare_ern_dataset(
        CANONICAL_DATA_DIR,
        config=projection,
    ).dataset


def _article_cohorts(dataset: Dataset) -> tuple[CohortSpecification, ...]:
    return tuple(
        CohortSpecification(start_date=snapshot.date, id=snapshot.date.isoformat())
        for snapshot in dataset.snapshots
        if (1871, 1) <= (snapshot.date.year, snapshot.date.month) <= (2015, 11)
    )


def _base_config(
    experiment: Part42ExperimentConfig,
    withdrawal_rates: tuple[Decimal, ...],
) -> StudyConfiguration:
    return StudyConfiguration(
        name=f"ERN Part 42 — {experiment.name}",
        description=f"Part 42 {experiment.name} published-table validation",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=withdrawal_rates,
        horizon_years=(experiment.horizon_years,),
        final_value_target_values=(experiment.fv_target,),
        expense_ratio=PART42_EXPENSE_RATIO,
        omy_contribution_amount=(
            experiment.omy_contribution.amount if experiment.omy else None
        ),
        omy_equity_weight=Decimal("0.75") if experiment.omy else None,
        omy_bond_weight=Decimal("0.25") if experiment.omy else None,
        omy_original_initial_wealth=INITIAL_WEALTH if experiment.omy else None,
    )


def _execute(
    experiment: Part42ExperimentConfig,
    cohorts: tuple[CohortSpecification, ...],
    withdrawal_rates: tuple[Decimal, ...],
    dataset: Dataset,
) -> ResearchExecutionResult:
    built = build_part42_study_plan(
        experiment_id=experiment.id,
        base_config=_base_config(experiment, withdrawal_rates),
        data_dir=None,
        omy_config=experiment,
        cohorts=cohorts,
        dataset=dataset,
        initial_wealth=Money(INITIAL_WEALTH, Currency.EUR),
    )
    return execute_study_plan(built, ExecutionOptions(summary_only=True))


@pytest.mark.ern_e2e
def test_part42_table01_failure_share_matches_published_all_column() -> None:
    dataset = _article_dataset()
    cohorts = _article_cohorts(dataset)
    assert len(cohorts) == 1739
    tables = _published_tables()
    table = tables["part42_table01"]
    all_column = table["columns"].index("All")
    published = {
        row[0][0]: row[1][all_column] for row in table["rows"]
    }
    experiments = {experiment.id: experiment for experiment in get_experiment_configs()}

    for scenario_id, scenario_name in zip(
        SCENARIO_IDS, (row[0][0] for row in table["rows"]), strict=True
    ):
        experiment = experiments[scenario_id]
        execution = _execute(
            experiment,
            cohorts,
            (Decimal("0.04"),),
            dataset,
        )
        assert len(execution.results) == len(cohorts)
        failures = 0
        for result in execution.results:
            assert result.statistics is not None
            failures += not result.statistics.success
        measured = Decimal(failures) * Decimal("100") / Decimal(len(cohorts))
        assert abs(measured - Decimal(str(published[scenario_name]))) <= Decimal("0.3")


@pytest.mark.ern_e2e
def test_part42_table05_failsafe_budgets_match_published_decades() -> None:
    dataset = _article_dataset()
    cohorts = _article_cohorts(dataset)
    assert len(cohorts) == 1739
    tables = _published_tables()
    table = tables["part42_table05"]
    experiments = {experiment.id: experiment for experiment in get_experiment_configs()}
    table05_units = 0

    for decade_row, published_budgets in table["rows"]:
        decade = decade_row[0]
        start_year = int(decade[:4])
        decade_cohorts = tuple(
            cohort
            for cohort in cohorts
            if start_year
            <= cohort.start_date.year + (cohort.start_date.month == 12)
            < start_year + 10
        )
        for index, scenario_id in enumerate(SCENARIO_IDS):
            experiment = experiments[scenario_id]
            budget = Decimal(published_budgets[index])
            below_rate = budget * Decimal("0.994") / INITIAL_WEALTH
            above_rate = (budget + Decimal("5")) / INITIAL_WEALTH
            execution = _execute(
                experiment,
                decade_cohorts,
                (below_rate, above_rate),
                dataset,
            )
            table05_units += len(execution.plan.units)
            assert len(execution.results) == 2 * len(decade_cohorts)

            lower_successes = 0
            upper_failures = 0
            threshold = (below_rate + above_rate) / Decimal("2")
            for unit, result in zip(
                execution.plan.units, execution.results, strict=True
            ):
                assert isinstance(unit, PlannedSimulationUnit)
                assert result.statistics is not None
                assert isinstance(unit.withdrawal_policy, FixedRealWithdrawalPolicy)
                withdrawal_rate = unit.withdrawal_policy.withdrawal_rate
                if withdrawal_rate < threshold:
                    assert abs(withdrawal_rate - below_rate) < Decimal("1e-15")
                    lower_successes += result.statistics.success
                else:
                    assert abs(withdrawal_rate - above_rate) < Decimal("1e-15")
                    upper_failures += not result.statistics.success

            assert lower_successes == len(decade_cohorts)
            assert upper_failures >= 1

    assert table05_units <= 25000
