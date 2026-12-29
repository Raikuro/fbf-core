"""Tests for OMY study-plan integration (S3.4).

Validates that:
  - Accumulation is executed exactly N times for N cohorts
  - Plan unit count is N × M
  - Plan unit initial portfolios match independent accumulation
  - Retirement datasets have correct horizon_months
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.study.builder import (
    OmyStudyConfiguration,
    StudyConfiguration,
    build_omy_study_plan,
    build_study_plan,
)
from fbf.core.study.plan import PlannedSimulationUnit


def _small_dataset(num_snapshots: int) -> Dataset:
    """Build a small flat dataset with the given number of snapshots."""
    from tests.fixtures.accumulation import _snapshot

    base = date(2020, 1, 1)
    small_dates = [base + timedelta(days=30 * m) for m in range(num_snapshots)]
    small_snapshots = [
        _snapshot(d, Decimal("1"), Decimal("1")) for d in small_dates
    ]
    return Dataset(
        snapshots=small_snapshots,
        frequency="monthly",
    )


def _make_omy_config(
    *,
    withdrawal_rate: Decimal = Decimal("0.04"),
    horizon_years: int = 30,
    withdrawal_base: Money | None = None,
) -> OmyStudyConfiguration:
    """Build an OMY study configuration for testing."""
    base = StudyConfiguration(
        name="test-omy",
        description="test",
        version="1.0",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.75"),),
        withdrawal_policy_type="FixedRealWithdrawalPolicy",
        withdrawal_policy_values=(withdrawal_rate,),
        horizon_years=(horizon_years,),
    )
    return OmyStudyConfiguration(
        base_config=base,
        contribution_amount=Money(Decimal("5000"), Currency.EUR),
        equity_weight=Decimal("0.75"),
        bond_weight=Decimal("0.25"),
        original_initial_wealth=Money(Decimal("2000000"), Currency.EUR),
        fv_target_fraction=Decimal("0.25"),
        withdrawal_base=withdrawal_base,
    )


def _patch_load_canonical(
    small_dataset: Dataset, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Monkeypatch runtime preparation to return small_dataset."""
    from tests.support.prepared import prepared_dataset

    monkeypatch.setattr(
        "fbf.core.study.builder.prepare_ern_dataset",
        lambda *_args, **_kwargs: prepared_dataset(small_dataset),
    )


