"""Annual fixed-real withdrawals against an independent Decimal oracle."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import (
    AllocationPolicy,
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
    WithdrawalFrequency,
)
from fbf.core.domain.policies.glidepath import (
    GlidepathAllocationPolicy,
    GlidepathCadence,
)
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.profiling import ExecutionProfiler
from fbf.core.execution.strategies.numba_executor import NumbaSimulationExecutor
from fbf.core.study.builder import build_initial_portfolio

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")
_GD = AssetClass(id="gold", name="", description="")
_WEALTH = Decimal(1000000)


def _make_dataset(
    n_snapshots: int,
    *,
    varying: bool = True,
    include_gold: bool = False,
) -> Dataset:
    snapshots: list[MarketSnapshot] = []
    equity = bond = gold = Decimal(100)
    current = date(1990, 1, 1)
    for m in range(n_snapshots):
        levels = {_EQ: equity, _BD: bond}
        if include_gold:
            levels[_GD] = gold
        snapshots.append(
            MarketSnapshot(
                date=current,
                index_levels=levels,
                inflation_cumulative=Decimal(0),
                running_ath=equity,
            )
        )
        if varying:
            equity_return = (
                Decimal("0.006") + Decimal((m % 5) - 2) * Decimal("0.0005")
            )
            if m % 9 == 4:
                equity_return = Decimal("-0.015")
            bond_return = Decimal("0.002") + Decimal((m % 3) - 1) * Decimal("0.0004")
            gold_return = Decimal("0.004") + Decimal((m % 7) - 3) * Decimal("0.0003")
        else:
            equity_return = bond_return = gold_return = Decimal(0)
        equity *= Decimal(1) + equity_return
        bond *= Decimal(1) + bond_return
        gold *= Decimal(1) + gold_return
        current = date(
            current.year + (current.month // 12), current.month % 12 + 1, 1
        )
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _context(
    dataset: Dataset,
    horizon: int,
    *,
    allocation_policy: AllocationPolicy,
    withdrawal_frequency: WithdrawalFrequency = WithdrawalFrequency.ANNUAL,
    withdrawal_rate: Decimal = Decimal("0.04"),
    expense_ratio: Decimal | None = Decimal("0.0005"),
    withdrawal_base: Decimal | None = None,
    external_cash_flow_schedule: ExternalCashFlowSchedule | None = None,
    final_value_target: Decimal | None = None,
    initial_wealth: Decimal = _WEALTH,
) -> SimulationContext:
    wealth = Money(initial_wealth, Currency.EUR)
    start = dataset[0].date
    return SimulationContext(
        experiment_name="annual-fixed-real",
        cohort=f"h-{horizon}",
        start_date=start,
        horizon_months=horizon,
        initial_wealth=wealth,
        initial_portfolio=build_initial_portfolio(wealth, dataset),
        dataset=dataset.slice(start, horizon),
        allocation_policy=allocation_policy,
        withdrawal_policy=FixedRealWithdrawalPolicy(
            withdrawal_rate, frequency=withdrawal_frequency
        ),
        final_value_target=final_value_target,
        withdrawal_base=(
            None
            if withdrawal_base is None
            else Money(withdrawal_base, Currency.EUR)
        ),
        external_cash_flow_schedule=external_cash_flow_schedule,
        expense_ratio=expense_ratio,
    )


@dataclass(frozen=True)
class _OracleResult:
    final_value: Decimal
    success: bool
    failure_month: int | None
    months_simulated: int
    values: tuple[Decimal, ...]
    withdrawals: tuple[Decimal, ...]
    net_cash_flows: tuple[Decimal, ...] | None


def _glidepath_weights(
    policy: GlidepathAllocationPolicy,
    dataset: Dataset,
    periods: int,
) -> list[Decimal]:
    flags: list[bool] = []
    if policy.mode == "active":
        snapshots = dataset.snapshots[:periods]
        has_cpi = any(snapshot.inflation_cumulative != 0 for snapshot in snapshots)
        peak = Decimal(0)
        for snapshot in snapshots:
            level = next(
                value
                for asset, value in snapshot.index_levels.items()
                if asset.id == "equity"
            )
            if has_cpi:
                level *= snapshot.inflation_cumulative
            peak = max(peak, level)
            flags.append(level < peak)
    weights: list[Decimal] = []
    underwater = 0
    for m in range(periods):
        if policy.cadence is GlidepathCadence.ANNUAL:
            advancement = m // 12
        elif policy.mode == "passive":
            advancement = m
        else:
            underwater += 1 if flags[m] else 0
            advancement = underwater
        weights.append(
            min(policy.start_equity + policy.slope * advancement, policy.end_equity)
        )
    return weights


def _constant_weights(
    policy: ConstantAllocationPolicy, asset_classes: tuple[AssetClass, ...]
) -> tuple[Decimal, ...]:
    if policy.allocations is not None:
        by_id = dict(policy.allocations)
        return tuple(by_id[asset_class.id] for asset_class in asset_classes)
    equity_weight = policy.equity_allocation
    assert equity_weight is not None
    return tuple(
        equity_weight
        if asset_class.id == "equity"
        else Decimal(1) - equity_weight
        for asset_class in asset_classes
    )


def _oracle(context: SimulationContext) -> _OracleResult:
    policy = context.withdrawal_policy
    assert isinstance(policy, FixedRealWithdrawalPolicy)
    allocation = context.allocation_policy
    snapshots = context.dataset.snapshots
    horizon = context.horizon_months
    periods = horizon - 1
    asset_classes = tuple(
        holding.asset_class for holding in context.initial_portfolio.holdings
    )
    initial_value = sum(
        (
            holding.units * snapshots[0].index_levels[holding.asset_class]
            for holding in context.initial_portfolio.holdings
        ),
        Decimal(0),
    )
    if isinstance(allocation, GlidepathAllocationPolicy):
        default_base = context.initial_wealth.amount
        weights = _glidepath_weights(allocation, context.dataset, periods)
        constant_weights: tuple[Decimal, ...] | None = None
    else:
        assert isinstance(allocation, ConstantAllocationPolicy)
        default_base = initial_value
        constant_weights = _constant_weights(allocation, asset_classes)
        weights = []
    base = (
        context.withdrawal_base.amount
        if context.withdrawal_base is not None
        else default_base
    )
    interval = 12 if policy.frequency is WithdrawalFrequency.ANNUAL else 1
    due_amount = (
        base * policy.withdrawal_rate
        if interval == 12
        else base * policy.withdrawal_rate / Decimal(12)
    )
    fee_monthly = (context.expense_ratio or Decimal(0)) / Decimal(12)
    schedule = context.external_cash_flow_schedule
    value = initial_value
    values = [initial_value]
    withdrawals = [Decimal(0)]
    net_cash_flows: list[Decimal] | None = (
        [Decimal(0)] if schedule is not None else None
    )
    for m in range(periods):
        due = due_amount if m % interval == 0 else Decimal(0)
        external = schedule.amount_at(m).amount if schedule is not None else Decimal(0)
        net_cash_flow = due - external
        if net_cash_flow > value:
            failure_month = m + 1
            return _OracleResult(
                final_value=Decimal(0),
                success=False,
                failure_month=failure_month,
                months_simulated=failure_month,
                values=tuple(values),
                withdrawals=tuple(withdrawals),
                net_cash_flows=(
                    None if net_cash_flows is None else tuple(net_cash_flows)
                ),
            )
        if isinstance(allocation, GlidepathAllocationPolicy):
            equity_class = next(
                asset_class for asset_class in asset_classes if asset_class.id == "equity"
            )
            bond_class = next(
                asset_class for asset_class in asset_classes if asset_class.id != "equity"
            )
            equity_return = (
                snapshots[m + 1].index_levels[equity_class]
                / snapshots[m].index_levels[equity_class]
            )
            bond_return = (
                snapshots[m + 1].index_levels[bond_class]
                / snapshots[m].index_levels[bond_class]
            )
            weight = weights[m]
            growth = weight * equity_return + (Decimal(1) - weight) * bond_return
        else:
            assert constant_weights is not None
            growth = sum(
                (
                    weight
                    * (
                        snapshots[m + 1].index_levels[asset_class]
                        / snapshots[m].index_levels[asset_class]
                    )
                    for asset_class, weight in zip(
                        asset_classes, constant_weights, strict=True
                    )
                ),
                Decimal(0),
            )
        value = (value - net_cash_flow) * (growth - fee_monthly)
        values.append(value)
        withdrawals.append(due)
        if net_cash_flows is not None:
            net_cash_flows.append(net_cash_flow)
    success = True
    if (
        context.final_value_target is not None
        and value < context.final_value_target * context.initial_wealth.amount
    ):
        success = False
    return _OracleResult(
        final_value=value,
        success=success,
        failure_month=None,
        months_simulated=horizon,
        values=tuple(values),
        withdrawals=tuple(withdrawals),
        net_cash_flows=None if net_cash_flows is None else tuple(net_cash_flows),
    )


def _run(
    contexts: Sequence[SimulationContext], *, materialize: bool = True
) -> tuple[tuple[SimulationResult, ...], dict[str, int | float]]:
    profiler = ExecutionProfiler()
    executor = NumbaSimulationExecutor(materialize_timeline=materialize, profiler=profiler)
    definition = EngineExperimentDefinition(
        name="annual-fixed-real",
        description="annual fixed-real oracle",
        simulation_contexts=tuple(contexts),
    )
    run = executor.execute(definition)
    return run.simulation_results, profiler.get_report().metrics


def _assert_decimal_close(actual: Decimal, expected: Decimal) -> None:
    tolerance = max(abs(expected), Decimal(1)) * Decimal("1e-9")
    assert abs(actual - expected) <= tolerance, (actual, expected)


def _assert_matches_oracle(result: SimulationResult, expected: _OracleResult) -> None:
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
        value = sum(
            (
                holding.units
                * monthly.market_snapshot.index_levels[holding.asset_class]
                for holding in monthly.portfolio.holdings
            ),
            Decimal(0),
        )
        _assert_decimal_close(value, expected.values[m])
        decision = monthly.withdrawal_decision
        assert decision is not None
        _assert_decimal_close(
            decision.nominal_amount.amount, expected.withdrawals[m]
        )
        if expected.net_cash_flows is None:
            assert monthly.net_cash_flow is None
        else:
            assert monthly.net_cash_flow is not None
            _assert_decimal_close(
                monthly.net_cash_flow.amount, expected.net_cash_flows[m]
            )


def test_annual_constant_allocation_matches_oracle() -> None:
    horizon = 49
    dataset = _make_dataset(horizon)
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
    )
    expected = _oracle(context)
    assert expected.failure_month is None
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_later_year_failure_matches_oracle() -> None:
    horizon = 61
    dataset = _make_dataset(horizon)
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_rate=Decimal("0.5"),
    )
    expected = _oracle(context)
    assert expected.failure_month is not None
    assert 13 < expected.failure_month < horizon
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_first_period_failure_matches_oracle() -> None:
    horizon = 13
    dataset = _make_dataset(horizon)
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_rate=Decimal("1.5"),
    )
    expected = _oracle(context)
    assert expected.failure_month == 1
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


@pytest.mark.parametrize(
    ("horizon", "expected_failure", "expected_success"),
    [(13, None, True), (14, 13, False)],
)
def test_annual_exact_boundary_matches_oracle(
    horizon: int,
    expected_failure: int | None,
    expected_success: bool,
) -> None:
    dataset = _make_dataset(horizon, varying=False)
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_rate=Decimal(1),
        expense_ratio=Decimal(0),
    )
    expected = _oracle(context)
    assert expected.failure_month == expected_failure
    assert expected.success is expected_success
    assert expected.final_value == Decimal(0)
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_explicit_withdrawal_base_matches_oracle() -> None:
    horizon = 25
    dataset = _make_dataset(horizon)
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_base=Decimal(500000),
    )
    expected = _oracle(context)
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


@pytest.mark.parametrize(
    "external_amount", [Decimal(2000), Decimal(-5000)]
)
def test_annual_external_schedule_matches_oracle(
    external_amount: Decimal,
) -> None:
    horizon = 27
    dataset = _make_dataset(horizon)
    schedule = ExternalCashFlowSchedule(
        start_period=2,
        end_period=15,
        monthly_amount=Money(external_amount, Currency.EUR),
        horizon_transitions=horizon - 1,
    )
    context = _context(
        dataset,
        horizon,
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        external_cash_flow_schedule=schedule,
    )
    expected = _oracle(context)
    assert expected.net_cash_flows is not None
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


@pytest.mark.parametrize("frequency", list(WithdrawalFrequency))
@pytest.mark.parametrize("rate", [Decimal("0.0437"), Decimal("0.9")])
@pytest.mark.parametrize(
    "external_amount", [Decimal(3000), Decimal("-1234.567")]
)
@pytest.mark.parametrize(
    ("start", "end"),
    [(0, 1), (0, 39), (1, 12), (11, 12), (12, 13), (12, 24), (13, 25), (38, 39)],
)
def test_net_cash_flow_is_the_withdrawal_minus_the_external_amount_of_the_month(
    start: int,
    end: int,
    external_amount: Decimal,
    rate: Decimal,
    frequency: WithdrawalFrequency,
) -> None:
    horizon = 40
    schedule = ExternalCashFlowSchedule(
        start_period=start,
        end_period=end,
        monthly_amount=Money(external_amount, Currency.EUR),
        horizon_transitions=horizon - 1,
    )
    results, _ = _run((
        _context(
            _make_dataset(horizon),
            horizon,
            allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
            withdrawal_frequency=frequency,
            withdrawal_rate=rate,
            external_cash_flow_schedule=schedule,
        ),
    ))
    # The rate of 90 % runs out of money, so its path is shorter than the schedule.
    assert results[0].statistics.success is (rate < Decimal("0.5"))

    interval = 12 if frequency is WithdrawalFrequency.ANNUAL else 1
    withdrawal = Decimal(str(float(_WEALTH) * float(rate) / (12 / interval)))
    monthly_results = results[0].timeline.monthly_results
    assert len(monthly_results) == results[0].statistics.months_simulated
    assert [
        None if monthly.net_cash_flow is None else monthly.net_cash_flow.amount
        for monthly in monthly_results
    ] == [Decimal(0)] + [
        (withdrawal if period % interval == 0 else Decimal(0))
        - schedule.amount_at(period).amount
        for period in range(len(monthly_results) - 1)
    ]


@pytest.mark.parametrize(
    ("mode", "cadence"),
    [
        ("passive", GlidepathCadence.MONTHLY),
        ("active", GlidepathCadence.MONTHLY),
        ("passive", GlidepathCadence.ANNUAL),
    ],
)
def test_annual_glidepath_matches_oracle(
    mode: str, cadence: GlidepathCadence
) -> None:
    horizon = 37
    dataset = _make_dataset(horizon)
    allocation = GlidepathAllocationPolicy(
        start_equity=Decimal("0.5"),
        end_equity=Decimal("0.9"),
        slope=Decimal("0.01"),
        mode=mode,
        cadence=cadence,
    )
    context = _context(dataset, horizon, allocation_policy=allocation)
    expected = _oracle(context)
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_glidepath_explicit_withdrawal_base_matches_oracle() -> None:
    horizon = 25
    dataset = _make_dataset(horizon)
    allocation = GlidepathAllocationPolicy(
        start_equity=Decimal("0.5"),
        end_equity=Decimal("0.9"),
        slope=Decimal("0.01"),
        mode="passive",
    )
    context = _context(
        dataset,
        horizon,
        allocation_policy=allocation,
        withdrawal_base=Decimal(500000),
    )
    expected = _oracle(context)
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_explicit_three_asset_allocation_matches_oracle() -> None:
    horizon = 25
    dataset = _make_dataset(horizon, include_gold=True)
    allocation = ConstantAllocationPolicy(
        allocations={
            "equity": Decimal("0.5"),
            "bond": Decimal("0.3"),
            "gold": Decimal("0.2"),
        }
    )
    context = _context(dataset, horizon, allocation_policy=allocation)
    expected = _oracle(context)
    results, _ = _run((context,))
    _assert_matches_oracle(results[0], expected)


def test_annual_shorter_horizons_derive_from_longest() -> None:
    dataset = _make_dataset(49)
    allocation = ConstantAllocationPolicy(Decimal("0.6"))
    horizons = (49, 25, 13, 7)
    contexts = tuple(
        _context(dataset, horizon, allocation_policy=allocation)
        for horizon in horizons
    )
    results, report = _run(contexts)
    assert report["numba_groups"] == 1
    assert report["numba_derived"] == len(contexts)
    for context, result in zip(contexts, results, strict=True):
        _assert_matches_oracle(result, _oracle(context))
        alone, _ = _run((context,))
        assert result.statistics == alone[0].statistics
        assert result.timeline == alone[0].timeline


def test_monthly_and_annual_contexts_use_distinct_groups() -> None:
    horizon = 37
    dataset = _make_dataset(horizon)
    allocation = ConstantAllocationPolicy(Decimal("0.6"))
    monthly = _context(
        dataset,
        horizon,
        allocation_policy=allocation,
        withdrawal_frequency=WithdrawalFrequency.MONTHLY,
    )
    annual = _context(
        dataset,
        horizon,
        allocation_policy=allocation,
        withdrawal_frequency=WithdrawalFrequency.ANNUAL,
    )
    results, report = _run((monthly, annual))
    assert report["numba_groups"] == 2
    _assert_matches_oracle(results[0], _oracle(monthly))
    _assert_matches_oracle(results[1], _oracle(annual))
    assert results[0].statistics != results[1].statistics
    monthly_alone, _ = _run((monthly,))
    assert results[0].statistics == monthly_alone[0].statistics
    assert results[0].timeline == monthly_alone[0].timeline
