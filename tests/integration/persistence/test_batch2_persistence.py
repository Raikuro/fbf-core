"""Regression tests for persistence schema v8 and Batch 2 corrections."""

from __future__ import annotations

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies.concrete import (
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
)
from fbf.core.execution.pipeline.simulation import (
    ExperimentDefinition as EngineExperimentDefinition,
    ExperimentRun,
    MonthlyResult,
    SimulationResult,
    SimulationStatistics,
    SimulationTimeline,
)
from fbf.core.execution.pipeline.simulation_context import SimulationContext
from fbf.core.execution.result import ResearchExecutionResult
from fbf.core.persistence.studies.sqlite import (
    PersistedPolicyNotExecutableError,
    SQLiteRepository,
)
from fbf.core.persistence.studies.sqlite.codecs import (
    AllocationPolicyCodec,
    SimulationResultCodec,
    WithdrawalPolicyCodec,
)
from fbf.core.persistence.studies.sqlite.sqlite_repository import (
    ExperimentIdentity,
    PersistenceReconstructionContext,
)
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import (
    ExperimentDefinition as StudyExperimentDefinition,
)
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.plan import PlannedSimulationUnit, ResearchPlan


class _StaticDatasetLoader:
    def __init__(self, dataset: Dataset) -> None:
        self._dataset = dataset

    def load(self) -> Dataset:
        return self._dataset


def _context(dataset: Dataset) -> PersistenceReconstructionContext:
    return PersistenceReconstructionContext(
        dataset_loader=_StaticDatasetLoader(dataset),
        policy_codecs={
            ("allocation", "AllocationPolicy"): AllocationPolicyCodec(),
            ("withdrawal", "WithdrawalPolicy"): WithdrawalPolicyCodec(),
        },
        simulation_result_codec=SimulationResultCodec(),
    )


def _dataset(asset: AssetClass, *, months: int = 3) -> Dataset:
    return Dataset(
        snapshots=tuple(
            MarketSnapshot(
                date=date(2020, month, 1),
                index_levels={asset: Decimal("100") + Decimal(month)},
                inflation=Decimal("0"),
                inflation_cumulative=Decimal("0"),
                is_ath=True,
                is_underwater=False,
                running_ath=Decimal("100") + Decimal(month),
                cape=None,
            )
            for month in range(1, months + 1)
        ),
        frequency="monthly",
    )


def _experiment(
    asset: AssetClass, dataset: Dataset
) -> StudyExperimentDefinition:
    return StudyExperimentDefinition(
        name="batch2",
        description="Batch 2 persistence regression",
        dataset=dataset,
        horizon_months=3,
        initial_wealth=Money(Decimal("100000"), Currency.EUR),
        cohorts=(CohortSpecification(start_date=dataset.start_date),),
        allocation_policies=(ConstantAllocationPolicy(Decimal("0.6")),),
        withdrawal_policies=(FixedRealWithdrawalPolicy(Decimal("0.04")),),
    )


def _unit(asset: AssetClass, dataset: Dataset) -> PlannedSimulationUnit:
    return PlannedSimulationUnit(
        cohort=CohortSpecification(start_date=dataset.start_date),
        parameter_config=ParameterConfiguration({"withdrawal_rate": "0.04"}),
        allocation_policy=ConstantAllocationPolicy(Decimal("0.6")),
        withdrawal_policy=FixedRealWithdrawalPolicy(Decimal("0.04")),
        initial_portfolio=Portfolio(
            (AssetHolding(asset_class=asset, units=Decimal("1000")),)
        ),
        dataset=dataset,
        horizon_months=3,
    )


