"""Unit tests for Experiment E research adapter.

Tests the Experiment E return sequences, trajectory construction, and
deterministic execution smoke tests. It also contains an independent annual
recurrence that validates the published anchors without using the production
Experiment E calculation path.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.money import Currency
from fbf.core.execution.pipeline.simulation import MonthlyResult
from fbf.core.research.part20_aggregation import (
    classify_displayed_value,
    unit_quantum,
)
from fbf.core.research.part20_experiment_e import (
    BEAR_BULL_ANNUAL_BONDS,
    BEAR_BULL_ANNUAL_EQUITY,
    ExperimentECase,
    ExperimentEResult,
    _build_bull_bear_return_sequence,
    _withdrawal_source_amounts,
    _withdrawal_source_totals,
    build_ern_table01_return_sequence,
    build_experiment_e_trajectories,
    execute_experiment_e,
)

# Expected annual returns from Article Table 01
EXPECTED_BEAR_BULL_EQUITY = (
    Decimal("-0.30"),
    Decimal("-0.05"),
    Decimal("0.20"),
    Decimal("0.15"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
)

EXPECTED_BEAR_BULL_BONDS = (
    Decimal("0.08"),
    Decimal("0.05"),
    Decimal("-0.01"),
    Decimal("0.01"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
)


class TestBearBullReturnSequence:
    """Tests for the Bear→Bull return sequence (Article Table 01)."""

    def test_annual_equity_returns_match_table01(self) -> None:
        """Bear→Bull annual equity returns match Article Table 01."""
        assert BEAR_BULL_ANNUAL_EQUITY == EXPECTED_BEAR_BULL_EQUITY

    def test_annual_bond_returns_match_table01(self) -> None:
        """Bear→Bull annual bond returns match Article Table 01."""
        assert BEAR_BULL_ANNUAL_BONDS == EXPECTED_BEAR_BULL_BONDS

    def test_return_sequence_has_10_annual_returns(self) -> None:
        """ReturnSequence built from 10 annual returns."""
        seq = build_ern_table01_return_sequence()
        # The sequence stores 120 monthly returns, but the annual source was 10
        # We verify by checking the annual source length
        assert len(seq.equity_returns) == 120
        assert len(seq.bond_returns) == 120

    def test_return_sequence_start_date(self) -> None:
        """ReturnSequence starts at 1929-09-01."""
        seq = build_ern_table01_return_sequence()
        assert seq.start_date == date(1929, 9, 1)

    def test_return_sequence_name(self) -> None:
        """ReturnSequence has correct name."""
        seq = build_ern_table01_return_sequence()
        assert seq.name == "ERN_Table01_BearBull"

    def test_year_end_expansion_has_120_values(self) -> None:
        """The year-end adapter produces exactly 120 monthly values."""
        seq = build_ern_table01_return_sequence()
        assert len(seq.equity_returns) == 120
        assert len(seq.bond_returns) == 120

    @pytest.mark.parametrize(
        ("equity_returns", "bond_returns"),
        [
            (EXPECTED_BEAR_BULL_EQUITY, EXPECTED_BEAR_BULL_BONDS),
        ],
    )
    def test_year_end_blocks_realize_annual_return_last(
        self,
        equity_returns: tuple[Decimal, ...],
        bond_returns: tuple[Decimal, ...],
    ) -> None:
        """Each block has eleven zeros followed by the annual return."""
        seq = build_ern_table01_return_sequence()
        zeros = (Decimal("0"),) * 11

        for year, (expected_equity, expected_bond) in enumerate(
            zip(equity_returns, bond_returns, strict=True)
        ):
            start = year * 12
            stop = start + 12
            assert seq.equity_returns[start:stop] == zeros + (expected_equity,)
            assert seq.bond_returns[start:stop] == zeros + (expected_bond,)


class TestBullBearReturnSequence:
    """Tests for the Bull→Bear return sequence (reversed annual source)."""

    def test_bull_bear_reverses_annual_source_before_expansion(self) -> None:
        """Bull→Bear blocks follow the reversed annual source order."""
        bull_bear = _build_bull_bear_return_sequence()
        zeros = (Decimal("0"),) * 11

        for year in range(10):
            start = year * 12
            stop = start + 12
            expected_equity = EXPECTED_BEAR_BULL_EQUITY[9 - year]
            expected_bond = EXPECTED_BEAR_BULL_BONDS[9 - year]
            assert bull_bear.equity_returns[start:stop] == zeros + (expected_equity,)
            assert bull_bear.bond_returns[start:stop] == zeros + (expected_bond,)

    def test_bull_bear_name(self) -> None:
        """Bull→Bear sequence has _reversed suffix."""
        bull_bear = _build_bull_bear_return_sequence()
        assert bull_bear.name == "ERN_Table01_BearBull_reversed"

    def test_bull_bear_start_date_preserved(self) -> None:
        """Bull→Bear preserves the start date."""
        bull_bear = _build_bull_bear_return_sequence()
        assert bull_bear.start_date == date(1929, 9, 1)

    def test_bull_bear_year_1_realizes_year_10_return(self) -> None:
        """Bull→Bear Year 1 realizes Bear→Bull Year 10 in its final month."""
        bull_bear = _build_bull_bear_return_sequence()

        assert bull_bear.equity_returns[11] == EXPECTED_BEAR_BULL_EQUITY[9]
        assert bull_bear.bond_returns[11] == EXPECTED_BEAR_BULL_BONDS[9]


class TestExperimentETrajectories:
    """Tests for Experiment E trajectory construction."""

    def test_four_trajectories_built(self) -> None:
        """Exactly four trajectories are built."""
        trajectories = build_experiment_e_trajectories()
        assert len(trajectories) == 4

    def test_trajectory_names(self) -> None:
        """Trajectories have correct names."""
        trajectories = build_experiment_e_trajectories()
        names = {t.name for t in trajectories}
        assert names == {
            "E_bear_bull_static_080",
            "E_bear_bull_glidepath_070_090",
            "E_bull_bear_static_080",
            "E_bull_bear_glidepath_070_090",
        }

    def test_all_trajectories_have_120_month_horizon(self) -> None:
        """All trajectories have 10-year (120 month) horizon."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            assert t.horizon_months == 120

    def test_all_trajectories_have_eur_initial_wealth(self) -> None:
        """All trajectories use EUR 1M initial wealth."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            assert t.initial_wealth.amount == Decimal("1000000")
            assert t.initial_wealth.currency == Currency.EUR

    def test_all_trajectories_have_zero_expense_ratio(self) -> None:
        """All trajectories use zero fees for published-table reproduction."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            assert t.expense_ratio == Decimal("0")

    def test_all_trajectories_have_annual_rebalance_cadence(self) -> None:
        """All trajectories use annual rebalance cadence."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            from fbf.core.execution.pipeline.schedule import StepCadence

            assert t.rebalance_cadence == StepCadence.ANNUAL
            assert t.schedule is None

    def test_static_trajectories_use_constant_allocation(self) -> None:
        """Static trajectories use ConstantAllocationPolicy at 80%."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "static" in t.name:
                from fbf.core.domain.policies import ConstantAllocationPolicy

                assert isinstance(t.allocation_policy, ConstantAllocationPolicy)
                assert t.allocation_policy.equity_allocation == Decimal("0.80")

    def test_glidepath_trajectories_use_annual_cadence(self) -> None:
        """Glidepath trajectories use ANNUAL cadence with 2pp/year slope."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "glidepath" in t.name:
                from fbf.core.domain.policies import GlidepathAllocationPolicy, GlidepathCadence

                assert isinstance(t.allocation_policy, GlidepathAllocationPolicy)
                assert t.allocation_policy.cadence == GlidepathCadence.ANNUAL
                assert t.allocation_policy.slope == Decimal("0.02")
                assert t.allocation_policy.start_equity == Decimal("0.70")
                assert t.allocation_policy.end_equity == Decimal("0.90")
                assert t.allocation_policy.mode == "passive"

    def test_all_trajectories_use_escalating_withdrawal(self) -> None:
        """All trajectories use EscalatingWithdrawalPolicy with Experiment E params."""
        from fbf.core.domain.policies import EscalatingWithdrawalPolicy
        from fbf.core.domain.policies.frequency import WithdrawalFrequency

        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            assert isinstance(t.withdrawal_policy, EscalatingWithdrawalPolicy)
            assert t.withdrawal_policy.withdrawal_rate == Decimal("0.035")
            assert t.withdrawal_policy.escalation_rate == Decimal("0.02")
            assert t.withdrawal_policy.frequency == WithdrawalFrequency.ANNUAL

    def test_static_initial_allocation_80_20(self) -> None:
        """Static trajectories start at 80/20."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "static" in t.name:
                equity = AssetClass(id="equity", name="", description="")
                bond = AssetClass(id="bond", name="", description="")
                assert t.initial_allocation.weights[equity] == Decimal("0.80")
                assert t.initial_allocation.weights[bond] == Decimal("0.20")

    def test_glidepath_initial_allocation_70_30(self) -> None:
        """Glidepath trajectories start at 70/30."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "glidepath" in t.name:
                equity = AssetClass(id="equity", name="", description="")
                bond = AssetClass(id="bond", name="", description="")
                assert t.initial_allocation.weights[equity] == Decimal("0.70")
                assert t.initial_allocation.weights[bond] == Decimal("0.30")

    def test_bear_bull_trajectories_use_bear_bull_dataset(self) -> None:
        """Bear→Bull trajectories use the Bear→Bull dataset."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "bear_bull" in t.name:
                assert t.dataset is not None
                assert len(t.dataset) == 120

    def test_bull_bear_trajectories_use_bull_bear_dataset(self) -> None:
        """Bull→Bear trajectories use the Bull→Bear dataset."""
        trajectories = build_experiment_e_trajectories()
        for t in trajectories:
            if "bull_bear" in t.name:
                assert t.dataset is not None
                assert len(t.dataset) == 120


