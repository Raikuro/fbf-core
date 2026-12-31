"""Declared withdrawal frequencies reach study plans."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.application.cohort_batches import open_study
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.execution import UnsupportedConfigurationError, execute_study_plan
from fbf.core.research.part3_study import (
    build_part3_plan_from_configuration,
    load_packaged_part3_configuration,
)
from fbf.core.research.part42_pipeline import Part42ExperimentConfig
from fbf.core.research.part42_plan import build_part42_study_plan
from fbf.core.study.builder import BuiltStudy, StudyConfiguration, build_study_plan
from fbf.core.study.definition import StudyDefinition
from fbf.core.study.internal.cohort.specification import CohortSpecification
from tests.fixtures.accumulation import _snapshot
from tests.support.yaml import load_yaml

DATA_DIR = "data/inputs/ern"
STUDIES = Path("examples/studies")
WEALTH = Money(Decimal(1000000), Currency.EUR)
FREQUENCY_STUDIES = (
    "ern_part2.yaml",
    "ern_part20.yaml",
    "ern_part42.yaml",
    "ern_part49.yaml",
    "ern_part52.yaml",
)
EXECUTABLE_ANNUAL_STUDIES = frozenset(
    {"ern_part2.yaml", "ern_part20.yaml", "ern_part42.yaml"}
)


def _build_declared_study(
    study_name: str,
    frequency: str | None,
) -> BuiltStudy:
    raw = load_yaml(STUDIES / study_name)
    if frequency is None:
        raw["withdrawal_policy"].pop("frequency", None)
    else:
        raw["withdrawal_policy"]["frequency"] = frequency
    config = StudyConfiguration.from_mapping(raw)
    selected: list[CohortSpecification] = []

    def keep_one(cohort: CohortSpecification) -> bool:
        if selected:
            return False
        selected.append(cohort)
        return True

    return build_study_plan(config, DATA_DIR, WEALTH, cohort_filter=keep_one)


@pytest.mark.parametrize("study_name", FREQUENCY_STUDIES)
def test_declared_and_default_frequencies_reach_every_policy(
    study_name: str,
) -> None:
    annual = _build_declared_study(study_name, "annual")
    assert all(
        unit.withdrawal_policy.frequency is WithdrawalFrequency.ANNUAL
        for unit in annual.plan.units
    )
    assert all(
        policy.frequency is WithdrawalFrequency.ANNUAL
        for policy in annual.experiment_definition.withdrawal_policies
    )
    if study_name in EXECUTABLE_ANNUAL_STUDIES:
        result = execute_study_plan(annual)
        assert len(result.results) == len(annual.plan.units)
    else:
        with pytest.raises(UnsupportedConfigurationError):
            execute_study_plan(annual)

    monthly = _build_declared_study(study_name, None)
    assert all(
        unit.withdrawal_policy.frequency is WithdrawalFrequency.MONTHLY
        for unit in monthly.plan.units
    )
    assert all(
        policy.frequency is WithdrawalFrequency.MONTHLY
        for policy in monthly.experiment_definition.withdrawal_policies
    )


def test_annual_frequency_is_preserved_when_a_study_is_opened() -> None:
    annual_raw = load_yaml(STUDIES / "ern_part2.yaml")
    annual_raw["withdrawal_policy"]["frequency"] = "annual"
    annual_definition = StudyDefinition(
        StudyConfiguration.from_mapping(annual_raw),
        WEALTH,
    )
    monthly_raw = load_yaml(STUDIES / "ern_part2.yaml")
    monthly_raw["withdrawal_policy"].pop("frequency", None)
    monthly_definition = StudyDefinition(
        StudyConfiguration.from_mapping(monthly_raw),
        WEALTH,
    )

    assert annual_definition.definition_hash != monthly_definition.definition_hash
    # Only the frequency differs, so opening both shows that it reaches the plan.
    open_study(monthly_definition, DATA_DIR)
    opened = open_study(annual_definition, DATA_DIR)
    assert opened.definition == annual_definition


def test_part3_declared_frequency_reaches_all_policies() -> None:
    configuration = replace(
        load_packaged_part3_configuration(),
        withdrawal_frequency=WithdrawalFrequency.ANNUAL,
        cohort_start_date=date(2015, 10, 1),
        cohort_end_date=date(2015, 12, 1),
    )

    built = build_part3_plan_from_configuration(
        Path(DATA_DIR), WEALTH, configuration=configuration
    )

    assert all(
        unit.withdrawal_policy.frequency is WithdrawalFrequency.ANNUAL
        for unit in built.plan.units
    )
    assert all(
        policy.frequency is WithdrawalFrequency.ANNUAL
        for policy in built.plan.experiment_definition.withdrawal_policies
    )


def test_part42_representative_policy_uses_declared_frequency() -> None:
    dataset = Dataset(
        snapshots=[
            _snapshot(
                date(2000, 1, 1) + timedelta(days=30 * month),
                Decimal(100),
                Decimal(100),
            )
            for month in range(13)
        ],
        frequency="monthly",
    )
    config = StudyConfiguration(
        name="part42-frequency",
        description="",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=(Decimal("0.04"),),
        horizon_years=(1,),
        withdrawal_frequency=WithdrawalFrequency.ANNUAL,
    )
    experiment = Part42ExperimentConfig(
        id="part42-frequency",
        name="Part 42 frequency test",
        horizon_years=1,
        omy=True,
        omy_contribution=Money(Decimal(5000), Currency.EUR),
        omy_duration_months=1,
        fixed_swr=Decimal("0.04"),
    )
    cohort = CohortSpecification(start_date=dataset.snapshots[0].date)
    built = build_part42_study_plan(
        experiment_id=experiment.id,
        base_config=config,
        data_dir=None,
        omy_config=experiment,
        cohorts=(cohort,),
        dataset=dataset,
        initial_wealth=WEALTH,
    )

    assert all(
        unit.withdrawal_policy.frequency is WithdrawalFrequency.ANNUAL
        for unit in built.plan.units
    )
    assert all(
        policy.frequency is WithdrawalFrequency.ANNUAL
        for policy in built.experiment_definition.withdrawal_policies
    )
