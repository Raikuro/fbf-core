"""Rule for the peak of active glidepaths, against the published tables of Parts 19 and 20."""

from __future__ import annotations

import json

import numpy as np

from tests.support.ern.constants import FIXTURE_DATA_DIR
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
    assert close >= 0.8 * total
    assert _close_active_rates(nominal_peak=False)[0] < 0.4 * total