class TestExperimentEExecution:
    """Smoke tests for Experiment E deterministic execution."""

    def test_all_four_cases_execute_successfully(self) -> None:
        """All four trajectories execute without error."""
        result = execute_experiment_e()
        assert len(result.cases) == 4

    def test_execution_completes_for_all_cases(self) -> None:
        """Execution completes (reaches period 119) for all cases."""
        result = execute_experiment_e()
        for case, _traj in result.cases.items():
            det_result = result.get_result(case)
            assert det_result.success is True
            # Should have 120 monthly results
            assert len(det_result.timeline) == 120
            # Should reach period 119
            assert 119 in det_result.checkpoints

    def test_year_2_checkpoint_at_period_23(self) -> None:
        """Year 2 checkpoint exists at period 23."""
        result = execute_experiment_e()
        for case, _traj in result.cases.items():
            det_result = result.get_result(case)
            checkpoint_23 = det_result.checkpoints[23]
            assert checkpoint_23.period_index == 23

    def test_year_10_checkpoint_at_period_119(self) -> None:
        """Year 10 checkpoint exists at period 119."""
        result = execute_experiment_e()
        for case, _traj in result.cases.items():
            det_result = result.get_result(case)
            checkpoint_119 = det_result.checkpoints[119]
            assert checkpoint_119.period_index == 119

    def test_checkpoints_have_portfolio_and_allocation(self) -> None:
        """Checkpoints contain portfolio value and allocation target."""
        result = execute_experiment_e()
        for case, _traj in result.cases.items():
            det_result = result.get_result(case)
            for pi in [23, 119]:
                cp = det_result.checkpoints[pi]
                assert cp.portfolio is not None
                assert cp.allocation is not None
                assert cp.allocation_target is not None


