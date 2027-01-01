"""The state of the market at the start of each cohort, and the published groups built on it."""

from __future__ import annotations

from collections import Counter
from datetime import date
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from fbf.core import (
    OpenStudy,
    StudyConfiguration,
    StudyDefinition,
    cohort_start_states,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.cape_regime import CapeRegime, classify_cape_regime
from tests.support.ern.part42_scenarios import SCENARIOS, Scenario, study_document
from tests.support.study_files import article_files
from tests.support.yaml import load_yaml
from tools.ern import compare_published_tables as comparison

STUDIES = Path("examples/studies")
DATA_DIR = "data/inputs/ern"
WEALTH = Money(Decimal(2000000), Currency.EUR)
# The runs of the 1,739 cohorts of the articles start the month before their label.
ARTICLE_COHORTS = {"start_date": "1871-01-01", "end_date": "2015-11-01"}
def _open(document: dict[str, Any]) -> OpenStudy:
    configuration = StudyConfiguration.from_mapping(document)
    return open_study(StudyDefinition(configuration, WEALTH), DATA_DIR, files=article_files())


def _part42(scenario: Scenario) -> OpenStudy:
    """The scenario with the data of the article."""
    return _open(study_document(scenario, article_data=True))


def _groups(study: OpenStudy) -> dict[str, NDArray[np.bool_]]:
    """The groups of table 01 of Part 42: by date, and by the state at the start."""
    states = cohort_start_states(study)
    assert all(state.cape is not None for state in states)
    high = np.array([state.cape is not None and state.cape > 20 for state in states])
    falls = [state.drawdown for state in states]
    # The label of a cohort is the month after the start of its run.
    starts = [cohort.start_date for cohort in study.cohorts]
    years = np.array([start.year + (start.month == 12) for start in starts])
    groups = {
        "All": years > 0,
        "Since 1926": years >= 1926,
        "Since 1950": years >= 1950,
        "CAPE <= 20": ~high,
        "CAPE > 20": high,
        "S&P 500 high": np.array([fall == 0 for fall in falls]),
    }
    names = ("Drawdown 0-10%", "Drawdown 10-20%", "Drawdown 20-30%", "Drawdown > 30%")
    limits = [Decimal(0), Decimal("0.1"), Decimal("0.2"), Decimal("0.3"), Decimal(1)]
    for name, (low, upper) in zip(names, pairwise(limits), strict=True):
        groups[name] = np.array([low < fall <= upper for fall in falls])
    return groups


@pytest.fixture(scope="module")
def article_study() -> OpenStudy:
    return _part42(next(scenario for scenario in SCENARIOS if scenario.id == "B"))


def test_groups_have_the_cohorts_of_the_published_rules(article_study: OpenStudy) -> None:
    states = cohort_start_states(article_study)
    assert len(states) == len(article_study.cohorts) == len(comparison.COHORTS) == 1739
    market = comparison.Market.of_article(comparison.PART42)

    published = comparison.part42_groups(market)
    groups = _groups(article_study)
    assert list(groups) == list(published)
    for name, chosen in groups.items():
        np.testing.assert_array_equal(chosen, published[name], err_msg=name)

    # Part 3: the regime of the CAPE of the month before each label.
    regimes = [classify_cape_regime(state.cape) for state in states if state.cape is not None]
    assert regimes == [
        classify_cape_regime(
            Decimal(str(market.cape[comparison.month_label(comparison.month_index(cohort) - 1)]))
        )
        for cohort in comparison.COHORTS
    ]
    counts = Counter(regimes)
    assert counts[CapeRegime.HIGH] == 358
    assert counts[CapeRegime.BELOW_15] == 803


def _failure_rates_by_group(scenario: Scenario) -> dict[str, float]:
    """Failures of the 4% rule of the study, in percent of the cohorts of each group."""
    study = _part42(scenario)
    batch = run_cohort_batch(study, range(len(study.cohorts)))
    failed = np.array([not outcome.success for outcome in batch.outcomes])
    return {name: 100 * float(np.mean(failed[chosen])) for name, chosen in _groups(study).items()}


@pytest.fixture(scope="module")
def independent_rates() -> dict[str, float]:
    """The values of table 01 that the engine takes no part in, by "row, group"."""
    failed = comparison.part42_values(
        comparison.Market.of_article(comparison.PART42),
        comparison.load_tables(),
        comparison.PART42,
    )[1]
    return {value.label: value.ours for value in failed}


@pytest.mark.parametrize(
    ("scenario", "row"),
    list(zip(SCENARIOS, comparison.PART42_PLANS, strict=True)),
    ids=[scenario.id for scenario in SCENARIOS],
)
def test_failure_rates_by_group_equal_the_independent_calculation(
    scenario: Scenario, row: str, independent_rates: dict[str, float]
) -> None:
    """``test_article_classification.py`` compares that one with the 100 published values."""
    for name, ours in _failure_rates_by_group(scenario).items():
        assert ours == pytest.approx(independent_rates[f"{row}, {name}"], abs=1e-9), name


@pytest.mark.parametrize(("scenario_id", "row"), [("A", "30Y"), ("C", "30Y contributions")])
def test_failure_rates_by_group_match_table_01_of_part_42(scenario_id: str, row: str) -> None:
    """With one more year of work, the state is that of the start of the work."""
    scenario = next(scenario for scenario in SCENARIOS if scenario.id == scenario_id)
    table = comparison.load_tables()["part42_table01"]
    published = dict(zip(table["columns"], {n: v for (n,), v in table["rows"]}[row], strict=True))
    for name, ours in _failure_rates_by_group(scenario).items():
        # The largest difference accepted for this table in test_article_classification.py.
        assert ours == pytest.approx(published[name], abs=0.07), name


def test_success_by_cape_matches_part_3() -> None:
    """4%, all equity, no final value: 89% over 30 years and 72% over 60 with CAPE 20-30."""
    document = load_yaml(STUDIES / "ern_part3_2016.yaml")
    document["cohorts"] |= ARTICLE_COHORTS
    document["allocation_policy"]["equity_allocation"] = [1.0]
    document["experiments"] = document["experiments"][:1]
    study = _open(document)
    states = cohort_start_states(study)
    batch = run_cohort_batch(study, range(len(study.cohorts)))

    successes: Counter[int] = Counter()
    totals: Counter[int] = Counter()
    for outcome in batch.outcomes:
        cape = states[outcome.cohort_index].cape
        assert cape is not None
        if classify_cape_regime(cape) is CapeRegime.HIGH:
            horizon = int(str(study.param_configs[outcome.configuration_index].values[
                "horizon_years"
            ]))
            totals[horizon] += 1
            successes[horizon] += outcome.success
    assert totals == {30: 358, 60: 358}
    for horizon, published in ((30, 89), (60, 72)):
        # The tolerance of the anchors of Part 3: 1 point.
        assert 100 * successes[horizon] / totals[horizon] == pytest.approx(published, abs=1)


def test_a_cohort_that_starts_in_the_projection_has_no_cape() -> None:
    document = load_yaml(STUDIES / "ern_part42.yaml")
    del document["omy"]
    document["cohorts"] |= {"start_date": "2026-01-01", "end_date": "2027-01-01"}
    study = _open(document)

    states = cohort_start_states(study)

    assert [state.cape is None for state in states] == [
        cohort.start_date > date(2026, 6, 1) for cohort in study.cohorts
    ]
    assert {state.cape is None for state in states} == {True, False}
    assert all(0 <= state.drawdown < 1 for state in states)
