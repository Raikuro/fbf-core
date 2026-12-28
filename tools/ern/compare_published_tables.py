#!/usr/bin/env python3
"""Compare the published tables of Parts 1, 2, 42, and 49 with an independent calculation.

Research evidence only. It reads the real return and CAPE series and the published values in
``tests/fixtures/ern/article_published_tables.json``. It does not import the simulation
engine, so an error in the engine cannot hide here.

The largest constant withdrawal of a cohort is linear in its cash flows, so it needs one
pass over its returns: withdraw at the start of the month, then apply the blended return
minus one twelfth of the annual fee.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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


# Part 1 states its cutoff and returns. Part 42 shows its returns; its cutoff is assumed.
PART1 = Projection("2016-09", (0.066, 0.066), (0.0, 0.026))
PART42 = Projection("2020-12", (0.035, 0.05), (0.0, 0.015))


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
        )

    def returns(self, weight: float, projection: Projection, months: int) -> list[float]:
        """Blended returns after the fee, from the first cohort."""
        first, cutoff = month_index(FIRST_COHORT), month_index(projection.cutoff)
        blended = []
        for index in range(first, first + months):
            if index <= cutoff:
                equity, bond = self.equity[month_label(index)], self.bond[month_label(index)]
            else:
                phase = 0 if index - cutoff <= 120 else 1
                equity = (1 + projection.equity[phase]) ** (1 / 12) - 1
                bond = (1 + projection.bond[phase]) ** (1 / 12) - 1
            blended.append(weight * equity + (1 - weight) * bond - FEE / 12)
        return blended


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


def report(name: str, pairs: Sequence[tuple[str, float, float]], unit: float) -> None:
    """Print how many cells are equal, one unit away, or further, and list the last ones."""
    steps = [round(abs(ours - published) / unit) for _, published, ours in pairs]
    print(
        f"{name}: {len(pairs)} values, {steps.count(0)} equal, "
        f"{steps.count(1)} one unit away, {sum(s > 1 for s in steps)} further"
    )
    for (label, published, ours), step in zip(pairs, steps, strict=True):
        if step > 1:
            print(f"    {label}: published {published:g}, ours {ours:g}")


def compare_success(market: Market, tables: dict[str, Any]) -> None:
    cache: dict[tuple[float, int], dict[float, list[float]]] = {}
    for name in ("part01_table01", "part02_table01"):
        pairs = []
        columns = tables[name]["columns"]
        for (target, equity, years), values in tables[name]["rows"]:
            key = (equity / 100, years)
            if key not in cache:
                cache[key] = success_table(market, PART1, *key)
            rates = cache[key][target / 100]
            for column, published in zip(columns, values, strict=True):
                # The tolerance only absorbs binary rounding of the rate itself.
                share = sum(rate >= column / 100 - 1e-12 for rate in rates) / len(rates)
                label = f"{equity}% equity, {years}Y, target {target}%, {column}%"
                pairs.append((label, published, float(round(100 * share))))
        report(name, pairs, 1)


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


def compare_part42(market: Market, tables: dict[str, Any], cutoff: str) -> None:
    projection = Projection(cutoff, PART42.equity, PART42.bond)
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
        f"part42_table05 (cutoff {cutoff}): {len(pairs)} values, {within} within $5, "
        f"largest difference {100 * largest:.2f}%"
    )
    for label, published, ours in pairs:
        if abs(ours - published) > 5:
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
    report(f"part42_table01 (cutoff {cutoff})", pairs, 0.1)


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
    compare_success(market, tables)
    compare_part42(market, tables, arguments.part42_cutoff)
    compare_part49(market, tables)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
