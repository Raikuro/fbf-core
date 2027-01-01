"""The shipped studies that show what Parts 20, 42, 49, and 52 conclude."""

from __future__ import annotations

import csv
import json
from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from fbf.core import (
    OpenStudy,
    StudyConfiguration,
    StudyDefinition,
    highest_withdrawal_rates,
    open_study,
    run_cohort_batch,
    split_cohorts,
)
from fbf.core.domain.model.money import Currency, Money
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tests.support.ern.part42_scenarios import SCENARIOS, study_configuration
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml

STUDIES = Path("examples/studies")
PART42_STUDIES = (
    "30y",
    "30y_delay",
    "30y_contributions",
    "50y",
    "50y_delay",
    "50y_contributions",
    "50y_pension",
    "50y_pension_delay",
    "50y_pension_contributions",
    "50y_pension_two_years",
)
MODES = {"passive": "pass.", "active": "actv."}


def _configuration(name: str) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(load_yaml(STUDIES / f"{name}.yaml"))


@lru_cache
def _high_cape_months() -> frozenset[str]:
    """A run starts the month before the first month of retirement, whose CAPE counts."""
    with (CANONICAL_DATA_DIR / "cape_shiller.csv").open(newline="") as handle:
        return frozenset(
            row["date"][:7] for row in csv.DictReader(handle) if float(row["value"]) > 20
        )


@lru_cache(maxsize=4)
def _run(name: str, *, high_cape: bool = False) -> tuple[OpenStudy, NDArray[np.int64]]:
    """Month of failure, or 0 if it succeeds, by cohort and configuration.

    With ``high_cape`` only those cohorts run, and the others have -1.
    """
    # Part 42 has amounts in money, and its article starts with 2,000,000.
    wealth = Decimal(2000000 if name.startswith("ern_part42") else 1000000)
    study = open_study(
        StudyDefinition(_configuration(name), Money(wealth, Currency.EUR)),
        str(CANONICAL_DATA_DIR),
        files=article_files(),
    )
    failures = np.full((len(study.cohorts), len(study.param_configs)), -1, dtype=np.int64)
    batches = split_cohorts(study)
    if high_cape:
        batches = tuple(
            range(index, index + 1)
            for index, cohort in enumerate(study.cohorts)
            if cohort.start_date.isoformat()[:7] in _high_cape_months()
        )
    for cohorts in batches:
        for outcome in run_cohort_batch(study, cohorts).outcomes:
            month = 0 if outcome.success else outcome.failure_month or outcome.months_simulated
            failures[outcome.cohort_index, outcome.configuration_index] = month
    assert np.count_nonzero(failures.min(axis=1) >= 0) == sum(map(len, batches))
    return study, failures


def _column(study: OpenStudy, **values: float) -> int:
    """Position of the only configuration with these values."""
    found = [
        index
        for index, configuration in enumerate(study.param_configs)
        if all(configuration.values[name] == value for name, value in values.items())
    ]
    assert len(found) == 1, values
    return found[0]


def _row(study: OpenStudy, month: str) -> int:
    return [cohort.start_date.isoformat()[:7] for cohort in study.cohorts].index(month)


# Part 52: the best rate of one cohort with each trigger.


@pytest.mark.parametrize(
    ("name", "step", "without_loan", "published"),
    [
        (
            "ern_part52_1965",
            0.03,
            3.58,
            {0.0: 3.7763, 0.2: 3.9083, 0.25: 3.9172, 0.3: 3.9423, 0.35: 3.7263},
        ),
        (
            "ern_part52_1929",
            0.08,
            3.61,
            {0.0: 4.3941, 0.2: 4.6274, 0.25: 4.6612, 0.3: 4.7967, 0.35: 4.9273},
        ),
    ],
)
def test_part52_best_rate_of_each_trigger(
    name: str, step: float, without_loan: float, published: dict[float, float]
) -> None:
    """The grid gives the published optimum, less at most what its steps cost."""
    study, failures = _run(name)
    assert len(study.cohorts) == 1
    best = dict.fromkeys(published, 0.0)
    for found in highest_withdrawal_rates(
        [configuration.values for configuration in study.param_configs],
        [int(month == 0) for month in failures[0]],
        1,
        Decimal(1),
    ):
        rate = 100 * float(found.withdrawal_rate or 0)
        trigger = float(found.parameters["drawdown_threshold"])
        if found.parameters["borrow_pct"] == 0:
            assert without_loan - step <= rate <= without_loan + 0.005
        best[trigger] = max(best[trigger], rate)
    for trigger, rate in published.items():
        assert rate - step <= best[trigger] <= rate, trigger
    assert sorted(best, key=best.__getitem__) == sorted(published, key=published.__getitem__)


