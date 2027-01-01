"""The state of the market at the start of each cohort, and the published groups built on it."""

from __future__ import annotations

import json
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
    CohortStartState,
    OpenStudy,
    StudyConfiguration,
    StudyDefinition,
    cohort_start_states,
    open_study,
    run_cohort_batch,
)
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.policies.cape_regime import CapeRegime, classify_cape_regime
from tests.support.yaml import load_yaml
from tools.ern import compare_published_tables as comparison

STUDIES = Path("examples/studies")
DATA_DIR = "data/inputs/ern"
WEALTH = Money(Decimal(2000000), Currency.EUR)
# The runs of the 1,739 cohorts of the articles start the month before their label.
ARTICLE_COHORTS = {"start_date": "1871-01-01", "end_date": "2015-11-01"}
GROUPS = (
    "CAPE <= 20",
    "CAPE > 20",
    "S&P 500 high",
    "Drawdown 0-10%",
    "Drawdown 10-20%",
    "Drawdown 20-30%",
    "Drawdown > 30%",
)


def _open(document: dict[str, Any]) -> OpenStudy:
    configuration = StudyConfiguration.from_mapping(document)
    return open_study(StudyDefinition(configuration, WEALTH), DATA_DIR)


def _part42(*, one_more_year: bool) -> OpenStudy:
    """75% equity and 4%, with the data of the article."""
    document = load_yaml(STUDIES / "ern_part42_2020.yaml")
    document["allocation_policy"]["equity_allocation"] = [0.75]
    document["withdrawal_policy"]["withdrawal_rate"] = [0.04]
    if not one_more_year:
        del document["omy"]
    return _open(document)


def _groups(states: tuple[CohortStartState, ...]) -> dict[str, NDArray[np.bool_]]:
    """The groups of table 01 of Part 42 by the state at the start."""
    assert all(state.cape is not None for state in states)
    high = np.array([state.cape is not None and state.cape > 20 for state in states])
    falls = [state.drawdown for state in states]
    limits = [Decimal(0), Decimal("0.1"), Decimal("0.2"), Decimal("0.3"), Decimal(1)]
    columns = [~high, high, np.array([fall == 0 for fall in falls])]
    for low, upper in pairwise(limits):
        columns.append(np.array([low < fall <= upper for fall in falls]))
    return dict(zip(GROUPS, columns, strict=True))


@pytest.fixture(scope="module")
def article_study() -> OpenStudy:
    return _part42(one_more_year=True)


def test_groups_have_the_cohorts_of_the_published_rules(article_study: OpenStudy) -> None:
    states = cohort_start_states(article_study)
    assert len(states) == len(article_study.cohorts) == len(comparison.COHORTS) == 1739
    market = comparison.Market.load()

    published = comparison.part42_groups(market)
    for name, chosen in _groups(states).items():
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


@pytest.mark.parametrize(
    ("row", "one_more_year"), [("30Y", False), ("30Y contributions", True)]
)
def test_failure_rates_by_group_match_table_01_of_part_42(
    row: str, one_more_year: bool
) -> None:
    """With one more year of work, the state is that of the start of the work."""
    study = _part42(one_more_year=one_more_year)
    batch = run_cohort_batch(study, range(len(study.cohorts)))
    failed = np.array([not outcome.success for outcome in batch.outcomes])

    table = comparison.load_tables()["part42_table01"]
    published = dict(zip(table["columns"], {n: v for (n,), v in table["rows"]}[row], strict=True))
    for name, chosen in _groups(cohort_start_states(study)).items():
        ours = 100 * float(np.mean(failed[chosen]))
        # The largest difference accepted for this table in test_article_classification.py.
        assert ours == pytest.approx(published[name], abs=0.24), name


def test_success_by_cape_matches_part_3() -> None:
    """4%, all equity, no final value: 89% over 30 years and 72% over 60 with CAPE 20-30."""
    path = Path("src/fbf/core/research/config/part3_2016.json")
    document = json.loads(path.read_text(encoding="utf-8"))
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
