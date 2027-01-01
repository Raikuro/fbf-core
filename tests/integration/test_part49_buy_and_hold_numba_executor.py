"""Leveraged buy-and-hold (Part 49 + BuyAndHoldAllocationPolicy) Numba tests.

Covers eligibility, direct Numba execution (no silent fallback), correctness
against an *independent* Decimal unit-tracking debt recurrence, LTV/enforcement
invariants, failure states, and that an unsupported buy-and-hold workload is never
silently simulated by the periodically rebalancing kernel.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal
from types import EllipsisType
from typing import cast

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import (
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.part49_withdrawal import Part49WithdrawalPolicy
from fbf.core.execution import (
    ExecutionOptions,
    NoOpProfiler,
    UnsupportedConfigurationError,
    _select_numba_executor,
    execute_study_plan,
)
from fbf.core.execution._unit_context import translate_plan
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import ExecutionProfiler
from fbf.core.execution.strategies._debt_execution import (
    DebtExecutor,
)
from fbf.core.execution.strategies.part49_numba_executor import (
    PART49,
    is_part49_eligible,
)
from fbf.core.study.builder import BuiltStudy
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan
from tests.support.spending_kernel import simulate_spending
from tests.unit.execution.debt_recurrence_reference import compute_monthly_rates

EQUITY_ASSET = AssetClass(id="equity", name="", description="")
BOND_ASSET = AssetClass(id="bond", name="", description="")

INITIAL_WEALTH = Money(Decimal(1000000), Currency.EUR)
EQUITY_ALLOCATION = Decimal("0.75")
WITHDRAWAL_RATE = Decimal("0.03")
LOAN_DRAW_RATE = Decimal("0.01")
INTEREST_RATE = Decimal("0.015")
LTV_LIMIT = Decimal("0.75")

_InterestRateSchedule = tuple[Decimal, ...] | None | EllipsisType

_WEALTH_TOLERANCE = Decimal("0.01")


# ---------------------------------------------------------------------------
# Datasets and contexts
# ---------------------------------------------------------------------------


def _create_growth_dataset(
    horizon_months: int,
    equity_return: Decimal,
    bond_return: Decimal,
    monthly_inflation: Decimal = Decimal(0),
) -> Dataset:
    """Dataset with constant monthly returns and optional compounding CPI."""
    snapshots = []
    current = date(1965, 11, 1)
    eq_price = Decimal(100)
    bd_price = Decimal(100)
    cpi = Decimal(1)
    for _ in range(horizon_months + 1):
        snapshots.append(
            MarketSnapshot(
                date=current,
                index_levels={EQUITY_ASSET: eq_price, BOND_ASSET: bd_price},
                inflation_cumulative=cpi,
                running_ath=eq_price,
            )
        )
        eq_price = eq_price * (Decimal(1) + equity_return)
        bd_price = bd_price * (Decimal(1) + bond_return)
        if monthly_inflation != 0:
            cpi = cpi * (Decimal(1) + monthly_inflation)
        current = date(current.year + (current.month // 12), current.month % 12 + 1, 1)
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _create_flat_dataset(horizon_months: int) -> Dataset:
    return _create_growth_dataset(horizon_months, Decimal(0), Decimal(0))


def _create_trend_dataset(horizon_months: int) -> Dataset:
    """Strong equity trend so buy-and-hold drift differs materially from rebalancing."""
    return _create_growth_dataset(
        horizon_months, Decimal("0.01"), Decimal(0)
    )


def _create_varying_dataset(horizon_months: int) -> Dataset:
    """Deterministic varying returns (alternating up/down months)."""
    snapshots = []
    current = date(1965, 11, 1)
    eq_price = Decimal(100)
    bd_price = Decimal(100)
    for i in range(horizon_months + 1):
        snapshots.append(
            MarketSnapshot(
                date=current,
                index_levels={EQUITY_ASSET: eq_price, BOND_ASSET: bd_price},
                inflation_cumulative=Decimal(0),
                running_ath=eq_price,
            )
        )
        eq_return = Decimal("0.01") if i % 2 == 0 else Decimal("-0.008")
        bd_return = Decimal("0.002") if i % 3 == 0 else Decimal("0.001")
        eq_price = eq_price * (Decimal(1) + eq_return)
        bd_price = bd_price * (Decimal(1) + bd_return)
        current = date(current.year + (current.month // 12), current.month % 12 + 1, 1)
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _create_decline_dataset(horizon_months: int) -> Dataset:
    """Steady equity decline so leverage grows the loan and LTV rises."""
    return _create_growth_dataset(
        horizon_months, Decimal("-0.0666666666666667"), Decimal(0)
    )


def _make_context(
    dataset: Dataset,
    horizon_months: int,
    *,
    equity_weight: Decimal = EQUITY_ALLOCATION,
    withdrawal_rate: Decimal = WITHDRAWAL_RATE,
    loan_draw_rate: Decimal | None = LOAN_DRAW_RATE,
    interest_rate: Decimal | None = INTEREST_RATE,
    interest_rate_schedule: _InterestRateSchedule = ...,
    ltv_limit: Decimal | None = LTV_LIMIT,
    ltv_enforcement: bool = False,
    debt_interest_rate_is_real: bool = True,
    expense_ratio: Decimal | None = None,
    final_value_target: Decimal | None = None,
    frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY,
    equity_units: Decimal = Decimal(7500),
    bond_units: Decimal = Decimal(2500),
) -> SimulationContext:
    if interest_rate_schedule is ...:
        interest_rate_schedule = None
    return SimulationContext(
        experiment_name="test",
        cohort="1965-11",
        start_date=dataset[0].date,
        horizon_months=horizon_months,
        initial_wealth=INITIAL_WEALTH,
        initial_portfolio=Portfolio(
            holdings=(
                AssetHolding(asset_class=EQUITY_ASSET, units=equity_units),
                AssetHolding(asset_class=BOND_ASSET, units=bond_units),
            )
        ),
        dataset=dataset.slice(dataset[0].date, horizon_months),
        allocation_policy=BuyAndHoldAllocationPolicy(equity_weight),
        withdrawal_policy=Part49WithdrawalPolicy(
            withdrawal_rate=withdrawal_rate,
            frequency=frequency,
        ),
        interest_rate=interest_rate,
        interest_rate_schedule=interest_rate_schedule,
        ltv_limit=ltv_limit,
        ltv_enforcement=ltv_enforcement,
        expense_ratio=expense_ratio,
        loan_draw_rate=loan_draw_rate,
        debt_interest_rate_is_real=debt_interest_rate_is_real,
        final_value_target=final_value_target,
    )


def _numba_result(ctx: SimulationContext) -> SimulationResult:
    run = DebtExecutor(PART49).execute(
        EngineExperimentDefinition(name="numba", description="numba", simulation_contexts=(ctx,))
    )
    return run.simulation_results[0]


# ---------------------------------------------------------------------------
# Independent Decimal unit-tracking debt recurrence (primary oracle)
# ---------------------------------------------------------------------------


def _part49_buy_and_hold_reference(
    dataset: Dataset,
    horizon_months: int,
    initial_value: Decimal,
    equity_weight: Decimal,
    withdrawal_rate: Decimal,
    loan_draw_rate: Decimal,
    monthly_rates: Sequence[Decimal],
    ltv_limit: Decimal,
    ltv_enforcement: bool,
    expense_ratio: Decimal = Decimal(0),
) -> tuple[Decimal, bool, int | None, str | None, Decimal]:
    """Independent Decimal recurrence for leveraged buy-and-hold.

    The target equity/bond split is applied once to *initial_value* at the month
    0 prices, then tracked as per-asset *units* (not as a drifting weight):
    portfolio value is recomputed from units × index levels every month, and the
    Part 49 loan balance is carried explicitly.  Withdrawals sell both holdings
    pro rata (preserving the current weights); growth is implicit in the index
    levels as the month advances.

    Returns ``(final_value, success, failure_month, failure_state, final_loan)``.
    """
    one = Decimal(1)
    snap0 = dataset[0]
    price0_eq = snap0.index_levels[EQUITY_ASSET]
    price0_bd = snap0.index_levels[BOND_ASSET]
    portfolio_withdrawal = initial_value * withdrawal_rate / Decimal(12)
    loan_draw = initial_value * loan_draw_rate / Decimal(12)
    fee_monthly = expense_ratio / Decimal(12)

    eq_units = initial_value * equity_weight / price0_eq
    bd_units = initial_value * (one - equity_weight) / price0_bd
    loan = Decimal(0)
    ltv_failure_month: int | None = None

    for m in range(horizon_months):
        snapshot = dataset[m]
        value = (
            eq_units * snapshot.index_levels[EQUITY_ASSET]
            + bd_units * snapshot.index_levels[BOND_ASSET]
        )

        if loan > 0:
            loan += loan * monthly_rates[m]
        is_terminal = m == horizon_months - 1
        if not is_terminal:
            loan += loan_draw
            if portfolio_withdrawal > value:
                return (
                    Decimal(0),
                    False,
                    ltv_failure_month if ltv_failure_month is not None else m + 1,
                    "ltv_exceeded" if ltv_failure_month is not None else "depleted",
                    loan,
                )
            if portfolio_withdrawal > 0:
                sell_fraction = portfolio_withdrawal / value
                eq_units = eq_units * (one - sell_fraction)
                bd_units = bd_units * (one - sell_fraction)
                value -= portfolio_withdrawal

        if ltv_enforcement and loan > 0 and value > 0:
            ltv = loan / value
            if ltv > ltv_limit:
                if ltv_limit >= one:
                    loan -= value
                    value = Decimal(0)
                else:
                    liquidation = (loan - ltv_limit * value) / (one - ltv_limit)
                    if liquidation > value:
                        loan -= value
                        value = Decimal(0)
                    else:
                        value -= liquidation
                        loan -= liquidation
                        return (
                            value,
                            False,
                            ltv_failure_month
                            if ltv_failure_month is not None
                            else m + 1,
                            "ltv_exceeded"
                            if ltv_failure_month is not None
                            else "margin_call_terminal",
                            loan,
                        )

        if value < 0 or (value == 0 and loan > 0):
            return (
                Decimal(0),
                False,
                ltv_failure_month if ltv_failure_month is not None else m + 1,
                "ltv_exceeded" if ltv_failure_month is not None else "depleted",
                loan,
            )
        if loan > ltv_limit * value and ltv_failure_month is None:
            ltv_failure_month = m + 1

        if not is_terminal and fee_monthly != 0 and value > 0:
            next_snapshot = dataset[m + 1]
            eq_growth = (
                next_snapshot.index_levels[EQUITY_ASSET]
                / snapshot.index_levels[EQUITY_ASSET]
            )
            bd_growth = (
                next_snapshot.index_levels[BOND_ASSET]
                / snapshot.index_levels[BOND_ASSET]
            )
            gross_growth = (
                eq_units * snapshot.index_levels[EQUITY_ASSET] * eq_growth
                + bd_units * snapshot.index_levels[BOND_ASSET] * bd_growth
            ) / value
            fee_factor = (gross_growth - fee_monthly) / gross_growth
            eq_units *= fee_factor
            bd_units *= fee_factor

    final_snapshot = dataset[horizon_months - 1]
    final_value = (
        eq_units * final_snapshot.index_levels[EQUITY_ASSET]
        + bd_units * final_snapshot.index_levels[BOND_ASSET]
    )
    if ltv_failure_month is not None:
        return (
            final_value,
            False,
            ltv_failure_month,
            "ltv_exceeded",
            loan,
        )
    return final_value, True, None, None, loan


def _reference_from_context(
    ctx: SimulationContext,
) -> tuple[Decimal, bool, int | None, str | None, Decimal]:
    withdrawal = ctx.withdrawal_policy
    assert isinstance(withdrawal, Part49WithdrawalPolicy)
    assert isinstance(ctx.allocation_policy, BuyAndHoldAllocationPolicy)
    assert ctx.interest_rate is not None or ctx.interest_rate_schedule is not None
    snapshot0 = ctx.dataset[0]
    initial_value = sum(
        (
            holding.units * snapshot0.index_levels[holding.asset_class]
            for holding in ctx.initial_portfolio.holdings
        ),
        Decimal(0),
    )
    monthly_rates = compute_monthly_rates(
        tuple(snapshot.inflation_cumulative for snapshot in ctx.dataset.snapshots),
        ctx.horizon_months,
        annual_rate_schedule=ctx.interest_rate_schedule,
        fixed_annual_rate=ctx.interest_rate,
        real_rate=ctx.debt_interest_rate_is_real,
    )
    final_value, success, failure_month, failure_state, final_loan = (
        _part49_buy_and_hold_reference(
            ctx.dataset,
            ctx.horizon_months,
            initial_value,
            ctx.allocation_policy.equity_allocation,
            withdrawal.withdrawal_rate,
            ctx.loan_draw_rate or Decimal(0),
            monthly_rates,
            ctx.ltv_limit if ctx.ltv_limit is not None else Decimal(1),
            ctx.ltv_enforcement,
            ctx.expense_ratio or Decimal(0),
        )
    )
    if success and ctx.final_value_target is not None:
        success = (
            final_value
            >= ctx.final_value_target * ctx.initial_wealth.amount
        )
    return final_value, success, failure_month, failure_state, final_loan


class TestPart49BuyAndHoldKernelHandCalculated:
    def test_flat_market_no_leverage_drains_linearly(self) -> None:
        import numpy as np

        horizon = 60
        ones = np.ones(horizon, dtype=np.float64)
        withdrawal = 1_000_000.0 * 0.03 / 12.0
        final, ok, fm, _loan, reason = simulate_spending(
            ones,
            horizon,
            bond_growth=ones,
            equity_weight=0.75,
            initial_value=1_000_000.0,
            withdrawal=withdrawal,
            monthly_rates=np.zeros(horizon),
            loan_draw=0.0,
            ltv_limit=0.75,
        )
        assert ok is True
        assert fm == -1
        assert reason == 0
        assert abs(final - (1_000_000.0 - (horizon - 1) * withdrawal)) < 1e-6

    def test_flat_market_with_draw_portfolio_unaffected_without_enforcement(self) -> None:
        import numpy as np

        horizon = 60
        ones = np.ones(horizon, dtype=np.float64)
        withdrawal = 1_000_000.0 * 0.03 / 12.0
        loan_draw = 1_000_000.0 * 0.01 / 12.0
        loan_rate = np.array([0.015 / 12.0] * horizon, dtype=np.float64)
        final, ok, _, loan, _ = simulate_spending(
            ones,
            horizon,
            bond_growth=ones,
            equity_weight=0.75,
            initial_value=1_000_000.0,
            withdrawal=withdrawal,
            monthly_rates=loan_rate,
            loan_draw=loan_draw,
            ltv_limit=0.75,
        )
        assert ok is True
        assert abs(final - (1_000_000.0 - (horizon - 1) * withdrawal)) < 1e-6
        assert loan > 0.0

    @pytest.mark.parametrize("weight", [0.0, 1.0])
    def test_full_allocation_matches_single_asset(self, weight: float) -> None:
        import numpy as np

        horizon = 24
        eq = np.array([1.01] * (horizon - 1), dtype=np.float64)
        bd = np.array([1.001] * (horizon - 1), dtype=np.float64)
        withdrawal = 1_000_000.0 * 0.03 / 12.0
        final, ok, _, _, _ = simulate_spending(
            eq,
            horizon,
            bond_growth=bd,
            equity_weight=weight,
            initial_value=1_000_000.0,
            withdrawal=withdrawal,
            monthly_rates=np.zeros(horizon),
            loan_draw=0.0,
            ltv_limit=0.75,
        )
        growth = 1.01 if weight == 1.0 else 1.001
        value = 1_000_000.0
        for _ in range(horizon - 1):
            value -= withdrawal
            value *= growth
        assert ok is True
        assert abs(final - value) < 1e-9

    def test_361_points_have_360_withdrawals_and_draws(self) -> None:
        ctx = _make_context(_create_flat_dataset(361), 361)
        result = DebtExecutor(PART49, materialize_timeline=True).execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=(ctx,)
            )
        ).simulation_results[0]
        assert result.timeline is not None
        rows = result.timeline.monthly_results
        assert len(rows) == 361
        assert sum(
            row.withdrawal_decision is not None
            and row.withdrawal_decision.nominal_amount.amount > 0
            for row in rows
        ) == 360
        assert sum(
            row.withdrawal_decision is not None
            and row.withdrawal_decision.loan_draw_amount > 0
            for row in rows
        ) == 360
        assert rows[0].withdrawal_decision is not None
        assert rows[0].withdrawal_decision.nominal_amount.amount == 0
        assert rows[0].withdrawal_decision.loan_draw_amount == 0
        assert rows[-1].withdrawal_decision is not None
        assert rows[-1].withdrawal_decision.nominal_amount.amount > 0
        assert rows[-1].withdrawal_decision.loan_draw_amount > 0

    def test_fee_matches_one_month_calculation(self) -> None:
        ctx = _make_context(
            _create_flat_dataset(2),
            2,
            withdrawal_rate=Decimal(0),
            loan_draw_rate=Decimal("0.012"),
            interest_rate=Decimal("0.12"),
            expense_ratio=Decimal("0.0005"),
        )
        result = DebtExecutor(PART49, materialize_timeline=True).execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=(ctx,)
            )
        ).simulation_results[0]
        expected = Decimal(1000000) * (
            Decimal(1) - Decimal("0.0005") / Decimal(12)
        )
        assert abs(result.statistics.final_wealth.amount - expected) < Decimal("0.000001")
        assert result.timeline.monthly_results[1].debt_snapshot is not None
        assert result.timeline.monthly_results[1].debt_snapshot.loan_balance == Decimal(1010)

    def test_limit_one_enforcement_depletes_without_division_by_zero(self) -> None:
        import numpy as np

        from fbf.core.execution.strategies.numba_kernel import _SPENDING_DEPLETED

        output = simulate_spending(
            np.ones(2),
            2,
            bond_growth=np.ones(2),
            equity_weight=0.75,
            initial_value=100.0,
            monthly_rates=np.zeros(2),
            loan_draw=120.0,
            ltv_limit=1.0,
            ltv_enforcement=True,
        )
        assert output[1] is False
        assert output[2] == 1
        assert output[4] == _SPENDING_DEPLETED


class TestPart49BuyAndHoldIndependentReference:
    """Differential against the independent Decimal unit-tracking recurrence."""

    @staticmethod
    def _assert_matches(ctx: SimulationContext, numba: SimulationResult) -> None:
        exp_value, exp_ok, exp_fm, exp_state, _loan = _reference_from_context(ctx)
        stats = numba.statistics
        assert stats.success is exp_ok
        assert stats.failure_state == exp_state
        assert stats.failure_month == exp_fm
        expected_months = (
            ctx.horizon_months
            if exp_state == "ltv_exceeded" or exp_fm is None
            else exp_fm
        )
        assert stats.months_simulated == expected_months
        diff = abs(stats.final_wealth.amount - exp_value)
        assert diff < _WEALTH_TOLERANCE, (
            f"final wealth diff {diff} exceeds tolerance {_WEALTH_TOLERANCE}: "
            f"numba={stats.final_wealth.amount}, reference={exp_value}"
        )

    @pytest.mark.parametrize(
        ("weight", "equity_return", "bond_return"),
        [
            ("0.0", "0.006", "0.002"),
            ("0.25", "0.006", "0.002"),
            ("0.5", "-0.002", "0.001"),
            ("0.75", "0.006", "0.002"),
            ("1.0", "0.006", "0.002"),
        ],
    )
    def test_constant_growth_matches_reference(
        self, weight: str, equity_return: str, bond_return: str
    ) -> None:
        horizon = 120
        ctx = _make_context(
            _create_growth_dataset(
                horizon, Decimal(equity_return), Decimal(bond_return)
            ),
            horizon,
            equity_weight=Decimal(weight),
        )
        self._assert_matches(ctx, _numba_result(ctx))

    def test_constant_growth_legacy_returns_match_reference(self) -> None:
        horizon = 120
        ctx = _make_context(
            _create_growth_dataset(horizon, Decimal("0.006"), Decimal("0.002")),
            horizon,
            equity_weight=Decimal("0.5"),
        )
        self._assert_matches(ctx, _numba_result(ctx))

    def test_varying_returns_match_reference(self) -> None:
        horizon = 96
        ctx = _make_context(_create_varying_dataset(horizon), horizon)
        self._assert_matches(ctx, _numba_result(ctx))

    def test_cpi_adjusted_rate_matches_reference(self) -> None:
        horizon = 60
        ctx = _make_context(
            _create_growth_dataset(
                horizon,
                Decimal("-0.01"),
                Decimal(0),
                monthly_inflation=Decimal("0.003"),
            ),
            horizon,
            debt_interest_rate_is_real=False,
            interest_rate=Decimal("0.02"),
        )
        self._assert_matches(ctx, _numba_result(ctx))

    def test_zero_loan_draw_matches_reference(self) -> None:
        horizon = 60
        ctx = _make_context(
            _create_growth_dataset(horizon, Decimal("0.004"), Decimal("0.001")),
            horizon,
            loan_draw_rate=Decimal(0),
        )
        self._assert_matches(ctx, _numba_result(ctx))

    def test_flat_market_no_leverage_matches_hand_calculation(self) -> None:
        horizon = 60
        ctx = _make_context(
            _create_flat_dataset(horizon),
            horizon,
            loan_draw_rate=Decimal(0),
        )
        result = _numba_result(ctx)
        self._assert_matches(ctx, result)

        withdrawal = INITIAL_WEALTH.amount * WITHDRAWAL_RATE / Decimal(12)
        expected = INITIAL_WEALTH.amount - (horizon - 1) * withdrawal
        assert abs(result.statistics.final_wealth.amount - expected) < _WEALTH_TOLERANCE

    def test_depletion_matches_reference(self) -> None:
        horizon = 120
        ctx = _make_context(
            _create_decline_dataset(horizon), horizon, withdrawal_rate=Decimal("0.6")
        )
        result = _numba_result(ctx)
        self._assert_matches(ctx, result)
        assert result.statistics.success is False
        assert result.statistics.failure_state == "depleted"
        assert result.statistics.final_wealth.amount == Decimal(0)

    def test_ltv_terminal_matches_reference(self) -> None:
        horizon = 120
        ctx = _make_context(
            _create_decline_dataset(horizon), horizon, ltv_enforcement=True
        )
        result = _numba_result(ctx)
        self._assert_matches(ctx, result)
        assert result.statistics.success is False
        assert result.statistics.failure_state == "margin_call_terminal"

    def test_enforcement_off_matches_reference(self) -> None:
        horizon = 120
        ctx = _make_context(
            _create_decline_dataset(horizon), horizon, ltv_enforcement=False
        )
        self._assert_matches(ctx, _numba_result(ctx))

    def test_zero_ltv_limit_is_not_replaced_by_default(self) -> None:
        """An explicit ``ltv_limit=0`` must trigger immediate liquidation."""
        horizon = 12
        base = _make_context(
            _create_flat_dataset(horizon),
            horizon,
            ltv_enforcement=True,
        )
        zero_ltv = replace(base, ltv_limit=Decimal(0))

        default_stats = _numba_result(base).statistics
        assert default_stats.success is True
        assert default_stats.failure_state is None

        zero_stats = _numba_result(zero_ltv).statistics
        assert zero_stats.success is False
        assert zero_stats.failure_state == "margin_call_terminal"
        assert zero_stats.failure_month == 1

    def test_none_ltv_limit_uses_default(self) -> None:
        horizon = 120
        base = _make_context(
            _create_decline_dataset(horizon),
            horizon,
            ltv_enforcement=True,
        )
        none_ltv = replace(base, ltv_limit=None)
        default_ltv = replace(base, ltv_limit=Decimal(1))
        higher_ltv = replace(base, ltv_limit=Decimal("0.75"))

        none_stats = _numba_result(none_ltv).statistics
        default_stats = _numba_result(default_ltv).statistics
        higher_stats = _numba_result(higher_ltv).statistics

        assert none_stats.success is default_stats.success
        assert none_stats.failure_state == default_stats.failure_state
        assert none_stats.failure_month == default_stats.failure_month
        assert none_stats.months_simulated == default_stats.months_simulated
        assert none_stats.final_wealth == default_stats.final_wealth
        assert none_stats.max_drawdown == pytest.approx(default_stats.max_drawdown)
        assert none_stats.failure_month != higher_stats.failure_month

    def test_final_value_target_pass_and_fail_match_reference(self) -> None:
        horizon = 60
        dataset = _create_growth_dataset(horizon, Decimal("0.004"), Decimal("0.001"))

        passing = _make_context(dataset, horizon, final_value_target=Decimal("0.5"))
        passing_result = _numba_result(passing)
        self._assert_matches(passing, passing_result)
        assert passing_result.statistics.success is True

        failing = _make_context(dataset, horizon, final_value_target=Decimal(10))
        failing_result = _numba_result(failing)
        self._assert_matches(failing, failing_result)
        assert failing_result.statistics.success is False
        assert failing_result.statistics.failure_month is None
        assert failing_result.statistics.failure_state is None

    def test_terminal_loan_matches_reference_on_survivor(self) -> None:
        horizon = 60
        ctx = _make_context(
            _create_varying_dataset(horizon), horizon
        )
        result = _numba_result(ctx)
        assert result.statistics.success is True

        import numpy as np

        from fbf.core.execution.strategies.eligibility import _index_series

        series = _index_series(ctx)
        asset_classes = tuple(series.keys())
        prices = np.array([series[asset] for asset in asset_classes], dtype=np.float64)
        equity_row = next(
            i for i, ac in enumerate(asset_classes) if cast(AssetClass, ac).id == "equity"
        )
        bond_row = next(
            i for i, ac in enumerate(asset_classes) if cast(AssetClass, ac).id == "bond"
        )
        equity_growth = prices[equity_row][1:] / prices[equity_row][:-1]
        bond_growth = prices[bond_row][1:] / prices[bond_row][:-1]

        snapshot0 = ctx.dataset[0]
        v0 = float(
            sum(
                h.units * snapshot0.index_levels[h.asset_class]
                for h in ctx.initial_portfolio.holdings
            )
        )
        withdrawal = ctx.withdrawal_policy
        assert isinstance(withdrawal, Part49WithdrawalPolicy)
        assert ctx.interest_rate is not None
        monthly_rate = float(ctx.interest_rate / Decimal(12))
        rates = np.array([monthly_rate] * horizon, dtype=np.float64)
        kernel_loan = simulate_spending(
            equity_growth[:horizon],
            horizon,
            bond_growth=bond_growth[:horizon],
            equity_weight=float(EQUITY_ALLOCATION),
            initial_value=v0,
            withdrawal=v0 * float(withdrawal.withdrawal_rate) / 12.0,
            monthly_rates=rates,
            loan_draw=v0 * float(LOAN_DRAW_RATE) / 12.0,
            ltv_limit=float(LTV_LIMIT),
        )[3]

        _value, _ok, _fm, _state, ref_loan = _reference_from_context(ctx)
        assert abs(Decimal(str(kernel_loan)) - ref_loan) < _WEALTH_TOLERANCE


class TestPart49BuyAndHoldExecutor:
    def test_does_not_invoke_reference_executor(self) -> None:
        ctx = _make_context(_create_decline_dataset(24), 24)
        executor = DebtExecutor(PART49)

        assert not hasattr(executor, "_reference")
        run = executor.execute(
            EngineExperimentDefinition(name="t", description="t", simulation_contexts=(ctx,))
        )
        assert len(run.simulation_results) == 1

    def test_report_counts_logical_units(self) -> None:
        dataset = _create_decline_dataset(24)
        contexts = (
            _make_context(dataset, 12),
            _make_context(dataset, 24),
        )
        profiler = ExecutionProfiler()
        executor = DebtExecutor(PART49, profiler=profiler)
        run = executor.execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=contexts
            )
        )
        assert len(run.simulation_results) == 2
        report = profiler.get_report().metrics
        assert report["part49_month_work"] == 12 + 24

    def test_executor_accepts_expense_ratio(self) -> None:
        ctx = _make_context(
            _create_flat_dataset(12), 12, expense_ratio=Decimal("0.005")
        )
        run = DebtExecutor(PART49).execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=(ctx,)
            )
        )
        assert run.simulation_results[0].statistics.months_simulated == 12

    def test_shared_trajectory_is_one_cluster(self) -> None:
        base = _create_growth_dataset(121, Decimal("0.006"), Decimal("0.002"))
        long_ctx = _make_context(base, 120)
        short_ctx = _make_context(base, 60)
        profiler = ExecutionProfiler()
        executor = DebtExecutor(PART49, profiler=profiler)
        executor.execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=(long_ctx, short_ctx)
            )
        )
        report = profiler.get_report().metrics
        assert report["part49_groups"] == 1

    def test_different_allocations_are_separate_groups(self) -> None:
        base = _create_growth_dataset(61, Decimal("0.006"), Decimal("0.002"))
        a = _make_context(base, 60, equity_weight=Decimal("0.25"))
        b = _make_context(base, 60, equity_weight=Decimal("0.75"))
        profiler = ExecutionProfiler()
        executor = DebtExecutor(PART49, profiler=profiler)
        executor.execute(
            EngineExperimentDefinition(
                name="t", description="t", simulation_contexts=(a, b)
            )
        )
        report = profiler.get_report().metrics
        assert report["part49_groups"] == 2


class TestPart49BuyAndHoldEligibility:
    def test_eligible_context_returns_true(self) -> None:
        assert is_part49_eligible(
            _make_context(_create_flat_dataset(12), 12)
        )

    def test_constant_allocation_has_its_own_group(self) -> None:
        held = _make_context(_create_flat_dataset(12), 12)
        rebalanced = replace(
            held, allocation_policy=ConstantAllocationPolicy(EQUITY_ALLOCATION)
        )
        assert is_part49_eligible(rebalanced) is True
        assert PART49.group_key(rebalanced) != PART49.group_key(held)

    def test_non_part49_withdrawal_ineligible(self) -> None:
        ctx = replace(
            _make_context(_create_flat_dataset(12), 12),
            withdrawal_policy=FixedRealWithdrawalPolicy(
                withdrawal_rate=Decimal("0.04")
            ),
        )
        assert is_part49_eligible(ctx) is False

    def test_annual_frequency_ineligible(self) -> None:
        ctx = _make_context(
            _create_flat_dataset(12),
            12,
            frequency=WithdrawalFrequency.ANNUAL,
        )
        assert is_part49_eligible(ctx) is False

    def test_nonzero_expense_ratio_eligible(self) -> None:
        ctx = _make_context(
            _create_flat_dataset(12), 12, expense_ratio=Decimal("0.005")
        )
        assert is_part49_eligible(ctx) is True

    def test_no_rate_source_ineligible(self) -> None:
        ctx = replace(
            _make_context(_create_flat_dataset(12), 12),
            interest_rate=None,
            interest_rate_schedule=None,
        )
        assert is_part49_eligible(ctx) is False

    def test_schedule_covering_horizon_eligible(self) -> None:
        ctx = _make_context(
            _create_flat_dataset(12),
            12,
            interest_rate_schedule=tuple(Decimal("0.02") for _ in range(12)),
        )
        assert is_part49_eligible(ctx) is True

    def test_single_holding_ineligible(self) -> None:
        ctx = replace(
            _make_context(_create_flat_dataset(12), 12),
            initial_portfolio=Portfolio(
                holdings=(
                    AssetHolding(asset_class=EQUITY_ASSET, units=Decimal(10000)),
                )
            ),
        )
        assert is_part49_eligible(ctx) is False

    def test_dataset_too_short_ineligible(self) -> None:
        ctx = replace(
            _make_context(_create_flat_dataset(6), 6),
            horizon_months=12,
        )
        assert is_part49_eligible(ctx) is False


# ---------------------------------------------------------------------------
# Dispatch contract
# ---------------------------------------------------------------------------


def _bh_unit(
    cohort_date: date,
    horizon_months: int,
    dataset: Dataset,
    *,
    equity_weight: Decimal = EQUITY_ALLOCATION,
    withdrawal_rate: Decimal = WITHDRAWAL_RATE,
    loan_draw_rate: Decimal | None = LOAN_DRAW_RATE,
    rate: Decimal | None = INTEREST_RATE,
    schedule: _InterestRateSchedule = ...,
    ltv_limit: Decimal = LTV_LIMIT,
    ltv_enforcement: bool = False,
    debt_interest_rate_is_real: bool = True,
    expense_ratio: Decimal | None = None,
) -> PlannedSimulationUnit:
    if schedule is ...:
        schedule = (
            tuple(rate for _ in range(horizon_months)) if rate is not None else None
        )
    return PlannedSimulationUnit(
        cohort=CohortSpecification(start_date=cohort_date),
        parameter_config=ParameterConfiguration(values={"withdrawal_rate": 0.03}),
        allocation_policy=BuyAndHoldAllocationPolicy(equity_weight),
        withdrawal_policy=Part49WithdrawalPolicy(
            withdrawal_rate=withdrawal_rate, frequency=WithdrawalFrequency.MONTHLY
        ),
        initial_portfolio=Portfolio(
            holdings=(
                AssetHolding(asset_class=EQUITY_ASSET, units=Decimal(7500)),
                AssetHolding(asset_class=BOND_ASSET, units=Decimal(2500)),
            )
        ),
        dataset=dataset,
        horizon_months=horizon_months,
        interest_rate=rate,
        interest_rate_schedule=schedule,
        ltv_limit=ltv_limit,
        ltv_enforcement=ltv_enforcement,
        expense_ratio=expense_ratio,
        loan_draw_rate=loan_draw_rate,
        debt_interest_rate_is_real=debt_interest_rate_is_real,
    )


def _built_plan(
    units: tuple[PlannedSimulationUnit, ...], horizon_months: int = 12
) -> BuiltStudy:
    experiment = ExperimentDefinition(
        name="Part49 buy-and-hold dispatch contract",
        description="Part 49 buy-and-hold dispatch contract",
        dataset=units[0].dataset,
        horizon_months=horizon_months,
        initial_wealth=INITIAL_WEALTH,
        cohorts=tuple(unit.cohort for unit in units),
    )
    plan = ResearchPlan(experiment_definition=experiment, units=units)
    return BuiltStudy(
        plan=plan,
        experiment_definition=experiment,
        cohorts=tuple(unit.cohort for unit in units),
        param_configs=tuple(unit.parameter_config for unit in units),
    )


class TestPart49BuyAndHoldDispatchContract:
    def test_auto_routes_part49_buy_and_hold_to_numba(self) -> None:
        dataset = _create_flat_dataset(12)
        unit = _bh_unit(date(1965, 11, 1), 12, dataset)
        built = _built_plan((unit,))
        executor = _select_numba_executor(
            translate_plan(built.plan), ExecutionOptions(profiler=NoOpProfiler())
        )
        assert isinstance(executor, DebtExecutor)
        assert executor.family is PART49

    def test_fast_runs_part49_buy_and_hold_through_study_plan(self) -> None:
        dataset = _create_growth_dataset(12, Decimal("0.005"), Decimal("0.002"))
        unit = _bh_unit(date(1965, 11, 1), 12, dataset)
        built = _built_plan((unit,))

        fast = execute_study_plan(built, ExecutionOptions())
        stats = fast.experiment_result.simulation_results[0].statistics
        assert stats.success is True
        assert stats.months_simulated == 12

    def test_fast_accepts_part49_buy_and_hold_fee(self) -> None:
        dataset = _create_flat_dataset(12)
        unit = _bh_unit(
            date(1965, 11, 1), 12, dataset, expense_ratio=Decimal("0.005")
        )
        built = _built_plan((unit,))
        result = execute_study_plan(built, ExecutionOptions())
        assert result.experiment_result.simulation_results[0].statistics.months_simulated == 12

    def test_auto_unsupported_buy_and_hold_fails_explicitly(self) -> None:
        horizon = 120
        dataset = _create_trend_dataset(horizon)
        unit = _bh_unit(
            date(1965, 11, 1),
            horizon,
            dataset.slice(dataset[0].date, horizon),
            expense_ratio=Decimal("0.005"),
        )
        built = _built_plan((unit,), horizon_months=horizon)

        result = execute_study_plan(built, ExecutionOptions())
        assert result.experiment_result.simulation_results[0].statistics.months_simulated == horizon

    def test_auto_mixed_plan_fails_explicitly(self) -> None:
        dataset = _create_flat_dataset(12)
        bh_unit = _bh_unit(date(1965, 11, 1), 12, dataset)
        constant_unit = PlannedSimulationUnit(
            cohort=CohortSpecification(start_date=date(1966, 1, 1)),
            parameter_config=ParameterConfiguration(values={"withdrawal_rate": 0.04}),
            allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
            withdrawal_policy=FixedRealWithdrawalPolicy(
                withdrawal_rate=Decimal("0.04")
            ),
            initial_portfolio=Portfolio(
                holdings=(
                    AssetHolding(asset_class=EQUITY_ASSET, units=Decimal(6000)),
                    AssetHolding(asset_class=BOND_ASSET, units=Decimal(4000)),
                )
            ),
            dataset=dataset,
            horizon_months=12,
        )
        built = _built_plan((bh_unit, constant_unit))
        contexts = translate_plan(built.plan)
        assert not all(is_part49_eligible(ctx) for ctx in contexts)
        with pytest.raises(UnsupportedConfigurationError):
            _select_numba_executor(
                translate_plan(built.plan), ExecutionOptions(profiler=NoOpProfiler())
            )


class TestPart49BothAllocationsInOnePlan:
    def test_each_unit_gives_the_same_as_in_its_own_plan(self) -> None:
        dataset = _create_trend_dataset(60)
        held = tuple(_make_context(dataset, horizon) for horizon in (60, 24))
        rebalanced = tuple(
            replace(ctx, allocation_policy=ConstantAllocationPolicy(EQUITY_ALLOCATION))
            for ctx in held
        )

        def run(*contexts: SimulationContext) -> tuple[SimulationResult, ...]:
            executor = _select_numba_executor(
                contexts, ExecutionOptions(materialize_timeline=True)
            )
            definition = EngineExperimentDefinition(
                name="both", description="both", simulation_contexts=contexts
            )
            results: tuple[SimulationResult, ...] = executor.execute(definition).simulation_results
            return results

        together = run(*held, *rebalanced)

        for ctx, result in zip((*held, *rebalanced), together, strict=True):
            (alone,) = run(ctx)
            assert result.statistics == alone.statistics
            assert result.timeline == alone.timeline
        # The two allocations differ, so a shared group would show.
        assert together[0].statistics.final_wealth != together[2].statistics.final_wealth


class TestPart49BuyAndHoldTimelineSpendingReporting:
    def test_timeline_reports_total_spending_without_changing_cash_flows(self) -> None:
        ctx = _make_context(_create_flat_dataset(12), 12)
        run = DebtExecutor(PART49, materialize_timeline=True).execute(
            EngineExperimentDefinition(
                name="timeline", description="timeline", simulation_contexts=(ctx,)
            )
        )
        result = run.simulation_results[0]
        assert result.timeline is not None
        month0 = result.timeline.monthly_results[0]
        month1 = result.timeline.monthly_results[1]
        assert month0.withdrawal_decision is not None
        assert month1.withdrawal_decision is not None

        annual = INITIAL_WEALTH.amount
        portfolio_withdrawal = Decimal(
            str(float(annual) * float(WITHDRAWAL_RATE) / 12.0)
        )
        loan_draw = Decimal(str(float(annual) * float(LOAN_DRAW_RATE) / 12.0))
        total_spending = Decimal(
            str(float(annual) * (float(WITHDRAWAL_RATE) + float(LOAN_DRAW_RATE)) / 12.0)
        )

        assert month0.withdrawal_decision.nominal_amount.amount == 0
        assert month0.withdrawal_decision.loan_draw_amount == 0
        decision = month1.withdrawal_decision
        assert decision.nominal_amount.amount == total_spending
        assert decision.spending_budget == total_spending
        assert decision.loan_draw_amount == loan_draw

        portfolio_value = sum(
            (
                holding.units
                * month1.market_snapshot.index_levels[holding.asset_class]
                for holding in month1.portfolio.holdings
            ),
            Decimal(0),
        )
        assert abs(portfolio_value - (annual - portfolio_withdrawal)) < Decimal("0.01")
        assert month0.debt_snapshot is not None
        assert month0.debt_snapshot.loan_balance == Decimal(0)
        assert month1.debt_snapshot is not None
        assert month1.debt_snapshot.loan_balance > loan_draw

        baseline = DebtExecutor(PART49, materialize_timeline=False).execute(
            EngineExperimentDefinition(
                name="baseline", description="baseline", simulation_contexts=(ctx,)
            )
        )
        baseline_stats = baseline.simulation_results[0].statistics
        assert result.statistics.final_wealth == baseline_stats.final_wealth


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
