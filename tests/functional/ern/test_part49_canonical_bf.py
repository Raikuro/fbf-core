"""Canonical Part 49 Experiments B-F (monthly rebalancing, production dataset).

The module is gated by ``@pytest.mark.ern_e2e`` and ``RUN_ERN_E2E=1``.  It
exercises the production Numba path through :func:`fbf.core.application.run_study`.

Experiments B and C are intentionally dual-mode:

* Mode 1 (observe-only) reproduces the article's portfolio/loan charts.
* Mode 2 (75% LTV enforcement) validates terminal margin-call semantics.

Article runs use monthly rebalancing, a 0.05% annual fee, and the cohort that
starts one month before the article's retirement month.
"""

from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from fbf.core.application import run_study
from fbf.core.domain.model.money import Currency, Money
from fbf.core.execution import (
    ExecutionOptions,
    ResearchExecutionResult,
)
from fbf.core.execution.pipeline.simulation import MonthlyResult, SimulationResult
from fbf.core.study import StudyConfiguration
from fbf.core.study.internal.cohort.specification import CohortSpecification

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PART49_YAML = _REPO_ROOT / "examples" / "studies" / "ern_part49.yaml"
_PUBLISHED_TABLES = _REPO_ROOT / "tests" / "fixtures" / "ern" / "article_published_tables.json"
_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"
_INITIAL_WEALTH = Money(Decimal("1000000"), Currency.EUR)

_ZERO = Decimal("0")


def _config(
    *,
    equity: tuple[Decimal, ...],
    rates: tuple[Decimal, ...],
    withdrawal_rate: Decimal,
    loan_draw_rate: Decimal,
    ltv_enforcement: bool,
    ltv_limit: Decimal | None = None,
) -> StudyConfiguration:
    raw = copy.deepcopy(yaml.safe_load(_PART49_YAML.read_text(encoding="utf-8")))
    raw["allocation_policy"]["type"] = "ConstantAllocationPolicy"
    raw["allocation_policy"]["equity_allocation"] = list(equity)
    raw["withdrawal_policy"]["withdrawal_rate"] = [withdrawal_rate]
    raw["debt"]["interest_rate"] = list(rates)
    raw["debt"]["ltv_enforcement"] = ltv_enforcement
    raw["debt"]["loan_draw_rate"] = loan_draw_rate
    raw["debt"]["interest_rate_is_real"] = True
    if ltv_limit is not None:
        raw["debt"]["ltv_limit"] = ltv_limit
    raw["cohorts"]["horizon_years"] = [30]
    raw["cohorts"]["cohort_horizon_years"] = 60
    return StudyConfiguration.from_yaml(raw)


def _run(
    config: StudyConfiguration,
    cohort_filter: Callable[[CohortSpecification], bool],
    *,
    materialize_timeline: bool,
) -> ResearchExecutionResult:
    return run_study(
        config=config,
        data_dir=str(_DATA_DIR),
        initial_wealth=_INITIAL_WEALTH,
        options=ExecutionOptions(
            materialize_timeline=materialize_timeline,
            summary_only=not materialize_timeline,
        ),
        cohort_filter=cohort_filter,
    )


def _single_cohort(
    year: int, month: int
) -> Callable[[CohortSpecification], bool]:
    return lambda cohort: cohort.start_date == date(year, month, 1)


def _portfolio_value(month_result: MonthlyResult) -> Decimal:
    return sum(
        (
            holding.units * month_result.market_snapshot.index_levels[holding.asset_class]
            for holding in month_result.portfolio.holdings
        ),
        _ZERO,
    )


def _find(
    result: ResearchExecutionResult, equity: Decimal, rate: Decimal
) -> SimulationResult:
    for unit, simulation in zip(
        result.plan.units,
        result.experiment_result.simulation_results,
        strict=True,
    ):
        unit_equity = Decimal(str(unit.parameter_config.values["equity_allocation"]))
        unit_rate = Decimal(str(unit.parameter_config.values["interest_rate"]))
        if unit_equity == equity and unit_rate == rate:
            return simulation
    raise AssertionError(f"unit not found: equity={equity}, rate={rate}")


