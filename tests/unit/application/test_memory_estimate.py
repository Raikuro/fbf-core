from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core.application.cohort_batches import OpenStudy, split_cohorts
from fbf.core.application.memory_estimate import (
    MemoryEstimate,
    OutputMode,
    estimate_memory,
    plan_workers,
)
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.part52_withdrawal import OnTrackRule
from fbf.core.execution import (
    _DEFAULT_MATERIALIZED_SLICE_UNITS,
    _DEFAULT_SUMMARY_SLICE_UNITS,
)
from fbf.core.study.builder import StudyConfiguration, StudyInputs
from fbf.core.study.definition import StudyDefinition, StudyProvenance
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration


def _study(
    cohort_count: int = 1,
    configurations: tuple[dict[str, Any], ...] | None = None,
    *,
    withdrawal_policy_type: str = "FixedRealWithdrawalPolicy",
    ffr_spread: Decimal | None = None,
    omy: bool = False,
) -> OpenStudy:
    config = StudyConfiguration(
        name="memory estimate test",
        description="",
        version="1",
        allocation_policy_type="ConstantAllocationPolicy",
        allocation_policy_values=(Decimal("0.6"),),
        withdrawal_policy_type=withdrawal_policy_type,
        withdrawal_policy_values=(Decimal("0.04"),),
        horizon_years=(1,),
        ffr_spread=ffr_spread,
    )
    if omy:
        config = replace(
            config,
            omy_contribution_amount=Decimal("1000"),
            omy_equity_weight=Decimal("0.6"),
            omy_bond_weight=Decimal("0.4"),
            omy_original_initial_wealth=Decimal("10000"),
            omy_duration_months=12,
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
    if configurations is None:
        configurations = (
            {
                "equity_allocation": 0.6,
                "withdrawal_rate": 0.04,
                "horizon_years": 1,
            },
        )
    return OpenStudy(
        definition=definition,
        inputs=inputs,
        cohorts=tuple(
            CohortSpecification(date(2000, 1, 1)) for _ in range(cohort_count)
        ),
        param_configs=tuple(ParameterConfiguration(values) for values in configurations),
        provenance=StudyProvenance("definition", "data", "version"),
    )


@pytest.mark.parametrize(
    ("study", "mode", "expected"),
    (
        (_study(), OutputMode.SUMMARY, 230_689_682),
        (_study(), OutputMode.MONTHLY, 230_722_715),
        (
            _study(
                withdrawal_policy_type="Part49WithdrawalPolicy",
                configurations=(
                    {
                        "equity_allocation": 0.6,
                        "withdrawal_rate": 0.04,
                        "horizon_years": 1,
                        "interest_rate": 0.03,
                    },
                ),
            ),
            OutputMode.SUMMARY,
            230_691_943,
        ),
        (
            _study(
                withdrawal_policy_type="Part49WithdrawalPolicy",
                configurations=(
                    {
                        "equity_allocation": 0.6,
                        "withdrawal_rate": 0.04,
                        "horizon_years": 1,
                        "interest_rate": 0.03,
                    },
                ),
            ),
            OutputMode.MONTHLY,
            230_736_988,
        ),
        (
            _study(
                withdrawal_policy_type="Part52WithdrawalPolicy",
                ffr_spread=Decimal("0.01"),
                configurations=(
                    {
                        "equity_allocation": 0.6,
                        "withdrawal_rate": 0.04,
                        "horizon_years": 1,
                        "interest_rate": 0.03,
                    },
                ),
            ),
            OutputMode.SUMMARY,
            230_694_002,
        ),
        (
            _study(
                withdrawal_policy_type="Part52WithdrawalPolicy",
                ffr_spread=Decimal("0.01"),
                configurations=(
                    {
                        "equity_allocation": 0.6,
                        "withdrawal_rate": 0.04,
                        "horizon_years": 1,
                        "interest_rate": 0.03,
                    },
                ),
            ),
            OutputMode.MONTHLY,
            230_727_464,
        ),
    ),
)
def test_exact_peak_bytes_for_small_studies(
    study: OpenStudy, mode: OutputMode, expected: int
) -> None:
    assert estimate_memory(study, mode).batch_bytes == expected


def test_a_glidepath_adds_the_compilation_of_its_kernel() -> None:
    # 280 MiB with the margin only on 200, and 1600 + 410 + 31*13 + 11*13 + 10.5*13 bytes.
    glidepath = {
        "type": "GlidepathAllocationPolicy",
        "start_equity": 0.6,
        "withdrawal_rate": 0.04,
        "horizon_years": 1,
    }

    assert estimate_memory(_study(configurations=(glidepath,))).batch_bytes == 293_604_242


def test_each_interest_rate_and_allocation_adds_monthly_series() -> None:
    def bytes_of(**changes: Any) -> int:
        base = {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1,
                "interest_rate": 0.03}
        study = _study(
            cohort_count=1000,
            withdrawal_policy_type="Part49WithdrawalPolicy",
            configurations=(base, base | changes),
        )
        return estimate_memory(study).batch_bytes

    # 13 months and 1000 cohorts, with the 10 % margin.
    another_withdrawal = bytes_of(withdrawal_rate=0.05)
    assert bytes_of(interest_rate=0.05) - another_withdrawal == 9 * 13 * 1100
    assert bytes_of(equity_allocation=0.8) - another_withdrawal == 12.5 * 13 * 1100


def test_the_federal_funds_schedule_counts_once_per_horizon_in_any_study() -> None:
    def bytes_of(policy: str, spread: Decimal | None) -> int:
        study = _study(
            cohort_count=1000, withdrawal_policy_type=policy, ffr_spread=spread
        )
        return estimate_memory(study).batch_bytes

    for policy in ("FixedRealWithdrawalPolicy", "Part52WithdrawalPolicy"):
        assert (
            bytes_of(policy, Decimal("0.005")) - bytes_of(policy, None) == 144 * 13 * 1100
        )


def test_each_horizon_has_its_own_market_series_with_the_on_track_rule() -> None:
    configurations = tuple(
        {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": years}
        for years in (1, 2)
    )
    shared = _study(
        cohort_count=1000,
        withdrawal_policy_type="Part52WithdrawalPolicy",
        configurations=configurations,
    )
    config = replace(shared.definition.config, debt_on_track=OnTrackRule())
    on_track = replace(shared, definition=replace(shared.definition, config=config))

    # The 13 months of the short horizon: prices and one growth series.
    assert (
        estimate_memory(on_track).batch_bytes - estimate_memory(shared).batch_bytes
        == (31 + 12.5) * 13 * 1100
    )


def test_the_extra_working_months_are_not_simulated() -> None:
    study = _study(omy=True, configurations=({"equity_allocation": 0.6, "withdrawal_rate": 0.04,
                                              "horizon_years": 2},))
    twelve_months_less = _study()

    for mode in OutputMode:
        assert estimate_memory(study, mode) == estimate_memory(twelve_months_less, mode)


def test_targets_share_monthly_paths_but_horizons_add_paths() -> None:
    target_only = _study(
        configurations=(
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1,
             "final_value_target": 0.0},
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1,
             "final_value_target": 0.5},
        )
    )
    one_target = _study(
        configurations=(
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1,
             "final_value_target": 0.0},
        )
    )
    two_horizons = _study(
        configurations=(
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1,
             "final_value_target": 0.0},
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 2,
             "final_value_target": 0.0},
        )
    )
    assert (
        estimate_memory(target_only, OutputMode.MONTHLY).batch_bytes
        - estimate_memory(target_only).batch_bytes
    ) == (
        estimate_memory(one_target, OutputMode.MONTHLY).batch_bytes
        - estimate_memory(one_target).batch_bytes
    )
    target_path_bytes = (
        estimate_memory(target_only, OutputMode.MONTHLY).batch_bytes
        - estimate_memory(target_only).batch_bytes
    )
    horizon_path_bytes = (
        estimate_memory(two_horizons, OutputMode.MONTHLY).batch_bytes
        - estimate_memory(two_horizons).batch_bytes
    )
    assert target_path_bytes == 33_033
    assert horizon_path_bytes == 96_558


