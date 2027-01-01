"""Unit tests for ExperimentDefinition domain value object."""

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal

import pytest

from fbf.core import CohortSpecification, ExperimentDefinition
from fbf.core.domain import AssetClass, Dataset, MarketSnapshot, Money
from fbf.core.domain.model.money import Currency


@pytest.fixture
def dummy_dataset() -> Dataset:
    asset = AssetClass(id="acwi", name="ACWI", description="Global equities")
    snapshot = MarketSnapshot(
        date=date(1871, 1, 1),
        index_levels={asset: Decimal("100.00")},
        inflation_cumulative=Decimal("0.00"),
        running_ath=Decimal("100.00"),
    )
    return Dataset(snapshots=[snapshot], frequency="monthly")


@pytest.fixture
def dummy_cohorts() -> tuple[CohortSpecification, ...]:
    return (
        CohortSpecification(start_date=date(1871, 1, 1)),
        CohortSpecification(start_date=date(1871, 2, 1)),
    )


def test_experiment_definition_valid_creation(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    exp = ExperimentDefinition(
        name="ERN Part 19 Study",
        description="Equity Glidepath Evaluation",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    assert exp.name == "ERN Part 19 Study"
    assert exp.description == "Equity Glidepath Evaluation"
    assert exp.dataset == dummy_dataset
    assert exp.horizon_months == 360
    assert exp.initial_wealth == Money(Decimal(1000000), Currency.EUR)
    assert isinstance(exp.cohorts, tuple)
    assert len(exp.cohorts) == 2


def test_experiment_definition_defensive_tuple_coercion(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    # Pass mutable lists
    cohorts_list = list(dummy_cohorts)

    exp = ExperimentDefinition(
        name="ERN Part 19 Study",
        description="Equity Glidepath Evaluation",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=cohorts_list,  # type: ignore[arg-type]
    )

    assert isinstance(exp.cohorts, tuple)


def test_experiment_definition_immutability(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    exp = ExperimentDefinition(
        name="ERN Study",
        description="Description",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    with pytest.raises(FrozenInstanceError):
        exp.name = "Modified Name"  # type: ignore[misc]

    with pytest.raises(FrozenInstanceError):
        exp.horizon_months = 480  # type: ignore[misc]


def test_experiment_definition_validation_empty_name(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    with pytest.raises(ValueError, match="name cannot be empty"):
        ExperimentDefinition(
            name="   ",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=dummy_cohorts,
        )


def test_experiment_definition_validation_empty_description(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    with pytest.raises(ValueError, match="description cannot be empty"):
        ExperimentDefinition(
            name="Study",
            description="",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=dummy_cohorts,
        )


def test_experiment_definition_validation_null_dataset(
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    with pytest.raises(ValueError, match="dataset cannot be None"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=None,  # type: ignore[arg-type]
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=dummy_cohorts,
        )


def test_experiment_definition_validation_invalid_horizon(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    with pytest.raises(ValueError, match="horizon_months must be positive"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=0,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=dummy_cohorts,
        )


def test_experiment_definition_validation_invalid_initial_wealth(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    with pytest.raises(ValueError, match="initial_wealth must be positive"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(0), Currency.EUR),
            cohorts=dummy_cohorts,
        )


def test_experiment_definition_validation_empty_cohorts(
    dummy_dataset: Dataset,
) -> None:
    with pytest.raises(ValueError, match="cohorts cannot be empty"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=(),
        )


def test_experiment_definition_validation_invalid_cohort_element(
    dummy_dataset: Dataset,
) -> None:
    with pytest.raises(ValueError, match="cohorts contain invalid elements"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=("1871-01-01",),  # type: ignore[arg-type]
        )


def test_experiment_definition_validation_duplicate_cohort_dates(
    dummy_dataset: Dataset,
) -> None:
    # Same canonical start_date, different external IDs
    c1 = CohortSpecification(start_date=date(1871, 1, 1), id="COHORT_1")
    c2 = CohortSpecification(start_date=date(1871, 1, 1), id="COHORT_2")

    with pytest.raises(ValueError, match="cohorts contain duplicate start dates"):
        ExperimentDefinition(
            name="Study",
            description="Description",
            dataset=dummy_dataset,
            horizon_months=360,
            initial_wealth=Money(Decimal(1000000), Currency.EUR),
            cohorts=(c1, c2),
        )


def test_experiment_definition_structural_equality_and_hashing(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    exp1 = ExperimentDefinition(
        name="Study A",
        description="Description A",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    exp2 = ExperimentDefinition(
        name="Study A",
        description="Description A",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    exp3 = ExperimentDefinition(
        name="Study B",
        description="Description B",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    assert exp1 == exp2
    assert exp1 != exp3
    assert hash(exp1) == hash(exp2)
    assert hash(exp1) != hash(exp3)


def test_experiment_definition_exclusions(
    dummy_dataset: Dataset,
    dummy_cohorts: tuple[CohortSpecification, ...],
) -> None:
    exp = ExperimentDefinition(
        name="Study",
        description="Description",
        dataset=dummy_dataset,
        horizon_months=360,
        initial_wealth=Money(Decimal(1000000), Currency.EUR),
        cohorts=dummy_cohorts,
    )

    # Exclusions check: targets, total_simulations, is_single_simulation do NOT exist
    assert not hasattr(exp, "targets")
    assert not hasattr(exp, "total_simulations")
    assert not hasattr(exp, "is_single_simulation")
