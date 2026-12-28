"""Shared materialization identity across study parameter configurations."""

from datetime import date
from decimal import Decimal

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import ConstantAllocationPolicy, ConstantWithdrawalPolicy
from fbf.core.study.internal.cohort.specification import CohortSpecification
from fbf.core.study.internal.experiment.definition import ExperimentDefinition
from fbf.core.study.internal.parameter.configuration import ParameterConfiguration
from fbf.core.study.plan import materialize_research_plan


def _dataset() -> Dataset:
    asset = AssetClass(id="equity", name="Equity", description="Equity")
    snapshots = []
    for month in range(1, 37):
        year, month_index = divmod(1999 * 12 + month - 1, 12)
        snapshots.append(
            MarketSnapshot(
                date=date(year, month_index + 1, 1),
                index_levels={asset: Decimal("100")},
                inflation=Decimal("0"),
                inflation_cumulative=Decimal("0"),
                is_ath=True,
                is_underwater=False,
                running_ath=Decimal("100"),
            )
        )
    return Dataset(snapshots=snapshots, frequency="monthly")


def test_units_share_dataset_and_schedule_but_not_portfolio() -> None:
    dataset = _dataset()
    cohort = CohortSpecification(start_date=date(2000, 1, 1))
    experiment = ExperimentDefinition(
        name="sharing",
        description="sharing test",
        dataset=dataset,
        horizon_months=24,
        initial_wealth=Money(Decimal("1000"), Currency.EUR),
        cohorts=(cohort,),
        allocation_policies=(ConstantAllocationPolicy(equity_allocation=Decimal("0.6")),),
        withdrawal_policies=(ConstantWithdrawalPolicy(withdrawal_rate=Decimal("0.03")),),
    )
    configs = (
        ParameterConfiguration({"withdrawal_rate": 0.03, "horizon_years": 1}),
        ParameterConfiguration({"withdrawal_rate": 0.04, "horizon_years": 1}),
        ParameterConfiguration({"withdrawal_rate": 0.03, "horizon_years": 2}),
    )
    plan = materialize_research_plan(
        experiment,
        dataset,
        (cohort,),
        configs,
        horizon_resolver=lambda config: int(config.values["horizon_years"]) * 12,
        policy_resolver=lambda config: (
            ConstantAllocationPolicy(equity_allocation=Decimal("0.6")),
            ConstantWithdrawalPolicy(
                withdrawal_rate=Decimal(str(config.values["withdrawal_rate"]))
            ),
        ),
        ffr_rates=tuple(
            (date(year, month, 1), Decimal("0.04"))
            for year in range(2000, 2003)
            for month in range(1, 13)
        ),
        ffr_spread=Decimal("0.005"),
    )

    short_a, short_b, long = plan.units
    assert short_a.initial_portfolio is not short_b.initial_portfolio
    assert short_a.dataset is short_b.dataset
    assert short_a.interest_rate_schedule is short_b.interest_rate_schedule
    assert short_a.interest_rate_schedule is not long.interest_rate_schedule