def _monthly_result(asset: AssetClass, dataset: Dataset) -> MonthlyResult:
    snapshot = dataset.snapshots[0]
    return MonthlyResult(
        date=snapshot.date,
        period_index=0,
        market_snapshot=snapshot,
        portfolio=Portfolio(
            (AssetHolding(asset_class=asset, units=Decimal("1000")),)
        ),
        allocation=None,
        allocation_target=None,
        allocation_drift=None,
        withdrawal_decision=None,
        rebalance_result=None,
        drawdown=None,
        cumulative_return=0.0,
        cumulative_inflation=0.0,
        events=(),
        debt_snapshot=None,
        is_repayment=False,
        net_cash_flow=None,
    )


def _simulation_result(asset: AssetClass, dataset: Dataset) -> SimulationResult:
    return SimulationResult(
        timeline=SimulationTimeline((_monthly_result(asset, dataset),)),
        statistics=SimulationStatistics(
            final_wealth=Money(Decimal("100000"), Currency.EUR),
            max_drawdown=None,
            success=True,
            failure_month=None,
            failure_state=None,
            months_simulated=1,
        ),
    )


def test_plan_round_trip_preserves_asset_class_metadata(tmp_path: Path) -> None:
    asset = AssetClass(
        id="custom",
        name="Custom Asset",
        description="Non-default asset metadata",
    )
    dataset = _dataset(asset)
    experiment = _experiment(asset, dataset)
    unit = _unit(asset, dataset)
    plan = ResearchPlan(experiment_definition=experiment, units=(unit,))
    context = _context(dataset)
    repo = SQLiteRepository(str(tmp_path / "plan.db"))

    experiment_id = repo.save_experiment(
        ExperimentIdentity(name="batch2", revision="1"), experiment, context
    )
    plan_id = repo.save_plan(plan, experiment_id, context)
    loaded_plan = repo.load_plan(plan_id, context)
    loaded_unit = loaded_plan.units[0]

    assert loaded_unit.initial_portfolio == unit.initial_portfolio
    assert loaded_unit.dataset.snapshots[0].index_levels[asset] == Decimal("101")
    with pytest.raises(PersistedPolicyNotExecutableError, match="not executable"):
        loaded_unit.allocation_policy.decide(cast(Any, None))
    with pytest.raises(PersistedPolicyNotExecutableError, match="not executable"):
        loaded_unit.withdrawal_policy.decide(cast(Any, None))


def test_execution_result_round_trip_preserves_asset_class_metadata(
    tmp_path: Path,
) -> None:
    asset = AssetClass(
        id="custom",
        name="Custom Asset",
        description="Non-default asset metadata",
    )
    dataset = _dataset(asset)
    experiment = _experiment(asset, dataset)
    unit = _unit(asset, dataset)
    plan = ResearchPlan(experiment_definition=experiment, units=(unit,))
    simulation_context = SimulationContext(
        experiment_name="batch2",
        cohort="2020-01-01",
        start_date=dataset.start_date,
        horizon_months=3,
        initial_wealth=Money(Decimal("100000"), Currency.EUR),
        initial_portfolio=unit.initial_portfolio,
        dataset=dataset,
        allocation_policy=unit.allocation_policy,
        withdrawal_policy=unit.withdrawal_policy,
    )
    simulation_result = _simulation_result(asset, dataset)
    execution_result = ResearchExecutionResult(
        plan=plan,
        experiment_result=ExperimentRun(
            definition=EngineExperimentDefinition(
                name="batch2",
                description="Batch 2 persistence regression",
                simulation_contexts=(simulation_context,),
            ),
            simulation_results=(simulation_result,),
        ),
    )
    context = _context(dataset)
    repo = SQLiteRepository(str(tmp_path / "result.db"))

    experiment_id = repo.save_experiment(
        ExperimentIdentity(name="batch2", revision="1"), experiment, context
    )
    plan_id = repo.save_plan(plan, experiment_id, context)
    result_id = repo.save_execution_result(plan_id, execution_result, context, 0.1)
    loaded = repo.load_execution_result(result_id, context)

    loaded_monthly = loaded.results[0].timeline.monthly_results[0]
    assert loaded_monthly.market_snapshot.index_levels == {
        asset: Decimal("101")
    }
    assert loaded_monthly.portfolio == simulation_result.timeline.monthly_results[
        0
    ].portfolio
    with sqlite3.connect(str(tmp_path / "result.db")) as conn:
        assert conn.execute(
            "SELECT asset_class_id, name, description FROM asset_classes "
            "WHERE asset_class_id = ?",
            (asset.id,),
        ).fetchone() == (asset.id, asset.name, asset.description)