def test_estimate_matches_cohort_splitting_and_small_study_whole_run() -> None:
    study = _study(
        cohort_count=7,
        configurations=(
            {"equity_allocation": 0.6, "withdrawal_rate": 0.04, "horizon_years": 1},
            {"equity_allocation": 0.8, "withdrawal_rate": 0.04, "horizon_years": 1},
            {"equity_allocation": 0.9, "withdrawal_rate": 0.04, "horizon_years": 1},
        ),
    )
    estimate = estimate_memory(study, max_units=4)
    ranges = split_cohorts(study, max_units=4)

    assert estimate.units == 21
    assert estimate.batch_units == len(ranges[0]) * len(study.param_configs) == 6
    assert estimate.run_bytes > estimate.batch_bytes
    small = estimate_memory(_study(cohort_count=2))
    assert small.run_bytes == small.batch_bytes


def test_default_batch_targets_are_mode_specific() -> None:
    study = _study(cohort_count=_DEFAULT_SUMMARY_SLICE_UNITS + 1)

    assert estimate_memory(study).batch_units == _DEFAULT_SUMMARY_SLICE_UNITS
    assert (
        estimate_memory(study, OutputMode.MONTHLY).batch_units
        == _DEFAULT_MATERIALIZED_SLICE_UNITS
    )


