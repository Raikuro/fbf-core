#!/usr/bin/env python3
"""Compare the published tables of Parts 1, 2, 19, 20, 42, and 49 without the engine.

Research evidence only. It reads the real return and CAPE series and the published values in
``tests/fixtures/ern/article_published_tables.json``. It does not import the simulation
engine, so an error in the engine cannot hide here.

The largest constant withdrawal of a cohort is linear in its cash flows, so it needs one
pass over its returns: withdraw at the start of the month, then apply the blended return
minus one twelfth of the annual fee.

Parts 1, 2, 19, 20, and 42 are compared twice: with the current data and default future
returns, and with the cutoff and future returns of each article. What changes between both is
the effect of the data; what remains in the second one has another cause.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"
_PUBLISHED = _REPO_ROOT / "tests" / "fixtures" / "ern" / "article_published_tables.json"

FEE = 0.0005
FIRST_COHORT = "1871-02"
LAST_COHORT = "2015-12"
TARGETS = (0.0, 0.25, 0.5, 0.75, 1.0)
DECADES = ("192", "193", "194", "195", "196", "197", "198", "199", "200")


@dataclass(frozen=True)
class Projection:
    """Last historical month, and real annual returns for 10 years and after them."""

    cutoff: str
    equity: tuple[float, float]
    bond: tuple[float, float]


# Latest data and default future returns of the project.
CURRENT = Projection("2026-06", (0.04, 0.055), (0.025, 0.0225))
# Part 1 states its cutoff and returns. Part 42 shows its returns; its cutoff is assumed.
PART1 = Projection("2016-09", (0.066, 0.066), (0.0, 0.026))
PART42 = Projection("2020-12", (0.035, 0.05), (0.0, 0.015))
# Part 19 states the cutoff of Parts 19 and 20, and only calls its returns "conservative".
PART19 = Projection("2017-07", CURRENT.equity, CURRENT.bond)
PART19_ALTERNATIVES = {
    "returns of Part 1": Projection(PART19.cutoff, PART1.equity, PART1.bond),
    "returns of Part 42": Projection(PART19.cutoff, PART42.equity, PART42.bond),
}


@dataclass(frozen=True)
class Plan:
    """Part 42 scenario: months, months of extra work, contribution, pension, target."""

    months: int
    delay: int
    contribution: float
    pension: float
    target: float


PART42_WEALTH = 2_000_000.0
PART42_PLANS = {
    "30Y": Plan(360, 0, 0, 0, 0.25),
    "30Y delay": Plan(360, 12, 0, 0, 0.25),
    "30Y contributions": Plan(360, 12, 5000, 0, 0.25),
    "50Y": Plan(600, 0, 0, 0, 0),
    "50Y delay": Plan(600, 12, 0, 0, 0),
    "50Y contributions": Plan(600, 12, 5000, 0, 0),
    "50Y pension": Plan(600, 0, 0, 3000, 0),
    "50Y pension delay": Plan(600, 12, 0, 3000, 0),
    "50Y pension contributions": Plan(600, 12, 5000, 3000, 0),
    "50Y pension 2-year delay": Plan(600, 24, 5000, 3000, 0),
}


def month_index(label: str) -> int:
    return int(label[:4]) * 12 + int(label[5:7]) - 1


def month_label(index: int) -> str:
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def load_series(name: str) -> dict[str, float]:
    with open(_DATA_DIR / name, newline="") as handle:
        return {row["date"][:7]: float(row["value"]) for row in csv.DictReader(handle)}


@dataclass(frozen=True)
class Market:
    equity: dict[str, float]
    bond: dict[str, float]
    cape: dict[str, float]
    drawdown: dict[str, float]
    nominal_equity: dict[str, float]

    @classmethod
    def load(cls) -> Market:
        equity = load_series("spx_tr_real.csv")
        level = peak = 1.0
        drawdown = {month_label(month_index(FIRST_COHORT) - 1): 0.0}
        for month in sorted(equity):
            level *= 1 + equity[month]
            peak = max(peak, level)
            drawdown[month] = 1 - level / peak
        return cls(
            equity,
            load_series("bond_10y_tr_real.csv"),
            load_series("cape_shiller.csv"),
            drawdown,
            load_series("extraction/spx_tr.csv"),
        )

    def assets(self, projection: Projection, months: int) -> list[tuple[float, float]]:
        """Equity and bond returns from the first cohort."""
        first, cutoff = month_index(FIRST_COHORT), month_index(projection.cutoff)
        returns = []
        for index in range(first, first + months):
            if index <= cutoff:
                equity, bond = self.equity[month_label(index)], self.bond[month_label(index)]
            else:
                phase = 0 if index - cutoff <= 120 else 1
                equity = (1 + projection.equity[phase]) ** (1 / 12) - 1
                bond = (1 + projection.bond[phase]) ** (1 / 12) - 1
            returns.append((equity, bond))
        return returns

    def returns(self, weight: float, projection: Projection, months: int) -> list[float]:
        """Blended returns after the fee, from the first cohort."""
        return [
            weight * equity + (1 - weight) * bond - FEE / 12
            for equity, bond in self.assets(projection, months)
        ]


COHORTS = [
    month_label(i) for i in range(month_index(FIRST_COHORT), month_index(LAST_COHORT) + 1)
]


def success_table(
    market: Market, projection: Projection, weight: float, years: int
) -> dict[float, list[float]]:
    """Largest annual withdrawal rate of every cohort, for each final target."""
    months = years * 12
    returns = market.returns(weight, projection, len(COHORTS) + months)
    rates: dict[float, list[float]] = {target: [] for target in TARGETS}
    for start in range(len(COHORTS)):
        wealth, withdrawals = 1.0, 0.0
        for value in returns[start : start + months]:
            wealth *= 1 + value
            withdrawals = (withdrawals + 1) * (1 + value)
        for target in TARGETS:
            rates[target].append((wealth - target) / withdrawals * 12)
    return rates


def report(
    name: str, pairs: Sequence[tuple[str, float, float]], unit: float, details: bool = True
) -> None:
    """Print how many cells are equal, one unit away, or further, and list the last ones."""
    steps = [round(abs(ours - published) / unit) for _, published, ours in pairs]
    print(
        f"{name}: {len(pairs)} values, {steps.count(0)} equal, "
        f"{steps.count(1)} one unit away, {sum(s > 1 for s in steps)} further"
    )
    for (label, published, ours), step in zip(pairs, steps, strict=True):
        if details and step > 1:
            print(f"    {label}: published {published:g}, ours {ours:g}")


def compare_success(
    market: Market, tables: dict[str, Any], projection: Projection, name_of_data: str
) -> None:
    cache: dict[tuple[float, int], dict[float, list[float]]] = {}
    for name in ("part01_table01", "part02_table01"):
        pairs = []
        columns = tables[name]["columns"]
        for (target, equity, years), values in tables[name]["rows"]:
            key = (equity / 100, years)
            if key not in cache:
                cache[key] = success_table(market, projection, *key)
            rates = cache[key][target / 100]
            for column, published in zip(columns, values, strict=True):
                # The tolerance only absorbs binary rounding of the rate itself.
                share = sum(rate >= column / 100 - 1e-12 for rate in rates) / len(rates)
                label = f"{equity}% equity, {years}Y, target {target}%, {column}%"
                pairs.append((label, published, float(round(100 * share))))
        report(f"{name} ({name_of_data})", pairs, 1, projection != CURRENT)


def part42_budgets(returns: Sequence[float], plan: Plan) -> list[float]:
    """Largest annual budget of every cohort for one Part 42 scenario."""
    budgets = []
    for start in range(len(COHORTS)):
        wealth, withdrawals = PART42_WEALTH, 0.0
        for month in range(plan.months):
            if month < plan.delay:
                wealth += plan.contribution
            else:
                withdrawals += 1
            if month >= 360:
                wealth += plan.pension
            growth = 1 + returns[start + month]
            wealth *= growth
            withdrawals *= growth
        budgets.append((wealth - plan.target * PART42_WEALTH) / withdrawals * 12)
    return budgets


def compare_part42(
    market: Market, tables: dict[str, Any], projection: Projection, name_of_data: str
) -> None:
    returns = market.returns(0.75, projection, len(COHORTS) + 600)
    budgets = {name: part42_budgets(returns, plan) for name, plan in PART42_PLANS.items()}

    decades = tables["part42_table05"]
    pairs = []
    for (decade,), values in decades["rows"]:
        for name, published in zip(decades["columns"], values, strict=True):
            chosen = [
                budget
                for cohort, budget in zip(COHORTS, budgets[name], strict=True)
                if cohort.startswith(decade[:3])
            ]
            pairs.append((f"{name}, {decade}", published, float(round(min(chosen)))))
    largest = max(abs(ours / published - 1) for _, published, ours in pairs)
    within = sum(abs(ours - published) <= 5 for _, published, ours in pairs)
    print(
        f"part42_table05 ({name_of_data}): {len(pairs)} values, {within} within $5, "
        f"largest difference {100 * largest:.2f}%"
    )
    for label, published, ours in pairs:
        if projection != CURRENT and abs(ours - published) > 5:
            print(f"    {label}: published {published:,.0f}, ours {ours:,.0f}")

    def before(cohort: str) -> str:
        return month_label(month_index(cohort) - 1)

    groups: dict[str, Callable[[str], bool]] = {
        "All": lambda c: True,
        "Since 1926": lambda c: c >= "1926",
        "Since 1950": lambda c: c >= "1950",
        "CAPE <= 20": lambda c: market.cape[before(c)] <= 20,
        "CAPE > 20": lambda c: market.cape[before(c)] > 20,
        "S&P 500 high": lambda c: market.drawdown[before(c)] <= 1e-12,
        "Drawdown 0-10%": lambda c: 1e-12 < market.drawdown[before(c)] <= 0.1,
        "Drawdown 10-20%": lambda c: 0.1 < market.drawdown[before(c)] <= 0.2,
        "Drawdown 20-30%": lambda c: 0.2 < market.drawdown[before(c)] <= 0.3,
        "Drawdown > 30%": lambda c: market.drawdown[before(c)] > 0.3,
    }
    failures = tables["part42_table01"]
    pairs = []
    for (name,), values in failures["rows"]:
        for group, published in zip(failures["columns"], values, strict=True):
            chosen = [
                budget
                for cohort, budget in zip(COHORTS, budgets[name], strict=True)
                if groups[group](cohort)
            ]
            share = 100 * sum(budget < 80_000 for budget in chosen) / len(chosen)
            pairs.append((f"{name}, {group}", published, round(share, 1)))
    report(f"part42_table01 ({name_of_data})", pairs, 0.1, projection != CURRENT)


Rates = Callable[[int, float], NDArray[np.float64]]
"""Largest annual rate in percent of every cohort, by horizon in years and final target."""

PERCENTILES = {"failsafe": 0.0, "1%": 0.01, "3%": 0.03, "5%": 0.05, "10%": 0.1, "25%": 0.25}


@dataclass(frozen=True)
class Glidepaths:
    """Rates of the strategies of Parts 19 and 20 with one set of data.

    An active glidepath only advances after a month that closes below the peak. With
    ``nominal_peak``, as in the engine, it is that of the nominal index since the retirement;
    without it, that of the real index since 1871.
    """

    returns: NDArray[np.float64]
    level: NDArray[np.float64]
    nominal_peak: bool

    @classmethod
    def load(cls, market: Market, projection: Projection, nominal_peak: bool) -> Glidepaths:
        returns = np.array(market.assets(projection, len(COHORTS) + 720))
        level = np.concatenate([[1.0], np.cumprod(1 + returns[:, 0])])
        if nominal_peak:
            first = month_index(FIRST_COHORT) - 1
            known = month_index(projection.cutoff) - first + 1
            nominal = [market.nominal_equity[month_label(first + i)] for i in range(known)]
            # Future inflation is zero, as in the engine.
            level = np.concatenate([nominal, nominal[-1] * level[known:] / level[known - 1]])
        return cls(returns, level, nominal_peak)

    def rates(self, strategy: str) -> Rates:
        glide = re.fullmatch(r"(\d+)->(\d+)%, ([\d.]+)%, (pass|actv)\.", strategy)
        if glide:
            start, end = int(glide[1]) / 100, int(glide[2]) / 100
            # The article rounds this slope: it covers 40 points in 30 years.
            slope = 0.4 / 360 if glide[3] == "0.11" else float(glide[3]) / 100
        else:
            start = end = int(strategy.removesuffix("% fixed")) / 100
            slope = 0.0
        active = glide is not None and glide[4] == "actv"
        cohorts = np.arange(len(COHORTS))
        weight = np.full(len(COHORTS), start)
        wealth, withdrawals = np.ones(len(COHORTS)), np.zeros(len(COHORTS))
        peaks = np.maximum.accumulate(self.level)
        peak = self.level[cohorts] if self.nominal_peak else peaks[cohorts]
        ends = {}
        for month in range(720):
            now = cohorts + month
            peak = np.maximum(peak, self.level[now])
            # An active glidepath can advance in the first month, a passive one cannot.
            advance = self.level[now] < peak * (1 - 1e-12) if active else month > 0
            weight = np.minimum(end, weight + slope * advance)
            equity, bond = self.returns[now, 0], self.returns[now, 1]
            growth = 1 + weight * equity + (1 - weight) * bond - FEE / 12
            wealth = wealth * growth
            withdrawals = (withdrawals + 1) * growth
            ends[month + 1] = (wealth, withdrawals)

        def rates(years: int, target: float) -> NDArray[np.float64]:
            final, factor = ends[years * 12]
            result: NDArray[np.float64] = (final - target) / factor * 1200
            return result

        return rates


def percentile(rates: NDArray[np.float64], name: str) -> float:
    """Largest rate that fails in at most that share of the cohorts."""
    return float(np.sort(rates)[int(PERCENTILES[name] * len(rates) + 1e-9)])


def glidepath_value(table: str, column: str, rates: Rates, high: NDArray[np.bool_]) -> float:
    """Our value of one column of a table of Parts 19 or 20, in percent, not rounded."""
    if table == "part19_table02":
        # The article labels these cohorts with the last day of their first month.
        cohort = month_index(column[:7]) - month_index(FIRST_COHORT)
        return float(rates(60, 0)[cohort])
    if table == "part20_table04":
        horizon, rate = column.split(" ")
        failed = rates(int(horizon[:2]), 0)[high] < float(rate[:-1]) - 1e-10
        return 100 * float(np.mean(failed))
    if table == "part20_table06":
        _, target, name = column.split(" ")
        return percentile(rates(60, float(target[:-1]) / 100)[high], name)
    group, name = column.split(" ")
    cohorts = {"all": np.full(len(high), True), "CAPE>20": high, "CAPE<=20": ~high}[group]
    years = 30 if table == "part20_table03" else 60
    return percentile(rates(years, 0)[cohorts], name)


GLIDEPATH_UNITS = {
    "part19_table01": 0.01,
    "part19_table02": 0.001,
    "part20_table02": 0.01,
    "part20_table03": 0.01,
    "part20_table04": 0.1,
    "part20_table06": 0.01,
}


def compare_glidepaths(
    market: Market,
    tables: dict[str, Any],
    projection: Projection,
    name_of_data: str,
    nominal_peak: bool = True,
) -> dict[str, list[int]]:
    """Units of difference of every value, by kind of strategy, over Parts 19 and 20."""
    glidepaths = Glidepaths.load(market, projection, nominal_peak)
    cape = [market.cape[month_label(month_index(cohort) - 1)] for cohort in COHORTS]
    high = np.array(cape) > 20
    cache: dict[str, Rates] = {}
    steps: dict[str, list[int]] = {"fixed": [], "pass.": [], "actv.": []}
    print(f"Parts 19 and 20 ({name_of_data})")
    for table, unit in GLIDEPATH_UNITS.items():
        digits = round(-np.log10(unit))
        pairs = []
        for (strategy,), values in tables[table]["rows"]:
            if strategy not in cache:
                cache[strategy] = glidepaths.rates(strategy)
            for column, published in zip(tables[table]["columns"], values, strict=True):
                ours = round(glidepath_value(table, column, cache[strategy], high), digits)
                pairs.append((f"{strategy}, {column}", published, ours))
                steps[strategy[-5:]].append(round(abs(ours - published) / unit))
        report(f"  {table}", pairs, unit, details=False)
    for kind, found in steps.items():
        print(
            f"  strategies {kind}: {len(found)} values, {found.count(0)} equal, "
            f"{found.count(1)} one unit away, {sum(step > 1 for step in found)} further"
        )
    return steps


def loan_path(
    market: Market, cohort: str, withdrawal: float, draw: float, interest: float
) -> list[tuple[float, float]]:
    """Portfolio and loan of a rebalanced 75/25 portfolio, before each month's action."""
    projection = Projection("2026-06", (0, 0), (0, 0))
    start = month_index(cohort) - month_index(FIRST_COHORT)
    returns = market.returns(0.75, projection, start + 360)[start:]
    portfolio, loan = 1.0, 0.0
    path = [(portfolio, loan)]
    for value in returns:
        portfolio = (portfolio - withdrawal / 12) * (1 + value)
        loan = (loan + draw / 12) * (1 + interest / 12)
        path.append((portfolio, loan))
    return path