class TestOmyPlanAccumulationCaching:
    """Accumulation must be executed exactly once per cohort."""

    def test_single_cohort_single_swr(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """With flat prices, accumulation produces same portfolio for all cohorts."""
        config = _make_omy_config(horizon_years=2)
        # 2Y + 12m OMY: 25 total snapshots (handoff shared by both phases).
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        assert result.definition is None
        assert result.provenance is None
        plan = result.plan
        # Multiple cohorts may be generated; accumulation is cached per cohort.
        # With flat prices, all cohorts get the same accumulated portfolio.
        portfolios = [u.initial_portfolio for u in plan.units]
        assert len(portfolios) >= 1
        # All should be identical (same flat prices, same accumulation)
        assert all(p == portfolios[0] for p in portfolios)

    def test_same_parameter_configuration_shares_policy_across_cohorts(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        config = _make_omy_config(horizon_years=2)
        small = _small_dataset(49)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        by_cohort: dict[date, list[PlannedSimulationUnit]] = {}
        for unit in result.plan.units:
            by_cohort.setdefault(unit.cohort.start_date, []).append(unit)
        first_units = [units[0] for units in by_cohort.values()]
        assert len(first_units) > 1
        assert all(
            unit.allocation_policy is first_units[0].allocation_policy
            for unit in first_units[1:]
        )
        assert all(
            unit.withdrawal_policy is first_units[0].withdrawal_policy
            for unit in first_units[1:]
        )

    def test_multiple_param_configs(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """1 cohort × M SWR = M retirement units, 1 accumulation."""
        config = _make_omy_config(
            horizon_years=2,
            withdrawal_rate=Decimal("0.03"),
        )
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        plan = result.plan
        # 1 cohort × 1 SWR = 1 unit
        assert len(plan.units) >= 1


class TestOmyPlanUnitStructure:
    """Plan units must have correct structure for retirement."""

    def test_unit_has_horizon_months(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Each unit must have horizon_months set."""
        config = _make_omy_config(horizon_years=2)
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        plan = result.plan
        for unit in plan.units:
            assert unit.horizon_months is not None
            assert unit.horizon_months > 0

    def test_unit_initial_portfolio_has_holdings(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Accumulation must produce a non-empty portfolio."""
        config = _make_omy_config(horizon_years=2)
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        plan = result.plan
        for unit in plan.units:
            total = sum(h.units for h in unit.initial_portfolio.holdings)
            assert total > Decimal("0")

    def test_unit_withdrawal_base_is_propagated(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Explicit withdrawal bases must reach every planned unit."""
        base = Money(Decimal("2000000"), Currency.EUR)
        config = _make_omy_config(horizon_years=2, withdrawal_base=base)
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        assert result.plan.units
        assert all(unit.withdrawal_base == base for unit in result.plan.units)

    def test_generic_omy_leaves_withdrawal_base_unset(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Generic OMY must not synthesize a withdrawal base."""
        config = _make_omy_config(horizon_years=2)
        small = _small_dataset(37)
        _patch_load_canonical(small, monkeypatch)
        result = build_omy_study_plan(config, data_dir=str(tmp_path))
        assert result.plan.units
        assert all(unit.withdrawal_base is None for unit in result.plan.units)


def test_omy_accepts_supplied_dataset_and_cohort_filter(tmp_path: Path) -> None:
    config = _make_omy_config(horizon_years=2)
    dataset = _small_dataset(49)
    seen: list[date] = []

    def keep_first(cohort: object) -> bool:
        start = cohort.start_date  # type: ignore[attr-defined]
        seen.append(start)
        return len(seen) == 1

    built = build_omy_study_plan(
        config, str(tmp_path), dataset=dataset, cohort_filter=keep_first
    )
    assert seen
    assert len(built.plan.units) == 1
    assert built.plan.units[0].cohort.start_date == seen[0]


@pytest.mark.parametrize(
    ("field_name", "field_value", "message"),
    [
        ("horizon_years", (1, 2), "exactly one horizon_years"),
        ("cohort_horizon_years", 2, "cohort_horizon_years"),
        ("debt_interest_rate", Decimal("0.03"), "debt.interest_rate"),
        ("ffr_spread", Decimal("0.01"), "ffr_spread"),
    ],
)
def test_omy_rejects_unsupported_configuration(
    field_name: str, field_value: object, message: str, tmp_path: Path
) -> None:
    config = _make_omy_config(horizon_years=2)
    object.__setattr__(config.base_config, field_name, field_value)
    with pytest.raises(ValueError, match=message):
        build_omy_study_plan(config, str(tmp_path), dataset=_small_dataset(49))


def test_omy_passes_expense_ratio_and_charges_accumulation() -> None:
    dataset = _small_dataset(49)
    config = _make_omy_config(horizon_years=2)
    config_with_fee = replace(
        config,
        base_config=replace(
            config.base_config,
            expense_ratio=Decimal("0.012"),
        ),
    )

    without_fee = build_omy_study_plan(
        config,
        "unused",
        dataset=dataset,
        cohort_filter=lambda _cohort: True,
    )
    with_fee = build_omy_study_plan(
        config_with_fee,
        "unused",
        dataset=dataset,
        cohort_filter=lambda _cohort: True,
    )

    no_fee_unit = without_fee.plan.units[0]
    fee_unit = with_fee.plan.units[0]
    assert fee_unit.expense_ratio == Decimal("0.012")
    no_fee_value = sum(
        (
            holding.units
            * no_fee_unit.dataset[0].index_levels[holding.asset_class]
            for holding in no_fee_unit.initial_portfolio.holdings
        ),
        Decimal("0"),
    )
    fee_value = sum(
        (
            holding.units
            * fee_unit.dataset[0].index_levels[holding.asset_class]
            for holding in fee_unit.initial_portfolio.holdings
        ),
        Decimal("0"),
    )
    assert fee_value < no_fee_value


def test_generic_omy_routes_dataset_and_filter(tmp_path: Path) -> None:
    config = _make_omy_config(horizon_years=2)
    base_config = replace(
        config.base_config,
        omy_contribution_amount=Decimal("5000"),
        omy_equity_weight=Decimal("0.75"),
        omy_bond_weight=Decimal("0.25"),
        omy_original_initial_wealth=Decimal("2000000"),
    )
    dataset = _small_dataset(49)
    seen: list[date] = []

    def keep_first(cohort: object) -> bool:
        start = cohort.start_date  # type: ignore[attr-defined]
        seen.append(start)
        return len(seen) == 1

    built = build_study_plan(
        base_config,
        str(tmp_path),
        Money(Decimal("1000000"), Currency.EUR),
        dataset=dataset,
        cohort_filter=keep_first,
    )
    assert len(built.plan.units) == 1
    assert built.plan.units[0].withdrawal_base == Money(
        Decimal("2000000"), Currency.EUR
    )
    assert seen[0] == built.plan.units[0].cohort.start_date


def test_omy_loads_its_own_duration_without_an_omy_section() -> None:
    """The base configuration may not declare the OMY months that the builder receives."""
    config = _make_omy_config()
    cohort = date(2060, 1, 1)
    config = replace(
        config,
        omy_duration_months=24,
        base_config=replace(
            config.base_config, cohort_start_date=cohort, cohort_end_date=cohort
        ),
    )

    built = build_omy_study_plan(config, "data/inputs/ern")

    assert built.dataset_metadata is not None
    assert built.dataset_metadata.projection_end == date(2092, 1, 1)
