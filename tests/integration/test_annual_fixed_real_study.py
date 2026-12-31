"""Annual fixed-real execution of an ERN study against a Decimal oracle."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from pathlib import Path

from fbf.core.application.cohort_batches import (
    combine_cohort_batches,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import WithdrawalFrequency
from fbf.core.study.builder import StudyConfiguration
from fbf.core.study.definition import StudyDefinition
from tests.support.yaml import load_yaml

STUDIES = Path("examples/studies")
DATA_DIR = "data/inputs/ern"
WEALTH = Money(Decimal(1000000), Currency.EUR)


@dataclass(frozen=True)
class _OraclePath:
    final_value: Decimal
    failure_month: int | None
    months_simulated: int


def _annual_definition() -> StudyDefinition:
    config = StudyConfiguration.from_mapping(load_yaml(STUDIES / "ern_part2.yaml"))
    return StudyDefinition(
        replace(
            config,
            withdrawal_frequency=WithdrawalFrequency.ANNUAL,
            cohort_start_date=date(1928, 12, 1),
            cohort_end_date=date(1929, 2, 1),
        ),
        WEALTH,
    )


def _oracle_path(
    dataset: Dataset,
    start_index: int,
    horizon_months: int,
    equity_weight: Decimal,
    withdrawal_rate: Decimal,
    expense_ratio: Decimal,
) -> _OraclePath:
    snapshots = dataset.snapshots[start_index : start_index + horizon_months]
    first_prices = snapshots[0].index_levels
    share = Decimal(1) / Decimal(str(len(first_prices)))
    initial_value = sum(
        (
            (WEALTH.amount * share) / price * price
            for price in first_prices.values()
        ),
        Decimal(0),
    )
    equity = next(
        asset_class for asset_class in first_prices if asset_class.id == "equity"
    )
    bond = next(
        asset_class for asset_class in first_prices if asset_class.id != "equity"
    )
    bond_weight = Decimal(1) - equity_weight
    fee_monthly = expense_ratio / Decimal(12)
    due = initial_value * withdrawal_rate
    value = initial_value
    periods = horizon_months - 1
    for period in range(periods):
        amount = due if period % 12 == 0 else Decimal(0)
        if value < amount:
            failure_month = period + 1
            return _OraclePath(
                final_value=Decimal(0),
                failure_month=failure_month,
                months_simulated=failure_month,
            )
        equity_return = (
            snapshots[period + 1].index_levels[equity]
            / snapshots[period].index_levels[equity]
        )
        bond_return = (
            snapshots[period + 1].index_levels[bond]
            / snapshots[period].index_levels[bond]
        )
        growth = equity_weight * equity_return + bond_weight * bond_return
        value = (value - amount) * (growth - fee_monthly)
    return _OraclePath(
        final_value=value,
        failure_month=None,
        months_simulated=horizon_months,
    )


def _assert_decimal_close(actual: Decimal, expected: Decimal) -> None:
    tolerance = max(abs(expected), Decimal(1)) * Decimal("1e-8")
    assert abs(actual - expected) <= tolerance, (actual, expected)


def test_annual_ern_part2_matches_independent_calculation() -> None:
    definition = _annual_definition()
    study = open_study(definition, DATA_DIR)
    assert len(study.cohorts) == 3
    combined = combine_cohort_batches(
        study,
        [
            run_cohort_batch(study, range(index, index + 1))
            for index in (2, 1, 0)
        ],
    )
    assert len(combined.outcomes) == 3 * len(study.param_configs)
    assert any(outcome.failure_month is not None for outcome in combined.outcomes)

    dataset = study.inputs.dataset
    index_by_date = {
        snapshot.date: index
        for index, snapshot in enumerate(dataset.snapshots)
    }
    expense_ratio = definition.config.expense_ratio or Decimal(0)
    path_cache: dict[
        tuple[int, int, Decimal, Decimal], _OraclePath
    ] = {}

    for outcome in combined.outcomes:
        cohort = study.cohorts[outcome.cohort_index]
        config = study.param_configs[outcome.configuration_index]
        equity_weight = Decimal(str(config.get("equity_allocation")))
        withdrawal_rate = Decimal(str(config.get("withdrawal_rate")))
        horizon_years = int(config.get("horizon_years"))
        target = Decimal(str(config.get("final_value_target")))
        horizon_months = horizon_years * 12 + 1
        cache_key = (
            outcome.cohort_index,
            horizon_months,
            equity_weight,
            withdrawal_rate,
        )
        expected = path_cache.get(cache_key)
        if expected is None:
            expected = _oracle_path(
                dataset,
                index_by_date[cohort.start_date],
                horizon_months,
                equity_weight,
                withdrawal_rate,
                expense_ratio,
            )
            path_cache[cache_key] = expected
        expected_success = (
            expected.failure_month is None
            and expected.final_value >= target * WEALTH.amount
        )
        assert outcome.success is expected_success
        assert outcome.failure_month == expected.failure_month
        assert outcome.failure_state == (
            None if expected.failure_month is None else "depleted"
        )
        assert outcome.months_simulated == expected.months_simulated
        _assert_decimal_close(outcome.final_wealth.amount, expected.final_value)