def test_invalid_batch_size_uses_split_validation() -> None:
    with pytest.raises(ValueError, match="max_units must be positive"):
        estimate_memory(_study(), max_units=0)


def test_plan_workers_keeps_default_batch_and_caps_by_batches() -> None:
    study = _study(cohort_count=100_000)
    default = estimate_memory(study)
    plan = plan_workers(
        study,
        memory_limit_bytes=default.batch_bytes * 3,
    )

    assert plan.max_units == _DEFAULT_SUMMARY_SLICE_UNITS
    assert plan.worker_bytes == default.batch_bytes
    assert plan.workers == 3
    capped = plan_workers(
        _study(cohort_count=40_000),
        memory_limit_bytes=default.batch_bytes * 100,
    )
    assert capped.workers == 2


def test_plan_workers_chooses_largest_batch_that_fits_and_exact_limit() -> None:
    study = _study(cohort_count=100)
    fitting = estimate_memory(study, max_units=9).batch_bytes
    plan = plan_workers(study, memory_limit_bytes=fitting)

    assert plan.max_units == 9
    assert plan.worker_bytes == fitting
    assert estimate_memory(study, max_units=plan.max_units).batch_bytes == fitting
    assert estimate_memory(study, max_units=10).batch_bytes > fitting
    exact = plan_workers(study, memory_limit_bytes=plan.worker_bytes)
    assert exact.workers == 1


def test_plan_workers_rejects_a_limit_below_one_cohort() -> None:
    study = _study(cohort_count=10)
    one_cohort = estimate_memory(study, max_units=1).batch_bytes

    with pytest.raises(ValueError, match=f"{one_cohort} bytes.*memory limit"):
        plan_workers(study, memory_limit_bytes=one_cohort - 1)


def test_estimate_does_not_build_a_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    import fbf.core.application.cohort_batches as cohort_batches

    def fail(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("estimate_memory must not build a plan")

    monkeypatch.setattr(cohort_batches, "build_cohort_plan", fail)

    assert isinstance(estimate_memory(_study()), MemoryEstimate)


def test_the_rates_of_a_variable_loan_count() -> None:
    fixed = InvestmentLoan(
        amount=Decimal("0.5"),
        interest_rate=Decimal("0.03"),
        repayment=LoanRepayment.AT_END,
        ltv_enforcement=False,
        ltv_is_failure=False,
    )
    variable = replace(
        fixed,
        interest_rate=None,
        variable_rate=VariableRate(ReferenceRate.FEDERAL_FUNDS, Decimal("0.01")),
    )

    def run_bytes(loan: InvestmentLoan) -> int:
        study = _study()
        config = replace(study.definition.config, loans=(loan,))
        definition = replace(study.definition, config=config)
        return estimate_memory(replace(study, definition=definition)).run_bytes

    assert run_bytes(variable) > run_bytes(fixed)
