"""The engine gives the largest rates of the independent calculation in every cohort.

``tests/integration/scripts/test_article_classification.py`` compares the same rates with the
tables and statements of Parts 1, 2, 3, 19, and 20, so together they compare the engine with them.
The targets of 25 and 75 % of Part 2 are not here: ``test_success_grid.py`` runs them.
"""

from __future__ import annotations

import pytest

from tests.support.ern.article_rates import article_context, cohorts_that_differ, strategy_of
from tests.support.ern.part20_planner import Part20ExecutionContext
from tools.ern import compare_published_tables as comparison

PART1_STRATEGIES = [f"{share}% fixed" for share in range(0, 101, 5)]
UPDATE_STRATEGIES = [f"{share}% fixed" for share in (0, 25, 50, 75, 100)]
# This table has all the strategies of the others, and two more fixed shares.
PART19_STRATEGIES = [row[0][0] for row in comparison.load_tables()["part20_table04"]["rows"]]

type Data = tuple[Part20ExecutionContext, comparison.Glidepaths]


def _load(projection: comparison.Projection, market: comparison.Market) -> Data:
    data = comparison.Glidepaths.load(market, projection, nominal_peak=True)
    return article_context(projection), data


@pytest.fixture(scope="module")
def part1() -> Data:
    return _load(comparison.PART1, comparison.Market.of_article(comparison.PART1))


@pytest.fixture(scope="module")
def part2_update() -> Data:
    return _load(comparison.PART2_UPDATE, comparison.Market.load())


@pytest.fixture(scope="module")
def part19() -> Data:
    return _load(comparison.PART19, comparison.Market.of_article(comparison.PART19))


def _check(data: Data, name: str, cases: list[tuple[int, float]], high_only: bool) -> None:
    context, glidepaths = data
    rates = glidepaths.rates(name)
    chosen = comparison.Market.load().high_cape() if high_only else None
    for years, target in cases:
        percent = rates(years, target)
        different = cohorts_that_differ(
            context, strategy_of(name), years, target, percent, chosen
        )
        assert different == [], (name, years, target)


@pytest.mark.ern_e2e
@pytest.mark.parametrize("name", PART1_STRATEGIES)
def test_fixed_shares_of_parts_1_to_3(part1: Data, name: str) -> None:
    targets = [(years, target) for years in (30, 60) for target in (0, 0.5, 1)]
    _check(part1, name, [*targets, (40, 0), (50, 0)], high_only=False)


@pytest.mark.ern_e2e
@pytest.mark.parametrize("name", UPDATE_STRATEGIES)
def test_updated_table_of_part_2(part2_update: Data, name: str) -> None:
    _check(part2_update, name, [(years, 0) for years in (30, 40, 50, 60)], high_only=False)


@pytest.mark.ern_e2e
@pytest.mark.parametrize("name", PART19_STRATEGIES)
def test_strategies_of_parts_19_and_20(part19: Data, name: str) -> None:
    _check(part19, name, [(60, 0), (30, 0)], high_only=False)
    _check(part19, name, [(60, 0.5), (60, 1)], high_only=True)
