"""Hand-calculated tests for the production accumulation phase."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.money import Currency, Money
from fbf.core.domain.model.portfolio import AssetHolding, Portfolio
from fbf.core.study.internal.accumulation import (
    AccumulationResult,
    run_accumulation_phase,
)
from tests.fixtures.accumulation import BOND, EQUITY, _snapshot


def _dataset(prices: list[tuple[Decimal, Decimal]]) -> Dataset:
    snapshots = [
        _snapshot(
            date(2020, 1, 1) + timedelta(days=30 * month),
            equity_price,
            bond_price,
        )
        for month, (equity_price, bond_price) in enumerate(prices)
    ]
    return Dataset(snapshots=snapshots, frequency="monthly")


def _portfolio_value(portfolio: Portfolio, dataset: Dataset, snapshot: int) -> Decimal:
    prices = dataset.snapshots[snapshot].index_levels
    return sum(
        (
            holding.units * prices[holding.asset_class]
            for holding in portfolio.holdings
        ),
        Decimal(0),
    )


def _portfolio(equity_units: str, bond_units: str) -> Portfolio:
    return Portfolio(
        holdings=(
            AssetHolding(asset_class=EQUITY, units=Decimal(equity_units)),
            AssetHolding(asset_class=BOND, units=Decimal(bond_units)),
        )
    )


def _run(
    *,
    initial_portfolio: Portfolio,
    contribution: str,
    weights: dict[AssetClass, Decimal],
    dataset: Dataset,
    months: int,
    expense_ratio: Decimal = Decimal(0),
) -> AccumulationResult:
    return run_accumulation_phase(
        initial_portfolio=initial_portfolio,
        contribution=Money(Decimal(contribution), Currency.EUR),
        target_weights=weights,
        dataset=dataset,
        equity_asset=EQUITY,
        bond_asset=BOND,
        months=months,
        expense_ratio=expense_ratio,
    )


def test_market_return_is_applied_once() -> None:
    dataset = _dataset([(Decimal(100), Decimal(50)), (Decimal(110), Decimal(50))])

    result = _run(
        initial_portfolio=_portfolio("1", "0"),
        contribution="0",
        weights={EQUITY: Decimal(1), BOND: Decimal(0)},
        dataset=dataset,
        months=1,
    )

    assert _portfolio_value(result.final_portfolio, dataset, 1) == Decimal(110)


def test_expense_ratio_reduces_monthly_growth() -> None:
    dataset = _dataset([(Decimal(100), Decimal(50)), (Decimal(110), Decimal(50))])

    result = _run(
        initial_portfolio=_portfolio("1", "0"),
        contribution="0",
        weights={EQUITY: Decimal(1), BOND: Decimal(0)},
        dataset=dataset,
        months=1,
        expense_ratio=Decimal("0.012"),
    )

    assert _portfolio_value(result.final_portfolio, dataset, 1) == Decimal("109.9")


def test_contribution_and_rebalanced_market_growth() -> None:
    dataset = _dataset([(Decimal(100), Decimal(50)), (Decimal(110), Decimal(51))])

    result = _run(
        initial_portfolio=_portfolio("7.5", "5"),
        contribution="100",
        weights={EQUITY: Decimal("0.75"), BOND: Decimal("0.25")},
        dataset=dataset,
        months=1,
    )

    assert _portfolio_value(result.final_portfolio, dataset, 1) == Decimal(1188)


def test_rebalance_changes_asset_mix_between_months() -> None:
    dataset = _dataset(
        [
            (Decimal(100), Decimal(100)),
            (Decimal(200), Decimal(100)),
            (Decimal(100), Decimal(100)),
        ]
    )

    first_month, both_months = (
        _run(
            initial_portfolio=_portfolio("5", "5"),
            contribution="0",
            weights={EQUITY: Decimal("0.5"), BOND: Decimal("0.5")},
            dataset=Dataset(snapshots=dataset.snapshots[: months + 1], frequency="monthly"),
            months=months,
        )
        for months in (1, 2)
    )

    assert _portfolio_value(first_month.final_portfolio, dataset, 1) == Decimal(1500)
    assert _portfolio_value(both_months.final_portfolio, dataset, 2) == Decimal(1125)


@pytest.mark.parametrize(("months", "expected"), [(12, "61000"), (24, "121000")])
def test_flat_prices_add_each_monthly_contribution(
    months: int,
    expected: str,
) -> None:
    dataset = _dataset(
        [(Decimal(1), Decimal(1)) for _ in range(months + 1)]
    )

    result = _run(
        initial_portfolio=_portfolio("500", "500"),
        contribution="5000",
        weights={EQUITY: Decimal("0.5"), BOND: Decimal("0.5")},
        dataset=dataset,
        months=months,
    )

    assert _portfolio_value(result.final_portfolio, dataset, months) == Decimal(expected)


def test_all_equity_value_tracks_market_price_ratio() -> None:
    equity_prices = [
        Decimal(100) * Decimal("1.01") ** month for month in range(13)
    ]
    dataset = _dataset([(price, Decimal(50)) for price in equity_prices])

    result = _run(
        initial_portfolio=_portfolio("10", "0"),
        contribution="0",
        weights={EQUITY: Decimal(1), BOND: Decimal(0)},
        dataset=dataset,
        months=12,
    )

    initial_value = _portfolio_value(_portfolio("10", "0"), dataset, 0)
    final_value = _portfolio_value(result.final_portfolio, dataset, 12)
    assert final_value / initial_value == equity_prices[-1] / equity_prices[0]


def test_wrong_snapshot_count_raises() -> None:
    dataset = _dataset([(Decimal(1), Decimal(1))] * 2)

    with pytest.raises(ValueError, match="13 snapshots"):
        _run(
            initial_portfolio=_portfolio("1", "1"),
            contribution="0",
            weights={EQUITY: Decimal("0.5"), BOND: Decimal("0.5")},
            dataset=dataset,
            months=12,
        )
