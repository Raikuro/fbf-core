"""Numba kernel for flow-adjusted drawdown calculations."""

from __future__ import annotations

import math

import numba
import numpy as np
from numpy.typing import NDArray

STATUS_OK = 0
STATUS_INVESTED_CAPITAL_NOT_FINITE = 1
STATUS_INVESTED_CAPITAL_NEGATIVE = 2
STATUS_INVESTED_CAPITAL_ZERO = 3
STATUS_GROWTH_FACTOR_NOT_FINITE = 4
STATUS_INDEX_NOT_FINITE = 5


@numba.njit(cache=True)
def drawdown_kernel(
    net_worth: NDArray[np.float64],
    flows: NDArray[np.float64],
    beginning: bool,
    out_index: NDArray[np.float64],
    out_drawdowns: NDArray[np.float64],
) -> tuple[float, int]:
    """Compute the investment index and drawdown path into preallocated arrays."""
    out_index[0] = 1.0
    out_drawdowns[0] = 0.0
    index_value = 1.0
    peak = 1.0
    max_drawdown = 0.0

    for period in range(1, net_worth.shape[0]):
        flow = flows[period]
        previous = net_worth[period - 1]
        current = net_worth[period]
        if beginning:
            invested_capital = previous + flow
            adjusted_wealth = current
        else:
            invested_capital = previous
            adjusted_wealth = current - flow

        if not math.isfinite(invested_capital):
            return 0.0, STATUS_INVESTED_CAPITAL_NOT_FINITE
        if invested_capital < 0.0:
            return 0.0, STATUS_INVESTED_CAPITAL_NEGATIVE
        if invested_capital == 0.0:
            if adjusted_wealth == 0.0:
                growth_factor = 1.0
            else:
                return 0.0, STATUS_INVESTED_CAPITAL_ZERO
        else:
            growth_factor = adjusted_wealth / invested_capital
            if not math.isfinite(growth_factor):
                return 0.0, STATUS_GROWTH_FACTOR_NOT_FINITE

        index_value = index_value * growth_factor
        if not math.isfinite(index_value):
            return 0.0, STATUS_INDEX_NOT_FINITE
        out_index[period] = index_value

        if index_value > peak:
            peak = index_value
        drawdown = 1.0 - index_value / peak
        if not (drawdown > 0.0):
            drawdown = 0.0
        out_drawdowns[period] = drawdown
        if drawdown > max_drawdown:
            max_drawdown = drawdown

    return max_drawdown, STATUS_OK


__all__ = [
    "STATUS_GROWTH_FACTOR_NOT_FINITE",
    "STATUS_INDEX_NOT_FINITE",
    "STATUS_INVESTED_CAPITAL_NEGATIVE",
    "STATUS_INVESTED_CAPITAL_NOT_FINITE",
    "STATUS_INVESTED_CAPITAL_ZERO",
    "STATUS_OK",
    "drawdown_kernel",
]