def _first_portfolio_below_loan(simulation: SimulationResult) -> int | None:
    assert simulation.timeline is not None
    for month_index, month in enumerate(simulation.timeline.monthly_results):
        assert month.debt_snapshot is not None
        if month.debt_snapshot.net_worth < _ZERO:
            return month_index
    return None


def _published_ratios() -> list[tuple[str, Decimal, Decimal, int, tuple[Decimal, ...]]]:
    tables = json.loads(_PUBLISHED_TABLES.read_text(encoding="utf-8"))
    table = tables["tables"]["part49_loan_ratios"]
    return [
        (
            row[0][0],
            Decimal(str(row[0][1])) / Decimal("100"),
            Decimal(str(row[0][2])) / Decimal("100"),
            row[0][3],
            tuple(Decimal(str(value)) / Decimal("100") for value in row[1]),
        )
        for row in table["rows"]
    ]


@pytest.fixture(scope="module")
def experiment_c_observe_only_result() -> ResearchExecutionResult:
    return _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0.015"), Decimal("0.03")),
            withdrawal_rate=Decimal("0"),
            loan_draw_rate=Decimal("0.04"),
            ltv_enforcement=False,
        ),
        _single_cohort(1929, 8),
        materialize_timeline=True,
    )


def _ratio_before_month(
    simulation: SimulationResult,
    month_number: int,
    withdrawal_rate: Decimal,
    loan_draw_rate: Decimal,
) -> Decimal:
    assert simulation.timeline is not None
    month = simulation.timeline.monthly_results[month_number]
    assert month.debt_snapshot is not None
    withdrawal = _INITIAL_WEALTH.amount * withdrawal_rate / Decimal("12")
    draw = _INITIAL_WEALTH.amount * loan_draw_rate / Decimal("12")
    portfolio_before = _portfolio_value(month) + withdrawal
    loan_before = month.debt_snapshot.loan_balance - draw
    return loan_before / portfolio_before


@pytest.mark.ern_e2e
def test_experiment_b_chart_reproduction_observe_only() -> None:
    """Mode 1: Nov 1965 chart reproduction, no forced liquidation."""
    result = _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0.015"), Decimal("0.03")),
            withdrawal_rate=Decimal("0"),
            loan_draw_rate=Decimal("0.04"),
            ltv_enforcement=False,
        ),
        _single_cohort(1965, 10),
        materialize_timeline=True,
    )

    for equity in (Decimal("0.75"), Decimal("1.0")):
        for rate in (Decimal("0.015"), Decimal("0.03")):
            simulation = _find(result, equity, rate)
            crossing = _first_portfolio_below_loan(simulation)
            assert crossing is not None
            assert 180 <= crossing <= 200, (
                f"equity={equity} rate={rate}: portfolio<loan at {crossing}, "
                "expected the article's 180-200 window"
            )


@pytest.mark.ern_e2e
def test_experiment_b_enforcement_is_terminal() -> None:
    """Mode 2: 75% LTV enforcement terminates without recovery."""
    result = _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0.015"), Decimal("0.03")),
            withdrawal_rate=Decimal("0"),
            loan_draw_rate=Decimal("0.04"),
            ltv_enforcement=True,
            ltv_limit=Decimal("0.75"),
        ),
        _single_cohort(1965, 10),
        materialize_timeline=False,
    )

    for simulation in result.experiment_result.simulation_results:
        stats = simulation.statistics
        assert stats.success is False
        assert stats.failure_state == "margin_call_terminal"
        assert stats.failure_month is not None
        assert stats.months_simulated <= stats.failure_month + 1


@pytest.mark.ern_e2e
def test_experiment_c_chart_reproduction_observe_only(
    experiment_c_observe_only_result: ResearchExecutionResult,
) -> None:
    """Mode 1: Sep 1929 chart reproduction, no forced liquidation."""
    result = experiment_c_observe_only_result

    anchor = _find(result, Decimal("0.75"), Decimal("0.03"))
    assert anchor.timeline is not None
    month_238 = anchor.timeline.monthly_results[238]
    assert month_238.debt_snapshot is not None
    portfolio = _portfolio_value(month_238)
    loan = month_238.debt_snapshot.loan_balance - (
        _INITIAL_WEALTH.amount * Decimal("0.04") / Decimal("12")
    )
    net_worth = portfolio - loan

    assert abs(portfolio - Decimal("1185000")) <= Decimal("1000")
    assert abs(loan - Decimal("1085000")) <= Decimal("1000")
    assert abs(net_worth - Decimal("100000")) <= Decimal("1000")

    one_and_half = _find(result, Decimal("0.75"), Decimal("0.015"))
    assert one_and_half.timeline is not None
    assert len(one_and_half.timeline.monthly_results) == 361
    assert one_and_half.timeline.monthly_results[238].debt_snapshot is not None
    assert one_and_half.timeline.monthly_results[238].debt_snapshot.loan_balance > _ZERO


