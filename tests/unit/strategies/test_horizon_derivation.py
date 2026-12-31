"""Horizon derivation matches isolated runs exactly for every supported family."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from decimal import Decimal

import numpy as np
import pytest
from numpy.typing import NDArray

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.cash_flow import ExternalCashFlowSchedule
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import Portfolio
from fbf.core.domain.policies import (
    AllocationPolicy,
    BuyAndHoldAllocationPolicy,
    ConstantAllocationPolicy,
    ConstantWithdrawalPolicy,
    FixedRealWithdrawalPolicy,
    Part49WithdrawalPolicy,
    Part52WithdrawalPolicy,
    WithdrawalPolicy,
)
from fbf.core.domain.policies.frequency import WithdrawalFrequency
from fbf.core.domain.policies.glidepath import (
    GlidepathAllocationPolicy,
    GlidepathCadence,
)
from fbf.core.execution.pipeline.executor import SimulationExecutor
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    SimulationResult,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.strategies import (
    _debt_execution,
    numba_executor,
    part49_numba_executor as part49_numba_executor_module,
    part52_numba_executor as part52_numba_executor_module,
)
from fbf.core.execution.strategies._market_cache import MarketCache
from fbf.core.execution.strategies._numba_results import (
    SimulatedPath,
    derive_shorter_path,
    path_drawdown,
)
from fbf.core.execution.strategies.drawdown import (
    FlowTiming,
    flows_from_timeline_net_cash_flows,
)
from fbf.core.execution.strategies.drawdown_adapter import (
    DrawdownResult,
    withdrawals_as_contribution_flows,
)
from fbf.core.execution.strategies.numba_executor import NumbaSimulationExecutor
from fbf.core.execution.strategies.part49_buy_and_hold_numba_executor import (
    Part49BuyAndHoldNumbaExecutor,
)
from fbf.core.execution.strategies.part49_numba_executor import Part49NumbaExecutor
from fbf.core.execution.strategies.part52_numba_executor import Part52NumbaExecutor
from fbf.core.study.builder import build_initial_portfolio
from tests.integration.test_part49_buy_and_hold_numba_executor import (
    _create_varying_dataset as _bh_varying_dataset,
    _make_context as _bh_context,
)
from tests.integration.test_part49_numba_executor import (
    _create_varying_dataset as _debt_varying_dataset,
    _make_context as _part49_context,
)
from tests.integration.test_part52_numba_executor import _make_context as _part52_context

_EQ = AssetClass(id="equity", name="", description="")
_BD = AssetClass(id="bond", name="", description="")
_WEALTH = Decimal(1000000)
_HORIZONS = (1, 2, 7, 13)


def _market(
    horizon: int,
    *,
    underwater_pattern: tuple[int, ...] = (),
) -> Dataset:
    periods = horizon - 1
    equity_returns = [
        Decimal("1.012") if m % 5 else Decimal("0.994") for m in range(periods)
    ]
    bond_returns = [
        Decimal("1.003") if m % 3 else Decimal("1.001") for m in range(periods)
    ]
    equity_price = Decimal(100)
    bond_price = Decimal(100)
    current = date(2000, 1, 1)
    snapshots = []
    for m in range(horizon):
        underwater = any(m % modulus == 0 for modulus in underwater_pattern)
        snapshots.append(
            MarketSnapshot(
                date=current,
                index_levels={_EQ: equity_price, _BD: bond_price},
                inflation=Decimal(0),
                inflation_cumulative=Decimal(0),
                is_ath=not underwater,
                is_underwater=underwater,
                running_ath=(
                    equity_price if not underwater else equity_price * Decimal("1.25")
                ),
            )
        )
        if m < periods:
            equity_price *= equity_returns[m]
            bond_price *= bond_returns[m]
            current = date(
                current.year + (current.month // 12),
                current.month % 12 + 1,
                1,
            )
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def _generic_context(
    dataset: Dataset,
    horizon: int,
    portfolio: Portfolio,
    allocation_policy: AllocationPolicy,
    withdrawal_policy: WithdrawalPolicy,
    *,
    expense_ratio: Decimal | None = None,
    external_cash_flow_schedule: ExternalCashFlowSchedule | None = None,
) -> SimulationContext:
    start = dataset[0].date
    return SimulationContext(
        experiment_name="horizon-derivation",
        cohort=f"c-{horizon}",
        start_date=start,
        horizon_months=horizon,
        initial_wealth=Money(_WEALTH, Currency.EUR),
        initial_portfolio=portfolio,
        dataset=dataset.slice(start, horizon),
        allocation_policy=allocation_policy,
        withdrawal_policy=withdrawal_policy,
        expense_ratio=expense_ratio,
        external_cash_flow_schedule=external_cash_flow_schedule,
    )


def _execute(
    executor: SimulationExecutor, contexts: Sequence[SimulationContext]
) -> tuple[SimulationResult, ...]:
    definition = EngineExperimentDefinition(
        name="horizon-derivation",
        description="horizon derivation",
        simulation_contexts=tuple(contexts),
    )
    return tuple(executor.execute(definition).simulation_results)


def _assert_equal(actual: SimulationResult, expected: SimulationResult) -> None:
    assert actual.statistics == expected.statistics
    assert actual.timeline == expected.timeline


def _generic_contexts(family: str, horizons: Sequence[int]) -> list[SimulationContext]:
    dataset = _market(max(horizons))
    portfolio = build_initial_portfolio(Money(_WEALTH, Currency.EUR), dataset)
    expense: Decimal | None = None
    schedule: ExternalCashFlowSchedule | None = None
    allowed = tuple(horizons)
    if family == "constant":
        allocation: AllocationPolicy = ConstantAllocationPolicy(Decimal("0.62"))
        withdrawal: WithdrawalPolicy = FixedRealWithdrawalPolicy(Decimal("0.035"))
        expense = Decimal("0.0005")
    elif family == "constant-external":
        allocation = ConstantAllocationPolicy(Decimal("0.58"))
        withdrawal = FixedRealWithdrawalPolicy(Decimal("0.03"))
        schedule = ExternalCashFlowSchedule(
            start_period=0,
            end_period=1,
            monthly_amount=Money(Decimal(500), Currency.EUR),
        )
        allowed = tuple(horizon for horizon in horizons if horizon >= 2)
    elif family == "constant-nominal":
        allocation = ConstantAllocationPolicy(Decimal("0.57"))
        withdrawal = ConstantWithdrawalPolicy(Decimal("0.04"))
    elif family in ("buy-and-hold", "buy-and-hold-annual"):
        allocation = BuyAndHoldAllocationPolicy(Decimal("0.68"))
        withdrawal = FixedRealWithdrawalPolicy(
            Decimal("0.035"),
            frequency=(
                WithdrawalFrequency.ANNUAL
                if family.endswith("-annual")
                else WithdrawalFrequency.MONTHLY
            ),
        )
        expense = Decimal("0.0005")
    elif family == "glidepath-passive":
        allocation = GlidepathAllocationPolicy(
            start_equity=Decimal("0.50"),
            end_equity=Decimal("0.85"),
            slope=Decimal("0.01"),
            mode="passive",
            cadence=GlidepathCadence.MONTHLY,
        )
        withdrawal = FixedRealWithdrawalPolicy(Decimal("0.035"))
        expense = Decimal("0.0005")
    elif family == "glidepath-active":
        allocation = GlidepathAllocationPolicy(
            start_equity=Decimal("0.50"),
            end_equity=Decimal("0.85"),
            slope=Decimal("0.01"),
            mode="active",
            cadence=GlidepathCadence.MONTHLY,
        )
        withdrawal = FixedRealWithdrawalPolicy(Decimal("0.035"))
    else:
        raise AssertionError(f"unknown generic family: {family}")
    return [
        _generic_context(
            dataset,
            horizon,
            portfolio,
            allocation,
            withdrawal,
            expense_ratio=expense,
            external_cash_flow_schedule=schedule,
        )
        for horizon in allowed
    ]


_GENERIC_FAMILIES = (
    "constant",
    "constant-external",
    "constant-nominal",
    "buy-and-hold",
    "buy-and-hold-annual",
    "glidepath-passive",
    "glidepath-active",
)


@pytest.mark.parametrize("family", _GENERIC_FAMILIES)
def test_generic_family_horizons_match_isolated_runs(family: str) -> None:
    contexts = _generic_contexts(family, _HORIZONS)
    horizons = [context.horizon_months for context in contexts]
    if family == "constant-external":
        assert 1 not in horizons
        assert 2 in horizons
    else:
        assert 1 in horizons
        assert 2 in horizons
    executor = NumbaSimulationExecutor(materialize_timeline=True)
    together = _execute(executor, contexts)
    for index, context in enumerate(contexts):
        alone = _execute(
            NumbaSimulationExecutor(materialize_timeline=True), (context,)
        )
        _assert_equal(together[index], alone[0])
    report = executor.report
    assert report is not None
    assert report.groups == 1
    assert report.longest_path_evaluations == 1
    assert report.month_work == max(horizons)
    assert report.month_work < sum(horizons)


def _new_debt_executor(
    family: str, materialize_timeline: bool = True
) -> SimulationExecutor:
    if family == "part49":
        return Part49NumbaExecutor(materialize_timeline=materialize_timeline)
    if family == "part49-buy-and-hold":
        return Part49BuyAndHoldNumbaExecutor(materialize_timeline=materialize_timeline)
    if family == "part52":
        return Part52NumbaExecutor(materialize_timeline=materialize_timeline)
    raise AssertionError(f"unknown debt family: {family}")


def _debt_contexts(
    family: str, horizons: Sequence[int]
) -> list[SimulationContext]:
    longest = max(horizons)
    schedule = tuple(
        Decimal("0.01") + Decimal(month % 4) * Decimal("0.005")
        for month in range(longest)
    )
    if family == "part49":
        dataset = _debt_varying_dataset(longest)
        return [
            _part49_context(
                dataset.slice(dataset[0].date, horizon),
                horizon,
                interest_rate_schedule=schedule,
            )
            for horizon in horizons
        ]
    if family == "part49-buy-and-hold":
        dataset = _bh_varying_dataset(longest)
        return [
            _bh_context(
                dataset,
                horizon,
                interest_rate_schedule=schedule,
            )
            for horizon in horizons
        ]
    if family == "part52":
        dataset = _debt_varying_dataset(longest)
        return [
            _part52_context(
                dataset.slice(dataset[0].date, horizon),
                horizon,
                interest_rate_schedule=schedule,
            )
            for horizon in horizons
        ]
    raise AssertionError(f"unknown debt family: {family}")


@pytest.mark.parametrize("family", ["part49", "part49-buy-and-hold", "part52"])
def test_debt_family_horizons_match_isolated_runs(family: str) -> None:
    contexts = _debt_contexts(family, _HORIZONS)
    horizons = [context.horizon_months for context in contexts]
    assert 1 in horizons
    assert 2 in horizons
    together = _execute(_new_debt_executor(family), contexts)
    for index, context in enumerate(contexts):
        alone = _execute(_new_debt_executor(family), (context,))
        _assert_equal(together[index], alone[0])


@pytest.mark.parametrize("family", ["part49", "part52"])
@pytest.mark.parametrize(
    ("changed_rate", "expected_groups"),
    [
        (Decimal("0.120000000000000013"), 2),
        (Decimal("0.120000000000000001"), 1),
    ],
)
def test_debt_rate_clusters_match_kernel_float_precision(
    family: str, changed_rate: Decimal, expected_groups: int
) -> None:
    base = _debt_contexts(family, (12,))[0]
    first_schedule = (Decimal("0.12"),) * base.horizon_months
    second_schedule = list(first_schedule)
    second_schedule[5] = changed_rate
    contexts = (
        replace(base, interest_rate_schedule=first_schedule),
        replace(base, interest_rate_schedule=tuple(second_schedule)),
    )
    family_definition = (
        part49_numba_executor_module._FAMILY
        if family == "part49"
        else part52_numba_executor_module._FAMILY
    )
    first_rates = np.array(
        [float(rate) for rate in family_definition.monthly_rates(contexts[0], 12)],
        dtype=np.float64,
    )
    second_rates = np.array(
        [float(rate) for rate in family_definition.monthly_rates(contexts[1], 12)],
        dtype=np.float64,
    )
    assert np.array_equal(first_rates, second_rates) is (expected_groups == 1)

    executor = _new_debt_executor(family)
    together = _execute(executor, contexts)
    assert isinstance(executor, (Part49NumbaExecutor, Part52NumbaExecutor))
    assert executor.report is not None
    assert executor.report.groups == expected_groups
    for index, context in enumerate(contexts):
        alone = _execute(_new_debt_executor(family), (context,))
        _assert_equal(together[index], alone[0])


@pytest.mark.parametrize("family", ["part49", "part52"])
def test_debt_simulation_receives_float64_monthly_rates(
    family: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    contexts = _debt_contexts(family, (2, 7))
    family_module = (
        part49_numba_executor_module
        if family == "part49"
        else part52_numba_executor_module
    )
    original_family: _debt_execution.DebtFamily = family_module._FAMILY
    received: dict[int, NDArray[np.float64]] = {}

    def recording_simulate(
        market: MarketCache,
        context: SimulationContext,
        horizon: int,
        rates: NDArray[np.float64],
        materialize_timeline: bool,
    ) -> SimulatedPath:
        received[horizon] = rates
        return original_family.simulate(
            market, context, horizon, rates, materialize_timeline
        )

    monkeypatch.setattr(
        family_module,
        "_FAMILY",
        replace(original_family, simulate=recording_simulate),
    )
    _execute(_new_debt_executor(family), contexts)

    assert set(received) == {2, 7}
    full_rates = np.array(
        [
            float(rate)
            for rate in original_family.monthly_rates(contexts[-1], 7)
        ],
        dtype=np.float64,
    )
    for horizon, rates in received.items():
        assert rates.dtype == np.float64
        np.testing.assert_array_equal(rates, full_rates[:horizon])


def _depleting(policy: WithdrawalPolicy) -> WithdrawalPolicy:
    """Return the same kind of policy with a rate that empties the portfolio in months."""
    rate = Decimal("1.6")
    if isinstance(policy, FixedRealWithdrawalPolicy):
        if policy.frequency is WithdrawalFrequency.ANNUAL:
            rate = Decimal("0.8")  # the second annual withdrawal cannot be paid
        return FixedRealWithdrawalPolicy(rate, frequency=policy.frequency)
    if isinstance(policy, Part49WithdrawalPolicy):
        return Part49WithdrawalPolicy(withdrawal_rate=rate)
    if isinstance(policy, Part52WithdrawalPolicy):
        return Part52WithdrawalPolicy(
            withdrawal_rate=rate,
            borrow_pct=policy.borrow_pct,
            drawdown_threshold=policy.drawdown_threshold,
        )
    raise AssertionError(f"unsupported depleted policy: {type(policy).__name__}")


@pytest.mark.parametrize(
    "family",
    [
        *(family for family in _GENERIC_FAMILIES if family != "constant-nominal"),
        "part49",
        "part49-buy-and-hold",
        "part52",
    ],
)
def test_failing_family_horizons_match_isolated_runs(family: str) -> None:
    """Horizons on both sides of the failure month; constant nominal never depletes."""
    generic = family in _GENERIC_FAMILIES
    horizons = range(2, 16)
    contexts = [
        replace(context, withdrawal_policy=_depleting(context.withdrawal_policy))
        for context in (_generic_contexts if generic else _debt_contexts)(family, horizons)
    ]

    def executor() -> SimulationExecutor:
        if generic:
            return NumbaSimulationExecutor(materialize_timeline=True)
        return _new_debt_executor(family)

    together = _execute(executor(), contexts)
    failure = together[-1].statistics.failure_month
    assert failure is not None
    assert 2 < failure < 14
    assert together[0].statistics.failure_month is None
    for result, context in zip(together, contexts, strict=True):
        _assert_equal(result, _execute(executor(), (context,))[0])


@pytest.mark.parametrize("depleting", [False, True])
@pytest.mark.parametrize("family", [*_GENERIC_FAMILIES, "part49", "part49-buy-and-hold", "part52"])
def test_float_flows_equal_the_decimal_amounts(
    family: str, depleting: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No tolerance: the timeline and the drawdown must read the same amounts."""
    generic = family in _GENERIC_FAMILIES
    contexts = (_generic_contexts if generic else _debt_contexts)(family, (2, 30))
    if depleting and family != "constant-nominal":
        contexts = [
            replace(context, withdrawal_policy=_depleting(context.withdrawal_policy))
            for context in contexts
        ]
    paths: list[SimulatedPath] = []

    def recording(path: SimulatedPath) -> DrawdownResult:
        paths.append(path)
        return path_drawdown(path)

    monkeypatch.setattr(numba_executor, "path_drawdown", recording)
    monkeypatch.setattr(_debt_execution, "path_drawdown", recording)
    statistics = []
    for materialize in (True, False):
        executor = (
            NumbaSimulationExecutor(materialize_timeline=materialize)
            if generic
            else _new_debt_executor(family, materialize)
        )
        statistics.append([result.statistics for result in _execute(executor, contexts)])
    assert statistics[0] == statistics[1]
    assert len(paths) == (2 if generic else 4)
    for path in paths:
        months = path.months_simulated
        expected = (
            withdrawals_as_contribution_flows(path.withdrawal_amounts[:months])
            if path.net_cash_flows is None
            else flows_from_timeline_net_cash_flows(path.net_cash_flows[:months])
        )
        assert len(expected) == months
        assert any(expected)
        assert path.flows.tolist() == list(expected)


