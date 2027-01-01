"""Published values and statements of the articles against the independent calculation.

``tests/functional/ern/test_article_rates.py`` checks that the engine gives the same rates, so
these results are also those of the engine.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from types import MappingProxyType

import numpy as np
import pytest
from numpy.typing import NDArray

from tools.ern import compare_published_tables as comparison
from tools.ern.compare_published_tables import Outcome, Value

# Values reproduced, explained, fitted, and unexplained, and the largest difference of the last ones
# in the unit of the table: points, or dollars in table 05 of Part 42.
EXPECTED = {
    "part01_table01": (171, 0, 6, 3, 0.65),
    "part02_table01": (427, 0, 12, 11, 0.93),
    "part02_table01_updated": (103, 0, 83, 14, 0.23),
    "part19_table01": (321, 0, 5, 4, 0.039),
    "part19_table02": (17, 4, 3, 0, 0),
    "part20_table02": (398, 0, 5, 7, 0.039),
    "part20_table03": (387, 0, 0, 23, 0.03),
    "part20_table04": (356, 0, 16, 58, 0.72),
    "part20_table06": (471, 0, 8, 13, 0.039),
    "part42_table05": (50, 0, 7, 33, 3.8),
    "part42_table01": (99, 0, 0, 1, 0.07),
    "part49_chart01_table": (12, 0, 0, 0, 0),
    "part49_loan_ratios": (14, 1, 0, 0, 0),
}

type Rates = Mapping[str, comparison.Rates]


@pytest.fixture(scope="module")
def market() -> comparison.Market:
    return comparison.Market.load()


@pytest.fixture(scope="module")
def comparisons(market: comparison.Market) -> tuple[comparison.Comparison, ...]:
    return tuple(comparison.classify(market, comparison.load_tables()))


@pytest.fixture(scope="module")
def cape(market: comparison.Market) -> NDArray[np.float64]:
    """CAPE of the month before each cohort."""
    months = [comparison.month_index(cohort) - 1 for cohort in comparison.COHORTS]
    values = np.array([market.cape[comparison.month_label(month)] for month in months])
    values.setflags(write=False)
    return values


@pytest.fixture(scope="module")
def part1_rates(market: comparison.Market) -> Rates:
    """Rates of the 21 equity shares of Parts 1 to 3."""
    data = comparison.Glidepaths.load(market, comparison.PART1, nominal_peak=True)
    names = [f"{share}% fixed" for share in range(0, 101, 5)]
    return MappingProxyType({name: data.rates(name) for name in names})


def _success(rates: NDArray[np.float64], withdrawal: float) -> float:
    return 100 * float(np.mean(rates >= withdrawal - 1e-10))


@pytest.mark.parametrize(
    ("published", "ours", "unit", "reproduced"),
    [
        (3.25, 3.2599, 0.01, True),
        (3.25, 3.2601, 0.01, False),
        (3.984, 3.9935, 0.001, True),
        (12.3, 12.349, 0.1, True),
        (12.3, 12.351, 0.1, False),
        (97, 97.49, 1, True),
        (97, 97.51, 1, False),
    ],
)
def test_a_value_is_reproduced_within_the_tolerance_of_the_article(
    published: float, ours: float, unit: float, reproduced: bool
) -> None:
    assert Value("table", "label", published, ours, unit).is_reproduced is reproduced


@pytest.mark.parametrize("table", EXPECTED)
def test_every_published_value_is_classified(
    comparisons: tuple[comparison.Comparison, ...], table: str
) -> None:
    items = [item for item in comparisons if item.value.table == table]
    outcomes = Counter(item.outcome for item in items)
    *counts, limit = EXPECTED[table]
    assert [outcomes[outcome] for outcome in Outcome] == counts
    rest = [item.remaining for item in items if item.outcome is Outcome.UNEXPLAINED]
    assert max(rest, default=0) <= limit


def test_no_table_is_left_out(comparisons: tuple[comparison.Comparison, ...]) -> None:
    assert {item.value.table for item in comparisons} == set(EXPECTED)
    assert len(comparisons) == 3143


def test_all_failsafe_rates_of_the_updated_table_are_reproduced(
    comparisons: tuple[comparison.Comparison, ...],
) -> None:
    failsafe = [
        item
        for item in comparisons
        if item.value.table == "part02_table01_updated" and item.value.label.endswith("failsafe")
    ]
    assert len(failsafe) == 20
    assert all(item.outcome in (Outcome.REPRODUCED, Outcome.FITTED) for item in failsafe)


def test_part1_longer_horizon_lowers_the_rate_of_each_cohort(part1_rates: Rates) -> None:
    """Over one point on average, but about half a point when the rate is low."""
    rates = part1_rates["80% fixed"]
    thirty, sixty = rates(30, 0), rates(60, 0)
    fall = thirty - sixty
    assert np.all(fall > 0)
    assert 1 < np.mean(fall) < 1.25
    assert np.mean(fall[thirty < 4.25]) == pytest.approx(0.5, abs=0.1)


def test_part2_success_by_equity_share(part1_rates: Rates) -> None:
    """What the article says of its two charts, whose lines have no printed numbers."""

    def curve(withdrawal: float, years: int, target: float) -> list[float]:
        return [_success(rates(years, target), withdrawal) for rates in part1_rates.values()]

    # Each curve has the shares from 0 to 100% in steps of 5.
    half = 10
    assert curve(4, 30, 0)[half] == pytest.approx(95, abs=0.5)
    assert curve(4, 60, 0)[half] == pytest.approx(65, abs=0.5)
    # "Pretty much fool-proof" for 30 years, also below half of equity.
    assert min(curve(3.5, 30, 0)[half - 3 :]) > 99
    for withdrawal in (3.5, 4.0):
        for target in (0.0, 1.0):
            # "Monotonically increasing": the largest fall is of less than one point.
            sixty = curve(withdrawal, 60, target)
            assert np.all(np.diff(sixty) > -1)
        # Preserving the capital is easier in 60 years than in 30, with enough equity.
        for thirty, longer in zip(
            curve(withdrawal, 30, 1)[half:], curve(withdrawal, 60, 1)[half:], strict=True
        ):
            assert longer > thirty


def test_part2_cost_of_preserving_the_capital(part1_rates: Rates) -> None:
    rates = part1_rates["80% fixed"]
    distances = {years: float(np.median(rates(years, 0) - rates(years, 1))) for years in (30, 60)}
    assert distances[30] == pytest.approx(1.25, abs=0.02)
    assert distances[60] == pytest.approx(0.19, abs=0.01)


def test_part3_statements_about_low_cape(
    part1_rates: Rates, cape: NDArray[np.float64]
) -> None:
    """The article rounds to 100%: at most 2 of 1,323 cohorts fail."""
    lowest, low = cape < 15, cape <= 20
    for share in range(45, 101, 5):
        assert _success(part1_rates[f"{share}% fixed"](30, 0)[lowest], 4) > 99.5
    for years in (30, 60):
        assert _success(part1_rates["100% fixed"](years, 0.5)[low], 3.5) > 99.5


def test_part3_lower_rate_is_safe_with_80_to_90_percent_equity(
    part1_rates: Rates, cape: NDArray[np.float64]
) -> None:
    group = (cape > 20) & (cape <= 30)
    for share in (80, 85, 90):
        assert _success(part1_rates[f"{share}% fixed"](60, 0.5)[group], 3.25) > 99.5


def test_part19_failure_rates_with_high_cape(
    market: comparison.Market, cape: NDArray[np.float64]
) -> None:
    """Chart of 3.5% for 60 years: approximate values, read from its bars."""
    data = comparison.Glidepaths.load(market, comparison.PART19, nominal_peak=True)
    high = cape > 20

    def failures(strategy: str) -> float:
        return 100 - _success(data.rates(strategy)(60, 0)[high], 3.5)

    fixed = {share: failures(f"{share}% fixed") for share in (60, 80, 100)}
    assert fixed == pytest.approx({60: 17, 80: 7, 100: 12}, abs=1.5)
    for slope in ("0.3", "0.4"):
        for mode in ("pass.", "actv."):
            assert failures(f"60->100%, {slope}%, {mode}") < min(fixed.values()) / 2


@pytest.mark.parametrize("reverse", [False, True])
def test_percentile_uses_hazen_order_statistics(reverse: bool) -> None:
    rates = np.array([1.0, 2.0, 3.0, 4.0])
    if reverse:
        rates = rates[::-1]
    assert comparison.percentile(rates, "25%") == 1.5
    assert comparison.percentile(rates, "failsafe") == 1.0


def test_part42_one_extra_return_fits_table_05() -> None:
    tables = comparison.load_tables()
    article = comparison.Market.of_article(comparison.PART42)
    fitted = article.with_extra_return(comparison.PART42.cutoff, comparison.PART42_EXTRA_RETURN)
    for market, limit in ((article, 22.2), (fitted, 3.8)):
        budgets, failures = comparison.part42_values(market, tables, comparison.PART42)
        assert len(budgets) == 90
        assert max(abs(value.ours - value.published) for value in budgets) < limit
        assert len(failures) == 100
        assert sum(value.steps == 0 for value in failures) >= 99


def _in_cohorts(item: comparison.Comparison) -> float:
    """The difference of a share of cohorts beyond the rounding of the article, in cohorts."""
    cohorts = 415 if item.value.table == "part20_table04" else len(comparison.COHORTS)
    return max(0, item.remaining - item.value.unit / 2) * cohorts / 100


def test_unexplained_shares_are_of_a_few_cohorts(
    comparisons: tuple[comparison.Comparison, ...],
) -> None:
    shares = [
        item
        for item in comparisons
        if item.outcome is Outcome.UNEXPLAINED
        and (item.value.table.startswith("part0") or item.value.table == "part20_table04")
    ]
    assert len(shares) == 86
    assert max(_in_cohorts(item) for item in shares) < 8
    assert max(
        _in_cohorts(item) for item in shares if item.value.table == "part20_table04"
    ) < 3
