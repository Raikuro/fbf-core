"""Flow-adjusted drawdown calculations for optimized simulation paths."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import NewType

import numpy as np
from numpy.typing import NDArray

from fbf.core.domain.model.money import Money

FloatSeries = Sequence[float] | NDArray[np.float64]
ContributionPositiveFlow = NewType("ContributionPositiveFlow", float)


class FlowTiming(Enum):
    """Timing of an external cash flow relative to an interval's return."""

    BEGINNING = "beginning"
    END = "end"


@dataclass(frozen=True, slots=True, eq=False)
class DrawdownPath:
    """Flow-adjusted investment index and its drawdown path."""

    investment_index: NDArray[np.float64]
    drawdowns: NDArray[np.float64]
    max_drawdown: float


def flows_from_timeline_net_cash_flows(
    net_cash_flows: Sequence[Money | None],
) -> tuple[ContributionPositiveFlow, ...]:
    """Convert timeline cash flows to the contribution-positive convention.

    ``MonthlyResult.net_cash_flow`` is positive for withdrawals and negative
    for contributions.  This conversion inverts that sign and represents
    ``None`` as a zero flow.  Use this boundary before calling
    :func:`compute_drawdown` with values taken from a simulation timeline.
    """
    return tuple(
        ContributionPositiveFlow(-float(flow.amount))
        if flow is not None
        else ContributionPositiveFlow(0.0)
        for flow in net_cash_flows
    )


def compute_drawdown(
    net_worth: FloatSeries,
    external_cash_flows: (
        Sequence[ContributionPositiveFlow] | NDArray[np.float64] | None
    ) = None,
    *,
    flow_timing: FlowTiming,
) -> DrawdownPath:
    """Compute a flow-adjusted investment index and its drawdown path.

    ``net_worth[t]`` is the observed net worth at observation ``t``.
    ``external_cash_flows[t]`` is the signed net external flow assigned to the
    interval ending at observation ``t``.  It uses the contribution-positive
    convention: positive is a contribution and negative is a withdrawal.
    Timeline values must be converted with
    :func:`flows_from_timeline_net_cash_flows`.  The first observation
    establishes the base, so its flow entry is ignored.

    ``FlowTiming.BEGINNING`` applies the flow before the interval return::

        W_t = (W_{t-1} + F_t) * G_t

    ``FlowTiming.END`` applies the flow after the interval return::

        W_t = W_{t-1} * G_t + F_t

    ``G_t`` is a growth factor, not a return rate.  Fees remain embedded in
    ``G_t`` because only external flows are added back.

    Flow-adjusted wealth is ``W_t - F_t`` for end-timed flows and ``W_t`` for
    beginning-timed flows.  Positive adjusted wealth produces a normal growth
    factor.  Zero adjusted wealth produces a zero growth factor, so the index
    reaches zero and drawdown reaches 100%.  Negative adjusted wealth produces
    a negative growth factor; the index may become negative and drawdown may
    exceed 100%.  Drawdown is not capped at 100%.

    Negative invested capital raises ``ValueError`` because a percentage
    return relative to negative capital is undefined.

    When beginning-timed invested capital is exactly zero and ending wealth is
    also zero, no capital remained exposed to market performance and the
    previous investment index is preserved.  Zero invested capital with
    non-zero adjusted wealth raises ``ValueError`` because the investment
    return cannot be inferred.

    Returns positive drawdowns as loss magnitudes, starting with zero at the
    base observation.
    """
    if not isinstance(flow_timing, FlowTiming):
        raise ValueError("unsupported flow timing")

    worth = np.asarray(net_worth, dtype=np.float64)
    if worth.shape[0] == 0:
        raise ValueError("net_worth must contain at least one observation")
    if not bool(np.isfinite(worth[0])) or float(worth[0]) <= 0.0:
        raise ValueError("net_worth[0] must be a positive finite value")
    if not bool(np.all(np.isfinite(worth))):
        raise ValueError("net_worth must contain only finite values")

    if external_cash_flows is None:
        flows = np.zeros(worth.shape[0], dtype=np.float64)
    else:
        flows = np.asarray(external_cash_flows, dtype=np.float64)
        if flows.shape[0] != worth.shape[0]:
            raise ValueError("external_cash_flows must match net_worth length")
        if not bool(np.all(np.isfinite(flows))):
            raise ValueError(
                "external_cash_flows must contain only finite values"
            )

    from fbf.core.execution.strategies import drawdown_kernel as kernel

    out_index = np.empty(worth.shape[0], dtype=np.float64)
    out_drawdowns = np.empty(worth.shape[0], dtype=np.float64)
    max_drawdown, status = kernel.drawdown_kernel(
        worth,
        flows,
        flow_timing is FlowTiming.BEGINNING,
        out_index,
        out_drawdowns,
    )
    if status != kernel.STATUS_OK:
        messages = {
            kernel.STATUS_INVESTED_CAPITAL_NOT_FINITE: (
                "invested capital is not finite"
            ),
            kernel.STATUS_INVESTED_CAPITAL_NEGATIVE: (
                "investment return is undefined because invested capital is "
                "negative"
            ),
            kernel.STATUS_INVESTED_CAPITAL_ZERO: (
                "investment return is undefined because flow-adjusted "
                "invested capital is zero"
            ),
            kernel.STATUS_GROWTH_FACTOR_NOT_FINITE: (
                "investment return is not a finite growth factor"
            ),
            kernel.STATUS_INDEX_NOT_FINITE: "investment index is not finite",
        }
        raise ValueError(messages[status])

    return DrawdownPath(
        investment_index=out_index,
        drawdowns=out_drawdowns,
        max_drawdown=float(max_drawdown),
    )


__all__ = [
    "ContributionPositiveFlow",
    "DrawdownPath",
    "FlowTiming",
    "compute_drawdown",
    "flows_from_timeline_net_cash_flows",
]