def compare_part49(market: Market, tables: dict[str, Any]) -> None:
    pairs = []
    ratios = tables["part49_loan_ratios"]
    for (cohort, withdrawal, draw, month), values in ratios["rows"]:
        for interest, published in zip(ratios["columns"], values, strict=True):
            path = loan_path(market, cohort, withdrawal / 100, draw / 100, interest / 100)
            portfolio, loan = path[month]
            label = f"{cohort}, {withdrawal}% + {draw}%, {interest}% interest, month {month}"
            pairs.append((label, published, round(100 * loan / portfolio, 2)))
    report("part49_loan_ratios", pairs, 0.01)

    portfolio, loan = loan_path(market, "1929-09", 0, 0.04, 0.03)[238]
    print(
        "part49 1929-09, loan only, 3% interest, month 238: "
        f"portfolio {1e6 * portfolio:,.0f} (published 1,185,000), "
        f"loan {1e6 * loan:,.0f} (published 1,085,000)"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--part42-cutoff",
        default=PART42.cutoff,
        metavar="YYYY-MM",
        help="last historical month for Part 42 (default: %(default)s)",
    )
    arguments = parser.parse_args()
    tables = json.loads(_PUBLISHED.read_text(encoding="utf-8"))["tables"]
    market = Market.load()
    part42 = Projection(arguments.part42_cutoff, PART42.equity, PART42.bond)
    compare_success(market, tables, CURRENT, "current data")
    compare_success(market, tables, PART1, f"data to {PART1.cutoff}")
    compare_glidepaths(market, tables, CURRENT, "current data")
    compare_glidepaths(market, tables, PART19, f"data to {PART19.cutoff}")
    for name, projection in PART19_ALTERNATIVES.items():
        compare_glidepaths(market, tables, projection, f"data to {projection.cutoff}, {name}")
    compare_glidepaths(
        market, tables, PART19, f"data to {PART19.cutoff}, real peak since 1871", False
    )
    compare_part42(market, tables, CURRENT, "current data")
    compare_part42(market, tables, part42, f"data to {part42.cutoff}")
    compare_part49(market, tables)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
