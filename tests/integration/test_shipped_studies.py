"""Every shipped study is materialized by the public Core builder."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import execute_study_plan
from fbf.core.execution.pipeline.simulation import SimulationStatistics
from fbf.core.study.builder import (
    BuiltStudy,
    OmyStudyConfiguration,
    StudyConfiguration,
    build_omy_study_plan,
    build_study_plan,
    load_yaml,
)

DATA_DIR = "data/inputs/ern"
EXPECTED_UNITS = {
    "ern_part2.yaml": (1739, 450, 782550),
    "ern_part3_replication.yaml": (1739, 168, 292152),
    "ern_grid.yaml": (1739, 180, 313020),
    "ern_part19.yaml": (1739, 135, 234765),
    "ern_part20.yaml": (1739, 320, 556480),
    "ern_part42.yaml": (2099, 45, 94455),
    "ern_part49.yaml": (1739, 6, 10434),
    "ern_part52.yaml": (1739, 6, 10434),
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
    config = StudyConfiguration.from_yaml(load_yaml(study_path))
    received = []

    def keep_edges(cohort: Any) -> bool:
        received.append(cohort)
        return len(received) == 1 or len(received) == expected_cohorts

    built = build_study_plan(
        config,
        DATA_DIR,
        Money(Decimal("1000000"), Currency.EUR),
        cohort_filter=keep_edges,
    )
    assert len(received) == expected_cohorts
    assert len(built.param_configs) == expected_configurations
    assert expected_cohorts * expected_configurations == expected_units
    assert len(built.plan.units) == 2 * expected_configurations
    assert {unit.cohort for unit in built.plan.units} == {received[0], received[-1]}
    assert all(unit.parameter_config in built.param_configs for unit in built.plan.units)


def test_part19_units_resolve_their_declared_policy_types() -> None:
    config = StudyConfiguration.from_yaml(
        load_yaml(Path("examples/studies/ern_part19.yaml"))
    )
    built = build_study_plan(
        config,
        DATA_DIR,
        Money(Decimal("1000000"), Currency.EUR),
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
    config = StudyConfiguration.from_yaml(
        load_yaml(Path("examples/studies/ern_part42.yaml"))
    )
    wealth = Money(Decimal("1000000"), Currency.EUR)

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
            withdrawal_base=Money(Decimal("2000000"), wealth.currency),
        ),
        DATA_DIR,
        cohort_filter=keep_edges,
    )
    assert len(generic.plan.units) == len(explicit.plan.units)
    for left, right in zip(generic.plan.units, explicit.plan.units, strict=True):
        assert left.cohort == right.cohort
        assert left.parameter_config == right.parameter_config
        assert left.dataset == right.dataset
        assert left.initial_portfolio == right.initial_portfolio
        assert left.final_value_target == right.final_value_target
        assert left.withdrawal_base == Money(Decimal("2000000"), wealth.currency)


def test_mixed_policy_execution_matches_separate_studies() -> None:
    glidepath = {
        "start_equity": 0.6, "end_equity": 0.8, "slope": 0.01, "mode": "passive"
    }

    def run(policy_type: str, *entries: dict[str, Any]) -> list[SimulationStatistics]:
        config = StudyConfiguration.from_yaml(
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
            Money(Decimal("1000000"), Currency.EUR),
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


def test_part3_example_matches_canonical_configuration_and_windows() -> None:
    from fbf.core.research import build_part3_plan_from_configuration
    from fbf.core.research.part3_pipeline import adapt_part3_to_builtin

    wealth = Money(Decimal("1000000"), Currency.EUR)
    shipped = StudyConfiguration.from_yaml(
        load_yaml(Path("examples/studies/ern_part3_replication.yaml"))
    )
    canonical = StudyConfiguration.from_yaml(
        load_yaml(Path("src/fbf/core/research/config/part3_canonical.yaml"))
    )
    assert shipped.experiments == canonical.experiments
    assert shipped.withdrawal_policy_values == canonical.withdrawal_policy_values
    assert shipped.final_value_target_values == canonical.final_value_target_values
    assert shipped.allocation_policy_values == canonical.allocation_policy_values
    assert shipped.horizon_years == canonical.horizon_years
    assert shipped.expense_ratio == canonical.expense_ratio
    assert shipped.cohort_start_date is not None
    assert shipped.cohort_end_date is not None
    assert canonical.cohort_start_date is not None
    assert canonical.cohort_end_date is not None
    assert shipped.cohort_start_date.month == 1
    assert shipped.cohort_end_date.month == 11
    assert shipped.cohort_start_date.year == canonical.cohort_start_date.year
    assert shipped.cohort_end_date.year == canonical.cohort_end_date.year
    assert shipped.cohort_start_date.month == canonical.cohort_start_date.month - 1
    assert shipped.cohort_end_date.month == canonical.cohort_end_date.month - 1

    narrow = replace(
        shipped,
        cohort_start_date=shipped.cohort_start_date.replace(year=2015, month=9),
        cohort_end_date=shipped.cohort_end_date.replace(year=2015, month=11),
    )
    generic = build_study_plan(
        narrow,
        DATA_DIR,
        wealth,
        cohort_filter=lambda cohort: True,
    )
    part3_config = replace(
        canonical,
        cohort_start_date=canonical.cohort_start_date.replace(year=2015, month=10),
        cohort_end_date=canonical.cohort_end_date.replace(year=2015, month=12),
    )
    specialized = build_part3_plan_from_configuration(
        Path(DATA_DIR), wealth, configuration=part3_config
    )
    generic_months = tuple(
        dict.fromkeys(unit.cohort.start_date.month for unit in generic.plan.units)
    )
    specialized_months = tuple(
        dict.fromkeys(unit.cohort.start_date.month for unit in specialized.plan.units)
    )
    assert generic_months == (9, 10, 11)
    assert specialized_months == (10, 11, 12)
    assert len(generic.plan.units) == len(specialized.plan.units)
    for generic_unit, part3_unit in zip(
        generic.plan.units, specialized.plan.units, strict=True
    ):
        assert generic_unit.dataset == part3_unit.dataset
        assert generic_unit.initial_portfolio == part3_unit.initial_portfolio
        assert generic_unit.final_value_target == part3_unit.final_value_target
        assert generic_unit.expense_ratio == part3_unit.expense_ratio
    generic_results = _statistics(generic)
    specialized_results = _statistics(adapt_part3_to_builtin(specialized))
    assert generic_results == specialized_results