def test_part52_a_timed_loan_reduces_the_failures_of_the_4_percent_rule() -> None:
    study, failures = _run("ern_part52_all_cohorts")
    failed = np.count_nonzero(failures, axis=0)

    def count(share: float, trigger: float) -> int:
        return int(
            failed[
                _column(study, withdrawal_rate=0.04, borrow_pct=share, drawdown_threshold=trigger)
            ]
        )

    assert {count(0.0, trigger) for trigger in (0.0, 0.2, 0.25, 0.3, 0.35)} == {105}
    timed = [count(0.4108, trigger) for trigger in (0.2, 0.25, 0.3, 0.35)]
    # The later the loan starts, the less it helps.
    assert timed == sorted(timed)
    assert timed[0] < 105 / 3
    assert timed[-1] < 105
    # Borrowing so much without timing is worse than with the trigger of 20 %.
    assert count(0.4108, 0.0) > timed[0]
    # A smaller loan is better without timing.
    assert count(0.25, 0.0) < min(count(0.25, trigger) for trigger in (0.2, 0.25, 0.3, 0.35))


# Part 49: more loan, more risk.


def test_part49_more_loan_fails_more_with_a_real_3_percent_interest() -> None:
    def failed(name: str) -> int:
        study, failures = _run(name)
        values = {"equity_allocation": 0.75}
        if name != "ern_part49_no_loan":
            values["interest_rate"] = 0.03
        return int(np.count_nonzero(failures[:, _column(study, **values)]))

    prudent, none, half, only = (
        failed(f"ern_part49{suffix}") for suffix in ("", "_no_loan", "_half_loan", "_loan_only")
    )
    assert prudent < none < half < only
    assert only > 10 * none


def test_part49_cohorts_of_the_article() -> None:
    study, failures = _run("ern_part49_loan_only")

    def month(cohort: str, equity: float, interest: float) -> int:
        column = _column(study, equity_allocation=equity, interest_rate=interest)
        return int(failures[_row(study, cohort), column])

    # "Somewhere around 180-200 months", dated one month after it happens.
    for equity in (0.75, 1.0):
        for interest in (0.015, 0.03):
            assert 181 <= month("1965-10", equity, interest) <= 201
    # "Depleted after only 12 years", and "dangerously close to a wipeout" with bonds.
    assert 144 <= month("1929-08", 1.0, 0.03) < 156
    assert month("1929-08", 0.75, 0.03) == 0
    # Half a loan comes close to the portfolio, up to 93 %, but does not pass it.
    study, failures = _run("ern_part49_half_loan")
    for interest in (0.0, 0.015, 0.03):
        column = _column(study, equity_allocation=0.75, interest_rate=interest)
        assert failures[_row(study, "1965-10"), column] == 0


# Part 42: one study for each scenario.


@pytest.mark.parametrize(
    ("name", "scenario"),
    list(zip(PART42_STUDIES, SCENARIOS, strict=True)),
    ids=PART42_STUDIES,
)
def test_part42_study_is_the_scenario_compared_with_the_article(name: str, scenario: Any) -> None:
    """``test_part42_published_tables.py`` compares these scenarios with the published tables."""
    shipped = _configuration(f"ern_part42_{name}_2020")
    assert Decimal("0.04") in shipped.withdrawal_policy_values
    expected = study_configuration(
        scenario, shipped.withdrawal_policy_values, article_data=True
    )
    assert shipped == replace(
        expected, name=shipped.name, description=shipped.description, version=shipped.version
    )


def _published(name: str) -> dict[str, Any]:
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    table: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["tables"][name]
    return table


@pytest.mark.ern_e2e
@pytest.mark.parametrize("position", range(10), ids=PART42_STUDIES)
def test_part42_failures_of_the_4_percent_rule(position: int) -> None:
    """One more year helps, and contributions help more: the first column of table 01."""
    rows = _published("part42_table01")["rows"]
    assert len(rows) == len(PART42_STUDIES)
    study, failures = _run(f"ern_part42_{PART42_STUDIES[position]}_2020")
    failed = np.count_nonzero(failures[:, _column(study, withdrawal_rate=0.04)])
    assert len(study.cohorts) == 1739
    assert round(100 * failed / 1739, 1) == rows[position][1][0]