def _growth_dataset(growths: Sequence[Decimal]) -> Dataset:
    snapshots: list[MarketSnapshot] = []
    current = date(2000, 1, 1)
    equity = Decimal(100)
    bond = Decimal(100)
    snapshots.append(
        MarketSnapshot(
            date=current,
            index_levels={_EQ: equity, _BD: bond},
            inflation=Decimal(0),
            inflation_cumulative=Decimal(0),
            is_ath=True,
            is_underwater=False,
            running_ath=equity,
        )
    )
    for growth in growths:
        equity *= growth
        bond *= growth
        current = date(
            current.year + (current.month // 12), current.month % 12 + 1, 1
        )
        snapshots.append(
            MarketSnapshot(
                date=current,
                index_levels={_EQ: equity, _BD: bond},
                inflation=Decimal(0),
                inflation_cumulative=Decimal(0),
                is_ath=True,
                is_underwater=False,
                running_ath=equity,
            )
        )
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


_FAILURE_CASES: tuple[
    tuple[str, Decimal, tuple[Decimal, ...], int | None, int | None], ...
] = (
    (
        "before-shorter",
        Decimal("6.0"),
        (
            Decimal("0.5"),
            Decimal("1.02"),
            Decimal("0.99"),
            Decimal("1.01"),
            Decimal("0.98"),
            Decimal("1.02"),
            Decimal("0.99"),
            Decimal("1.01"),
            Decimal("1.02"),
        ),
        2,
        2,
    ),
    (
        "at-shorter-boundary",
        Decimal("1.2"),
        (
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("0.01"),
            Decimal("1.02"),
            Decimal("0.99"),
            Decimal("1.01"),
            Decimal("0.98"),
            Decimal("1.02"),
        ),
        5,
        None,
    ),
    (
        "between-horizons",
        Decimal("1.2"),
        (
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("1.05"),
            Decimal("0.01"),
            Decimal("1.02"),
            Decimal("0.99"),
            Decimal("1.01"),
        ),
        7,
        None,
    ),
    (
        "never",
        Decimal("0.12"),
        (
            Decimal("1.02"),
            Decimal("0.99"),
            Decimal("1.03"),
            Decimal("0.98"),
            Decimal("1.01"),
            Decimal("1.02"),
            Decimal("0.97"),
            Decimal("1.01"),
            Decimal("1.02"),
        ),
        None,
        None,
    ),
)


@pytest.mark.parametrize(
    ("case", "rate", "growths", "long_failure", "short_failure"),
    _FAILURE_CASES,
)
def test_failure_timings_match_isolated_runs(
    case: str,
    rate: Decimal,
    growths: tuple[Decimal, ...],
    long_failure: int | None,
    short_failure: int | None,
) -> None:
    dataset = _growth_dataset(growths)
    portfolio = build_initial_portfolio(Money(_WEALTH, Currency.EUR), dataset)
    allocation = ConstantAllocationPolicy(Decimal("0.6"))
    withdrawal = FixedRealWithdrawalPolicy(rate)
    contexts = [
        _generic_context(dataset, horizon, portfolio, allocation, withdrawal)
        for horizon in (5, 10)
    ]
    executor = NumbaSimulationExecutor(materialize_timeline=True)
    together = _execute(executor, contexts)
    short_alone = _execute(
        NumbaSimulationExecutor(materialize_timeline=True), (contexts[0],)
    )[0]
    long_alone = _execute(
        NumbaSimulationExecutor(materialize_timeline=True), (contexts[1],)
    )[0]
    assert together[0].statistics.failure_month == short_failure
    assert together[1].statistics.failure_month == long_failure
    _assert_equal(together[0], short_alone)
    _assert_equal(together[1], long_alone)
    short = together[0].statistics.failure_month
    long = together[1].statistics.failure_month
    if case == "before-shorter":
        assert long is not None
        assert long < 5
    elif case == "at-shorter-boundary":
        assert long == 5
        assert short is None
    elif case == "between-horizons":
        assert long is not None
        assert 5 < long < 10
        assert short is None
    else:
        assert long is None
        assert short is None


def test_unavailable_longest_drawdown_does_not_hide_shorter_drawdown() -> None:
    path = SimulatedPath(
        values=np.array([100.0, 80.0, float("nan")], dtype=np.float64),
        final_value=float("nan"),
        failure_month=None,
        failure_state=None,
        months_simulated=3,
        withdrawal_amounts=[Decimal(0)] * 3,
        flows=np.zeros(3),
        flow_timing=FlowTiming.END,
    )
    long_drawdown = path_drawdown(path)
    assert long_drawdown.max_drawdown is None
    shorter, shorter_drawdown = derive_shorter_path(path, long_drawdown, 2)
    assert shorter.months_simulated == 2
    assert shorter.final_value == 80.0
    assert shorter.values.tolist() == [100.0, 80.0]
    assert shorter.failure_month is None
    assert shorter.failure_state is None
    assert shorter_drawdown.drawdowns[0] is None
    assert shorter_drawdown.drawdowns[1] == pytest.approx(0.2)
    assert shorter_drawdown.max_drawdown == pytest.approx(0.2)


def test_derived_single_month_has_unavailable_drawdown() -> None:
    path = SimulatedPath(
        values=np.array([100.0, 80.0, 70.0], dtype=np.float64),
        final_value=70.0,
        failure_month=None,
        failure_state=None,
        months_simulated=3,
        withdrawal_amounts=[Decimal(0)] * 3,
        flows=np.zeros(3),
        flow_timing=FlowTiming.END,
    )
    drawdown = path_drawdown(path)
    assert drawdown.max_drawdown is not None
    shorter, shorter_drawdown = derive_shorter_path(path, drawdown, 1)
    assert shorter.months_simulated == 1
    assert shorter.final_value == 100.0
    assert shorter_drawdown.drawdowns == (None,)
    assert shorter_drawdown.max_drawdown is None
