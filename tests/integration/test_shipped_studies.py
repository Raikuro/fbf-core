"""Every shipped study is materialized by the public Core builder."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core import StudyDefinition, open_study, run_cohort_batch
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import execute_study_plan
from fbf.core.execution.pipeline.simulation import SimulationStatistics
from fbf.core.study.builder import (
    BuiltStudy,
    OmyStudyConfiguration,
    StudyConfiguration,
    build_omy_study_plan,
    build_study_plan,
)
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

DATA_DIR = "data/inputs/ern"
EXPECTED_UNITS = {
    "ern_part2.yaml": (1739, 450, 782550),
    "ern_part2_2016.yaml": (1739, 450, 782550),
    "ern_part3_replication.yaml": (1739, 168, 292152),
    "ern_part3_2016.yaml": (1739, 168, 292152),
    "ern_grid.yaml": (1739, 180, 313020),
    "ern_grid_2016.yaml": (1739, 180, 313020),
    "ern_success_grid_2016.yaml": (1739, 3780, 6573420),
    "ern_part19.yaml": (1739, 135, 234765),
    "ern_part19_2017.yaml": (1739, 135, 234765),
    "ern_part20.yaml": (1739, 320, 556480),
    "ern_part20_2017.yaml": (1739, 320, 556480),
    "ern_part42.yaml": (2099, 45, 94455),
    "ern_part42_2020.yaml": (1739, 45, 78255),
    "ern_part49.yaml": (1739, 6, 10434),
    "ern_part52.yaml": (1739, 6, 10434),
    "ern_part20_failure_rates.yaml": (1739, 430, 747770),
    "ern_part20_failure_rates_2017.yaml": (1739, 430, 747770),
    "ern_part20_final_targets.yaml": (1739, 615, 1069485),
    "ern_part20_final_targets_2017.yaml": (1739, 615, 1069485),
    "ern_part42_30y_2020.yaml": (1739, 21, 36519),
    "ern_part42_30y_contributions_2020.yaml": (1739, 21, 36519),
    "ern_part42_30y_delay_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_contributions_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_delay_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_pension_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_pension_contributions_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_pension_delay_2020.yaml": (1739, 21, 36519),
    "ern_part42_50y_pension_two_years_2020.yaml": (1739, 21, 36519),
    "ern_part49_half_loan.yaml": (1739, 6, 10434),
    "ern_part49_loan_only.yaml": (1739, 6, 10434),
    "ern_part49_no_loan.yaml": (1739, 2, 3478),
    "ern_part52_1929.yaml": (1, 3045, 3045),
    "ern_part52_1965.yaml": (1, 5355, 5355),
    "ern_part52_all_cohorts.yaml": (1739, 75, 130425),
}


def _statistics(built: BuiltStudy) -> list[SimulationStatistics]:
    return [
        replace(result.statistics, execution_time_seconds=0.0)
        for result in execute_study_plan(built).results
    ]


def _study_files() -> tuple[Path, ...]:
    return tuple(sorted(Path("examples/studies").glob("*.yaml")))


@pytest.mark.parametrize("study_path", _study_files(), ids=lambda path: path.name)
def test_every_shipped_study_builds_expected_filtered_plan(
    study_path: Path,
) -> None:
    assert {path.name for path in _study_files()} == set(EXPECTED_UNITS), (
        "Update EXPECTED_UNITS whenever a shipped study is added or removed"
    )
    expected_cohorts, expected_configurations, expected_units = EXPECTED_UNITS[
        study_path.name
    ]
    config = StudyConfiguration.from_mapping(load_yaml(study_path))
    received = []

    def keep_edges(cohort: Any) -> bool:
        received.append(cohort)
        return len(received) == 1 or len(received) == expected_cohorts

    built = build_study_plan(
        config,
        DATA_DIR,
        Money(Decimal(1000000), Currency.EUR),
        cohort_filter=keep_edges,
        files=article_files(),
    )
    assert len(received) == expected_cohorts
    assert len(built.param_configs) == expected_configurations
    assert expected_cohorts * expected_configurations == expected_units
    edges = {received[0], received[-1]}
    assert len(built.plan.units) == len(edges) * expected_configurations
    assert {unit.cohort for unit in built.plan.units} == edges
    assert all(unit.parameter_config in built.param_configs for unit in built.plan.units)


def test_part19_units_resolve_their_declared_policy_types() -> None:
    config = StudyConfiguration.from_mapping(
        load_yaml(Path("examples/studies/ern_part19.yaml"))
    )
    built = build_study_plan(
        config,
        DATA_DIR,
        Money(Decimal(1000000), Currency.EUR),
        cohort_filter=lambda cohort: cohort.start_date == date(1929, 9, 1),
    )
    entries = config.explicit_configurations
    assert entries is not None
    targets = config.final_value_target_values
    assert targets is not None
    # Units keep the order of the entries, each one repeated for every target.
    expected_entries = [entry for entry in entries for _ in targets]
    seen_types = set()
    for entry, unit in zip(expected_entries, built.plan.units, strict=True):
        policy = unit.allocation_policy
        policy_type = entry.get("type", "GlidepathAllocationPolicy")
        seen_types.add(policy_type)
        assert type(policy).__name__ == policy_type
        for key, value in entry.items():
            if key != "type":
                expected = value if key == "mode" else Decimal(str(value))
                assert getattr(policy, key) == expected
    assert seen_types == {"ConstantAllocationPolicy", "GlidepathAllocationPolicy"}


def test_part42_generic_builder_matches_explicit_omy_units() -> None:
    config = StudyConfiguration.from_mapping(
        load_yaml(Path("examples/studies/ern_part42.yaml"))
    )
    wealth = Money(Decimal(1000000), Currency.EUR)

    def keep_edges(cohort: Any) -> bool:
        return cohort.start_date.year in (1871, 2015)

    generic = build_study_plan(
        config, DATA_DIR, wealth, cohort_filter=keep_edges
    )
    assert config.omy_contribution_amount is not None
    assert config.omy_equity_weight is not None
    assert config.omy_bond_weight is not None
    assert config.omy_original_initial_wealth is not None
    assert config.final_value_target_values is not None
    original = Money(config.omy_original_initial_wealth, wealth.currency)
    explicit = build_omy_study_plan(
        OmyStudyConfiguration(
            base_config=config,
            contribution_amount=Money(config.omy_contribution_amount, wealth.currency),
            equity_weight=config.omy_equity_weight,
            bond_weight=config.omy_bond_weight,
            original_initial_wealth=original,
            fv_target_fraction=config.final_value_target_values[0],
            withdrawal_base=Money(Decimal(2000000), wealth.currency),
        ),
        DATA_DIR,
        cohort_filter=keep_edges,
        files=article_files(),
    )
    assert len(generic.plan.units) == len(explicit.plan.units)
    for left, right in zip(generic.plan.units, explicit.plan.units, strict=True):
        assert left.cohort == right.cohort
        assert left.parameter_config == right.parameter_config
        assert left.dataset == right.dataset
        assert left.initial_portfolio == right.initial_portfolio
        assert left.final_value_target == right.final_value_target
        assert left.withdrawal_base == Money(Decimal(2000000), wealth.currency)


def test_mixed_policy_execution_matches_separate_studies() -> None:
    glidepath = {
        "start_equity": 0.6, "end_equity": 0.8, "slope": 0.01, "mode": "passive"
    }

    def run(policy_type: str, *entries: dict[str, Any]) -> list[SimulationStatistics]:
        config = StudyConfiguration.from_mapping(
            {
                "metadata": {"name": "mixed"},
                "cohorts": {"horizon_years": [30]},
                "allocation_policy": {
                    "type": policy_type, "configurations": list(entries)
                },
                "withdrawal_policy": {
                    "type": "FixedRealWithdrawalPolicy", "withdrawal_rate": [0.04]
                },
            }
        )
        built = build_study_plan(
            config,
            DATA_DIR,
            Money(Decimal(1000000), Currency.EUR),
            cohort_filter=lambda cohort: cohort.start_date == date(1950, 1, 1),
        )
        return _statistics(built)

    low, path, high = run(
        "ConstantAllocationPolicy",
        {"equity_allocation": 0.6},
        {"type": "GlidepathAllocationPolicy", **glidepath},
        {"equity_allocation": 0.8},
    )
    assert [low, high] == run(
        "ConstantAllocationPolicy", {"equity_allocation": 0.6}, {"equity_allocation": 0.8}
    )
    assert [path] == run("GlidepathAllocationPolicy", glidepath)
    assert len({item.final_wealth.amount for item in (low, path, high)}) == 3


def test_default_60_year_cohorts_match_part3_retirement_universe() -> None:
    """The 1,739 retirements of the article: each run starts the month before its label."""
    wealth = Money(Decimal(1000000), Currency.EUR)
    config = StudyConfiguration(
        name="default-ern-window",
        description="",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.5"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=(Decimal("0.04"),),
        horizon_years=(60,),
        cohort_horizon_years=60,
    )
    built = build_study_plan(config, DATA_DIR, wealth)

    assert len(built.cohorts) == len(built.plan.units) == 1739
    assert built.cohorts[0].start_date == date(1871, 1, 31)
    assert built.cohorts[-1].start_date == date(2015, 11, 1)
    for unit in built.plan.units:
        first = unit.dataset[0]
        assert first.date == unit.cohort.start_date
        assert len(unit.dataset) == 721
        # Each cohort buys its portfolio at its own prices.
        value = sum(
            holding.units * first.index_levels[holding.asset_class]
            for holding in unit.initial_portfolio.holdings
        )
        assert abs(value - wealth.amount) < Decimal("0.0001")


@pytest.mark.parametrize("fee", ["0", "0.0005"])
def test_part3_study_charges_the_declared_fee(fee: str) -> None:
    """A fee of 0 is a fee of 0, not the 0.05% of the articles."""
    wealth = Money(Decimal(1000000), Currency.EUR)
    document = load_yaml(Path("examples/studies/ern_part3_replication.yaml"))
    document["expense_ratio"] = float(fee)
    document["cohorts"] |= {"start_date": "1950-01-01", "end_date": "1950-01-01"}
    config = StudyConfiguration.from_mapping(document)

    built = build_study_plan(config, DATA_DIR, wealth)

    assert {unit.expense_ratio for unit in built.plan.units} == {Decimal(fee)}


def test_part3_study_without_a_fee_ends_with_more_wealth() -> None:
    wealth = Money(Decimal(1000000), Currency.EUR)

    def final_wealths(fee: float) -> list[Decimal]:
        document = load_yaml(Path("examples/studies/ern_part3_replication.yaml"))
        document["expense_ratio"] = fee
        document["cohorts"] |= {"start_date": "1950-01-01", "end_date": "1950-01-01"}
        config = StudyConfiguration.from_mapping(document)
        study = open_study(StudyDefinition(config, wealth), DATA_DIR)
        batch = run_cohort_batch(study, range(len(study.cohorts)))
        return [outcome.final_wealth.amount for outcome in batch.outcomes]

    pairs = list(zip(final_wealths(0.0), final_wealths(0.0005), strict=True))
    # A run that fails ends with nothing with either fee.
    survived = [(free, charged) for free, charged in pairs if charged > 0]
    assert survived
    assert all(free > charged for free, charged in survived)

