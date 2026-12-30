"""Rule for the peak of active glidepaths, against the published tables of Parts 19 and 20."""

from __future__ import annotations

import json

import numpy as np

from fbf.core.datasets import load_canonical_dataset
from fbf.core.execution._glidepath import active_glidepath_underwater_flags
from tests.support.ern.constants import CANONICAL_DATA_DIR, FIXTURE_DATA_DIR
from tools.ern import compare_published_tables as comparison

RATE_TABLES = ("part19_table01", "part20_table02", "part20_table03", "part20_table06")


def _close_active_rates(nominal_peak: bool) -> tuple[int, int]:
    """Active withdrawal rates within 0.01 points of the published value, and all of them."""
    path = FIXTURE_DATA_DIR / "article_published_tables.json"
    tables = json.loads(path.read_text(encoding="utf-8"))["tables"]
    market = comparison.Market.load()
    glidepaths = comparison.Glidepaths.load(market, comparison.PART19, nominal_peak)
    previous = [comparison.month_index(cohort) - 1 for cohort in comparison.COHORTS]
    high = np.array([market.cape[comparison.month_label(month)] for month in previous]) > 20
    close = total = 0
    for table in RATE_TABLES:
        for (strategy,), values in tables[table]["rows"]:
            if not strategy.endswith("actv."):
                continue
            rates = glidepaths.rates(strategy)
            for column, published in zip(tables[table]["columns"], values, strict=True):
                ours = comparison.glidepath_value(table, column, rates, high)
                close += abs(ours - published) <= 0.01 + 1e-9
                total += 1
    return close, total


def test_nominal_peak_since_the_retirement_fits_the_published_rates() -> None:
    close, total = _close_active_rates(nominal_peak=True)
    assert total == 504
    assert close >= 0.85 * total
    assert _close_active_rates(nominal_peak=False)[0] < 0.45 * total


def test_every_cohort_is_underwater_in_the_months_of_the_published_nominal_index() -> None:
    dataset = load_canonical_dataset(CANONICAL_DATA_DIR)
    level = comparison.Glidepaths.load(
        comparison.Market.load(), comparison.CURRENT, nominal_peak=True
    ).level
    for cohort in range(0, len(comparison.COHORTS), 7):
        start = dataset.snapshots[cohort].date
        flags = active_glidepath_underwater_flags(dataset.slice(start, 720), 720)
        path = level[cohort : cohort + 720]
        expected = path < np.maximum.accumulate(path) * (1 - 1e-12)
        assert flags == expected.tolist(), start