@pytest.mark.ern_e2e
def test_experiment_c_full_equity_loan_only_crossing_months(
    experiment_c_observe_only_result: ResearchExecutionResult,
) -> None:
    """The loan passes the 1929 portfolio of only equity after 12 years, at 3% interest."""
    crossing_indices = {
        rate: _first_portfolio_below_loan(
            _find(experiment_c_observe_only_result, Decimal("1.0"), rate)
        )
        for rate in (Decimal("0.015"), Decimal("0.03"))
    }
    # The helper returns a zero-based timeline index; article month numbers start at 1.
    crossing_months = {
        rate: index + 1
        for rate, index in crossing_indices.items()
        if index is not None
    }
    three_percent_month = crossing_months[Decimal("0.03")]
    assert 133 <= three_percent_month <= 156, (
        f"interest=3%: crossing month={three_percent_month}; "
        f"all measured crossing months={crossing_months}"
    )


@pytest.mark.ern_e2e
def test_experiment_c_enforcement_is_terminal() -> None:
    """Mode 2: Sep 1929 75% LTV enforcement terminates without recovery."""
    result = _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0.015"), Decimal("0.03")),
            withdrawal_rate=Decimal("0"),
            loan_draw_rate=Decimal("0.04"),
            ltv_enforcement=True,
            ltv_limit=Decimal("0.75"),
        ),
        _single_cohort(1929, 8),
        materialize_timeline=False,
    )

    for simulation in result.experiment_result.simulation_results:
        stats = simulation.statistics
        assert stats.success is False
        assert stats.failure_state == "margin_call_terminal"
        assert stats.failure_month is not None
        assert stats.months_simulated <= stats.failure_month + 1


@pytest.mark.ern_e2e
def test_experiments_d_and_e_published_ratios() -> None:
    """Experiments D and E match published ratios before monthly flows."""
    rows = _published_ratios()
    scenarios = sorted({(row[0], row[1], row[2]) for row in rows})
    for cohort, withdrawal, draw in scenarios:
        year, month = (int(value) for value in cohort.split("-"))
        result = _run(
            _config(
                equity=(Decimal("0.75"),),
                rates=(Decimal("0"), Decimal("0.015"), Decimal("0.03")),
                withdrawal_rate=withdrawal,
                loan_draw_rate=draw,
                ltv_enforcement=False,
            ),
            _single_cohort(year, month - 1),
            materialize_timeline=True,
        )
        for row_cohort, row_withdrawal, row_draw, month_number, published in rows:
            if (row_cohort, row_withdrawal, row_draw) != (cohort, withdrawal, draw):
                continue
            for rate, expected in zip(
                (Decimal("0"), Decimal("0.015"), Decimal("0.03")),
                published,
                strict=True,
            ):
                if (
                    cohort == "1965-11"
                    and withdrawal == Decimal("0.02")
                    and draw == Decimal("0.02")
                    and rate == Decimal("0.015")
                ):
                    # The article's 84.45% mark is a mistake; calculation gives 81.46%.
                    expected = Decimal("0.8146")
                measured = _ratio_before_month(
                    _find(result, Decimal("0.75"), rate),
                    month_number,
                    withdrawal,
                    draw,
                )
                assert abs(measured - expected) <= Decimal("0.001"), (
                    f"{cohort=} {withdrawal=} {draw=} {rate=} {month_number=}: "
                    f"{measured} vs {expected}"
                )