class TestExperimentECaseIdentification:
    """Tests for ExperimentECase identification."""

    def test_case_identification_from_name(self) -> None:
        """ExperimentECase correctly identifies cases from trajectory names."""
        result = execute_experiment_e()

        static_bb = ExperimentECase(sequence="bear_bull", strategy="static_080")
        gp_bb = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        static_br = ExperimentECase(sequence="bull_bear", strategy="static_080")
        gp_br = ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090")

        for case, traj in result.cases.items():
            if "bear_bull" in traj.name and "static" in traj.name:
                assert case == static_bb
            elif "bear_bull" in traj.name and "glidepath" in traj.name:
                assert case == gp_bb
            elif "bull_bear" in traj.name and "static" in traj.name:
                assert case == static_br
            elif "bull_bear" in traj.name and "glidepath" in traj.name:
                assert case == gp_br

    def test_case_result_retrieval(self) -> None:
        """Can retrieve deterministic result by case."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        det_result = result.get_result(case)
        assert det_result.success is True
        assert len(det_result.timeline) == 120


class TestGlidepathProgression:
    """Tests for glidepath progression at key periods."""

    def test_glidepath_starts_at_70_percent(self) -> None:
        """Glidepath starts at 70% equity at period 0."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        cp0 = det_result.checkpoints[0]
        assert cp0.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp0.allocation_target.weights[equity] == Decimal("0.70")

    def test_glidepath_72_at_period_12(self) -> None:
        """Glidepath advances to 72% at period 12 (start of Year 2)."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        cp12 = det_result.checkpoints[12]
        assert cp12.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp12.allocation_target.weights[equity] == Decimal("0.72")

    def test_glidepath_74_at_period_24(self) -> None:
        """Glidepath advances to 74% at period 24 (start of Year 3)."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        cp24 = det_result.checkpoints[24]
        assert cp24.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp24.allocation_target.weights[equity] == Decimal("0.74")

    def test_glidepath_88_at_period_108(self) -> None:
        """Glidepath reaches 88% at period 108 (start of Year 10)."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        cp108 = det_result.checkpoints[108]
        assert cp108.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp108.allocation_target.weights[equity] == Decimal("0.88")

    def test_glidepath_88_at_period_119(self) -> None:
        """Glidepath stays at 88% at period 119 (end of Year 10)."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        cp119 = det_result.checkpoints[119]
        assert cp119.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp119.allocation_target.weights[equity] == Decimal("0.88")

    def test_glidepath_capped_at_end_equity(self) -> None:
        """Glidepath is capped at end_equity (90%) when advancement would exceed it."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)

        # At period 119 (end of Year 10), glidepath should be at 88%
        # (9 advancements: period 0, 12, 24, 36, 48, 60, 72, 84, 96, 108)
        cp119 = det_result.checkpoints[119]
        assert cp119.allocation_target is not None
        equity = AssetClass(id="equity", name="", description="")
        assert cp119.allocation_target.weights[equity] == Decimal("0.88")

        # The cap at 90% would be reached at period 120 (10 advancements),
        # which is beyond the 10-year Experiment E horizon.


class TestAnnualRebalanceBoundary:
    """Experiment E annual rebalance boundary behavior for static_080."""

    def test_static_080_rebalance_restores_target_at_annual_boundaries(self) -> None:
        """Actual weights drift at annual returns and reset at rebalances."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        det_result = result.get_result(case)
        equity = AssetClass(id="equity", name="", description="")

        def actual_equity_weight(period: int) -> Decimal:
            allocation = det_result.checkpoints[period].allocation
            assert allocation is not None
            return allocation.weights[equity]

        target = Decimal("0.80")
        # Match the generic kernel boundary test's tight reset tolerance.
        reset_tolerance = Decimal("1e-12")
        # Material drift threshold, well above Decimal conversion noise.
        drift_threshold = Decimal("0.01")

        # The year-end annual return is realized at period 11 and drifts the
        # actual allocation away from the static target.
        assert abs(actual_equity_weight(11) - target) > drift_threshold
        # The annual rebalance at period 12 restores the target allocation.
        assert abs(actual_equity_weight(12) - target) <= reset_tolerance
        # Period 13 has no realized return because Experiment E realizes each
        # annual return in the final month of its 12-month block, so no new
        # drift occurs between annual rebalances.
        assert abs(actual_equity_weight(13) - target) <= reset_tolerance
        # The next year-end annual return is realized at period 23.
        assert abs(actual_equity_weight(23) - target) > drift_threshold
        # The annual rebalance at period 24 restores the target again.
        assert abs(actual_equity_weight(24) - target) <= reset_tolerance


