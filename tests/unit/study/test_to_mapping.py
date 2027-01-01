"""``StudyConfiguration.to_mapping`` is the inverse of ``from_mapping``, for every setting."""

from __future__ import annotations

from dataclasses import fields
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from fbf.core.domain import Currency, Money
from fbf.core.study import StudyConfiguration, StudyDefinition
from tests.support.yaml import load_yaml

_SHIPPED = sorted((Path(__file__).resolve().parents[3] / "examples" / "studies").glob("*.yaml"))

# Together, these studies give every setting a value that is not its default.
_STUDIES = (
    """\
metadata: {name: Part 49 and OMY, description: Debt and OMY, version: v1}
dataset: {}
allocation_policy: {type: ConstantAllocationPolicy, equity_allocation: [0.5, 0.75]}
withdrawal_policy:
  {type: Part49WithdrawalPolicy, withdrawal_rate: [0.03, 0.04], frequency: annual}
cohorts: {horizon_years: [30, 40]}
final_value_target: [0.25]
expense_ratio: 0.002
omy: {contribution_amount: 12000, equity_weight: 0.6, bond_weight: 0.4,
      original_initial_wealth: 2000000, duration_months: 18}
debt: {interest_rate: 0.05, ltv_limit: 0.8, ltv_enforcement: false, ltv_is_failure: false,
       loan_draw_rate: 0.01, interest_rate_is_real: true}
""",
    """\
allocation_policy:
  type: GlidepathAllocationPolicy
  start_equity: [0.6]
  end_equity: [1]
  slope: [0.003]
  mode: [passive]
withdrawal_policy: {type: Part52WithdrawalPolicy, withdrawal_rate: [0.04]}
cohorts: {horizon_years: [20]}
debt: {interest_rate: [0.04, 0.05], borrow_pct: [0.1, 0.2], drawdown_threshold: [0.2],
       repays: false}
""",
    """\
allocation_policy: {type: ConstantAllocationPolicy, equity_allocation: [0.75]}
withdrawal_policy: {type: Part52WithdrawalPolicy, withdrawal_rate: [0.04]}
cohorts: {horizon_years: [30]}
debt: {borrow_pct: 0.4, drawdown_threshold: 0.2,
       variable_rate: {reference: federal_funds, spread: 0.01, inflation_adjustment: 0.02}}
""",
    """\
allocation_policy:
  type: ConstantAllocationPolicy
  allocations: {equity: 0.6, bond: 0.4}
withdrawal_policy: {type: Part52WithdrawalPolicy}
cohorts: {horizon_years: [30]}
debt: {interest_rate: 0.04, borrow_pct: 0.4,
       on_track: {portfolio_return: 0.05, loan_rate: 0.02, final_value_target: 0.1}}
experiments:
  - {id: one, withdrawal_rate: 0.035, final_value_target: 0}
  - {id: two, withdrawal_rate: 0.04, final_value_target: 0.5}
""",
    """\
metadata: {name: Projected}
dataset:
  historical_data_cutoff: '2020-12-31'
  projection:
    end_date: '2050-12-31'
    phase_months: 60
    equity: {annual_real_return: 0.05, annual_real_return_after: 0.03}
    bonds: {annual_real_return: 0.02, annual_real_return_after: 0.01}
    inflation: {mode: constant, annual_rate: 0.025}
    ffr: {policy: constant_rate, constant_rate: 0.03}
allocation_policy:
  type: ConstantAllocationPolicy
  configurations: [{equity_allocation: 0.6}]
withdrawal_policy: {type: FixedRealWithdrawalPolicy, withdrawal_rate: [0.04]}
cohorts:
  horizon_years: [35]
  cohort_horizon_years: 60
  start_date: '2000-01'
  end_date: '2020-01-01'
social_security: {monthly_amount: 1000, start_year: 10}
""",
    """\
dataset:
  files:
    equity: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
    cpi: bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
allocation_policy: {type: ConstantAllocationPolicy, equity_allocation: [0.5]}
withdrawal_policy: {type: FixedRealWithdrawalPolicy, withdrawal_rate: [0.04]}
cohorts: {horizon_years: [30]}
""",
    """\
allocation_policy: {type: ConstantAllocationPolicy, equity_allocation: [1.2, 1.5]}
withdrawal_policy: {type: FixedRealWithdrawalPolicy, withdrawal_rate: [0.04]}
cohorts: {horizon_years: [30]}
loans:
  - {amount: 0.3, variable_rate: {reference: federal_funds, spread: 0.01},
     repayment: instalments, term_years: 30, review_months: 12,
     ltv_enforcement: false, ltv_is_failure: false}
  - {amount: 0.2, interest_rate: 0.04, interest_rate_is_real: true, repayment: at_end,
     ltv_enforcement: true, ltv_is_failure: false, ltv_limit: 0.5}
""",
)


def _parse(text: str) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(yaml.safe_load(text))


def _hash(config: StudyConfiguration) -> str:
    return StudyDefinition(config, Money(Decimal(1000000), Currency.EUR)).definition_hash


def _assert_round_trip(config: StudyConfiguration) -> None:
    mapping: dict[str, Any] = config.to_mapping()
    restored = StudyConfiguration.from_mapping(mapping)

    assert restored == config
    assert _hash(restored) == _hash(config)


def test_every_field_has_a_study_that_sets_it() -> None:
    # A field without one would not be checked: add it to a study above and to to_mapping().
    baseline = _parse(
        "cohorts: {horizon_years: [1]}\n"
        "allocation_policy: {type: ConstantAllocationPolicy}\n"
        "withdrawal_policy: {type: FixedRealWithdrawalPolicy, withdrawal_rate: [0]}\n"
    )
    configs = [_parse(text) for text in _STUDIES]

    assert [
        field.name
        for field in fields(StudyConfiguration)
        if all(
            getattr(config, field.name) == getattr(baseline, field.name) for config in configs
        )
    ] == []


@pytest.mark.parametrize("text", _STUDIES)
def test_every_setting_survives_the_round_trip(text: str) -> None:
    _assert_round_trip(_parse(text))


def test_there_are_shipped_studies() -> None:
    assert _SHIPPED


@pytest.mark.parametrize("path", _SHIPPED, ids=lambda path: path.stem)
def test_shipped_study_survives_the_round_trip(path: Path) -> None:
    _assert_round_trip(StudyConfiguration.from_mapping(load_yaml(path)))