def test_persisted_policy_codecs_reject_execution() -> None:
    allocation = AllocationPolicyCodec().load({"equity_allocation": "0.6"})
    withdrawal = WithdrawalPolicyCodec().load({"withdrawal_rate": "0.04"})

    with pytest.raises(PersistedPolicyNotExecutableError, match="not executable"):
        allocation.decide(cast(Any, None))
    with pytest.raises(PersistedPolicyNotExecutableError, match="not executable"):
        withdrawal.decide(cast(Any, None))


class _TrackingConnection(sqlite3.Connection):
    closed: bool = False

    def close(self) -> None:
        self.closed = True
        super().close()


class _PragmaFailingConnection(_TrackingConnection):
    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:
        if "journal_mode" in sql:
            raise sqlite3.OperationalError("simulated PRAGMA failure")
        return super().execute(sql, parameters)


def _install_pragma_failing_connect(
    monkeypatch: pytest.MonkeyPatch, opened: list[_PragmaFailingConnection]
) -> None:
    real_connect = sqlite3.connect

    def tracking_connect(*args: Any, **kwargs: Any) -> _PragmaFailingConnection:
        kwargs["factory"] = _PragmaFailingConnection
        conn = cast(_PragmaFailingConnection, real_connect(*args, **kwargs))
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)


@pytest.mark.parametrize("connection_method", ("_connect", "_connect_immediate"))
def test_open_connection_closes_on_pragma_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connection_method: str,
) -> None:
    repo = SQLiteRepository(str(tmp_path / f"pragma-failure-{connection_method}.db"))
    opened: list[_PragmaFailingConnection] = []
    _install_pragma_failing_connect(monkeypatch, opened)

    with pytest.raises(
        sqlite3.OperationalError, match="simulated PRAGMA failure"
    ), getattr(repo, connection_method)():
        pass

    assert len(opened) == 1
    assert opened[0].closed


def test_connect_immediate_uses_begin_immediate_and_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    traces: list[str] = []
    opened: list[_TrackingConnection] = []
    real_connect = sqlite3.connect

    def tracking_connect(*args: Any, **kwargs: Any) -> _TrackingConnection:
        kwargs["factory"] = _TrackingConnection
        conn = cast(_TrackingConnection, real_connect(*args, **kwargs))
        conn.set_trace_callback(traces.append)
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    repo = SQLiteRepository(str(tmp_path / "transaction.db"))
    traces.clear()
    opened.clear()

    with repo._connect_immediate() as conn:
        conn.execute("SELECT 1")

    assert any("BEGIN IMMEDIATE" in trace.upper() for trace in traces)
    assert opened[-1].closed


def test_connect_closes_on_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[_TrackingConnection] = []
    real_connect = sqlite3.connect

    def tracking_connect(*args: Any, **kwargs: Any) -> _TrackingConnection:
        kwargs["factory"] = _TrackingConnection
        conn = cast(_TrackingConnection, real_connect(*args, **kwargs))
        opened.append(conn)
        return conn

    monkeypatch.setattr(sqlite3, "connect", tracking_connect)
    repo = SQLiteRepository(str(tmp_path / "close.db"))
    opened.clear()

    with pytest.raises(RuntimeError, match="boom"), repo._connect() as conn:
        conn.execute("SELECT 1")
        raise RuntimeError("boom")

    assert opened[-1].closed
