from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from fbf.core import (
    HighestRate,
    StudyConfiguration,
    StudyDefinition,
    build_study_plan,
    execute_study_plan,
    highest_withdrawal_rates,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.optimization import EvaluationOutcome, SWROptimizer

_DATA_DIR = "data/inputs/ern"
_WEALTH = Money(Decimal(1000000), Currency.EUR)


def _find(successes: list[int], target: str = "0.95", rates: Any = (0.03, 0.04, 0.05)) -> Any:
    configurations = [{"withdrawal_rate": rate, "horizon_years": 30} for rate in rates]
    (result,) = highest_withdrawal_rates(configurations, successes, 100, Decimal(target))
    return result


def test_the_target_itself_is_reached() -> None:
    assert _find([100, 95, 94]) == HighestRate(
        parameters={"horizon_years": 30},
        withdrawal_rate=Decimal("0.04"),
        configuration_index=1,
        next_rate=Decimal("0.05"),
    )


def test_no_rate_and_every_rate() -> None:
    none = _find([94, 0, 0])
    assert (none.withdrawal_rate, none.configuration_index) == (None, None)
    assert none.next_rate == Decimal("0.03")
    every = _find([100, 100, 100], "1")
    assert (every.withdrawal_rate, every.next_rate) == (Decimal("0.05"), None)


def test_a_rate_above_a_failing_one_does_not_count() -> None:
    assert _find([100, 90, 100]).withdrawal_rate == Decimal("0.03")


def test_rates_can_be_text_in_any_order() -> None:
    found = _find([94, 100, 95], rates=("0.05", "0.03", "0.04"))
    assert (found.withdrawal_rate, found.configuration_index) == (Decimal("0.04"), 2)


def test_each_combination_of_the_other_parameters_has_its_rate() -> None:
    configurations = [
        {"withdrawal_rate": rate, "horizon_years": years}
        for rate in (0.03, 0.04)
        for years in (30, 60)
    ]
    found = highest_withdrawal_rates(configurations, [10, 10, 10, 5], 10, Decimal(1))
    assert [(item.parameters, item.withdrawal_rate) for item in found] == [
        ({"horizon_years": 30}, Decimal("0.04")),
        ({"horizon_years": 60}, Decimal("0.03")),
    ]


@pytest.mark.parametrize("target", ["0", "-1", "1.01", "NaN", "Infinity"])
def test_an_invalid_target_is_refused(target: str) -> None:
    with pytest.raises(ValueError, match="target"):
        _find([1, 1, 1], target)


def test_inconsistent_successes_are_refused() -> None:
    configurations = [{"withdrawal_rate": 0.03}]
    for successes, simulations in (([], 1), ([2], 1), ([-1], 1), ([0], 0)):
        with pytest.raises(ValueError):
            highest_withdrawal_rates(configurations, successes, simulations, Decimal(1))
    with pytest.raises(ValueError, match="withdrawal_rate"):
        highest_withdrawal_rates([{"horizon_years": 30}], [1], 1, Decimal(1))


def _config(rates: list[Decimal]) -> StudyConfiguration:
    return StudyConfiguration.from_yaml(
        {
            "metadata": {"name": "rates", "version": "1.0"},
            "allocation_policy": {
                "type": "ConstantAllocationPolicy",
                "equity_allocation": ["0.75"],
            },
            "withdrawal_policy": {
                "type": "FixedRealWithdrawalPolicy",
                "withdrawal_rate": [str(rate) for rate in rates],
            },
            "cohorts": {
                "horizon_years": [30],
                "start_date": date(1960, 1, 1),
                "end_date": date(1969, 12, 1),
            },
        }
    )


@pytest.mark.parametrize("target", [Decimal("0.5"), Decimal("0.95"), Decimal(1)])
def test_a_grid_gives_the_rate_of_the_optimizer(target: Decimal) -> None:
    step = Decimal("0.001")
    study = open_study(
        StudyDefinition(_config([step * index for index in range(101)]), _WEALTH), _DATA_DIR
    )
    successes = [0] * len(study.param_configs)
    for outcome in run_cohort_batch(study, range(len(study.cohorts))).outcomes:
        successes[outcome.configuration_index] += outcome.success
    (found,) = highest_withdrawal_rates(
        [configuration.values for configuration in study.param_configs],
        successes,
        len(study.cohorts),
        target,
    )

    class Evaluator:
        def evaluate(self, candidate: Decimal) -> EvaluationOutcome:
            results = execute_study_plan(
                build_study_plan(_config([candidate]), _DATA_DIR, _WEALTH)
            ).results
            survived = sum(result.statistics.success for result in results)
            return EvaluationOutcome(Decimal(survived) / len(results) >= target, {})

    searched = SWROptimizer().optimize(Evaluator(), Decimal(0), Decimal("0.1"), step)
    assert found.withdrawal_rate is not None
    assert searched.candidate_value is not None
    assert 0 < found.withdrawal_rate < Decimal("0.1")
    assert abs(found.withdrawal_rate - searched.candidate_value) <= step
