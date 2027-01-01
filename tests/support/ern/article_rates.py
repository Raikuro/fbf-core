"""Check that the engine gives the largest withdrawal rates of the independent calculation.

``tools/ern/compare_published_tables.py`` calculates the largest rate of every cohort without the
engine and compares it with the published tables. If the engine succeeds just below that rate
and fails just above it, its own largest rate is the same, and so is every published
comparison. This needs two runs per cohort instead of the 17 of a search.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

import numpy as np
from numpy.typing import NDArray

from fbf.core.datasets.ern import ProjectionConfig, prepare_ern_dataset
from fbf.core.execution import ExecutionOptions
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.ern.part20_planner import Part20ExecutionContext
from tests.support.ern.part20_strategies import Part20Strategy
from tests.support.ern.part1920_cape_vintage import build_context_from_cape_dir
from tools.ern.compare_published_tables import COHORTS, Projection

# Relative distance from the largest rate at which the result must change.
MARGIN = 1e-9
ARTICLES_DIR = CANONICAL_DATA_DIR.parent / "articles"
_LAST_MONTH = date(2075, 12, 1)
_COHORT_DATES = np.array([f"{cohort}-01" for cohort in COHORTS])


def article_context(projection: Projection) -> Part20ExecutionContext:
    """The data and the future returns of an article, or the current data if it has no files."""
    directory = ARTICLES_DIR / projection.cutoff
    prepared = prepare_ern_dataset(
        CANONICAL_DATA_DIR,
        config=ProjectionConfig(
            historical_data_cutoff=date.fromisoformat(f"{projection.cutoff}-01"),
            equity_annual=Decimal(str(projection.equity[0])),
            equity_annual_after=Decimal(str(projection.equity[1])),
            bond_annual=Decimal(str(projection.bond[0])),
            bond_annual_after=Decimal(str(projection.bond[1])),
        ),
        required_through=_LAST_MONTH,
        files={path.stem: path.read_bytes() for path in directory.glob("*.csv")},
    )
    return build_context_from_cape_dir(CANONICAL_DATA_DIR, prepared=prepared)


def strategy_of(name: str) -> Part20Strategy:
    """Production strategy of a row of the tables, such as ``60->100%, 0.4%, actv.``"""
    glide = re.fullmatch(r"(\d+)->(\d+)%, ([\d.]+)%, (pass|actv)\.", name)
    if glide is None:
        share = Decimal(name.removesuffix("% fixed")) / 100
        return Part20Strategy(id=name, kind="static", equity_allocation=share)
    start, end, slope, mode = glide.groups()
    # The article rounds this slope: it covers 40 points in 30 years.
    monthly = Decimal("0.4") / 360 if slope == "0.11" else Decimal(slope) / 100
    return Part20Strategy(
        id=name,
        kind="glidepath",
        start_equity=Decimal(start) / 100,
        end_equity=Decimal(end) / 100,
        slope=monthly,
        mode="passive" if mode == "pass" else "active",
    )


def article_name(strategy_id: str) -> str:
    """Name in the tables of a production strategy, the opposite of :func:`strategy_of`."""
    kind, first, *rest = strategy_id.split("_")
    if kind == "static":
        return f"{int(first)}% fixed"
    last, slope, mode = rest
    percent = f"{100 * float(slope):.2f}".rstrip("0")
    return f"{int(first)}->{int(last)}%, {percent}%, {'pass' if mode == 'passive' else 'actv'}."


def cohorts_that_differ(
    context: Part20ExecutionContext,
    strategy: Part20Strategy,
    years: int,
    target: float,
    percent: NDArray[np.float64],
    chosen: NDArray[np.bool_] | None = None,
) -> list[str]:
    """Cohorts whose largest rate in the engine is not the given one, in percent.

    A rate below zero means that the cohort misses the target without any withdrawal, so the
    engine must fail with the smallest one.
    """
    selected = np.full(len(COHORTS), True) if chosen is None else chosen
    dates = _COHORT_DATES[selected].tolist()
    rates = percent[selected] / 100
    possible = rates > 0
    below = np.where(possible, rates * (1 - MARGIN), MARGIN)
    above = np.where(possible, rates * (1 + MARGIN), MARGIN)
    rows = [
        (strategy, cohort, Decimal(repr(float(rate))))
        for withdrawals in (below, above)
        for cohort, rate in zip(dates, withdrawals, strict=True)
    ]
    bundle = context.build_units(
        rows=rows,
        horizon_months=years * 12 + 1,
        final_value_target=Decimal(str(target)),
        step_label=f"{strategy.id} {years}Y {target}",
    )
    succeeds = context.execute(bundle, ExecutionOptions(summary_only=True))
    # The growth factors of one strategy are of no use to the next one.
    context.glidepath_gf_cache.clear()
    low, high = succeeds[: len(dates)], succeeds[len(dates) :]
    return [
        cohort
        for cohort, expected, first, second in zip(dates, possible, low, high, strict=True)
        if first != expected or second
    ]