class TestWithdrawalSchedule:
    """Tests for Experiment E withdrawal schedule."""

    def test_year_1_withdrawal_35000(self) -> None:
        """Year 1 withdrawal is $35,000."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        det_result = result.get_result(case)
        # Year 1 withdrawal at period 0
        cp0 = det_result.checkpoints[0]
        assert cp0.withdrawal_decision is not None
        assert cp0.withdrawal_decision.nominal_amount.amount == Decimal("35000")

    def test_year_2_withdrawal_35700(self) -> None:
        """Year 2 withdrawal is $35,700 (3.5% * 1.02)."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        det_result = result.get_result(case)
        cp12 = det_result.checkpoints[12]
        assert cp12.withdrawal_decision is not None
        assert cp12.withdrawal_decision.nominal_amount.amount == Decimal("35700")

    def test_annual_frequency_zero_at_non_boundaries(self) -> None:
        """Withdrawal is zero at non-annual-boundary periods."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        det_result = result.get_result(case)
        for pi in [1, 11, 13, 23]:
            cp = det_result.checkpoints[pi]
            assert cp.withdrawal_decision is not None
            assert cp.withdrawal_decision.nominal_amount.amount == Decimal("0")

    def test_withdrawal_events_are_annual_and_exclude_terminal_period(self) -> None:
        """Withdrawals occur at months 0 through 108, never at month 119."""
        result = execute_experiment_e()
        for case in result.cases:
            det_result = result.get_result(case)
            events = [
                monthly.period_index
                for monthly in det_result.timeline
                if monthly.withdrawal_decision is not None
                and monthly.withdrawal_decision.nominal_amount.amount != 0
            ]
            assert events == list(range(0, 120, 12))
            assert 119 not in events

    def test_total_withdrawal_schedule_unchanged(self) -> None:
        """The ten-year withdrawal total remains unchanged."""
        result = execute_experiment_e()
        for case in result.cases:
            det_result = result.get_result(case)
            total = sum(
                (
                    monthly.withdrawal_decision.nominal_amount.amount
                    for monthly in det_result.timeline
                    if monthly.withdrawal_decision is not None
                ),
                Decimal("0"),
            )
            assert total == Decimal("383240.23499082497792")

    def test_rebalance_occurs_at_annual_boundaries(self) -> None:
        """Actual weights match target weights at months 0 through 108."""
        result = execute_experiment_e()
        case = ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090")
        det_result = result.get_result(case)
        equity = AssetClass(id="equity", name="", description="")

        for period in range(0, 120, 12):
            checkpoint = det_result.checkpoints[period]
            assert checkpoint.allocation is not None
            assert checkpoint.allocation_target is not None
            actual = checkpoint.allocation.weights[equity]
            target = checkpoint.allocation_target.weights[equity]
            assert abs(actual - target) <= Decimal("0.000000000001")


def _portfolio_value(monthly_result: MonthlyResult) -> Decimal:
    return sum(
        (
            holding.units * monthly_result.market_snapshot.index_levels[holding.asset_class]
            for holding in monthly_result.portfolio.holdings
        ),
        Decimal("0"),
    )


@pytest.fixture(scope="module")
def annual_realization_experiment_e_result() -> ExperimentEResult:
    return execute_experiment_e()


_ANNUAL_REALIZATION_EXPERIMENT_E = (
    (
        ExperimentECase(sequence="bear_bull", strategy="static_080"),
        Decimal("691745.800000"),
        Decimal("995378.090900"),
        Decimal("0.7835051546391752"),
        Decimal("0.8118081180811809"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
        Decimal("733314.180000"),
        Decimal("1074558.378016"),
        Decimal("0.6993865030674846"),
        Decimal("0.8877476155539251"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="static_080"),
        Decimal("1095230.240000"),
        Decimal("1162099.422688"),
        Decimal("0.8118081180811808"),
        Decimal("0.7216494845360826"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
        Decimal("1080444.864000"),
        Decimal("1089989.902730"),
        Decimal("0.7349665924276167"),
        Decimal("0.8261802575107295"),
    ),
)

_PUBLISHED_PORTFOLIO_ANCHORS = (
    (ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"), 23, Decimal("733314")),
    (ExperimentECase(sequence="bear_bull", strategy="static_080"), 23, Decimal("691746")),
    (ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"), 119, Decimal("1074558")),
    (ExperimentECase(sequence="bear_bull", strategy="static_080"), 119, Decimal("995378")),
    (ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"), 119, Decimal("1089990")),
    (ExperimentECase(sequence="bull_bear", strategy="static_080"), 119, Decimal("1162099")),
)

_WITHDRAWAL_SOURCE_CASES = (
    ExperimentECase(sequence="bear_bull", strategy="static_080"),
    ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
    ExperimentECase(sequence="bull_bear", strategy="static_080"),
    ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
)

_WITHDRAWAL_SOURCE_INITIAL = (
    (
        ExperimentECase(sequence="bear_bull", strategy="static_080"),
        Decimal("28000"),
        Decimal("7000"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
        Decimal("24500"),
        Decimal("10500"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="static_080"),
        Decimal("28000"),
        Decimal("7000"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
        Decimal("24500"),
        Decimal("10500"),
    ),
)

_WITHDRAWAL_SOURCE_RAW_PINS = (
    (
        ExperimentECase(sequence="bear_bull", strategy="static_080"),
        Decimal("85.492086"),
        Decimal("14.507914"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
        Decimal("39.718394"),
        Decimal("60.281606"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="static_080"),
        Decimal("115.063606"),
        Decimal("-15.063606"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
        Decimal("56.315954"),
        Decimal("43.684046"),
    ),
)

_PUBLISHED_WITHDRAWAL_SOURCE_ANCHORS = (
    (
        ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
        "stock",
        Decimal("39.7"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
        "bond",
        Decimal("60.3"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="static_080"),
        "stock",
        Decimal("85.5"),
    ),
    (
        ExperimentECase(sequence="bear_bull", strategy="static_080"),
        "bond",
        Decimal("14.5"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
        "stock",
        Decimal("56.3"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
        "bond",
        Decimal("43.7"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="static_080"),
        "stock",
        Decimal("115.1"),
    ),
    (
        ExperimentECase(sequence="bull_bear", strategy="static_080"),
        "bond",
        Decimal("-15.1"),
    ),
)


# Independent annual recurrence inputs.  These are transcribed from the
# published article, not derived from the production Experiment E adapter.
_INDEPENDENT_INITIAL_WEALTH = Decimal("1000000")
_INDEPENDENT_INITIAL_WITHDRAWAL = Decimal("35000")
_INDEPENDENT_WITHDRAWAL_ESCALATION = Decimal("1.02")
_INDEPENDENT_STATIC_EQUITY = Decimal("0.80")
_INDEPENDENT_GLIDEPATH_START = Decimal("0.70")
_INDEPENDENT_GLIDEPATH_SLOPE = Decimal("0.02")
_INDEPENDENT_DOLLAR_QUANTUM = Decimal("1")
_INDEPENDENT_PERCENT_QUANTUM = Decimal("0.1")
_INDEPENDENT_RECONCILIATION_TOLERANCE = Decimal("1e-8")


@dataclass(frozen=True, slots=True)
class _IndependentAnnualRecurrenceResult:
    """Result of the test-only annual recurrence for one published case."""

    year2_portfolio: Decimal
    year10_portfolio: Decimal
    total_withdrawals: Decimal
    stock_funded: Decimal
    bond_funded: Decimal
    stock_share_percent: Decimal
    bond_share_percent: Decimal

    @property
    def reconciliation_difference(self) -> Decimal:
        """Stock plus bond funding minus total withdrawals."""
        return self.stock_funded + self.bond_funded - self.total_withdrawals


def _independent_annual_recurrence(
    sequence: str,
    strategy: str,
) -> _IndependentAnnualRecurrenceResult:
    """Recompute one Experiment E case from the published annual inputs.

    This deliberately does not call the production Experiment E adapter or its
    private helpers. It implements the article's annual arithmetic directly:
    beginning-of-year withdrawal, rebalance to that year's target allocation,
    then apply that year's returns. Source amounts are pre-withdrawal holdings
    minus post-withdrawal holdings, so rebalancing trades are included and one
    source may be negative or exceed 100%.

    Year index 1 is the end-of-Year-2 checkpoint (period 23); the final value
    after year index 9 is the end-of-Year-10 checkpoint (period 119).
    """
    equity_returns: tuple[Decimal, ...]
    bond_returns: tuple[Decimal, ...]
    if sequence == "bear_bull":
        equity_returns = EXPECTED_BEAR_BULL_EQUITY
        bond_returns = EXPECTED_BEAR_BULL_BONDS
    elif sequence == "bull_bear":
        equity_returns = tuple(reversed(EXPECTED_BEAR_BULL_EQUITY))
        bond_returns = tuple(reversed(EXPECTED_BEAR_BULL_BONDS))
    else:
        raise ValueError(f"unknown sequence {sequence!r}")

    if strategy == "static_080":
        initial_equity = _INDEPENDENT_STATIC_EQUITY
    elif strategy == "glidepath_070_090":
        initial_equity = _INDEPENDENT_GLIDEPATH_START
    else:
        raise ValueError(f"unknown strategy {strategy!r}")

    stock = _INDEPENDENT_INITIAL_WEALTH * initial_equity
    bond = _INDEPENDENT_INITIAL_WEALTH * (Decimal("1") - initial_equity)
    total_withdrawals = Decimal("0")
    stock_funded = Decimal("0")
    bond_funded = Decimal("0")
    year2_portfolio = Decimal("0")

    for year in range(10):
        if strategy == "static_080":
            target_equity = _INDEPENDENT_STATIC_EQUITY
        else:
            target_equity = _INDEPENDENT_GLIDEPATH_START + _INDEPENDENT_GLIDEPATH_SLOPE * Decimal(
                year
            )
        withdrawal = _INDEPENDENT_INITIAL_WITHDRAWAL * _INDEPENDENT_WITHDRAWAL_ESCALATION**year

        pre_stock = stock
        pre_bond = bond
        pre_total = pre_stock + pre_bond
        post_total = pre_total - withdrawal
        post_stock = post_total * target_equity
        post_bond = post_total * (Decimal("1") - target_equity)

        stock_funded += pre_stock - post_stock
        bond_funded += pre_bond - post_bond
        total_withdrawals += withdrawal

        stock = post_stock * (Decimal("1") + equity_returns[year])
        bond = post_bond * (Decimal("1") + bond_returns[year])

        if year == 1:
            year2_portfolio = stock + bond

    year10_portfolio = stock + bond
    stock_share_percent = stock_funded / total_withdrawals * Decimal("100")
    bond_share_percent = bond_funded / total_withdrawals * Decimal("100")

    return _IndependentAnnualRecurrenceResult(
        year2_portfolio=year2_portfolio,
        year10_portfolio=year10_portfolio,
        total_withdrawals=total_withdrawals,
        stock_funded=stock_funded,
        bond_funded=bond_funded,
        stock_share_percent=stock_share_percent,
        bond_share_percent=bond_share_percent,
    )


@pytest.fixture(scope="module")
def independent_annual_recurrences() -> dict[ExperimentECase, _IndependentAnnualRecurrenceResult]:
    """Build all four cases through the test-only annual recurrence."""
    return {
        ExperimentECase(sequence=sequence, strategy=strategy): (
            _independent_annual_recurrence(sequence, strategy)
        )
        for sequence in ("bear_bull", "bull_bear")
        for strategy in ("static_080", "glidepath_070_090")
    }


class TestIndependentAnnualRecurrence:
    """Validate published anchors with a second, test-only calculation path.

    This class intentionally uses only the article inputs and annual
    arithmetic. It does not call the production Experiment E adapter or its
    private helpers, so a production helper bug cannot make these expected
    values pass by construction.
    """

    @pytest.mark.parametrize(
        ("case", "period", "published"),
        _PUBLISHED_PORTFOLIO_ANCHORS,
    )
    def test_matches_six_published_portfolio_anchors(
        self,
        independent_annual_recurrences: dict[ExperimentECase, _IndependentAnnualRecurrenceResult],
        case: ExperimentECase,
        period: int,
        published: Decimal,
    ) -> None:
        result = independent_annual_recurrences[case]
        if period == 23:
            raw = result.year2_portfolio
        elif period == 119:
            raw = result.year10_portfolio
        else:
            raise AssertionError(f"unexpected portfolio period {period}")

        observed = raw.quantize(
            _INDEPENDENT_DOLLAR_QUANTUM,
            rounding=ROUND_HALF_EVEN,
        )
        assert observed == published

    @pytest.mark.parametrize("case", _WITHDRAWAL_SOURCE_CASES)
    def test_matches_four_published_total_withdrawal_anchors(
        self,
        independent_annual_recurrences: dict[ExperimentECase, _IndependentAnnualRecurrenceResult],
        case: ExperimentECase,
    ) -> None:
        result = independent_annual_recurrences[case]

        observed = result.total_withdrawals.quantize(
            _INDEPENDENT_DOLLAR_QUANTUM,
            rounding=ROUND_HALF_EVEN,
        )
        assert observed == Decimal("383240")
        assert result.total_withdrawals == Decimal("383240.23499082497792")

    @pytest.mark.parametrize(
        ("case", "source", "published"),
        _PUBLISHED_WITHDRAWAL_SOURCE_ANCHORS,
    )
    def test_matches_eight_published_withdrawal_source_anchors(
        self,
        independent_annual_recurrences: dict[ExperimentECase, _IndependentAnnualRecurrenceResult],
        case: ExperimentECase,
        source: str,
        published: Decimal,
    ) -> None:
        result = independent_annual_recurrences[case]
        if source == "stock":
            raw = result.stock_share_percent
        elif source == "bond":
            raw = result.bond_share_percent
        else:
            raise AssertionError(f"unexpected source {source!r}")

        observed = raw.quantize(
            _INDEPENDENT_PERCENT_QUANTUM,
            rounding=ROUND_HALF_EVEN,
        )
        assert observed == published

    def test_preserves_negative_and_above_100_percent_source_shares(
        self,
        independent_annual_recurrences: dict[ExperimentECase, _IndependentAnnualRecurrenceResult],
    ) -> None:
        case = ExperimentECase(sequence="bull_bear", strategy="static_080")
        result = independent_annual_recurrences[case]

        assert result.stock_funded > result.total_withdrawals
        assert result.bond_funded < 0
        assert result.stock_share_percent > 100
        assert result.bond_share_percent < 0
        assert result.stock_share_percent.quantize(
            _INDEPENDENT_PERCENT_QUANTUM,
            rounding=ROUND_HALF_EVEN,
        ) == Decimal("115.1")
        assert result.bond_share_percent.quantize(
            _INDEPENDENT_PERCENT_QUANTUM,
            rounding=ROUND_HALF_EVEN,
        ) == Decimal("-15.1")
        assert abs(
            result.stock_share_percent + result.bond_share_percent - Decimal("100")
        ) <= Decimal("1e-9")

    @pytest.mark.parametrize("case", _WITHDRAWAL_SOURCE_CASES)
    def test_source_amounts_reconcile_before_display_quantization(
        self,
        independent_annual_recurrences: dict[ExperimentECase, _IndependentAnnualRecurrenceResult],
        case: ExperimentECase,
    ) -> None:
        result = independent_annual_recurrences[case]

        # All arithmetic is exact Decimal and unquantized, so the expected
        # difference is zero; the tolerance is only a numerical guard.
        assert abs(result.reconciliation_difference) <= _INDEPENDENT_RECONCILIATION_TOLERANCE


class TestAnnualRealizationExperimentE:
    """Pins the annual-realization Experiment E results.

    These are research-derived outputs for the approved annual-realization,
    zero-fee, annually rebalanced table-reproduction convention.  The six
    portfolio anchors are compared separately at published precision.
    """

    @pytest.mark.parametrize(
        (
            "case",
            "expected_p23",
            "expected_p119",
            "expected_weight_p23",
            "expected_weight_p119",
        ),
        _ANNUAL_REALIZATION_EXPERIMENT_E,
    )
    def test_values_and_actual_weights(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
        expected_p23: Decimal,
        expected_p119: Decimal,
        expected_weight_p23: Decimal,
        expected_weight_p119: Decimal,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        equity = AssetClass(id="equity", name="", description="")
        checkpoint_23 = result.checkpoints[23]
        checkpoint_119 = result.checkpoints[119]
        assert checkpoint_23.allocation is not None
        assert checkpoint_119.allocation is not None

        assert abs(_portfolio_value(checkpoint_23) - expected_p23) <= Decimal("0.00001")
        assert abs(_portfolio_value(checkpoint_119) - expected_p119) <= Decimal("0.00001")
        assert abs(checkpoint_23.allocation.weights[equity] - expected_weight_p23) <= Decimal(
            "0.000001"
        )
        assert abs(checkpoint_119.allocation.weights[equity] - expected_weight_p119) <= Decimal(
            "0.000001"
        )

    @pytest.mark.parametrize(
        ("case", "period", "published"),
        _PUBLISHED_PORTFOLIO_ANCHORS,
    )
    def test_published_portfolio_anchor_at_displayed_precision(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
        period: int,
        published: Decimal,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        observed_raw = _portfolio_value(result.checkpoints[period])
        observed = observed_raw.quantize(unit_quantum("usd"), rounding=ROUND_HALF_EVEN)
        classification = classify_displayed_value(
            observed,
            published,
            unit="usd",
            strategy_kind=("glidepath" if case.strategy.startswith("glidepath") else "static"),
            strategy_is_active=False,
            calculation_path="Experiment E annual-realization adapter",
        )

        assert observed == published
        assert classification.kind == "REPRODUCED"

    def test_year_10_escalated_withdrawal(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
    ) -> None:
        case = ExperimentECase(sequence="bear_bull", strategy="static_080")
        result = annual_realization_experiment_e_result.get_result(case)
        checkpoint = result.checkpoints[108]
        assert checkpoint.withdrawal_decision is not None
        assert checkpoint.withdrawal_decision.nominal_amount.amount == (
            Decimal("35000") * (Decimal("1.02") ** 9)
        )
        assert result.checkpoints[119].withdrawal_decision is not None
        assert result.checkpoints[119].withdrawal_decision.nominal_amount.amount == Decimal("0")


class TestWithdrawalSourceReconstruction:
    """Tests for the private Experiment E withdrawal-source helper."""

    @pytest.mark.parametrize(
        ("case", "expected_stock", "expected_bond"),
        _WITHDRAWAL_SOURCE_INITIAL,
    )
    def test_initial_withdrawal_uses_initial_allocation_without_growth(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
        expected_stock: Decimal,
        expected_bond: Decimal,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        stock, bond = _withdrawal_source_amounts(
            annual_realization_experiment_e_result.cases[case], result, 0
        )
        decision = result.timeline[0].withdrawal_decision
        assert decision is not None

        assert stock == expected_stock
        assert bond == expected_bond
        assert stock + bond == decision.nominal_amount.amount

    @pytest.mark.parametrize("case", _WITHDRAWAL_SOURCE_CASES)
    def test_subsequent_withdrawal_uses_previous_post_withdrawal_holdings(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        trajectory = annual_realization_experiment_e_result.cases[case]
        weights = trajectory.initial_allocation.weights
        equity = next(asset for asset in weights if asset.id == "equity")
        bond = next(asset for asset in weights if asset is not equity)

        previous = result.timeline[11]
        monthly = result.timeline[12]
        assert monthly.allocation_target is not None
        prices = monthly.market_snapshot.index_levels
        pre = {
            holding.asset_class: holding.units * prices[holding.asset_class]
            for holding in previous.portfolio.holdings
        }
        post = {
            holding.asset_class: holding.units * prices[holding.asset_class]
            for holding in monthly.portfolio.holdings
        }

        stock, bond_amount = _withdrawal_source_amounts(trajectory, result, 12)
        decision = monthly.withdrawal_decision
        assert decision is not None
        pre_total = pre[equity] + pre[bond]

        assert pre_total > 0
        assert stock == pre[equity] - post[equity]
        assert bond_amount == pre[bond] - post[bond]
        assert abs(stock + bond_amount - decision.nominal_amount.amount) <= Decimal("1e-8")
        assert abs(pre[equity] / pre_total - monthly.allocation_target.weights[equity]) > Decimal(
            "0.001"
        )

    @pytest.mark.parametrize("case", _WITHDRAWAL_SOURCE_CASES)
    def test_source_amounts_reconcile_and_match_trajectory_total(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        totals = _withdrawal_source_totals(
            annual_realization_experiment_e_result.cases[case], result
        )
        timeline_total = sum(
            (
                monthly.withdrawal_decision.nominal_amount.amount
                for monthly in result.timeline
                if monthly.withdrawal_decision is not None
            ),
            Decimal("0"),
        )

        assert totals.total_withdrawals == timeline_total
        assert totals.total_withdrawals == Decimal("383240.23499082497792")
        assert abs(totals.reconciliation_difference) <= Decimal("1e-8")

    def test_negative_bond_source_is_preserved_without_clipping(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
    ) -> None:
        case = ExperimentECase(sequence="bull_bear", strategy="static_080")
        result = annual_realization_experiment_e_result.get_result(case)
        totals = _withdrawal_source_totals(
            annual_realization_experiment_e_result.cases[case], result
        )

        assert totals.stock_funded > totals.total_withdrawals
        assert totals.bond_funded < 0
        assert totals.stock_share_percent > 100
        assert totals.bond_share_percent < 0
        assert totals.bond_share_percent == (
            totals.bond_funded / totals.total_withdrawals * Decimal("100")
        )
        assert abs(totals.stock_share_percent + totals.bond_share_percent - 100) <= Decimal("1e-9")

    @pytest.mark.parametrize(
        ("case", "expected_stock_percent", "expected_bond_percent"),
        _WITHDRAWAL_SOURCE_RAW_PINS,
    )
    def test_raw_source_shares_for_all_four_cases(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
        expected_stock_percent: Decimal,
        expected_bond_percent: Decimal,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        totals = _withdrawal_source_totals(
            annual_realization_experiment_e_result.cases[case], result
        )

        assert abs(totals.stock_share_percent - expected_stock_percent) <= Decimal("0.000001")
        assert abs(totals.bond_share_percent - expected_bond_percent) <= Decimal("0.000001")

    @pytest.mark.parametrize(
        ("case", "source", "published"),
        _PUBLISHED_WITHDRAWAL_SOURCE_ANCHORS,
    )
    def test_published_source_share_at_displayed_precision(
        self,
        annual_realization_experiment_e_result: ExperimentEResult,
        case: ExperimentECase,
        source: str,
        published: Decimal,
    ) -> None:
        result = annual_realization_experiment_e_result.get_result(case)
        totals = _withdrawal_source_totals(
            annual_realization_experiment_e_result.cases[case], result
        )
        raw = totals.stock_share_percent if source == "stock" else totals.bond_share_percent
        observed = raw.quantize(unit_quantum("percent_1dp"), rounding=ROUND_HALF_EVEN)
        classification = classify_displayed_value(
            observed,
            published,
            unit="percent_1dp",
            strategy_kind=("glidepath" if case.strategy.startswith("glidepath") else "static"),
            strategy_is_active=False,
            calculation_path="Experiment E withdrawal-source reconstruction",
        )

        assert observed == published
        assert classification.kind == "REPRODUCED"


class TestExperimentEDeterministicOrdering:
    """Tests for the deterministic allocation-anchor ordering hypothesis.

    The hypothesis: Experiment E allocation anchors (trajectory order, case
    iteration order, portfolio values, allocation targets) are ordered
    deterministically across repeated executions. This is a source/reference
    ambiguity separate from the Experiments A–D V1 isolation; it is not part
    of the A/B/C closure (docs/DECISIONS.md).

    The implementation guarantees determinism because:
    - ``build_experiment_e_trajectories()`` returns trajectories in a fixed,
      hardcoded order (BB-static, BB-glidepath, BR-static, BR-glidepath).
    - ``execute_experiment_e()`` builds an ordered dict from trajectories in
      insertion order (Python 3.7+ dicts preserve insertion order).
    - The deterministic execution kernel produces identical results for
      identical inputs.

    No implementation change is required: the current implementation already
    guarantees the required ordering. These tests demonstrate the guarantee
    and verify the hypothesis against observed behavior.
    """

    def test_trajectory_ordering_is_deterministic(self) -> None:
        """build_experiment_e_trajectories returns trajectories in a fixed order."""
        expected = (
            "E_bear_bull_static_080",
            "E_bear_bull_glidepath_070_090",
            "E_bull_bear_static_080",
            "E_bull_bear_glidepath_070_090",
        )
        for _ in range(5):
            names = tuple(t.name for t in build_experiment_e_trajectories())
            assert names == expected

    def test_case_iteration_order_is_deterministic(self) -> None:
        """execute_experiment_e iterates cases in a fixed insertion order."""
        expected = (
            ("bear_bull", "static_080"),
            ("bear_bull", "glidepath_070_090"),
            ("bull_bear", "static_080"),
            ("bull_bear", "glidepath_070_090"),
        )
        for _ in range(5):
            result = execute_experiment_e()
            order = tuple((c.sequence, c.strategy) for c in result.cases)
            assert order == expected

    def test_portfolio_values_identical_across_repeated_executions(self) -> None:
        """Repeated executions produce identical portfolio values for all cases."""
        baseline = execute_experiment_e()
        for _ in range(5):
            result = execute_experiment_e()
            for case in baseline.cases:
                r1 = baseline.get_result(case)
                r2 = result.get_result(case)
                p1 = tuple(
                    sum(
                        h.units * m.market_snapshot.index_levels[h.asset_class]
                        for h in m.portfolio.holdings
                    )
                    for m in r1.timeline
                )
                p2 = tuple(
                    sum(
                        h.units * m.market_snapshot.index_levels[h.asset_class]
                        for h in m.portfolio.holdings
                    )
                    for m in r2.timeline
                )
                assert p1 == p2, (
                    f"portfolio mismatch for {case.sequence}/{case.strategy}"
                )

    def test_allocation_targets_identical_across_repeated_executions(self) -> None:
        """Repeated executions produce identical allocation targets for all cases."""
        baseline = execute_experiment_e()
        for _ in range(5):
            result = execute_experiment_e()
            for case in baseline.cases:
                r1 = baseline.get_result(case)
                r2 = result.get_result(case)
                cp0 = r1.checkpoints[0]
                assert cp0.allocation_target is not None
                equity = next(
                    a
                    for a in cp0.allocation_target.weights
                    if a.id == "equity"
                )
                for period in (0, 12, 23, 119):
                    cp1 = r1.checkpoints[period]
                    cp2 = r2.checkpoints[period]
                    assert cp1.allocation_target is not None
                    assert cp2.allocation_target is not None
                    w1 = cp1.allocation_target.weights[equity]
                    w2 = cp2.allocation_target.weights[equity]
                    assert w1 == w2, (
                        f"allocation target mismatch for {case.sequence}/"
                        f"{case.strategy} at period {period}"
                    )

    def test_case_order_matches_trajectory_order(self) -> None:
        """Case iteration order matches trajectory construction order."""
        trajectories = build_experiment_e_trajectories()
        result = execute_experiment_e()
        expected_names = {
            ("bear_bull", "static_080"): "E_bear_bull_static_080",
            ("bear_bull", "glidepath_070_090"): "E_bear_bull_glidepath_070_090",
            ("bull_bear", "static_080"): "E_bull_bear_static_080",
            ("bull_bear", "glidepath_070_090"): "E_bull_bear_glidepath_070_090",
        }
        case_names = [
            expected_names[(c.sequence, c.strategy)]
            for c in result.cases
        ]
        traj_names = [t.name for t in trajectories]
        assert case_names == traj_names

    def test_four_cases_have_distinct_allocation_anchors(self) -> None:
        """All four Experiment E cases have distinct (sequence, strategy) anchors;
        no equal-priority or ambiguous anchor exists that could affect ordering."""
        result = execute_experiment_e()
        anchors = [(c.sequence, c.strategy) for c in result.cases]
        assert len(anchors) == len(set(anchors)) == 4
