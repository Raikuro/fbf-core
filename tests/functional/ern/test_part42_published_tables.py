"""Part 42 production checks with the data of the article."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from fbf.core.datasets.ern import prepare_ern_dataset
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
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.yaml import load_yaml
from tools.ern import compare_published_tables as comparison

INITIAL_WEALTH = Decimal(2000000)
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


def _article_dataset() -> Dataset:
    study = load_yaml(CANONICAL_DATA_DIR.parents[2] / "examples/studies/ern_part42_2020.yaml")
    projection = StudyConfiguration.from_mapping(study).projection_config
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


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    return _article_dataset()


@pytest.fixture(scope="module")
def cohorts(dataset: Dataset) -> tuple[CohortSpecification, ...]:
    chosen = _article_cohorts(dataset)
    assert len(chosen) == len(comparison.COHORTS) == 1739
    return chosen


@pytest.fixture(scope="module")
def returns() -> tuple[float, ...]:
    months = len(comparison.COHORTS) + 600
    return tuple(comparison.Market.load().returns(0.75, comparison.PART42, months))


def _failures(execution: ResearchExecutionResult) -> list[tuple[str | None, Decimal]]:
    """Cohort, by its first month, and withdrawal rate of the units that fail."""
    failed = []
    for unit, result in zip(execution.plan.units, execution.results, strict=True):
        assert isinstance(unit, PlannedSimulationUnit)
        assert isinstance(unit.withdrawal_policy, FixedRealWithdrawalPolicy)
        assert result.statistics is not None
        if not result.statistics.success:
            failed.append((unit.cohort.id, unit.withdrawal_policy.withdrawal_rate))
    return failed


@pytest.mark.ern_e2e
@pytest.mark.parametrize(
    ("scenario_id", "plan_name"),
    list(zip(SCENARIO_IDS, comparison.PART42_PLANS, strict=True)),
)
def test_part42_budgets_equal_the_independent_calculation(
    dataset: Dataset,
    cohorts: tuple[CohortSpecification, ...],
    returns: tuple[float, ...],
    scenario_id: str,
    plan_name: str,
) -> None:
    """The same cohorts fail the 4% rule, and the lowest budget of each decade is the same.

    ``test_article_classification.py`` compares these results with both published tables.
    """
    experiment = next(e for e in get_experiment_configs() if e.id == scenario_id)
    budgets = comparison.part42_budgets(returns, comparison.PART42_PLANS[plan_name])
    execution = _execute(experiment, cohorts, (Decimal("0.04"),), dataset)
    assert len(execution.results) == len(cohorts)
    assert [cohort for cohort, _ in _failures(execution)] == [
        cohort.id for cohort, budget in zip(cohorts, budgets, strict=True) if budget < 80_000
    ]

    for decade in comparison.DECADES:
        members = [
            (budget, cohort)
            for label, budget, cohort in zip(comparison.COHORTS, budgets, cohorts, strict=True)
            if label.startswith(decade)
        ]
        lowest, worst = min(members, key=lambda member: member[0])
        rate = lowest / float(INITIAL_WEALTH)
        safe, unsafe = (Decimal(repr(rate * factor)) for factor in (1 - 1e-9, 1 + 1e-9))
        execution = _execute(
            experiment, tuple(cohort for _, cohort in members), (safe, unsafe), dataset
        )
        assert _failures(execution) == [(worst.id, unsafe)], (plan_name, decade)


@pytest.mark.ern_e2e
@pytest.mark.parametrize(("months", "is_safe"), [(17, False), (18, True)])
def test_part42_eighteen_months_make_the_4_percent_rule_safe(
    dataset: Dataset,
    cohorts: tuple[CohortSpecification, ...],
    returns: tuple[float, ...],
    months: int,
    is_safe: bool,
) -> None:
    """Fifty years with the pension, and contributions during the delay."""
    contributions = next(e for e in get_experiment_configs() if e.id == "F_contrib")
    experiment = replace(contributions, omy_duration_months=months)
    execution = _execute(experiment, cohorts, (Decimal("0.04"),), dataset)
    assert len(execution.results) == len(cohorts)
    plan = replace(comparison.PART42_PLANS["50Y pension contributions"], delay=months)
    budgets = comparison.part42_budgets(returns, plan)
    failed = [cohort for cohort, _ in _failures(execution)]
    assert failed == [c.id for c, b in zip(cohorts, budgets, strict=True) if b < 80_000]
    assert is_safe == (not failed)
