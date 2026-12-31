"""Buy-and-hold unit tracking, executor timing, and routing tests."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import (
    AllocationPolicy,
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    WithdrawalFrequency,
    WithdrawalPolicy,
)
from fbf.core.execution import (
    ExecutionOptions,
    _select_numba_executor,
    execute_study_plan,
)
from fbf.core.execution.errors import UnsupportedConfigurationError
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import NoOpProfiler
from fbf.core.execution.strategies.numba_executor import (
    NumbaSimulationExecutor,
    _is_buy_and_hold_eligible,
)
from fbf.core.study.builder import BuiltStudy, build_initial_portfolio
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan
from tests.support.spending_kernel import simulate_spending
from tests.unit.strategies.test_annual_fixed_real import (
    _make_dataset as _varying_dataset,
    _oracle as _annual_oracle,
)

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")

_WEALTH = Decimal(1000000)


def _bh_dataset(
    n_snapshots: int,
    eq_growth: str = "1.006",
    bd_growth: str = "1.002",
) -> Dataset:
    """Market with a constant monthly equity/bond growth ratio."""
    pe = pb = Decimal(100)
    snaps = []
    d = date(1900, 1, 1)
    for _ in range(n_snapshots):
        snaps.append(
            MarketSnapshot(
                date=d,
                index_levels={_EQ: pe, _BD: pb},
                inflation=Decimal(0),
                inflation_cumulative=Decimal(0),
                is_ath=True,
                is_underwater=False,
                running_ath=Decimal(100),
            )
        )
        pe *= Decimal(eq_growth)
        pb *= Decimal(bd_growth)
        d = date(d.year + (d.month // 12), d.month % 12 + 1, 1)
    return Dataset(snapshots=tuple(snaps), frequency="monthly")


def _flat_dataset(n_snapshots: int) -> Dataset:
    return _bh_dataset(n_snapshots, eq_growth="1", bd_growth="1")


def _clone_dataset(dataset: Dataset) -> Dataset:
    snapshots = tuple(
        MarketSnapshot(
            date=snap.date,
            index_levels=dict(snap.index_levels),
            inflation=snap.inflation,
            inflation_cumulative=snap.inflation_cumulative,
            is_ath=snap.is_ath,
            is_underwater=snap.is_underwater,
            running_ath=snap.running_ath,
        )
        for snap in dataset.snapshots
    )
    return Dataset(snapshots=snapshots, frequency=dataset.frequency)


def _make_context(
    dataset: Dataset,
    horizon: int,
    w: str = "0.6",
    rate: str = "0.04",
    wealth: Decimal = _WEALTH,
    fvt: Decimal | None = None,
    fee: Decimal | None = None,
    portfolio: Portfolio | None = None,
    *,
    allocation_policy: AllocationPolicy | None = None,
    withdrawal_policy: WithdrawalPolicy | None = None,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    withdrawal_base: Decimal | None = None,
) -> SimulationContext:
    start = dataset[0].date
    if portfolio is None:
        portfolio = build_initial_portfolio(Money(_WEALTH, Currency.EUR), dataset)
    if allocation_policy is None:
        allocation_policy = BuyAndHoldAllocationPolicy(Decimal(w))
    if withdrawal_policy is None:
        withdrawal_policy = FixedRealWithdrawalPolicy(
            withdrawal_rate=Decimal(rate), frequency=frequency
        )
    return SimulationContext(
        experiment_name="test",
        cohort=f"c-{horizon}",
        start_date=start,
        horizon_months=horizon,
        initial_wealth=Money(wealth, Currency.EUR),
        initial_portfolio=portfolio,
        dataset=dataset.slice(start, horizon),
        allocation_policy=allocation_policy,
        withdrawal_policy=withdrawal_policy,
        final_value_target=fvt,
        withdrawal_base=(
            None if withdrawal_base is None else Money(withdrawal_base, Currency.EUR)
        ),
        expense_ratio=fee,
    )


def _run_results(
    contexts: list[SimulationContext], *, materialize: bool = True
) -> list[SimulationResult]:
    executor = NumbaSimulationExecutor(materialize_timeline=materialize)
    definition = EngineExperimentDefinition(
        name="test", description="test", simulation_contexts=tuple(contexts)
    )
    return list(executor.execute(definition).simulation_results)


def _bh_returns(
    dataset: Dataset, periods: int
) -> tuple[list[Decimal], list[Decimal]]:
    snaps = dataset.snapshots
    eq = [
        snaps[m + 1].index_levels[_EQ] / snaps[m].index_levels[_EQ]
        for m in range(periods)
    ]
    bd = [
        snaps[m + 1].index_levels[_BD] / snaps[m].index_levels[_BD]
        for m in range(periods)
    ]
    return eq, bd


def _bh_fixed_real_recurrence(
    eq_returns: list[Decimal],
    bd_returns: list[Decimal],
    initial_value: Decimal,
    w0: Decimal,
    withdrawal_rate: Decimal,
    *,
    fee_annual: Decimal = Decimal(0),
    withdrawal_interval: int = 1,
) -> tuple[Decimal, bool, int | None, Decimal]:
    """Independent Decimal weight recurrence for fixed-real withdrawals.

    Returns ``(final_value, success, fail_period, final_weight)`` where
    ``fail_period`` is zero-based, matching the scalar kernel result.
    """
    value = initial_value
    weight = w0
    one = Decimal(1)
    withdrawal = (
        initial_value * withdrawal_rate
        if withdrawal_interval == 12
        else initial_value * withdrawal_rate / Decimal(12)
    )
    fee_monthly = fee_annual / Decimal(12)
    for m in range(len(eq_returns)):
        due = withdrawal if m % withdrawal_interval == 0 else Decimal(0)
        if due > value:
            return Decimal(0), False, m, weight
        value -= due
        ge = eq_returns[m]
        gb = bd_returns[m]
        blended = weight * ge + (one - weight) * gb
        if blended != 0:
            weight = weight * ge / blended
        value *= blended - fee_monthly
    return value, True, None, weight


@dataclass(frozen=True)
class _OracleResult:
    success: bool
    failure_month: int | None
    final_value: Decimal
    months_simulated: int
    values: tuple[Decimal, ...]
    withdrawals: tuple[Decimal, ...]
    weights: tuple[Decimal, ...] | None = None


def _initial_value(context: SimulationContext) -> Decimal:
    snapshot = context.dataset[0]
    return sum(
        (
            holding.units * snapshot.index_levels[holding.asset_class]
            for holding in context.initial_portfolio.holdings
        ),
        Decimal(0),
    )


def _bh_oracle(context: SimulationContext) -> _OracleResult:
    """Independent Decimal unit-tracking oracle for buy-and-hold."""
    allocation = context.allocation_policy
    assert isinstance(allocation, BuyAndHoldAllocationPolicy)
    withdrawal_policy = context.withdrawal_policy
    horizon = context.horizon_months
    periods = horizon - 1
    snapshots = context.dataset.snapshots

    initial = _initial_value(context)
    initial_weight = allocation.equity_allocation
    equity_units = (
        initial * initial_weight / snapshots[0].index_levels[_EQ]
    )
    bond_units = (
        initial * (Decimal(1) - initial_weight)
        / snapshots[0].index_levels[_BD]
    )
    fee_monthly = (context.expense_ratio or Decimal(0)) / Decimal(12)

    if isinstance(withdrawal_policy, FixedRealWithdrawalPolicy):
        base = (
            context.withdrawal_base.amount
            if context.withdrawal_base is not None
            else context.initial_wealth.amount
        )
        interval = (
            12 if withdrawal_policy.frequency is WithdrawalFrequency.ANNUAL else 1
        )
        fixed_due = (
            base * withdrawal_policy.withdrawal_rate
            if interval == 12
            else base * withdrawal_policy.withdrawal_rate / Decimal(12)
        )
        monthly_rate: Decimal | None = None
    elif isinstance(withdrawal_policy, ConstantWithdrawalPolicy):
        assert withdrawal_policy.frequency is WithdrawalFrequency.MONTHLY
        interval = 1
        fixed_due = Decimal(0)
        monthly_rate = withdrawal_policy.withdrawal_rate / Decimal(12)
    else:
        raise AssertionError(f"unsupported withdrawal policy: {withdrawal_policy!r}")

    values = [initial]
    withdrawals = [Decimal(0)]
    weights = [initial_weight]
    for m in range(periods):
        equity_value = equity_units * snapshots[m].index_levels[_EQ]
        bond_value = bond_units * snapshots[m].index_levels[_BD]
        value = equity_value + bond_value
        if monthly_rate is not None:
            due = value * monthly_rate
        else:
            due = fixed_due if m % interval == 0 else Decimal(0)
        if due > value:
            failure_month = m + 1
            return _OracleResult(
                success=False,
                failure_month=failure_month,
                final_value=Decimal(0),
                months_simulated=failure_month,
                values=tuple(values),
                withdrawals=tuple(withdrawals),
                weights=tuple(weights),
            )
        remaining = value - due
        if due > 0 and value != 0:
            sale_factor = remaining / value
            equity_units *= sale_factor
            bond_units *= sale_factor
        gross = (
            equity_units * snapshots[m + 1].index_levels[_EQ]
            + bond_units * snapshots[m + 1].index_levels[_BD]
        )
        fee_amount = remaining * fee_monthly
        net = gross - fee_amount
        if gross != 0:
            fee_factor = net / gross
            equity_units *= fee_factor
            bond_units *= fee_factor
        total = (
            equity_units * snapshots[m + 1].index_levels[_EQ]
            + bond_units * snapshots[m + 1].index_levels[_BD]
        )
        values.append(total)
        withdrawals.append(due)
        weights.append(
            equity_units * snapshots[m + 1].index_levels[_EQ] / total
            if total != 0
            else Decimal(0)
        )
    return _OracleResult(
        success=True,
        failure_month=None,
        final_value=values[-1],
        months_simulated=horizon,
        values=tuple(values),
        withdrawals=tuple(withdrawals),
        weights=tuple(weights),
    )


def _constant_nominal_oracle(context: SimulationContext) -> _OracleResult:
    allocation = context.allocation_policy
    withdrawal = context.withdrawal_policy
    assert isinstance(allocation, ConstantAllocationPolicy)
    assert isinstance(withdrawal, ConstantWithdrawalPolicy)
    equity_weight = allocation.equity_allocation
    assert equity_weight is not None
    bond_weight = Decimal(1) - equity_weight
    rate_monthly = withdrawal.withdrawal_rate / Decimal(12)
    fee_monthly = (context.expense_ratio or Decimal(0)) / Decimal(12)
    snapshots = context.dataset.snapshots
    horizon = context.horizon_months
    value = _initial_value(context)
    values = [value]
    withdrawals = [Decimal(0)]
    weights = [equity_weight]
    for m in range(horizon - 1):
        due = value * rate_monthly
        if due > value:
            failure_month = m + 1
            return _OracleResult(
                success=False,
                failure_month=failure_month,
                final_value=Decimal(0),
                months_simulated=failure_month,
                values=tuple(values),
                withdrawals=tuple(withdrawals),
                weights=tuple(weights),
            )
        equity_growth = (
            snapshots[m + 1].index_levels[_EQ]
            / snapshots[m].index_levels[_EQ]
        )
        bond_growth = (
            snapshots[m + 1].index_levels[_BD]
            / snapshots[m].index_levels[_BD]
        )
        blended = (
            equity_weight * equity_growth + bond_weight * bond_growth
        )
        value = (value - due) * (blended - fee_monthly)
        values.append(value)
        withdrawals.append(due)
        weights.append(equity_weight)
    return _OracleResult(
        success=True,
        failure_month=None,
        final_value=values[-1],
        months_simulated=horizon,
        values=tuple(values),
        withdrawals=tuple(withdrawals),
        weights=tuple(weights),
    )


def _assert_decimal_close(actual: Decimal, expected: Decimal) -> None:
    tolerance = max(abs(expected), Decimal(1)) * Decimal("1e-9")
    assert abs(actual - expected) <= tolerance, (actual, expected)


def _assert_float_close(actual: float, expected: float) -> None:
    assert actual == pytest.approx(expected, rel=1e-9, abs=1e-12), (actual, expected)


def _monthly_value(monthly: Any) -> Decimal:
    return sum(
        (
            holding.units
            * monthly.market_snapshot.index_levels[holding.asset_class]
            for holding in monthly.portfolio.holdings
        ),
        Decimal(0),
    )


def _assert_matches_value_oracle(
    result: SimulationResult, expected: _OracleResult
) -> None:
    statistics = result.statistics
    assert statistics.success is expected.success
    assert statistics.failure_month == expected.failure_month
    assert statistics.failure_state == (
        None if expected.failure_month is None else "depleted"
    )
    assert statistics.months_simulated == expected.months_simulated
    _assert_decimal_close(statistics.final_wealth.amount, expected.final_value)
    timeline = result.timeline.monthly_results
    assert len(timeline) == expected.months_simulated
    for m, monthly in enumerate(timeline):
        _assert_decimal_close(_monthly_value(monthly), expected.values[m])
        decision = monthly.withdrawal_decision
        assert decision is not None
        _assert_decimal_close(
            decision.nominal_amount.amount, expected.withdrawals[m]
        )
        if expected.weights is not None and expected.values[m] != 0:
            assert monthly.allocation is not None
            _assert_decimal_close(
                monthly.allocation.weights[_EQ], expected.weights[m]
            )


def _assert_results_equivalent(
    buy_and_hold: SimulationResult, constant: SimulationResult
) -> None:
    assert buy_and_hold.statistics.success is constant.statistics.success
    assert buy_and_hold.statistics.failure_month == constant.statistics.failure_month
    assert buy_and_hold.statistics.failure_state == constant.statistics.failure_state
    assert (
        buy_and_hold.statistics.months_simulated
        == constant.statistics.months_simulated
    )
    _assert_decimal_close(
        buy_and_hold.statistics.final_wealth.amount,
        constant.statistics.final_wealth.amount,
    )
    buy_dd = buy_and_hold.statistics.max_drawdown
    constant_dd = constant.statistics.max_drawdown
    if buy_dd is None or constant_dd is None:
        assert buy_dd is constant_dd
    else:
        _assert_float_close(buy_dd, constant_dd)
    buy_months = buy_and_hold.timeline.monthly_results
    constant_months = constant.timeline.monthly_results
    assert len(buy_months) == len(constant_months)
    for buy_month, constant_month in zip(
        buy_months, constant_months, strict=True
    ):
        _assert_decimal_close(
            _monthly_value(buy_month), _monthly_value(constant_month)
        )
        assert buy_month.withdrawal_decision is not None
        assert constant_month.withdrawal_decision is not None
        _assert_decimal_close(
            buy_month.withdrawal_decision.nominal_amount.amount,
            constant_month.withdrawal_decision.nominal_amount.amount,
        )
        if buy_month.drawdown is None or constant_month.drawdown is None:
            assert buy_month.drawdown is constant_month.drawdown
        else:
            _assert_float_close(buy_month.drawdown, constant_month.drawdown)


def _simulate_buy_and_hold(
    equity_growth: NDArray[np.float64],
    bond_growth: NDArray[np.float64],
    initial_value: float,
    equity_weight: float,
    withdrawal: float,
    periods: int,
    *,
    fee_annual: float = 0.0,
    out_weights: NDArray[np.float64] | None = None,
    withdrawal_interval: int = 1,
) -> tuple[float, bool, int]:
    """Return the final value, the success, and the period that fails, from 0, or -1."""
    final_value, success, failure_month, _, _ = simulate_spending(
        equity_growth,
        periods + 1,
        bond_growth=bond_growth,
        initial_value=initial_value,
        equity_weight=equity_weight,
        withdrawal=withdrawal,
        withdrawal_interval=withdrawal_interval,
        fee_monthly=fee_annual / 12.0,
        out_weights=out_weights,
    )
    return final_value, success, failure_month - 1 if failure_month > 0 else -1


class TestBuyAndHoldKernelHandCalculated:
    def test_flat_market_constant_split(self) -> None:
        periods = 60
        eq = np.ones(periods, dtype=np.float64)
        bd = np.ones(periods, dtype=np.float64)
        c = 1_000_000.0 * 0.04 / 12.0
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, c, periods
        )
        assert ok is True
        assert fm == -1
        assert abs(final - (1_000_000.0 - periods * c)) < 1e-6

    def test_zero_withdrawal_equals_weighted_buy_and_hold(self) -> None:
        periods = 23
        eq = np.array([1.01] * periods, dtype=np.float64)
        bd = np.array([1.001] * periods, dtype=np.float64)
        final, ok, _ = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.7, 0.0, periods
        )
        expected = 0.7 * 1_000_000.0 * 1.01**periods + 0.3 * 1_000_000.0 * 1.001**periods
        assert ok is True
        assert abs(final - expected) < 1e-6

    @pytest.mark.parametrize("w", ["0.0", "1.0"])
    def test_full_allocation_matches_single_asset(self, w: str) -> None:
        periods = 24
        eq = np.array([1.01] * periods, dtype=np.float64)
        bd = np.array([1.001] * periods, dtype=np.float64)
        c = 1_000_000.0 * 0.04 / 12.0
        final, ok, _ = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, float(w), c, periods
        )
        growth = 1.01 if w == "1.0" else 1.001
        value = 1_000_000.0
        for _ in range(periods):
            value = (value - c) * growth
        assert ok is True
        assert abs(final - value) < 1e-9

    def test_weights_drift_versus_rebalanced(self) -> None:
        periods = 24
        eq = np.array([1.02] * periods, dtype=np.float64)
        bd = np.array([1.0] * periods, dtype=np.float64)
        final_bh, _, _ = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 0.0, periods
        )
        value = 1_000_000.0
        for _ in range(periods):
            value *= 0.5 * 1.02 + 0.5 * 1.0
        assert final_bh > value

    def test_exact_boundary_withdrawal_is_not_depleted(self) -> None:
        periods = 100
        eq = np.ones(periods, dtype=np.float64)
        bd = np.ones(periods, dtype=np.float64)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 10_000.0, periods
        )
        assert ok is True
        assert fm == -1
        assert final == 0.0

    def test_exceeding_withdrawal_depletes_at_its_period(self) -> None:
        periods = 101
        eq = np.ones(periods, dtype=np.float64)
        bd = np.ones(periods, dtype=np.float64)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 10_000.0, periods
        )
        assert ok is False
        assert fm == 100
        assert final == 0.0

    def test_annual_interval_withdraws_at_first_period(self) -> None:
        periods = 14
        eq = np.ones(periods, dtype=np.float64)
        bd = np.ones(periods, dtype=np.float64)
        final, ok, fm = _simulate_buy_and_hold(
            eq,
            bd,
            1_000_000.0,
            0.5,
            10_000.0,
            periods,
            withdrawal_interval=12,
        )
        assert ok is True
        assert fm == -1
        assert final == 980_000.0

    @pytest.mark.parametrize("w", ["0.0", "0.25", "0.5", "0.75", "1.0"])
    @pytest.mark.parametrize("periods", [1, 12, 60, 83])
    def test_kernel_matches_independent_recurrence(
        self, w: str, periods: int
    ) -> None:
        dataset = _bh_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        c = float(_WEALTH * Decimal("0.04") / 12)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, float(_WEALTH), float(Decimal(w)), c, periods
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec, bd_dec, _WEALTH, Decimal(w), Decimal("0.04")
        )
        assert ok is exp_ok
        assert (fm if fm >= 0 else None) == exp_fm
        _assert_decimal_close(Decimal(str(final)), exp_value)

    def test_depletion_matches_independent_recurrence(self) -> None:
        periods = 80
        dataset = _flat_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        c = float(_WEALTH * Decimal("0.7") / 12)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, float(_WEALTH), 0.5, c, periods
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec, bd_dec, _WEALTH, Decimal("0.5"), Decimal("0.7")
        )
        assert ok is exp_ok is False
        assert fm == exp_fm
        assert final == 0.0
        assert exp_value == 0


class TestBuyAndHoldKernelFee:
    def test_additive_fee_is_not_multiplicative(self) -> None:
        eq = np.array([1.10], dtype=np.float64)
        bd = np.array([1.10], dtype=np.float64)
        final, ok, _ = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 0.0, 1, fee_annual=0.12
        )
        assert ok is True
        assert abs(final - 1_090_000.0) < 1e-6

    def test_fee_does_not_change_drifting_weights(self) -> None:
        periods = 24
        eq = np.full(periods, 1.02, dtype=np.float64)
        bd = np.full(periods, 1.001, dtype=np.float64)
        c = 1_000_000.0 * 0.04 / 12.0
        weights_fee = np.empty(periods + 1, dtype=np.float64)
        weights_no_fee = np.empty(periods + 1, dtype=np.float64)
        final_fee, ok_fee, _ = _simulate_buy_and_hold(
            eq,
            bd,
            1_000_000.0,
            0.6,
            c,
            periods,
            fee_annual=0.012,
            out_weights=weights_fee,
        )
        final_no_fee, ok_no_fee, _ = _simulate_buy_and_hold(
            eq,
            bd,
            1_000_000.0,
            0.6,
            c,
            periods,
            fee_annual=0.0,
            out_weights=weights_no_fee,
        )
        assert ok_fee is True
        assert ok_no_fee is True
        assert np.array_equal(weights_fee, weights_no_fee)
        assert final_fee < final_no_fee

    def test_zero_periods_have_no_growth_fee_or_withdrawal(self) -> None:
        eq = np.empty(0, dtype=np.float64)
        bd = np.empty(0, dtype=np.float64)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 1_000.0, 0, fee_annual=0.12
        )
        assert ok is True
        assert fm == -1
        assert final == 1_000_000.0

    def test_final_period_grows_and_charges_fee(self) -> None:
        eq = np.array([1.10, 1.10], dtype=np.float64)
        bd = np.array([1.10, 1.10], dtype=np.float64)
        final, ok, _ = _simulate_buy_and_hold(
            eq, bd, 1_000_000.0, 0.5, 1_000.0, 2, fee_annual=0.12
        )
        expected = (999_000.0 * 1.09 - 1_000.0) * 1.09
        assert ok is True
        assert abs(final - expected) < 1e-6

    @pytest.mark.parametrize("fee", ["0", "0.0005", "0.012", "0.06"])
    @pytest.mark.parametrize("w", ["0.0", "0.25", "0.6", "1.0"])
    @pytest.mark.parametrize("periods", [1, 12, 60])
    def test_fee_matches_independent_recurrence(
        self, fee: str, w: str, periods: int
    ) -> None:
        dataset = _bh_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        c = float(_WEALTH * Decimal("0.04") / 12)
        final, ok, fm = _simulate_buy_and_hold(
            eq,
            bd,
            float(_WEALTH),
            float(Decimal(w)),
            c,
            periods,
            fee_annual=float(Decimal(fee)),
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec,
            bd_dec,
            _WEALTH,
            Decimal(w),
            Decimal("0.04"),
            fee_annual=Decimal(fee),
        )
        assert ok is exp_ok
        assert (fm if fm >= 0 else None) == exp_fm
        _assert_decimal_close(Decimal(str(final)), exp_value)

    def test_high_fee_depletion_matches_independent_recurrence(self) -> None:
        periods = 120
        dataset = _flat_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        c = float(_WEALTH * Decimal("0.04") / 12)
        final, ok, fm = _simulate_buy_and_hold(
            eq, bd, float(_WEALTH), 0.5, c, periods, fee_annual=0.6
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec,
            bd_dec,
            _WEALTH,
            Decimal("0.5"),
            Decimal("0.04"),
            fee_annual=Decimal("0.6"),
        )
        assert ok is exp_ok is False
        assert fm == exp_fm
        assert final == 0.0
        assert exp_value == 0


class TestBuyAndHoldScalarKernel:
    def test_single_matches_recurrence(self) -> None:
        periods = 60
        dataset = _bh_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        wealth, ok, fm = _simulate_buy_and_hold(
            eq,
            bd,
            float(_WEALTH),
            0.75,
            float(_WEALTH) * 0.04 / 12.0,
            periods,
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec, bd_dec, _WEALTH, Decimal("0.75"), Decimal("0.04")
        )
        assert ok is exp_ok
        assert fm == (-1 if exp_fm is None else exp_fm)
        _assert_decimal_close(Decimal(str(wealth)), exp_value)

    def test_single_fee_matches_recurrence(self) -> None:
        periods = 60
        dataset = _bh_dataset(periods + 1)
        eq_dec, bd_dec = _bh_returns(dataset, periods)
        eq = np.array([float(g) for g in eq_dec], dtype=np.float64)
        bd = np.array([float(g) for g in bd_dec], dtype=np.float64)
        wealth, ok, fm = _simulate_buy_and_hold(
            eq,
            bd,
            float(_WEALTH),
            0.75,
            float(_WEALTH) * 0.04 / 12.0,
            periods,
            fee_annual=0.012,
        )
        exp_value, exp_ok, exp_fm, _ = _bh_fixed_real_recurrence(
            eq_dec,
            bd_dec,
            _WEALTH,
            Decimal("0.75"),
            Decimal("0.04"),
            fee_annual=Decimal("0.012"),
        )
        assert ok is exp_ok
        assert fm == (-1 if exp_fm is None else exp_fm)
        _assert_decimal_close(Decimal(str(wealth)), exp_value)


class TestBuyAndHoldExecutorDifferential:
    @pytest.mark.parametrize("w", ["0.0", "0.25", "0.5", "0.75", "1.0"])
    def test_matches_independent_recurrence(self, w: str) -> None:
        horizon = 61
        context = _make_context(_bh_dataset(horizon), horizon, w=w)
        expected = _bh_oracle(context)
        result = _run_results([context])[0]
        _assert_matches_value_oracle(result, expected)

    @pytest.mark.parametrize("fee", [None, "0", "0.0005", "0.012"])
    @pytest.mark.parametrize("w", ["0.25", "0.6", "0.9"])
    def test_fee_matches_independent_recurrence(
        self, fee: str | None, w: str
    ) -> None:
        horizon = 72
        fee_decimal = None if fee is None else Decimal(fee)
        context = _make_context(
            _varying_dataset(horizon), horizon, w=w, rate="0.04", fee=fee_decimal
        )
        expected = _bh_oracle(context)
        result = _run_results([context])[0]
        _assert_matches_value_oracle(result, expected)

    def test_fee_hand_calculated_flat_market(self) -> None:
        horizon = 24
        context = _make_context(
            _flat_dataset(horizon),
            horizon,
            w="0.5",
            rate="0",
            fee=Decimal("0.012"),
        )
        result = _run_results([context])[0]
        expected = _WEALTH * (
            Decimal(1) - Decimal("0.012") / Decimal(12)
        ) ** (horizon - 1)
        assert result.statistics.success is True
        assert result.statistics.months_simulated == horizon
        _assert_decimal_close(result.statistics.final_wealth.amount, expected)

    def test_horizon_one_has_no_withdrawal_growth_or_fee(self) -> None:
        context = _make_context(
            _flat_dataset(1),
            1,
            rate="0.04",
            fee=Decimal("0.012"),
        )
        result = _run_results([context])[0]
        expected = _bh_oracle(context)
        assert result.statistics.success is True
        assert result.statistics.final_wealth.amount == _WEALTH
        _assert_matches_value_oracle(result, expected)

    def test_initial_allocation_is_applied_at_month_zero(self) -> None:
        horizon = 12
        dataset = _bh_dataset(13)
        finals = {
            w: _run_results([_make_context(dataset, horizon, w=w, rate="0")])[
                0
            ].statistics.final_wealth.amount
            for w in ("0.0", "0.5", "1.0")
        }
        assert finals["0.0"] < finals["0.5"] < finals["1.0"]

    def test_final_value_target_applied_per_context(self) -> None:
        base = _flat_dataset(61)
        surviving = _make_context(base, 60, w="0.5", rate="0")
        demanding = _make_context(base, 60, w="0.5", rate="0", fvt=Decimal("1.5"))
        results = _run_results([surviving, demanding])
        assert results[0].statistics.success is True
        assert results[1].statistics.success is False

    @pytest.mark.parametrize("w", ["1.0", "0.0"])
    @pytest.mark.parametrize(
        ("horizon", "rate", "fee", "varying"),
        [
            pytest.param(49, "0.04", Decimal("0.0005"), True, id="survival"),
            pytest.param(61, "0.5", Decimal("0.0005"), True, id="failure"),
            pytest.param(2, "12", None, False, id="exact-zero-success"),
            pytest.param(3, "12", None, False, id="exact-zero-failure"),
        ],
    )
    def test_full_allocation_matches_constant_allocation(
        self,
        w: str,
        horizon: int,
        rate: str,
        fee: Decimal | None,
        varying: bool,
    ) -> None:
        dataset = _varying_dataset(horizon, varying=varying)
        buy_and_hold_context = _make_context(
            dataset, horizon, w=w, rate=rate, fee=fee
        )
        constant_context = _make_context(
            dataset,
            horizon,
            w=w,
            rate=rate,
            fee=fee,
            allocation_policy=ConstantAllocationPolicy(Decimal(w)),
        )
        buy_and_hold_expected = _bh_oracle(buy_and_hold_context)
        annual_expected = _annual_oracle(constant_context)
        if horizon == 61 and varying and rate == "0.5":
            assert annual_expected.failure_month is not None
        if horizon == 2:
            assert annual_expected.success is True
            assert annual_expected.final_value == 0
        if horizon == 3:
            assert annual_expected.failure_month == 2
        buy_result = _run_results([buy_and_hold_context])[0]
        constant_result = _run_results([constant_context])[0]
        _assert_matches_value_oracle(buy_result, buy_and_hold_expected)
        _assert_results_equivalent(buy_result, constant_result)

    @pytest.mark.parametrize("frequency", list(WithdrawalFrequency))
    @pytest.mark.parametrize(
        "rate", [pytest.param("0.04", id="survival"), pytest.param("0.5", id="failure")]
    )
    def test_mixed_assets_track_decimal_units(
        self, frequency: WithdrawalFrequency, rate: str
    ) -> None:
        horizon = 37
        context = _make_context(
            _varying_dataset(horizon),
            horizon,
            w="0.6",
            rate=rate,
            fee=Decimal("0.0005"),
            frequency=frequency,
        )
        expected = _bh_oracle(context)
        result = _run_results([context])[0]
        _assert_matches_value_oracle(result, expected)
        if rate == "0.5":
            assert expected.failure_month is not None
        else:
            assert expected.failure_month is None


class TestConstantNominalTiming:
    def _context(self, horizon: int, rate: str) -> SimulationContext:
        return _make_context(
            _varying_dataset(horizon),
            horizon,
            w="0.6",
            fee=Decimal("0.0005"),
            allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
            withdrawal_policy=ConstantWithdrawalPolicy(
                Decimal(rate), frequency=WithdrawalFrequency.MONTHLY
            ),
        )

    def test_withdraws_once_per_period_before_final_valuation(self) -> None:
        horizon = 13
        context = self._context(horizon, "0.04")
        expected = _constant_nominal_oracle(context)
        result = _run_results([context])[0]
        _assert_matches_value_oracle(result, expected)
        months = result.timeline.monthly_results
        assert len(months) == horizon
        assert expected.withdrawals[0] == 0
        assert all(amount > 0 for amount in expected.withdrawals[1:])
        assert sum(
            1
            for month in months[1:]
            if month.withdrawal_decision is not None
            and month.withdrawal_decision.nominal_amount.amount > 0
        ) == horizon - 1

    def test_failed_percentage_withdrawal_reports_first_month(self) -> None:
        horizon = 5
        context = self._context(horizon, "13")
        expected = _constant_nominal_oracle(context)
        assert expected.success is False
        assert expected.failure_month == 1
        result = _run_results([context])[0]
        _assert_matches_value_oracle(result, expected)
        assert len(result.timeline.monthly_results) == 1


class TestBuyAndHoldEligibility:
    @pytest.mark.parametrize("frequency", list(WithdrawalFrequency))
    def test_buy_and_hold_fixed_real_is_eligible(
        self, frequency: WithdrawalFrequency
    ) -> None:
        context = _make_context(_bh_dataset(37), 36, frequency=frequency)
        assert _is_buy_and_hold_eligible(context) is True

    def test_non_zero_fee_is_eligible(self) -> None:
        context = _make_context(_bh_dataset(37), 36, fee=Decimal("0.0005"))
        assert _is_buy_and_hold_eligible(context) is True

    def test_constant_allocation_is_not_buy_and_hold_eligible(self) -> None:
        base = _bh_dataset(37)
        context = _make_context(base, 36)
        constant = SimulationContext(
            experiment_name=context.experiment_name,
            cohort=context.cohort,
            start_date=context.start_date,
            horizon_months=context.horizon_months,
            initial_wealth=context.initial_wealth,
            initial_portfolio=context.initial_portfolio,
            dataset=context.dataset,
            allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
            withdrawal_policy=context.withdrawal_policy,
        )
        assert _is_buy_and_hold_eligible(constant) is False

    def test_initial_portfolio_value_mismatch_is_not_eligible(self) -> None:
        context = _make_context(_flat_dataset(37), 36, wealth=Decimal(990000))
        assert _is_buy_and_hold_eligible(context) is False
        with pytest.raises(UnsupportedConfigurationError):
            _run_results([context])

    def test_leveraged_part49_is_not_eligible(self) -> None:
        from fbf.core.domain.policies.part49_withdrawal import (
            Part49WithdrawalPolicy,
        )

        context = _make_context(_bh_dataset(37), 36)
        leveraged = SimulationContext(
            experiment_name=context.experiment_name,
            cohort="leveraged",
            start_date=context.start_date,
            horizon_months=context.horizon_months,
            initial_wealth=context.initial_wealth,
            initial_portfolio=context.initial_portfolio,
            dataset=context.dataset,
            allocation_policy=BuyAndHoldAllocationPolicy(Decimal("0.6")),
            withdrawal_policy=Part49WithdrawalPolicy(
                withdrawal_rate=Decimal("0.04")
            ),
            loan_draw_rate=Decimal("0.4"),
            interest_rate=Decimal("0.02"),
        )
        assert _is_buy_and_hold_eligible(leveraged) is False
        with pytest.raises(UnsupportedConfigurationError):
            _run_results([leveraged])

    def test_three_asset_portfolio_is_not_eligible(self) -> None:
        gold = AssetClass(id="gold", name="", description="")
        base = _bh_dataset(37)
        portfolio = build_initial_portfolio(Money(_WEALTH, Currency.EUR), base)
        three_asset = Portfolio(
            holdings=(
                *portfolio.holdings,
                AssetHolding(asset_class=gold, units=Decimal(1)),
            )
        )
        context = _make_context(base, 36, portfolio=three_asset)
        assert _is_buy_and_hold_eligible(context) is False


class TestBuyAndHoldGrouping:
    def test_shared_trajectory_is_one_cluster(self) -> None:
        base = _bh_dataset(121)
        long_ctx = _make_context(base, 120)
        short_ctx = _make_context(base, 60)
        executor = NumbaSimulationExecutor(materialize_timeline=True)
        run = executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(long_ctx, short_ctx),
            )
        )
        report = executor.report
        assert report is not None
        assert report.groups == 1
        assert report.derived_results == 1
        for ctx, result in zip(
            (long_ctx, short_ctx), run.simulation_results, strict=True
        ):
            expected = _bh_oracle(ctx)
            _assert_matches_value_oracle(result, expected)

    def test_different_allocations_are_separate_groups(self) -> None:
        base = _bh_dataset(61)
        a = _make_context(base, 60, w="0.25")
        b = _make_context(base, 60, w="0.75")
        executor = NumbaSimulationExecutor()
        executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(a, b),
            )
        )
        assert executor.report is not None
        assert executor.report.groups == 2

    def test_different_fees_are_separate_groups(self) -> None:
        base = _bh_dataset(61)
        no_fee = _make_context(base, 60, fee=None)
        with_fee = _make_context(base, 60, fee=Decimal("0.0005"))
        executor = NumbaSimulationExecutor(materialize_timeline=True)
        run = executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(no_fee, with_fee),
            )
        )
        assert executor.report is not None
        assert executor.report.groups == 2
        for ctx, result in zip(
            (no_fee, with_fee), run.simulation_results, strict=True
        ):
            _assert_matches_value_oracle(result, _bh_oracle(ctx))

    def test_same_non_zero_fee_is_one_group(self) -> None:
        base = _bh_dataset(61)
        a = _make_context(base, 60, fee=Decimal("0.0005"))
        b = _make_context(base, 60, fee=Decimal("0.0005"))
        executor = NumbaSimulationExecutor()
        executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(a, b),
            )
        )
        assert executor.report is not None
        assert executor.report.groups == 1

    def test_monthly_and_annual_buy_and_hold_use_distinct_groups(self) -> None:
        base = _bh_dataset(61)
        monthly = _make_context(
            base, 60, frequency=WithdrawalFrequency.MONTHLY
        )
        annual = _make_context(base, 60, frequency=WithdrawalFrequency.ANNUAL)
        executor = NumbaSimulationExecutor(materialize_timeline=True)
        run = executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(monthly, annual),
            )
        )
        assert executor.report is not None
        assert executor.report.groups == 2
        assert executor.report.longest_path_evaluations == 2
        monthly_result, annual_result = run.simulation_results
        _assert_matches_value_oracle(monthly_result, _bh_oracle(monthly))
        _assert_matches_value_oracle(annual_result, _bh_oracle(annual))
        assert monthly_result.statistics != annual_result.statistics

    def test_distinct_datasets_are_not_merged(self) -> None:
        base = _bh_dataset(61)
        a = _make_context(base, 60)
        b = _make_context(_clone_dataset(base), 60)
        executor = NumbaSimulationExecutor()
        executor.execute(
            EngineExperimentDefinition(
                name="test",
                description="test",
                simulation_contexts=(a, b),
            )
        )
        assert executor.report is not None
        assert executor.report.groups == 2


class TestBuyAndHoldRouting:
    def _built_plan(self, fee: Decimal | None = None) -> BuiltStudy:
        dataset = _bh_dataset(121)
        start = dataset[0].date
        cohort = CohortSpecification(start_date=start)
        policy = BuyAndHoldAllocationPolicy(Decimal("0.6"))
        portfolio = build_initial_portfolio(Money(_WEALTH, Currency.EUR), dataset)
        experiment = ExperimentDefinition(
            name="test",
            description="test",
            dataset=dataset,
            horizon_months=120,
            initial_wealth=Money(_WEALTH, Currency.EUR),
            cohorts=(cohort,),
            allocation_policies=(policy,),
            withdrawal_policies=(
                FixedRealWithdrawalPolicy(withdrawal_rate=Decimal("0.04")),
            ),
        )
        unit = PlannedSimulationUnit(
            cohort=cohort,
            parameter_config=ParameterConfiguration(
                {
                    "equity_allocation": 0.6,
                    "withdrawal_rate": 0.04,
                    "horizon_years": 10,
                }
            ),
            allocation_policy=policy,
            withdrawal_policy=FixedRealWithdrawalPolicy(
                withdrawal_rate=Decimal("0.04")
            ),
            initial_portfolio=portfolio,
            dataset=dataset.slice(start, 120),
            horizon_months=120,
            expense_ratio=fee,
        )
        plan = ResearchPlan(experiment_definition=experiment, units=(unit,))
        return BuiltStudy(
            plan=plan,
            experiment_definition=experiment,
            cohorts=(cohort,),
            param_configs=(),
        )

    def test_select_routes_buy_and_hold_to_numba(self) -> None:
        built = self._built_plan()
        executor = _select_numba_executor(
            built, ExecutionOptions(profiler=NoOpProfiler())
        )
        assert isinstance(executor, NumbaSimulationExecutor)

    def test_select_routes_non_zero_fee_buy_and_hold_to_numba(self) -> None:
        built = self._built_plan(fee=Decimal("0.0005"))
        executor = _select_numba_executor(
            built, ExecutionOptions(profiler=NoOpProfiler())
        )
        assert isinstance(executor, NumbaSimulationExecutor)

    def test_non_zero_fee_buy_and_hold_executes(self) -> None:
        fee = Decimal("0.0005")
        built = self._built_plan(fee=fee)
        result = execute_study_plan(built, ExecutionOptions())
        assert len(result.results) == 1
        unit = built.plan.units[0]
        eq_dec, bd_dec = _bh_returns(unit.dataset, 119)
        expected, expected_ok, _, _ = _bh_fixed_real_recurrence(
            eq_dec,
            bd_dec,
            _WEALTH,
            Decimal("0.6"),
            Decimal("0.04"),
            fee_annual=fee,
        )
        statistics = result.results[0].statistics
        assert statistics.success is expected_ok
        _assert_decimal_close(statistics.final_wealth.amount, expected)

    def test_non_zero_fee_buy_and_hold_requires_numba(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import builtins

        built = self._built_plan(fee=Decimal("0.0005"))
        original_import = builtins.__import__

        def _block_numba(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "numba" or name.startswith("numba."):
                raise ModuleNotFoundError(f"No module named '{name}'")
            return original_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", _block_numba)
        with pytest.raises(
            ModuleNotFoundError, match="Execution requires the optional Numba"
        ):
            execute_study_plan(built, ExecutionOptions())

    def test_select_mixes_generic_policy_families(self) -> None:
        built = self._built_plan()
        unit = built.plan.units[0]
        constant_unit = PlannedSimulationUnit(
            cohort=unit.cohort,
            parameter_config=ParameterConfiguration(
                {
                    "equity_allocation": 0.7,
                    "withdrawal_rate": 0.04,
                    "horizon_years": 10,
                }
            ),
            allocation_policy=ConstantAllocationPolicy(Decimal("0.7")),
            withdrawal_policy=unit.withdrawal_policy,
            initial_portfolio=unit.initial_portfolio,
            dataset=unit.dataset,
            horizon_months=unit.horizon_months,
        )
        mixed = ResearchPlan(
            experiment_definition=built.plan.experiment_definition,
            units=(unit, constant_unit),
        )
        mixed_built = BuiltStudy(
            plan=mixed,
            experiment_definition=built.experiment_definition,
            cohorts=built.cohorts,
            param_configs=(),
        )
        executor = _select_numba_executor(
            mixed_built, ExecutionOptions(profiler=NoOpProfiler())
        )
        assert isinstance(executor, NumbaSimulationExecutor)
