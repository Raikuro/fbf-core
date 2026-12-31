from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.datasets import load_canonical_dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import ExecutionOptions, execute_study_plan
from fbf.core.research.part42_pipeline import (
    Part42ExperimentConfig,
    get_experiment_configs,
)
from fbf.core.research.part42_plan import build_part42_study_plan
from fbf.core.study.builder import StudyConfiguration, build_study_plan
from fbf.core.study.definition import StudyDefinition
from fbf.core.study.internal.cohort.specification import CohortSpecification

DATA_DIR = "data/inputs/ern"
INITIAL_WEALTH = Money(Decimal(2000000), Currency.EUR)


def _yaml_like(experiment: Part42ExperimentConfig) -> dict[str, object]:
    cfg = experiment
    data: dict[str, object] = {
        "metadata": {
            "name": cfg.name,
            "description": cfg.name,
            "version": "1",
        },
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.75],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [0.04],
        },
        "cohorts": {
            "horizon_years": [cfg.horizon_years],
            "start_date": "1920-01-01",
            "end_date": "1920-03-01",
        },
        "final_value_target": [str(cfg.fv_target)],
        "expense_ratio": "0.0005",
    }
    if cfg.omy:
        data["omy"] = {
            "contribution_amount": str(cfg.omy_contribution.amount),
            "equity_weight": "0.75",
            "bond_weight": "0.25",
            "original_initial_wealth": "2000000",
            "duration_months": cfg.omy_duration_months,
        }
    if cfg.social_security:
        data["social_security"] = {
            "monthly_amount": str(cfg.ss_amount.amount),
            "start_year": cfg.ss_start_year,
        }
    return data


@pytest.mark.parametrize(
    "experiment",
    get_experiment_configs(),
    ids=lambda cfg: cfg.id,
)
def test_declared_part42_scenario_matches_research_plan(
    experiment: Part42ExperimentConfig,
) -> None:
    dataset = load_canonical_dataset(Path(DATA_DIR))
    cohorts = (
        CohortSpecification(date(1920, 1, 1)),
        CohortSpecification(date(1920, 2, 1)),
        CohortSpecification(date(1920, 3, 1)),
    )
    data = _yaml_like(experiment)
    config = StudyConfiguration.from_mapping(data)
    definition = StudyDefinition(config, INITIAL_WEALTH)
    # Build from the stored text, so the scenario is proved to be repeatable.
    restored = StudyDefinition.from_text(definition.to_text())
    assert restored == definition
    config = restored.config

    declared = build_study_plan(
        config,
        DATA_DIR,
        INITIAL_WEALTH,
        dataset=dataset,
        cohort_filter=lambda cohort: cohort in cohorts,
    )
    canonical = build_part42_study_plan(
        experiment_id=experiment.id,
        base_config=config,
        data_dir=DATA_DIR,
        omy_config=experiment,
        cohorts=cohorts,
        dataset=dataset,
        initial_wealth=INITIAL_WEALTH,
    )

    declared_units = declared.plan.units
    canonical_units = canonical.plan.units
    assert len(declared_units) == len(canonical_units)
    for actual, expected in zip(declared_units, canonical_units, strict=True):
        assert actual.dataset == expected.dataset
        assert actual.initial_portfolio == expected.initial_portfolio
        assert actual.final_value_target == expected.final_value_target
        assert actual.expense_ratio == expected.expense_ratio
        assert actual.external_cash_flow_schedule == expected.external_cash_flow_schedule

    options = ExecutionOptions(summary_only=True)
    declared_result = execute_study_plan(declared, options)
    canonical_result = execute_study_plan(canonical, options)
    declared_stats = [
        replace(result.statistics, execution_time_seconds=0.0)
        for result in declared_result.results
    ]
    canonical_stats = [
        replace(result.statistics, execution_time_seconds=0.0)
        for result in canonical_result.results
    ]
    assert declared_stats == canonical_stats
