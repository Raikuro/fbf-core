"""Part 42 production checks with the data of the article."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.policies.concrete import FixedRealWithdrawalPolicy
from fbf.core.execution import ExecutionOptions, execute_study_plan
from fbf.core.execution.result import ResearchExecutionResult
from fbf.core.study.builder import build_study_plan, load_study_inputs
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.plan import PlannedSimulationUnit
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.ern.part42_scenarios import (
    INITIAL_WEALTH,
    SCENARIOS,
    Scenario,
    study_configuration,
)
from tests.support.study_files import article_files
from tools.ern import compare_published_tables as comparison


def _execute(
    scenario: Scenario,
    withdrawal_rates: tuple[Decimal, ...],
    dataset: Dataset,
    cohorts: tuple[date, ...] | None = None,
) -> ResearchExecutionResult:
    """Run the study with the data of the article, on all its cohorts or on ``cohorts``."""

    def chosen(cohort: CohortSpecification) -> bool:
        return cohorts is None or cohort.start_date in cohorts

    built = build_study_plan(
        # The dataset already has the files of the article, and it is read only once.
        replace(
            study_configuration(scenario, withdrawal_rates, article_data=True), data_files=None
        ),
        str(CANONICAL_DATA_DIR),
        INITIAL_WEALTH,
        dataset=dataset,
        cohort_filter=chosen,
    )
    return execute_study_plan(built, ExecutionOptions(summary_only=True))


@pytest.fixture(scope="module")
def dataset() -> Dataset:
    config = study_configuration(SCENARIOS[0], article_data=True)
    return load_study_inputs(config, str(CANONICAL_DATA_DIR), files=article_files()).dataset


@pytest.fixture(scope="module")
def cohorts(dataset: Dataset) -> tuple[date, ...]:
    """Start of each cohort of the article, the month before its label."""
    chosen = tuple(
        snapshot.date
        for snapshot in dataset.snapshots
        if (1871, 1) <= (snapshot.date.year, snapshot.date.month) <= (2015, 11)
    )
    assert len(chosen) == len(comparison.COHORTS) == 1739
    return chosen


@pytest.fixture(scope="module")
def returns() -> tuple[float, ...]:
    months = len(comparison.COHORTS) + 600
    market = comparison.Market.of_article(comparison.PART42)
    return tuple(market.returns(0.75, comparison.PART42, months))


def _failures(execution: ResearchExecutionResult) -> list[tuple[date, Decimal]]:
    """Cohort, by its start, and withdrawal rate of the units that fail."""
    failed = []
    for unit, result in zip(execution.plan.units, execution.results, strict=True):
        assert isinstance(unit, PlannedSimulationUnit)
        assert isinstance(unit.withdrawal_policy, FixedRealWithdrawalPolicy)
        assert result.statistics is not None
        if not result.statistics.success:
            failed.append((unit.cohort.start_date, unit.withdrawal_policy.withdrawal_rate))
    return failed


@pytest.mark.ern_e2e
@pytest.mark.parametrize(
    ("scenario", "plan_name"),
    list(zip(SCENARIOS, comparison.PART42_PLANS, strict=True)),
    ids=[scenario.id for scenario in SCENARIOS],
)
def test_part42_budgets_equal_the_independent_calculation(
    dataset: Dataset,
    cohorts: tuple[date, ...],
    returns: tuple[float, ...],
    scenario: Scenario,
    plan_name: str,
) -> None:
    """The same cohorts fail the 4% rule, and the lowest budget of each decade is the same.

    ``test_article_classification.py`` compares these results with both published tables.
    """
    budgets = comparison.part42_budgets(returns, comparison.PART42_PLANS[plan_name])
    execution = _execute(scenario, (Decimal("0.04"),), dataset)
    assert len(execution.results) == len(cohorts)
    assert [cohort for cohort, _ in _failures(execution)] == [
        cohort for cohort, budget in zip(cohorts, budgets, strict=True) if budget < 80_000
    ]

    for decade in comparison.DECADES:
        members = [
            (budget, cohort)
            for label, budget, cohort in zip(comparison.COHORTS, budgets, cohorts, strict=True)
            if label.startswith(decade)
        ]
        lowest, worst = min(members, key=lambda member: member[0])
        rate = lowest / float(INITIAL_WEALTH.amount)
        safe, unsafe = (Decimal(repr(rate * factor)) for factor in (1 - 1e-9, 1 + 1e-9))
        execution = _execute(
            scenario, (safe, unsafe), dataset, tuple(cohort for _, cohort in members)
        )
        assert _failures(execution) == [(worst, unsafe)], (plan_name, decade)


@pytest.mark.ern_e2e
@pytest.mark.parametrize(("months", "is_safe"), [(17, False), (18, True)])
def test_part42_eighteen_months_make_the_4_percent_rule_safe(
    dataset: Dataset,
    cohorts: tuple[date, ...],
    returns: tuple[float, ...],
    months: int,
    is_safe: bool,
) -> None:
    """Fifty years with the pension, and contributions during the delay."""
    contributions = next(s for s in SCENARIOS if s.id == "F_contrib")
    scenario = replace(contributions, omy_months=months)
    execution = _execute(scenario, (Decimal("0.04"),), dataset)
    assert len(execution.results) == len(cohorts)
    plan = replace(comparison.PART42_PLANS["50Y pension contributions"], delay=months)
    budgets = comparison.part42_budgets(returns, plan)
    failed = [cohort for cohort, _ in _failures(execution)]
    assert failed == [c for c, b in zip(cohorts, budgets, strict=True) if b < 80_000]
    assert is_safe == (not failed)
