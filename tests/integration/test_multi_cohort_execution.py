"""Integration tests for real multi-cohort research plan execution.

Verifies end-to-end execution across multiple rolling cohorts:
- Domain materialization (Dataset.slice & materialize_research_plan)
- Per-cohort dataset alignment (unit.dataset[0].date <= unit.cohort.start_date)
- Caching identity (unit_a.dataset is unit_b.dataset for same cohort)
- Stateless ResearchExecutor -> NumbaSimulationExecutor execution
- Sequential execution & parallel ProcessPoolExecutor execution
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import (
    ConstantAllocationPolicy,
    FixedRealWithdrawalPolicy,
    GlidepathAllocationPolicy,
)
from fbf.core.execution.executor import ResearchExecutor
from fbf.core.execution.pipeline.simulation import SimulationResult
from fbf.core.execution.plan_executor import execute_plan
from fbf.core.execution.strategies.numba_executor import NumbaSimulationExecutor
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.plan import ResearchPlan, materialize_research_plan

_EQUITY = AssetClass(id="equity", name="", description="")
_BOND = AssetClass(id="bond", name="", description="")


def make_large_dataset(num_months: int = 120, start_year: int = 2000) -> Dataset:
    snapshots = []
    for i in range(num_months):
        m = i + 1
        year = start_year + (m - 1) // 12
        month = ((m - 1) % 12) + 1
        snapshots.append(
            MarketSnapshot(
                date=date(year, month, 1),
                index_levels={_EQUITY: Decimal(100 + i), _BOND: Decimal("100")},
                inflation=Decimal("0.00"),
                inflation_cumulative=Decimal("1.00"),
                is_ath=True,
                is_underwater=False,
                running_ath=Decimal(100 + i),
            )
        )
    return Dataset(snapshots=snapshots, frequency="monthly")


def make_multi_cohort_experiment(horizon_months: int = 12) -> ExperimentDefinition:
    dataset = make_large_dataset(120)
    return ExperimentDefinition(
        name="multi-cohort-experiment",
        description="Multi-cohort integration test",
        dataset=dataset,
        horizon_months=horizon_months,
        initial_wealth=Money(Decimal("100000"), Currency.EUR),
        cohorts=(
            CohortSpecification(start_date=date(2000, 1, 1), id="c1"),
            CohortSpecification(start_date=date(2000, 6, 1), id="c2"),
            CohortSpecification(start_date=date(2001, 1, 1), id="c3"),
        ),
        allocation_policies=(
            ConstantAllocationPolicy(equity_allocation=Decimal("0.75")),
        ),
        withdrawal_policies=(
            FixedRealWithdrawalPolicy(withdrawal_rate=Decimal("0.04")),
        ),
    )


class TestMultiCohortExecution:
    def _make_plan(
        self,
        exp: ExperimentDefinition,
        param_configs: tuple[ParameterConfiguration, ...],
    ) -> ResearchPlan:
        return materialize_research_plan(
            experiment_def=exp,
            canonical_trajectory=exp.dataset,
            cohorts=exp.cohorts,
            param_configs=param_configs,
            horizon_resolver=lambda c: exp.horizon_months,
            policy_resolver=lambda c: (
                exp.allocation_policies[0],
                exp.withdrawal_policies[0],
            ),
        )

    def test_plan_materialization_assigns_cohort_datasets(self) -> None:
        exp = make_multi_cohort_experiment(horizon_months=12)
        param_configs = (
            ParameterConfiguration(values={"rate": 0.03}),
            ParameterConfiguration(values={"rate": 0.04}),
        )
        plan = self._make_plan(exp, param_configs)

        assert len(plan) == 6  # 3 cohorts * 2 param configs

        # Verify cohort alignment & horizon length
        for unit in plan:
            assert unit.dataset is not None
            # With ERN Part 52 baseline slicing, dataset[0] may be one month
            # before cohort.start_date when the baseline snapshot exists.
            first_date = unit.dataset[0].date
            assert first_date <= unit.cohort.start_date
            assert len(unit.dataset) == 12

        # Verify dataset identity caching per cohort
        c1_units = [u for u in plan if u.cohort.start_date == date(2000, 1, 1)]
        assert len(c1_units) == 2
        assert c1_units[0].dataset is c1_units[1].dataset

        c2_units = [u for u in plan if u.cohort.start_date == date(2000, 6, 1)]
        assert len(c2_units) == 2
        assert c2_units[0].dataset is c2_units[1].dataset

        # Different cohorts receive different dataset instances
        assert c1_units[0].dataset is not c2_units[0].dataset

    def test_sequential_multi_cohort_real_engine_execution(self) -> None:
        exp = make_multi_cohort_experiment(horizon_months=12)
        plan = self._make_plan(
            exp,
            (ParameterConfiguration(values={"rate": 0.04}),),
        )

        sim_executor = NumbaSimulationExecutor()
        research_executor = ResearchExecutor(simulation_executor=sim_executor)

        result = research_executor.execute(plan)

        assert len(result.results) == 3
        for res in result.results:
            assert res.statistics.success is True
            assert res.statistics.months_simulated == 12

    def test_active_glidepath_cohorts_match_individual_numba_runs(self) -> None:
        base = make_multi_cohort_experiment(horizon_months=12)
        nominal_prices = [
            "100", "110", "105", "115", "100", "120",
            "115", "125", "110", "130", "125", "135",
        ]
        snapshots = [
            replace(
                snapshot,
                index_levels={_EQUITY: Decimal(nominal_prices[i % 12]), _BOND: Decimal("100")},
                inflation_cumulative=Decimal("1"),
                is_ath=False,
                is_underwater=False,
                running_ath=Decimal("1000"),
            )
            for i, snapshot in enumerate(base.dataset.snapshots)
        ]
        dataset = Dataset(snapshots=snapshots, frequency="monthly")
        exp = replace(
            base,
            dataset=dataset,
            allocation_policies=(
                GlidepathAllocationPolicy(
                    Decimal("0.60"), Decimal("0.90"), Decimal("0.01"), "active"
                ),
            ),
        )
        configs = (ParameterConfiguration(values={"rate": 0.04}),)
        combined_plan = self._make_plan(exp, configs)
        combined = execute_plan(
            combined_plan,
            simulation_executor=NumbaSimulationExecutor(materialize_timeline=True),
            summary_only=False,
        )

        def weights(result: SimulationResult) -> list[Decimal]:
            timeline = result.timeline
            return [
                monthly.allocation_target.weights[_EQUITY]
                for monthly in timeline.monthly_results
                if monthly.allocation_target is not None
            ]

        for cohort, combined_result in zip(exp.cohorts, combined.results, strict=True):
            solo_exp = replace(exp, cohorts=(cohort,))
            solo_plan = self._make_plan(solo_exp, configs)
            solo = execute_plan(
                solo_plan,
                simulation_executor=NumbaSimulationExecutor(materialize_timeline=True),
                summary_only=False,
            )
            assert weights(combined_result) == weights(solo.results[0])
        assert len({tuple(weights(result)) for result in combined.results}) > 1

    def test_plan_executor_multi_cohort_execution(self) -> None:
        exp = make_multi_cohort_experiment(horizon_months=12)
        plan = self._make_plan(
            exp,
            (
                ParameterConfiguration(values={"rate": 0.03}),
                ParameterConfiguration(values={"rate": 0.04}),
            ),
        )

        result = execute_plan(
            plan,
            simulation_executor=NumbaSimulationExecutor(),
        )

        assert len(result.results) == 6
        for res in result.results:
            assert res.statistics.success is True
            assert res.statistics.months_simulated == 12