# Part 20: glidepaths against fixed shares, with a CAPE above 20.


def _strategy(values: Mapping[str, Any]) -> str:
    if "start_equity" not in values:
        return f"{100 * values['equity_allocation']:.0f}% fixed"
    slope = f"{100 * values['slope']:.2f}".rstrip("0")
    return (
        f"{100 * values['start_equity']:.0f}->{100 * values['end_equity']:.0f}%, "
        f"{slope}%, {MODES[values['mode']]}"
    )


def _high_cape_failures(name: str, other: str) -> dict[tuple[str, float, float], float]:
    """Percentage of failures by strategy, the value of ``other``, and withdrawal rate."""
    study, failures = _run(name, high_cape=True)
    rows = np.flatnonzero(failures.min(axis=1) >= 0)
    assert len(rows) == 416
    shares = 100 * np.count_nonzero(failures[rows], axis=0) / len(rows)
    result = {
        (
            _strategy(configuration.values),
            float(configuration.values[other]),
            round(100 * float(configuration.values["withdrawal_rate"]), 2),
        ): float(share)
        for configuration, share in zip(study.param_configs, shares, strict=True)
    }
    assert len(result) == len(study.param_configs)
    return result


@pytest.mark.ern_e2e
def test_part20_failure_rates_match_the_whole_table() -> None:
    failures = _high_cape_failures("ern_part20_failure_rates_2017", "horizon_years")
    published = _published("part20_table04")
    differences = []
    for (strategy,), shares in published["rows"]:
        for column, share in zip(published["columns"], shares, strict=True):
            horizon, rate = column.split(" ")
            ours = failures[strategy, float(horizon[:-1]), float(rate[:-1])]
            differences.append(abs(ours - share))
    assert len(differences) == len(failures) == 430
    assert max(differences) < 0.8
    assert sum(differences) / len(differences) < 0.1


@pytest.mark.ern_e2e
def test_part20_final_targets_agree_with_the_published_rates() -> None:
    """A rate below the published one for a share of failures fails less, and above it, more.

    Rates within 0.05 points of a published one say nothing. A share can be 0.3 points off,
    about one cohort of 416.
    """
    failures = _high_cape_failures("ern_part20_final_targets_2017", "final_value_target")
    published = _published("part20_table06")
    rates_of = {
        (strategy, float(column.split(" ")[1][:-1]) / 100, column.split(" ")[2]): rate
        for (strategy,), rates in published["rows"]
        for column, rate in zip(published["columns"], rates, strict=True)
    }
    assert len(rates_of) == 492
    checked = 0
    for (strategy, target, rate), share in failures.items():
        for label, limit in (("failsafe", 0), ("1%", 1), ("3%", 3), ("5%", 5)):
            known = rates_of[strategy, target, label]
            if rate < known - 0.05:
                assert share <= limit + 0.3, (strategy, target, rate)
                checked += 1
            elif rate > known + 0.05:
                assert share >= limit - 0.3, (strategy, target, rate)
                checked += 1
    assert checked > 2000


@pytest.mark.ern_e2e
@pytest.mark.parametrize("target", [0.0, 0.5, 1.0])
def test_part20_the_best_glidepath_beats_every_fixed_share(target: float) -> None:
    for name in ("ern_part20_final_targets", "ern_part20_final_targets_2017"):
        failures = _high_cape_failures(name, "final_value_target")
        at_rate = {key[0]: share for key, share in failures.items() if key[1:] == (target, 3.5)}
        assert len(at_rate) == 41
        fixed = min(share for strategy, share in at_rate.items() if strategy.endswith("fixed"))
        paths = {key: share for key, share in at_rate.items() if not key.endswith("fixed")}
        best = min(paths, key=paths.__getitem__)
        assert best.startswith("60->100%")
        assert paths[best] < fixed / 2
        # The glidepath of Kitces and Pfau is worse than most fixed shares.
        kitces = at_rate["30->70%, 0.11%, pass."]
        worse_than = [share for key, share in at_rate.items() if key.endswith("fixed")]
        assert sum(kitces > share for share in worse_than) > len(worse_than) / 2
