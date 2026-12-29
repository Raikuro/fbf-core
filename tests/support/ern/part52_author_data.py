"""Market data and results of the author's own Part 52 calculation, as contexts."""

from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.domain.policies import ConstantAllocationPolicy
from fbf.core.domain.policies.part52_withdrawal import Part52WithdrawalPolicy
from fbf.core.execution.pipeline.simulation_context import SimulationContext

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "ern"
INITIAL_WEALTH = Decimal("1000000")
_EQUITY = AssetClass(id="equity", name="", description="")
_BOND = AssetClass(id="bond", name="", description="")


def read_rows(name: str) -> list[dict[str, str]]:
    """Read a fixture table."""
    with (FIXTURES / name).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def optimized_scenarios() -> list[dict[str, Any]]:
    """Return the author's optimized scenarios that the production kernel supports.

    It supports borrowing every month, and a trigger on the index with repayment.
    """
    document = json.loads(
        (FIXTURES / "part52_author_scenarios.json").read_text(encoding="utf-8")
    )
    return [
        row
        for row in document["scenarios"]
        if row["optimized"]
        and (
            row["drawdown_threshold"] == "0"
            or (row["drawdown_threshold"] is not None and row["repays"])
        )
    ]


def author_context(
    first_withdrawal: date,
    *,
    withdrawal_rate: Decimal,
    borrow_pct: Decimal,
    drawdown_threshold: Decimal,
    spread: Decimal,
) -> SimulationContext:
    """Return one cohort with the author's market data."""
    rows = read_rows(f"part52_solver_workbook_{first_withdrawal:%Y_%m}.csv")
    cpi = [Decimal(row["cpi"]) for row in rows]
    levels = {
        asset: [Decimal(row[column]) / price for row, price in zip(rows, cpi, strict=True)]
        for asset, column in ((_EQUITY, "spx_tr"), (_BOND, "bond_10y"))
    }
    snapshots = []
    for month, row in enumerate(rows):
        equity = levels[_EQUITY]
        high = max(equity[: month + 1])
        snapshots.append(
            MarketSnapshot(
                date=date.fromisoformat(row["date"]),
                index_levels={asset: values[month] for asset, values in levels.items()},
                inflation=cpi[month] / cpi[month - 1] - 1 if month else Decimal("0"),
                inflation_cumulative=cpi[month],
                is_ath=equity[month] == high,
                is_underwater=equity[month] < high,
                running_ath=high,
            )
        )
    # The loan of a month pays the rate of the month before.
    ffr = [Decimal(row["ffr"]) for row in rows]
    return SimulationContext(
        experiment_name="part52-author-data",
        cohort=f"{first_withdrawal:%Y-%m}",
        start_date=first_withdrawal,
        horizon_months=len(rows),
        initial_wealth=Money(INITIAL_WEALTH, Currency.EUR),
        initial_portfolio=Portfolio(
            holdings=tuple(
                AssetHolding(
                    asset_class=asset,
                    units=INITIAL_WEALTH * weight / levels[asset][0],
                )
                for asset, weight in ((_EQUITY, Decimal("0.75")), (_BOND, Decimal("0.25")))
            )
        ),
        dataset=Dataset(snapshots=tuple(snapshots), frequency="monthly"),
        allocation_policy=ConstantAllocationPolicy(equity_allocation=Decimal("0.75")),
        withdrawal_policy=Part52WithdrawalPolicy(
            withdrawal_rate, borrow_pct, drawdown_threshold
        ),
        interest_rate_schedule=tuple(rate + spread for rate in [ffr[0], *ffr[:-1]]),
        ltv_enforcement=False,
        expense_ratio=Decimal("0.0005"),
    )
