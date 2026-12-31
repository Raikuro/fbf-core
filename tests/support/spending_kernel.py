"""Call the spending kernel with only the arguments that a check needs."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from fbf.core.execution.strategies.numba_kernel import _simulate_spending

SpendingResult = tuple[float, bool, int, float, int]


def simulate_spending(
    growth_factors: NDArray[np.float64],
    horizon: int,
    *,
    bond_growth: NDArray[np.float64] | None = None,
    equity_weight: float = 0.0,
    fee_monthly: float = 0.0,
    initial_value: float = 100.0,
    withdrawal: float = 0.0,
    withdrawal_interval: int = 1,
    external_flow: tuple[float, int, int] | None = None,
    out_values: NDArray[np.float64] | None = None,
    out_weights: NDArray[np.float64] | None = None,
    monthly_rates: NDArray[np.float64] | None = None,
    loan_draw: float = 0.0,
    out_loan: NDArray[np.float64] | None = None,
    ltv_limit: float = 1.0,
    ltv_enforcement: bool = False,
    ltv_is_failure: bool = True,
    out_ltv: NDArray[np.float64] | None = None,
    equity_prices: NDArray[np.float64] | None = None,
    drawdown_threshold: float = 0.0,
    repays: bool = True,
    on_track: tuple[float, float, float] | None = None,
) -> SpendingResult:
    """Run the kernel: without a loan, unless there are ``monthly_rates``."""

    def output(array: NDArray[np.float64] | None) -> NDArray[np.float64]:
        return np.empty(horizon) if array is None else array

    result: SpendingResult = _simulate_spending(
        growth_factors,
        None if bond_growth is None else (bond_growth, equity_weight, fee_monthly),
        initial_value,
        withdrawal,
        withdrawal_interval,
        None,
        external_flow,
        horizon,
        output(out_values),
        out_weights,
        None if monthly_rates is None else (monthly_rates, loan_draw, output(out_loan)),
        None
        if monthly_rates is None
        else (ltv_limit, ltv_enforcement, ltv_is_failure, output(out_ltv)),
        None if equity_prices is None else (equity_prices, drawdown_threshold, repays),
        on_track,
        None,
    )
    return result
