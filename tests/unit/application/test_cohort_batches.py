from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.application.cohort_batches import (
    CohortBatchResult,
    OpenStudy,
    UnitOutcome,
    combine_cohort_batches,
    run_cohort_batch,
    run_trajectories,
    split_cohorts,
)
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.study.builder import StudyConfiguration, StudyInputs
from fbf.core.study.definition import StudyDefinition, StudyProvenance
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration


def _study(cohort_count: int, config_count: int) -> OpenStudy:
    config = StudyConfiguration(
        name="batch test",
        description="",
        version="1",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.6"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=(Decimal("0.04"),),
        horizon_years=(1,),
    )
    definition = StudyDefinition(
        config=config,
        initial_wealth=Money(Decimal("1000"), Currency.EUR),
    )
    asset = AssetClass(id="equity", name="Equity", description="")
    snapshot = MarketSnapshot(
        date=date(2000, 1, 1),
        index_levels={asset: Decimal("1")},
        inflation=Decimal("0"),
        inflation_cumulative=Decimal("0"),
        is_ath=False,
        is_underwater=False,
        running_ath=Decimal("1"),
    )
    inputs = StudyInputs(
        dataset=Dataset(snapshots=(snapshot,), frequency="monthly"),
        metadata=None,
        ffr=None,
    )
    return OpenStudy(
        definition=definition,
        inputs=inputs,
        cohorts=tuple(
            CohortSpecification(date(2000 + index, 1, 1))
            for index in range(cohort_count)
        ),
        param_configs=tuple(
            ParameterConfiguration({"configuration": index})
            for index in range(config_count)
        ),
        provenance=StudyProvenance("definition", "data", "version"),
    )


def _batch(study: OpenStudy, cohorts: range) -> CohortBatchResult:
    return CohortBatchResult(
        cohorts,
        tuple(
            UnitOutcome(
                cohort, configuration, True, None, None, study.definition.initial_wealth, 0.0, 12
            )
            for cohort in cohorts
            for configuration in range(len(study.param_configs))
        ),
        study.provenance,
    )


@pytest.mark.parametrize(
    ("cohort_count", "config_count", "max_units", "expected"),
    (
        (8, 2, 4, (range(0, 2), range(2, 4), range(4, 6), range(6, 8))),
        (8, 2, 5, (range(0, 3), range(3, 6), range(6, 8))),
        (2, 4, 100, (range(0, 2),)),
        (3, 5, 2, (range(0, 1), range(1, 2), range(2, 3))),
    ),
)
def test_split_cohorts_uses_whole_cohorts_and_covers_each_once(
    cohort_count: int,
    config_count: int,
    max_units: int,
    expected: tuple[range, ...],
) -> None:
    ranges = split_cohorts(
        _study(cohort_count, config_count), max_units=max_units
    )

    assert ranges == expected
    assert sorted(index for item in ranges for index in item) == list(
        range(cohort_count)
    )


@pytest.mark.parametrize("max_units", (0, -1))
def test_split_cohorts_rejects_non_positive_max_units(max_units: int) -> None:
    with pytest.raises(ValueError, match="max_units must be positive"):
        split_cohorts(_study(2, 1), max_units=max_units)


@pytest.mark.parametrize(
    ("cohorts", "message"),
    (
        (range(0, 0), "must not be empty"),
        (range(0, 3, 2), "step 1"),
        (range(-1, 1), "outside"),
        (range(0, 4), "outside"),
    ),
)
def test_run_cohort_batch_rejects_invalid_ranges(
    cohorts: range,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        run_cohort_batch(_study(3, 1), cohorts)


@pytest.mark.parametrize(
    ("cohorts", "message"),
    (
        (range(0, 0), "must not be empty"),
        (range(0, 3, 2), "step 1"),
        (range(-1, 1), "outside"),
        (range(0, 4), "outside"),
    ),
)
def test_run_trajectories_rejects_invalid_ranges(
    cohorts: range,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        run_trajectories(_study(3, 2), cohorts, 0)


@pytest.mark.parametrize("configuration_index", (-1, 2, 100))
def test_run_trajectories_rejects_invalid_configuration_indexes(
    configuration_index: int,
) -> None:
    with pytest.raises(
        ValueError,
        match=f"configuration_index {configuration_index}.*outside",
    ):
        run_trajectories(_study(2, 2), range(0, 2), configuration_index)


@pytest.mark.parametrize(
    ("ranges", "positions"),
    (
        ((range(2, 5),), "0, 1"),
        ((range(0, 1), range(2, 5)), "1"),
        ((range(0, 3),), "3, 4"),
    ),
)
def test_combine_cohort_batches_reports_missing_positions(
    ranges: tuple[range, ...],
    positions: str,
) -> None:
    study = _study(5, 1)
    batches = tuple(
        _batch(study, item) for item in ranges
    )

    with pytest.raises(ValueError, match=positions):
        combine_cohort_batches(study, batches)


@pytest.mark.parametrize(
    ("ranges", "positions"),
    (
        ((range(0, 3), range(2, 5)), "2"),
        ((range(0, 2), range(0, 2), range(2, 5)), "0, 1"),
    ),
)
def test_combine_cohort_batches_reports_overlapping_positions(
    ranges: tuple[range, ...],
    positions: str,
) -> None:
    study = _study(5, 1)
    batches = tuple(
        _batch(study, item) for item in ranges
    )

    with pytest.raises(ValueError, match=positions):
        combine_cohort_batches(study, batches)


def test_combine_cohort_batches_reports_all_positions_for_empty_input() -> None:
    with pytest.raises(ValueError, match="0, 1, 2, 3, 4"):
        combine_cohort_batches(_study(5, 1), ())


def test_combine_cohort_batches_rejects_foreign_provenance() -> None:
    study = _study(2, 1)
    foreign = StudyProvenance("other-definition", "data", "version")

    with pytest.raises(ValueError, match="provenance"):
        combine_cohort_batches(
            study,
            (replace(_batch(study, range(0, 2)), provenance=foreign),),
        )


def test_combine_cohort_batches_orders_the_outcomes() -> None:
    study = _study(5, 2)
    batches = [_batch(study, item) for item in (range(3, 5), range(0, 1), range(1, 3))]

    assert combine_cohort_batches(study, iter(batches)) == _batch(study, range(5))


def test_combine_cohort_batches_rejects_outcomes_missing_or_out_of_order() -> None:
    study = _study(3, 2)
    whole = _batch(study, range(3))

    for outcomes in (whole.outcomes[:-1], whole.outcomes[::-1]):
        with pytest.raises(ValueError, match="all its outcomes in plan order"):
            combine_cohort_batches(study, (replace(whole, outcomes=outcomes),))


@pytest.mark.parametrize(
    ("ranges", "message"),
    (
        ((range(4),), "outside"),
        ((range(0, 3, 2), range(1, 2)), "step 1"),
        ((range(3), range(3, 3)), "must not be empty"),
    ),
)
def test_combine_cohort_batches_rejects_invalid_ranges(
    ranges: tuple[range, ...], message: str
) -> None:
    study = _study(3, 1)

    with pytest.raises(ValueError, match=message):
        combine_cohort_batches(study, [_batch(study, item) for item in ranges])
