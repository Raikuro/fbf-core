#!/usr/bin/env python3
"""Compare the published tables of Parts 1, 2, 19, 20, 42, and 49 without the engine.

Research evidence only. It reads the real return and CAPE series and the published values in
``tests/fixtures/ern/article_published_tables.json``. It does not import the simulation
engine, so an error in the engine cannot hide here.

The largest constant withdrawal of a cohort is linear in its cash flows, so it needs one
pass over its returns: withdraw at the start of the month, then apply the blended return
minus one twelfth of the annual fee.

Parts 1, 2, 19, 20, and 42 are compared twice: with the current data and default future
returns, and with the data and future returns of each article. What changes between both is
the effect of the data; what remains in the second one has another cause.

``classify`` then sorts every value into reproduced, explained, fitted, or unexplained. The tests in
``tests/functional/ern`` show that the engine gives the same results as this calculation.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"
_ARTICLES = _REPO_ROOT / "data" / "inputs" / "articles"
_FIXTURES = _REPO_ROOT / "tests" / "fixtures" / "ern"
_PUBLISHED = _FIXTURES / "article_published_tables.json"
_AUTHOR_RETURNS = _FIXTURES / "author_returns_2022.csv"
_CAPE_2017 = _FIXTURES / "cape_vintages" / "part1920_20170821" / "cape_shiller.csv"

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
# Fitted to the budgets of table 05 only: a level of the portfolio 0.095% higher at the end of
# 2020; the data cannot tell in which month it arises.
PART42_EXTRA_RETURN = 0.00095
# Fitted to the tables. The article would show this return of bonds as the 2.6% of ``PART1``.
PART1_FITTED = Projection(PART1.cutoff, PART1.equity, (0.0, 0.0255))
# The table that Part 2 added in 2023 states its cutoff, but not its future returns.
PART2_UPDATE = Projection("2023-05", CURRENT.equity, CURRENT.bond)
# Part 19 states the cutoff of Parts 19 and 20, and only calls its returns "conservative". The
# author published a forecast of 3.75% for equity one month before. The returns after ten years
# are the ones of Parts 1 and 6. Only the 1.5% of bonds is fitted, with the fixed shares.
PART19 = Projection("2017-07", (0.0375, 0.066), (0.015, 0.026))
# Fitted to the tables: no article states the return of equity after ten years.
PART19_FITTED = Projection(PART19.cutoff, (0.0375, 0.065), PART19.bond)
# All four returns are fitted to the table, rounded to a quarter of a point.
PART2_UPDATE_FITTED = Projection(PART2_UPDATE.cutoff, (0.04, 0.07), (0.015, 0.0225))
PART19_ALTERNATIVES = {
    "default returns": Projection(PART19.cutoff, CURRENT.equity, CURRENT.bond),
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


def load_series(path: Path, column: str = "value") -> dict[str, float]:
    with path.open(newline="") as handle:
        return {row["date"][:7]: float(row[column]) for row in csv.DictReader(handle)}


def drawdowns(equity: dict[str, float]) -> dict[str, float]:
    """Fall of the real index from its highest month-end value since 1871."""
    level = peak = 1.0
    result = {month_label(month_index(FIRST_COHORT) - 1): 0.0}
    for month in sorted(equity):
        level *= 1 + equity[month]
        peak = max(peak, level)
        result[month] = 1 - level / peak
    return result


@dataclass(frozen=True)
class Market:
    equity: dict[str, float]
    bond: dict[str, float]
    cape: dict[str, float]
    drawdown: dict[str, float]
    nominal_equity: dict[str, float]

    @classmethod
    def load(cls) -> Market:
        equity = load_series(_DATA_DIR / "spx_tr_real.csv")
        return cls(
            equity,
            load_series(_DATA_DIR / "bond_10y_tr_real.csv"),
            load_series(_DATA_DIR / "cape_shiller.csv"),
            drawdowns(equity),
            load_series(_DATA_DIR / "extraction" / "spx_tr.csv"),
        )

    @classmethod
    def of_article(cls, projection: Projection) -> Market:
        """The data of the studies of an article, which ends at its cutoff, with the current CAPE.

        The nominal index is the real one by the CPI, as in the engine.
        """
        directory = _ARTICLES / projection.cutoff
        equity = load_series(directory / "equity.csv")
        cpi = load_series(directory / "cpi.csv")
        level = 1.0
        nominal = {month_label(month_index(FIRST_COHORT) - 1): cpi[min(cpi)]}
        for month in sorted(equity):
            level *= 1 + equity[month]
            nominal[month] = level * cpi[month]
        return cls(
            equity,
            load_series(directory / "bonds.csv"),
            load_series(_DATA_DIR / "cape_shiller.csv"),
            drawdowns(equity),
            nominal,
        )

    def with_author_returns(self) -> Market:
        """The same data with the returns that the author used in 2022."""
        equity = self.equity | load_series(_AUTHOR_RETURNS, "equity")
        bond = self.bond | load_series(_AUTHOR_RETURNS, "bond")
        return replace(self, equity=equity, bond=bond, drawdown=drawdowns(equity))

    def with_extra_return(self, month: str, extra: float) -> Market:
        """The same data with extra added to the equity and bond returns of one month."""
        equity = self.equity | {month: self.equity[month] + extra}
        bond = self.bond | {month: self.bond[month] + extra}
        return replace(self, equity=equity, bond=bond)

    def with_cape_of_2017(self) -> Market:
        """The same data with the CAPE that was public when Parts 19 and 20 appeared."""
        return replace(self, cape=self.cape | load_series(_CAPE_2017))

    def high_cape(self) -> NDArray[np.bool_]:
        """Cohorts whose CAPE of the month before is above 20."""
        before = [month_label(month_index(cohort) - 1) for cohort in COHORTS]
        return np.array([self.cape[month] for month in before]) > 20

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


@dataclass(frozen=True)
class Value:
    """One published value and ours, not rounded. ``unit`` is the last digit shown."""

    table: str
    label: str
    published: float
    ours: float
    unit: float

    @property
    def steps(self) -> int:
        """Units of difference after rounding ours like the article."""
        return round(abs(round(self.ours / self.unit) - self.published / self.unit))

    @property
    def is_reproduced(self) -> bool:
        """At most 0.01 away before rounding, or half of the last digit if it shows fewer."""
        limit = max(0.01, self.unit / 2) if self.unit != 0.01 else 0.01
        return abs(self.ours - self.published) <= limit + 1e-9


def report(name: str, values: Sequence[Value], details: bool = True) -> None:
    """Print how many cells are equal, one unit away, or further, and list the last ones."""
    steps = [value.steps for value in values]
    print(
        f"{name}: {len(values)} values, {steps.count(0)} equal, "
        f"{steps.count(1)} one unit away, {sum(s > 1 for s in steps)} further"
    )
    for value in values:
        if details and value.steps > 1:
            print(f"    {value.label}: published {value.published:g}, ours {value.ours:.6g}")


def success_values(
    market: Market, tables: dict[str, Any], projection: Projection, name: str
) -> list[Value]:
    """Values of the success tables of Parts 1 and 2."""
    updated = name == "part02_table01_updated"
    cache: dict[tuple[float, int], dict[float, list[float]]] = {}
    values = []
    for fields, row in tables[name]["rows"]:
        target, equity, years = (0, *fields) if updated else fields
        key = (equity / 100, years)
        if key not in cache:
            cache[key] = success_table(market, projection, *key)
        rates = cache[key][target / 100]
        for column, published in zip(tables[name]["columns"], row, strict=True):
            if column == "failsafe":
                ours, unit = 100 * min(rates), 0.01
            else:
                # The tolerance only absorbs binary rounding of the rate itself.
                passed = sum(rate >= column / 100 - 1e-12 for rate in rates)
                ours, unit = 100 * passed / len(rates), 0.1 if updated else 1
            label = f"{equity}% equity, {years}Y, target {target}%, {column}"
            values.append(Value(name, label, published, ours, unit))
    return values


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


def part42_groups(market: Market) -> dict[str, NDArray[np.bool_]]:
    """Cohorts of each column of table 01: by date, CAPE, and distance from the peak."""
    before = [month_label(month_index(cohort) - 1) for cohort in COHORTS]
    year = np.array([int(cohort[:4]) for cohort in COHORTS])
    fall = np.array([market.drawdown[month] for month in before])
    high = market.high_cape()
    return {
        "All": year > 0,
        "Since 1926": year >= 1926,
        "Since 1950": year >= 1950,
        "CAPE <= 20": ~high,
        "CAPE > 20": high,
        "S&P 500 high": fall <= 1e-12,
        "Drawdown 0-10%": (fall > 1e-12) & (fall <= 0.1),
        "Drawdown 10-20%": (fall > 0.1) & (fall <= 0.2),
        "Drawdown 20-30%": (fall > 0.2) & (fall <= 0.3),
        "Drawdown > 30%": fall > 0.3,
    }


def part42_values(
    market: Market, tables: dict[str, Any], projection: Projection
) -> tuple[list[Value], list[Value]]:
    """Budgets by decade (table 05) and failures of the 4% rule (table 01)."""
    returns = market.returns(0.75, projection, len(COHORTS) + 600)
    budgets = {
        name: np.array(part42_budgets(returns, plan)) for name, plan in PART42_PLANS.items()
    }
    lowest = []
    decades = tables["part42_table05"]
    for (decade,), row in decades["rows"]:
        chosen = np.array([cohort.startswith(decade[:3]) for cohort in COHORTS])
        for name, published in zip(decades["columns"], row, strict=True):
            ours = float(np.min(budgets[name][chosen]))
            lowest.append(Value("part42_table05", f"{name}, {decade}", published, ours, 1))
    failed = []
    failures = tables["part42_table01"]
    groups = part42_groups(market)
    for (name,), row in failures["rows"]:
        for group, published in zip(failures["columns"], row, strict=True):
            ours = 100 * float(np.mean(budgets[name][groups[group]] < 80_000))
            failed.append(Value("part42_table01", f"{name}, {group}", published, ours, 0.1))
    return lowest, failed


def compare_part42(
    market: Market, tables: dict[str, Any], projection: Projection, name_of_data: str
) -> None:
    lowest, failed = part42_values(market, tables, projection)
    largest = max(abs(value.ours / value.published - 1) for value in lowest)
    further = [value for value in lowest if value.steps > 5]
    print(
        f"part42_table05 ({name_of_data}): {len(lowest)} values, "
        f"{len(lowest) - len(further)} within $5, largest difference {100 * largest:.2f}%"
    )
    for value in further if projection != CURRENT else ():
        print(f"    {value.label}: published {value.published:,.0f}, ours {value.ours:,.0f}")
    report(f"part42_table01 ({name_of_data})", failed, projection != CURRENT)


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
    """Percentile as ``prctile`` in Matlab, the program of the author. Failsafe is the minimum."""
    return float(np.quantile(rates, PERCENTILES[name], method="hazen"))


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


# Table 02 of Part 19 calls this strategy "0.4%", but its values are those of a slope of 0.3%.
MISPRINTED_SLOPE = ("part19_table02", "60->100%, 0.4%, actv.", "60->100%, 0.3%, actv.")


def glidepath_values(
    market: Market,
    tables: dict[str, Any],
    projection: Projection,
    nominal_peak: bool = True,
    correct_slope: bool = False,
) -> list[Value]:
    """Values of the tables of Parts 19 and 20. Each label starts with the strategy."""
    glidepaths = Glidepaths.load(market, projection, nominal_peak)
    high = market.high_cape()
    cache: dict[str, Rates] = {}
    values = []
    for table, unit in GLIDEPATH_UNITS.items():
        for (strategy,), row in tables[table]["rows"]:
            simulated = strategy
            if correct_slope and (table, strategy) == MISPRINTED_SLOPE[:2]:
                simulated = MISPRINTED_SLOPE[2]
            if simulated not in cache:
                cache[simulated] = glidepaths.rates(simulated)
            for column, published in zip(tables[table]["columns"], row, strict=True):
                ours = glidepath_value(table, column, cache[simulated], high)
                values.append(Value(table, f"{strategy}, {column}", published, ours, unit))
    return values


def compare_glidepaths(
    market: Market,
    tables: dict[str, Any],
    projection: Projection,
    name_of_data: str,
    nominal_peak: bool = True,
) -> None:
    """Print the units of difference of Parts 19 and 20, by table and by kind of strategy."""
    values = glidepath_values(market, tables, projection, nominal_peak)
    print(f"Parts 19 and 20 ({name_of_data})")
    for table in GLIDEPATH_UNITS:
        report(f"  {table}", [v for v in values if v.table == table], details=False)
    for kind in ("fixed", "pass.", "actv."):
        report(f"  strategies {kind}", [v for v in values if f"{kind}, " in v.label], False)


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


def part49_values(market: Market, tables: dict[str, Any]) -> list[Value]:
    """Loan divided by portfolio, printed on charts 04 to 06."""
    ratios = tables["part49_loan_ratios"]
    values = []
    for (cohort, withdrawal, draw, month), row in ratios["rows"]:
        for interest, published in zip(ratios["columns"], row, strict=True):
            path = loan_path(market, cohort, withdrawal / 100, draw / 100, interest / 100)
            portfolio, loan = path[month]
            label = f"{cohort}, {withdrawal}% + {draw}%, {interest}% interest, month {month}"
            ours = 100 * loan / portfolio
            values.append(Value("part49_loan_ratios", label, published, ours, 0.01))
    return values


def part49_growth(market: Market, tables: dict[str, Any]) -> list[Value]:
    """Final value after 30 years without withdrawals, printed on chart 01."""
    chart = tables["part49_chart01_table"]
    first = month_index("1925-01") - month_index(FIRST_COHORT)
    summary: dict[tuple[str, str], float] = {}
    for share in (75, 100):
        returns = market.returns(share / 100, CURRENT, len(COHORTS) + 360)
        logs = np.concatenate([[0.0], np.cumsum(np.log1p(returns))])
        starts = np.arange(first, first + 66 * 12)
        multiples = np.exp(logs[starts + 360] - logs[starts])
        for name, function in (("min", np.min), ("median", np.median), ("max", np.max)):
            multiple = float(function(multiples))
            summary[name, f"{share}/{100 - share} multiple"] = multiple
            summary[name, f"{share}/{100 - share} return"] = 100 * (multiple ** (1 / 30) - 1)
    return [
        Value("part49_chart01_table", f"{name}, {column}", published, summary[name, column], 0.01)
        for (name,), row in chart["rows"]
        for column, published in zip(chart["columns"], row, strict=True)
    ]


class Outcome(StrEnum):
    REPRODUCED = "reproduced"
    EXPLAINED = "explained"
    FITTED = "fitted"
    UNEXPLAINED = "unexplained"


# The article prints 84.45. Its next chart has half of the loan, and implies 81.44.
MISPRINTED = {"1965-11, 2% + 2%, 1.5% interest, month 201"}


@dataclass(frozen=True)
class Comparison:
    """A published value with ours, without the mistakes of the article, and with fitted returns."""

    value: Value
    corrected: Value
    fitted: Value

    @property
    def outcome(self) -> Outcome:
        if self.value.is_reproduced:
            return Outcome.REPRODUCED
        if self.corrected.is_reproduced or self.value.label in MISPRINTED:
            return Outcome.EXPLAINED
        if self.fitted.is_reproduced:
            return Outcome.FITTED
        return Outcome.UNEXPLAINED

    @property
    def remaining(self) -> float:
        """The smallest difference, with or without the fitted returns."""
        return min(abs(v.ours - v.published) for v in (self.corrected, self.fitted))


def classify(market: Market, tables: dict[str, Any]) -> list[Comparison]:
    """Compare every published value, with the data of its article.

    The update of Part 2 and Part 49 have no data of their date, and use the returns of the author
    of 2022. Parts 19 and 20 also use the CAPE of 2017. The fitted returns are numbers that no
    article states, so a value that needs them is not reproduced.
    """
    author = market.with_author_returns()
    part1, part19, part42 = (Market.of_article(data) for data in (PART1, PART19, PART42))
    part19 = part19.with_cape_of_2017()

    def first(projection: Projection) -> list[Value]:
        names = ("part01_table01", "part02_table01")
        return [v for name in names for v in success_values(part1, tables, projection, name)]

    def update(projection: Projection) -> list[Value]:
        return success_values(author, tables, projection, "part02_table01_updated")

    def last(data: Market) -> list[Value]:
        return [value for table in part42_values(data, tables, PART42) for value in table]

    unfitted = [*first(PART1), *update(PART2_UPDATE)]
    budgets = last(part42)
    loans = [*part49_growth(author, tables), *part49_values(author, tables)]
    ours = [*unfitted, *glidepath_values(part19, tables, PART19), *budgets, *loans]
    corrected = [
        *unfitted,
        *glidepath_values(part19, tables, PART19, correct_slope=True),
        *budgets,
        *loans,
    ]
    fitted = [
        *first(PART1_FITTED),
        *update(PART2_UPDATE_FITTED),
        *glidepath_values(part19, tables, PART19_FITTED, correct_slope=True),
        *last(part42.with_extra_return(PART42.cutoff, PART42_EXTRA_RETURN)),
        *loans,
    ]
    return [Comparison(*values) for values in zip(ours, corrected, fitted, strict=True)]


def report_classification(comparisons: Sequence[Comparison]) -> None:
    print("Classification")
    for table in dict.fromkeys(item.value.table for item in comparisons):
        items = [item for item in comparisons if item.value.table == table]
        counts = Counter(item.outcome for item in items)
        found = ", ".join(f"{counts[outcome]} {outcome}" for outcome in Outcome)
        rest = [i.remaining for i in items if i.outcome is Outcome.UNEXPLAINED]
        print(f"  {table}: {found}, largest unexplained difference {max(rest, default=0):.3g}")


def load_tables() -> dict[str, Any]:
    tables: dict[str, Any] = json.loads(_PUBLISHED.read_text(encoding="utf-8"))["tables"]
    return tables


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--unexplained", action="store_true", help="only list the values without an explanation"
    )
    only_unexplained = parser.parse_args().unexplained
    tables = load_tables()
    market = Market.load()
    if only_unexplained:
        for item in classify(market, tables):
            if item.outcome is Outcome.UNEXPLAINED:
                value = item.corrected
                print(
                    f"{value.table}: {value.label}: published {value.published:g}, "
                    f"ours {value.ours:.6g}, with fitted returns {item.fitted.ours:.6g}"
                )
        return 0
    for data, projection, name_of_data in (
        (market, CURRENT, "current data"),
        (market, PART1, f"current data to {PART1.cutoff}"),
        (Market.of_article(PART1), PART1, "data of the article"),
    ):
        for name in ("part01_table01", "part02_table01"):
            values = success_values(data, tables, projection, name)
            report(f"{name} ({name_of_data})", values, projection != CURRENT)
    part19 = Market.of_article(PART19)
    compare_glidepaths(market, tables, CURRENT, "current data")
    compare_glidepaths(market, tables, PART19, f"current data to {PART19.cutoff}")
    compare_glidepaths(part19, tables, PART19, "data of the article")
    for name, projection in PART19_ALTERNATIVES.items():
        compare_glidepaths(part19, tables, projection, f"data of the article, {name}")
    compare_glidepaths(
        part19, tables, PART19, "data of the article, real peak since 1871", False
    )
    part42 = Market.of_article(PART42)
    compare_part42(market, tables, CURRENT, "current data")
    compare_part42(market, tables, PART42, f"current data to {PART42.cutoff}")
    compare_part42(market.with_author_returns(), tables, PART42, "returns of the author")
    compare_part42(part42, tables, PART42, "data of the article")
    fitted = part42.with_extra_return(PART42.cutoff, PART42_EXTRA_RETURN)
    compare_part42(fitted, tables, PART42, "data of the article, one fitted month")
    report("part49_loan_ratios", part49_values(market, tables))
    portfolio, loan = loan_path(market, "1929-09", 0, 0.04, 0.03)[238]
    print(
        "part49 1929-09, loan only, 3% interest, month 238: "
        f"portfolio {1e6 * portfolio:,.0f} (published 1,185,000), "
        f"loan {1e6 * loan:,.0f} (published 1,085,000)"
    )
    report_classification(classify(market, tables))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
