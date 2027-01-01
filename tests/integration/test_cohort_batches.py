"""Batches of cohorts, run in any order, give the results of the whole study."""

from __future__ import annotations

import pickle
import shutil
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from fbf.core.application import cohort_batches
from fbf.core.application.cohort_batches import (
    CohortBatchResult,
    combine_cohort_batches,
    open_study,
    run_cohort_batch,
    run_trajectories,
)
from fbf.core.datasets.ern import FfrFuturePolicy, ProjectionConfig
from fbf.core.domain.model.loan import (
    InvestmentLoan,
    LoanRepayment,
    ReferenceRate,
    VariableRate,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies import WithdrawalFrequency
from fbf.core.errors import CoreError
from fbf.core.execution import (
    ExecutionOptions,
    ResearchExecutionResult,
    UnsupportedConfigurationError,
    execute_study_plan,
)
from fbf.core.study.builder import (
    BuiltStudy,
    StudyConfiguration,
    build_cohort_plan as _build_cohort_plan,
    load_ffr_rates,
)
from fbf.core.study.definition import StudyDefinition
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

STUDIES = Path("examples/studies")
DATA_DIR = "data/inputs/ern"
WEALTH = Money(Decimal(1000000), Currency.EUR)
# A mortgage and a margin loan.
LOANS: dict[str, Any] = {
    "allocation_policy_values": (Decimal("0.75"), Decimal("1.5")),
    "loans": (
        InvestmentLoan(
            amount=Decimal("0.3"),
            interest_rate=Decimal("0.03"),
            repayment=LoanRepayment.INSTALMENTS,
            term_years=20,
            ltv_enforcement=False,
            ltv_is_failure=False,
        ),
        InvestmentLoan(
            amount=Decimal("0.2"),
            interest_rate=Decimal("0.04"),
            repayment=LoanRepayment.AT_END,
            ltv_enforcement=True,
            ltv_is_failure=False,
            ltv_limit=Decimal("0.35"),
        ),
    ),
}


# A mortgage and a margin loan, both at the federal funds rate plus a spread.
VARIABLE_LOANS: dict[str, Any] = {
    "allocation_policy_values": (Decimal("0.75"), Decimal("1.5")),
    "loans": (
        InvestmentLoan(
            amount=Decimal("0.3"),
            interest_rate=None,
            repayment=LoanRepayment.INSTALMENTS,
            term_years=20,
            review_months=24,
            ltv_enforcement=False,
            ltv_is_failure=False,
            variable_rate=VariableRate(
                reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("0.015")
            ),
        ),
        InvestmentLoan(
            amount=Decimal("0.2"),
            interest_rate=None,
            repayment=LoanRepayment.AT_END,
            ltv_enforcement=True,
            ltv_is_failure=False,
            ltv_limit=Decimal("0.35"),
            variable_rate=VariableRate(
                reference=ReferenceRate.FEDERAL_FUNDS, spread=Decimal("0.025")
            ),
        ),
    ),
}


def _definition(study: str, **changes: Any) -> StudyDefinition:
    """Return a shipped study with all its parameters, but only three cohorts."""
    config = StudyConfiguration.from_mapping(load_yaml(STUDIES / study))
    bounds: dict[str, Any] = {
        "cohort_start_date": date(1928, 12, 1),
        "cohort_end_date": date(1929, 2, 1),
    }
    return StudyDefinition(replace(config, **(bounds | changes)), WEALTH)


def _run_in_batches(definition: StudyDefinition) -> CohortBatchResult:
    """Compare one batch per cohort, in reverse order, with the unbatched path."""
    study = open_study(definition, DATA_DIR, files=article_files())
    assert len(study.cohorts) == 3
    combined = combine_cohort_batches(
        study,
        [
            pickle.loads(pickle.dumps(run_cohort_batch(study, range(index, index + 1))))
            for index in (2, 1, 0)
        ],
    )

    built = definition.build(DATA_DIR, files=article_files())
    whole = execute_study_plan(built)
    assert combined == run_cohort_batch(study, range(3))
    assert combined.provenance == built.provenance
    for outcome, unit, result in zip(
        combined.outcomes, built.plan.units, whole.results, strict=True
    ):
        assert study.cohorts[outcome.cohort_index] == unit.cohort
        assert study.param_configs[outcome.configuration_index] == unit.parameter_config
        statistics = result.statistics
        assert (
            outcome.success,
            outcome.failure_month,
            outcome.failure_state,
            outcome.final_wealth,
            outcome.max_drawdown,
            outcome.months_simulated,
        ) == (
            statistics.success,
            statistics.failure_month,
            statistics.failure_state,
            statistics.final_wealth,
            statistics.max_drawdown,
            statistics.months_simulated,
        )
    return combined


def _check_trajectories(definition: StudyDefinition) -> None:
    """Compare the monthly trajectories of first, middle, and last configurations."""
    study = open_study(definition, DATA_DIR, files=article_files())
    whole = run_cohort_batch(study, range(len(study.cohorts)))
    expected = {
        (outcome.cohort_index, outcome.configuration_index): outcome
        for outcome in whole.outcomes
    }
    last = len(study.param_configs) - 1
    for configuration_index in dict.fromkeys((0, last // 2, last)):
        trajectories = run_trajectories(
            study, range(len(study.cohorts)), configuration_index
        )
        assert [item.outcome.cohort_index for item in trajectories] == list(
            range(len(study.cohorts))
        )
        for trajectory in trajectories:
            outcome = trajectory.outcome
            assert outcome.configuration_index == configuration_index
            assert outcome == expected[(outcome.cohort_index, configuration_index)]
            assert len(trajectory.months) == outcome.months_simulated


@pytest.mark.parametrize("study", sorted(path.name for path in STUDIES.glob("*.yaml")))
def test_batches_of_every_shipped_study_match_the_whole_study(study: str) -> None:
    combined = _run_in_batches(_definition(study))

    if study not in ("ern_part49.yaml", "ern_part52.yaml"):
        assert {outcome.success for outcome in combined.outcomes} == {True, False}


@pytest.mark.parametrize(
    ("study", "changes"),
    [
        ("ern_part2.yaml", {}),
        ("ern_part2.yaml", LOANS),
        ("ern_part42.yaml", {}),
        # A limit that fails some paths, and a loan that the target subtracts from the wealth.
        ("ern_part49.yaml", {"debt_ltv_limit": Decimal("0.4")}),
        ("ern_part52.yaml", {}),
    ],
    ids=("generic", "loans", "one-more-year", "part49", "part52"),
)
def test_final_targets_share_one_simulation(
    monkeypatch: pytest.MonkeyPatch, study: str, changes: dict[str, Any]
) -> None:
    # The first target is not the lowest, so most of its paths miss it.
    targets = tuple(map(Decimal, ("1.5", "0", "0.5", "1")))
    definition = _definition(study, **changes, final_value_target_values=targets)
    combined = _run_in_batches(definition)

    units = []

    def execute(plan: BuiltStudy, options: ExecutionOptions) -> ResearchExecutionResult:
        units.append(len(plan.plan.units))
        return execute_study_plan(plan, options)

    monkeypatch.setattr(cohort_batches, "execute_study_plan", execute)
    opened = open_study(definition, DATA_DIR)
    assert run_cohort_batch(opened, range(3)) == combined
    assert units == [len(combined.outcomes) // len(targets)]
    assert len({outcome.success for outcome in combined.outcomes}) == 2


@pytest.mark.parametrize("study", sorted(path.name for path in STUDIES.glob("*.yaml")))
def test_trajectories_of_every_shipped_study_match_the_batch(study: str) -> None:
    _check_trajectories(_definition(study))


@pytest.mark.parametrize(
    ("study", "changes"),
    [
        ("ern_part49.yaml", {"allocation_policy_type": "BuyAndHoldAllocationPolicy"}),
        (
            "ern_part2.yaml",
            {
                "social_security_monthly_amount": Decimal(1000),
                "social_security_start_year": 3,
            },
        ),
        ("ern_part2.yaml", LOANS),
        ("ern_part2.yaml", VARIABLE_LOANS),
    ],
    ids=("part49-buy-and-hold", "social-security", "loans", "variable-loans"),
)
def test_batches_match_in_cases_that_no_shipped_study_has(
    study: str, changes: dict[str, Any]
) -> None:
    _run_in_batches(_definition(study, **changes))


@pytest.mark.parametrize(
    ("study", "changes"),
    [
        ("ern_part49.yaml", {"allocation_policy_type": "BuyAndHoldAllocationPolicy"}),
        (
            "ern_part2.yaml",
            {
                "social_security_monthly_amount": Decimal(1000),
                "social_security_start_year": 3,
            },
        ),
        ("ern_part2.yaml", LOANS),
        ("ern_part2.yaml", VARIABLE_LOANS),
    ],
    ids=("part49-buy-and-hold", "social-security", "loans", "variable-loans"),
)
def test_trajectories_match_the_batch_in_cases_that_no_shipped_study_has(
    study: str, changes: dict[str, Any]
) -> None:
    _check_trajectories(_definition(study, **changes))


def test_the_loans_of_a_study_reach_its_results() -> None:
    study = open_study(_definition("ern_part2.yaml", **LOANS), DATA_DIR)
    last = len(study.param_configs) - 1

    for trajectory in run_trajectories(study, range(3), last):
        first, second = trajectory.months[:2]
        assert first.debt_snapshot is not None
        assert second.debt_snapshot is not None
        assert first.debt_snapshot.loan_balance == 500_000
        assert first.debt_snapshot.net_worth == 1_000_000
        # Each loan has one month of its own interest, in the money of the start.
        prices = (
            second.market_snapshot.inflation_cumulative
            / first.market_snapshot.inflation_cumulative
        )
        nominal = 300_000 * (1 + Decimal("0.03") / 12) + 200_000 * (1 + Decimal("0.04") / 12)
        assert float(second.debt_snapshot.loan_balance) == pytest.approx(float(nominal / prices))
        final = trajectory.months[-1].debt_snapshot
        assert final is not None
        if trajectory.outcome.failure_state is None:
            assert float(trajectory.outcome.final_wealth.amount) == pytest.approx(
                float(final.net_worth), abs=1
            )


@pytest.mark.parametrize(
    ("policy", "after_the_cutoff"),
    [
        (FfrFuturePolicy(), "0.0545"),
        (FfrFuturePolicy("constant_rate", Decimal("0.031")), "0.031"),
    ],
)
def test_a_variable_loan_follows_the_projection_of_its_reference(
    policy: FfrFuturePolicy, after_the_cutoff: str
) -> None:
    rates = _rates_after_a_cutoff(policy)

    # The cutoff is January 2000, month 48, whose rate is that of the interest of month 49.
    assert rates[49] == Decimal("0.0545")
    assert set(rates[50:]) == {Decimal(after_the_cutoff)}


def test_a_variable_loan_without_rates_after_the_cutoff_can_be_refused() -> None:
    with pytest.raises(ValueError, match="forward filling is disabled"):
        _rates_after_a_cutoff(FfrFuturePolicy("fail"))


def _rates_after_a_cutoff(policy: FfrFuturePolicy) -> tuple[Decimal, ...]:
    definition = _definition(
        "ern_part2.yaml",
        **VARIABLE_LOANS,
        cohort_start_date=date(1996, 1, 1),
        cohort_end_date=date(1996, 1, 1),
        projection_config=ProjectionConfig(
            historical_data_cutoff=date(2000, 1, 1), ffr=policy
        ),
    )
    rates = definition.build(DATA_DIR).plan.units[0].reference_rates
    assert rates is not None
    return rates


def test_variable_loan_rates_reach_the_results() -> None:
    study = open_study(_definition("ern_part2.yaml", **VARIABLE_LOANS), DATA_DIR)
    last = len(study.param_configs) - 1
    rates = dict(load_ffr_rates(DATA_DIR))

    for trajectory in run_trajectories(study, range(3), last):
        first, second = trajectory.months[:2]
        assert second.debt_snapshot is not None
        start_rate = rates[first.market_snapshot.date]
        prices = (
            second.market_snapshot.inflation_cumulative
            / first.market_snapshot.inflation_cumulative
        )
        mortgage = 300_000 * (
            1 + (start_rate + Decimal("0.015")) / 12
        )
        margin = 200_000 * (
            1 + (start_rate + Decimal("0.025")) / 12
        )
        assert float(second.debt_snapshot.loan_balance) == pytest.approx(
            float((mortgage + margin) / prices)
        )


@pytest.mark.parametrize("study", ["ern_part49.yaml", "ern_part52.yaml"])
def test_the_ltv_settings_of_a_study_reach_its_results(study: str) -> None:
    ltv_states = {"ltv_exceeded", "margin_call_terminal"}
    found = {}
    for sale in (False, True):
        for failure in (False, True):
            combined = _run_in_batches(
                _definition(
                    study,
                    debt_ltv_limit=Decimal("0.05"),
                    debt_ltv_enforcement=sale,
                    debt_ltv_is_failure=failure,
                )
            )
            states = {outcome.failure_state for outcome in combined.outcomes}
            found[sale, failure] = states & ltv_states

    assert found == {
        (False, False): set(),
        (False, True): {"ltv_exceeded"},
        (True, False): set(),
        (True, True): {"margin_call_terminal"},
    }


def test_a_batch_builds_only_its_cohorts_and_reads_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    shutil.copytree(DATA_DIR, data_dir)
    # Part 52 also needs the federal funds rate file.
    study = open_study(_definition("ern_part52.yaml"), str(data_dir))
    shutil.rmtree(data_dir)
    executed: list[BuiltStudy] = []

    def execute(plan: BuiltStudy, options: Any) -> Any:
        executed.append(plan)
        return execute_study_plan(plan, options)

    monkeypatch.setattr(cohort_batches, "execute_study_plan", execute)
    result = run_cohort_batch(study, range(1, 2))

    assert [plan.cohorts for plan in executed] == [(study.cohorts[1],)]
    assert {unit.cohort for unit in executed[0].plan.units} == {study.cohorts[1]}
    assert {outcome.cohort_index for outcome in result.outcomes} == {1}


@pytest.mark.parametrize(
    ("study", "configuration_index"),
    [("ern_part2.yaml", 1), ("ern_part42.yaml", 1)],
)
def test_trajectories_build_only_the_chosen_configuration(
    study: str,
    configuration_index: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    shutil.copytree(DATA_DIR, data_dir)
    opened = open_study(_definition(study), str(data_dir))
    shutil.rmtree(data_dir)
    executed: list[BuiltStudy] = []

    def execute(plan: BuiltStudy, options: Any) -> Any:
        executed.append(plan)
        return execute_study_plan(plan, options)

    monkeypatch.setattr(cohort_batches, "execute_study_plan", execute)
    trajectories = run_trajectories(opened, range(2), configuration_index)

    configuration = opened.param_configs[configuration_index]
    assert [plan.param_configs for plan in executed] == [(configuration,)]
    assert len(executed[0].plan.units) == 2
    assert {unit.cohort for unit in executed[0].plan.units} == set(
        opened.cohorts[:2]
    )
    assert {unit.parameter_config for unit in executed[0].plan.units} == {
        configuration
    }
    assert [item.outcome.cohort_index for item in trajectories] == [0, 1]
    assert {item.outcome.configuration_index for item in trajectories} == {
        configuration_index
    }


def test_an_impossible_study_fails_when_it_is_opened() -> None:
    definition = _definition(
        "ern_part2.yaml",
        horizon_years=(60,),
        cohort_horizon_years=1,
        cohort_start_date=None,
        cohort_end_date=None,
    )

    with pytest.raises(ValueError, match="does not cover the full requested horizon"):
        open_study(definition, DATA_DIR)


def test_definition_refuses_leveraged_weights_without_loans() -> None:
    with pytest.raises(ValueError, match="declare it under loans"):
        _definition(
            "ern_grid.yaml",
            allocation_policy_values=(Decimal("0.5"), Decimal("1.5")),
        )


@pytest.mark.parametrize(
    ("study", "changes"),
    [
        ("ern_part49.yaml", {"withdrawal_frequency": WithdrawalFrequency.ANNUAL}),
        ("ern_part52.yaml", {"withdrawal_frequency": WithdrawalFrequency.ANNUAL}),
        ("ern_grid.yaml", {"withdrawal_policy_type": "Part49WithdrawalPolicy"}),
        ("ern_grid.yaml", {"withdrawal_policy_type": "Part52WithdrawalPolicy"}),
        (
            "ern_grid.yaml",
            {
                "withdrawal_policy_type": "ConstantWithdrawalPolicy",
                "withdrawal_frequency": WithdrawalFrequency.ANNUAL,
            },
        ),
        (
            "ern_part52.yaml",
            {"allocation_policy_type": "BuyAndHoldAllocationPolicy"},
        ),
        (
            "ern_part42.yaml",
            {"allocation_policy_type": "BuyAndHoldAllocationPolicy"},
        ),
    ],
    ids=(
        "part49-annual",
        "part52-annual",
        "grid-part49-policy",
        "grid-part52-policy",
        "grid-constant-annual",
        "part52-buy-and-hold",
        "part42-buy-and-hold",
    ),
)
def test_open_study_refuses_a_study_the_engine_does_not_support(
    study: str, changes: dict[str, Any]
) -> None:
    with pytest.raises(
        UnsupportedConfigurationError, match="does not support this study yet"
    ) as error:
        open_study(_definition(study, **changes), DATA_DIR)

    assert isinstance(error.value, CoreError)


def test_open_study_builds_the_plan_of_one_cohort_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cohort_counts: list[int] = []

    def recording(
        definition: StudyDefinition,
        inputs: Any,
        cohorts: Any,
        *,
        param_configs: Any = None,
    ) -> Any:
        cohort_counts.append(len(cohorts))
        return _build_cohort_plan(
            definition,
            inputs,
            cohorts,
            param_configs=param_configs,
        )

    monkeypatch.setattr(cohort_batches, "build_cohort_plan", recording)
    open_study(_definition("ern_grid.yaml"), DATA_DIR)

    assert cohort_counts == [1]
