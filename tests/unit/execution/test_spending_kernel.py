"""Rules that the spending kernel applies in the same way to every study."""

from __future__ import annotations

import inspect
from typing import Any

import numpy as np
import pytest

from fbf.core.execution.strategies.numba_kernel import (
    _SPENDING_DEPLETED,
    _SPENDING_SUCCESS,
    _simulate_spending,
)
from tests.support.spending_kernel import simulate_spending

_ROWS = 5
_LOAN: dict[str, Any] = {"monthly_rates": np.zeros(_ROWS)}
_DRIFT: dict[str, Any] = {"bond_growth": np.ones(_ROWS), "equity_weight": 0.6}
_STUDIES: dict[str, dict[str, Any]] = {
    "fixed real": {},
    "external flow of zero": {"external_flow": (0.0, 1, 3)},
    "buy and hold": _DRIFT,
    "loan": _LOAN,
    "loan, buy and hold": _LOAN | _DRIFT,
    "loan by index": _LOAN | {"equity_prices": np.ones(_ROWS), "drawdown_threshold": 0.2},
}


@pytest.mark.parametrize("study", _STUDIES)
def test_horizon_and_failure_month_mean_the_same_for_every_study(study: str) -> None:
    """In a flat market, 100 pays 30 three times, and the fourth payment fails."""
    values = np.full(_ROWS, np.nan)

    def run(rows: int) -> tuple[float, bool, int, float, int]:
        return simulate_spending(
            np.ones(_ROWS), rows, withdrawal=30.0, out_values=values, **_STUDIES[study]
        )

    assert run(4) == (10.0, True, -1, 0.0, _SPENDING_SUCCESS)
    assert values.tolist()[:4] == [100.0, 70.0, 40.0, 10.0]
    assert np.isnan(values[4])
    assert run(5) == (0.0, False, 4, 0.0, _SPENDING_DEPLETED)


@pytest.mark.parametrize("study", _STUDIES)
def test_one_row_is_only_a_valuation(study: str) -> None:
    assert simulate_spending(np.ones(_ROWS), 1, withdrawal=500.0, **_STUDIES[study]) == (
        100.0, True, -1, 0.0, _SPENDING_SUCCESS,
    )


def test_a_forced_sale_that_is_not_enough_sells_everything() -> None:
    """Restoring 40 % would need to sell (110 - 40) / 0.6, more than the portfolio of 100."""
    result = simulate_spending(
        np.ones(3),
        3,
        monthly_rates=np.zeros(3),
        loan_draw=110.0,
        ltv_limit=0.4,
        ltv_enforcement=True,
        ltv_is_failure=False,
    )
    assert result == (0.0, False, 1, 10.0, _SPENDING_DEPLETED)


def test_the_loan_is_repaid_only_when_the_index_is_back_at_its_high() -> None:
    loans = np.empty(5)
    simulate_spending(
        np.ones(5),
        5,
        withdrawal=10.0,
        monthly_rates=np.zeros(5),
        loan_draw=10.0,
        out_loan=loans,
        equity_prices=np.array([100.0, 75.0, 90.0, 101.0, 101.0]),
        drawdown_threshold=0.2,
    )
    assert loans.tolist() == [0.0, 0.0, 10.0, 10.0, 0.0]


def test_a_loan_that_is_never_repaid_stays_at_a_new_high() -> None:
    """The same path as above, for a study that does not repay."""
    loans = np.empty(5)
    simulate_spending(
        np.ones(5),
        5,
        withdrawal=10.0,
        monthly_rates=np.zeros(5),
        loan_draw=10.0,
        out_loan=loans,
        equity_prices=np.array([100.0, 75.0, 90.0, 101.0, 101.0]),
        drawdown_threshold=0.2,
        repays=False,
    )
    assert loans.tolist() == [0.0, 0.0, 10.0, 10.0, 10.0]


def test_a_repayment_that_the_portfolio_cannot_pay_is_a_failure() -> None:
    """In month 3, 15 pays the spending of 10, and the 5 left do not pay the 10 of the loan."""
    result = simulate_spending(
        np.ones(5),
        5,
        initial_value=35.0,
        withdrawal=10.0,
        monthly_rates=np.zeros(5),
        loan_draw=10.0,
        equity_prices=np.array([100.0, 75.0, 90.0, 101.0, 101.0]),
        drawdown_threshold=0.2,
    )
    assert result == (0.0, False, 4, 10.0, _SPENDING_DEPLETED)


def test_no_argument_has_a_default() -> None:
    """Numba takes about 80 microseconds more to start a call that omits an argument."""
    parameters = inspect.signature(_simulate_spending.py_func).parameters.values()
    assert [p.name for p in parameters if p.default is not inspect.Parameter.empty] == []
