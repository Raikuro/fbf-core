"""Independent pure-Python reference for flow-adjusted drawdown calculations."""

from __future__ import annotations

import math
from collections.abc import Sequence

from fbf.core.execution.strategies.drawdown import FlowTiming


def _growth_factor(
    previous: float,
    current: float,
    flow: float,
    flow_timing: FlowTiming,
) -> float:
    if flow_timing is FlowTiming.BEGINNING:
        invested_capital = previous + flow
        adjusted_wealth = current
    elif flow_timing is FlowTiming.END:
        invested_capital = previous
        adjusted_wealth = current - flow
    else:
        raise ValueError("unsupported flow timing")

    if not math.isfinite(invested_capital):
        raise ValueError("invested capital is not finite")
    if invested_capital < 0.0:
        raise ValueError(
            "investment return is undefined because invested capital is "
            "negative"
        )
    if invested_capital == 0.0:
        if adjusted_wealth == 0.0:
            return 1.0
        raise ValueError(
            "investment return is undefined because flow-adjusted invested "
            "capital is zero"
        )

    growth_factor = adjusted_wealth / invested_capital
    if not math.isfinite(growth_factor):
        raise ValueError("investment return is not a finite growth factor")
    return growth_factor


def reference_drawdown(
    net_worth: Sequence[float],
    external_cash_flows: Sequence[float] | None = None,
    *,
    flow_timing: FlowTiming,
) -> tuple[tuple[float, ...], tuple[float, ...], float]:
    """Compute drawdowns with the original Python loop."""
    if not isinstance(flow_timing, FlowTiming):
        raise ValueError("unsupported flow timing")

    worth = tuple(float(value) for value in net_worth)
    if not worth:
        raise ValueError("net_worth must contain at least one observation")
    if not math.isfinite(worth[0]) or worth[0] <= 0.0:
        raise ValueError("net_worth[0] must be a positive finite value")
    if not all(math.isfinite(value) for value in worth):
        raise ValueError("net_worth must contain only finite values")

    if external_cash_flows is None:
        flows = tuple(0.0 for _ in worth)
    else:
        flows = tuple(float(flow) for flow in external_cash_flows)
        if len(flows) != len(worth):
            raise ValueError("external_cash_flows must match net_worth length")
        if not all(math.isfinite(flow) for flow in flows):
            raise ValueError(
                "external_cash_flows must contain only finite values"
            )

    investment_index = [1.0]
    drawdowns = [0.0]
    peak = 1.0
    max_drawdown = 0.0

    for period in range(1, len(worth)):
        growth_factor = _growth_factor(
            worth[period - 1],
            worth[period],
            flows[period],
            flow_timing,
        )
        index_value = investment_index[-1] * growth_factor
        if not math.isfinite(index_value):
            raise ValueError("investment index is not finite")
        investment_index.append(index_value)

        peak = max(peak, index_value)
        drawdown = max(0.0, 1.0 - index_value / peak)
        drawdowns.append(drawdown)
        max_drawdown = max(max_drawdown, drawdown)

    return tuple(investment_index), tuple(drawdowns), max_drawdown