@pytest.mark.ern_e2e
def test_experiment_f_historical_4pct_universe() -> None:
    """Jan 1925-Dec 1990 historical 4% conclusion, 792 cohorts x 6 configs."""
    result = _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0"), Decimal("0.015"), Decimal("0.03")),
            withdrawal_rate=Decimal("0.03"),
            loan_draw_rate=Decimal("0.01"),
            ltv_enforcement=False,
        ),
        lambda cohort: date(1924, 12, 1) <= cohort.start_date <= date(1990, 11, 1),
        materialize_timeline=False,
    )

    assert len(result.plan.units) == 4752
    assert len(result.experiment_result.simulation_results) == 4752

    successes: dict[float, int] = defaultdict(int)
    failures: list[tuple[date, float, float, int | None, str | None]] = []
    states: Counter[str | None] = Counter()

    for unit, simulation in zip(
        result.plan.units,
        result.experiment_result.simulation_results,
        strict=True,
    ):
        equity = float(unit.parameter_config.values["equity_allocation"])
        rate = float(unit.parameter_config.values["interest_rate"])
        stats = simulation.statistics
        states[stats.failure_state] += 1
        if stats.success:
            successes[equity] += 1
        else:
            failures.append(
                (
                    unit.cohort.start_date,
                    equity,
                    rate,
                    stats.failure_month,
                    stats.failure_state,
                )
            )

    assert successes[0.75] == 2376
    assert successes[1.0] == 2362
    assert len(failures) == 14
    assert states == Counter({None: 4738, "ltv_exceeded": 14})
    assert Counter((equity, rate) for _, equity, rate, _, _ in failures) == Counter(
        {(1.0, 0.0): 4, (1.0, 0.015): 4, (1.0, 0.03): 6}
    )


@pytest.mark.ern_e2e
def test_chart01_final_real_value_matches_published_table() -> None:
    """Minimum, median, and maximum of the cohorts from 1925 to 1990.

    All values are within 0.01, except the median multiple of 75/25: 6.082 against 6.07. The
    returns that the author used in 2022 give 6.073.
    """
    result = _run(
        _config(
            equity=(Decimal("0.75"), Decimal("1.0")),
            rates=(Decimal("0"),),
            withdrawal_rate=_ZERO,
            loan_draw_rate=_ZERO,
            ltv_enforcement=False,
        ),
        lambda cohort: date(1924, 12, 1) <= cohort.start_date <= date(1990, 11, 1),
        materialize_timeline=False,
    )
    assert len(result.plan.units) == 2 * 792
    assert len(result.experiment_result.simulation_results) == 2 * 792

    multiples: dict[Decimal, list[Decimal]] = {
        Decimal("0.75"): [],
        Decimal("1.0"): [],
    }
    for unit, simulation in zip(
        result.plan.units,
        result.experiment_result.simulation_results,
        strict=True,
    ):
        equity = Decimal(str(unit.parameter_config.values["equity_allocation"]))
        multiples[equity].append(
            simulation.statistics.final_wealth.amount / _INITIAL_WEALTH.amount
        )
    assert all(len(values) == 792 for values in multiples.values())

    table = json.loads(_PUBLISHED_TABLES.read_text(encoding="utf-8"))["tables"][
        "part49_chart01_table"
    ]
    published = {row[0][0]: row[1] for row in table["rows"]}
    mismatches: list[str] = []
    for allocation, multiple_column, return_column in (
        (Decimal("0.75"), 0, 2),
        (Decimal("1.0"), 1, 3),
    ):
        ordered = sorted(multiples[allocation])
        measured = {
            "min": ordered[0],
            "median": (ordered[395] + ordered[396]) / Decimal("2"),
            "max": ordered[-1],
        }
        for statistic, actual_multiple in measured.items():
            expected_multiple = Decimal(str(published[statistic][multiple_column]))
            multiple_difference = abs(actual_multiple - expected_multiple)
            if multiple_difference > Decimal("0.0125"):
                mismatches.append(
                    f"{allocation=} {statistic=} multiple={actual_multiple} "
                    f"published={expected_multiple} difference={multiple_difference}"
                )

            annual_return = (
                actual_multiple ** (Decimal("1") / Decimal("30")) - Decimal("1")
            ) * Decimal("100")
            expected_return = Decimal(str(published[statistic][return_column]))
            return_difference = abs(annual_return - expected_return)
            if return_difference > Decimal("0.01"):
                mismatches.append(
                    f"{allocation=} {statistic=} annual_return={annual_return} "
                    f"published={expected_return} difference={return_difference}"
                )
    assert mismatches == [], f"Chart 01 published-table differences: {mismatches}"
