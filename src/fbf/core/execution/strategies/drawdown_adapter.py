"""Optional drawdown projections built on the shared drawdown implementation.

The execution layer records raw net-worth observations.  This adapter is the
single boundary that converts those observations into the optional drawdown
contract used by ``MonthlyResult`` and ``SimulationStatistics``:

* the first observation has no interval, so its drawdown is unavailable;
* one valid observation cannot produce a measurable interval, so the maximum
  drawdown is unavailable;
* invalid or unmeasurable paths are unavailable rather than reported as zero;
* all actual drawdown mathematics remains in :mod:`drawdown`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from numpy.typing import NDArray

from fbf.core.execution.strategies.drawdown import (
    ContributionPositiveFlow,
    FlowTiming,
    compute_drawdown,
)

FloatSeries = Sequence[float] | NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class DrawdownResult:
    """Optional per-observation drawdowns and the optional maximum."""

    months: int
    path: NDArray[np.float64] | None
    max_drawdown: float | None

    @property
    def drawdowns(self) -> tuple[float | None, ...]:
        if self.path is None:
            return (None,) * self.months
        return (None, *self.path.tolist()[1:])


def withdrawals_as_contribution_flows(
    withdrawal_amounts: Sequence[float | Decimal],
) -> tuple[ContributionPositiveFlow, ...]:
    """Convert positive withdrawal amounts to contribution-positive flows.

    This is the boundary for simulations whose recorded values are already
    post-withdrawal observations (``FlowTiming.END``).  A withdrawal is a
    negative external contribution.
    """
    return tuple(
        ContributionPositiveFlow(-float(amount)) for amount in withdrawal_amounts
    )


def _unavailable(months: int) -> DrawdownResult:
    return DrawdownResult(
        months=months,
        path=None,
        max_drawdown=None,
    )


def compute_optional_drawdown(
    net_worth: FloatSeries,
    external_cash_flows: (
        Sequence[ContributionPositiveFlow] | NDArray[np.float64] | None
    ) = None,
    *,
    flow_timing: FlowTiming,
) -> DrawdownResult:
    """Return optional drawdowns for an observed net-worth path.

    ``net_worth`` must contain only the observations the execution kernel
    actually recorded.  When the path cannot define a drawdown (no
    observations, a single observation, a non-positive/non-finite initial
    value, or an undefined flow-adjusted return), every value is ``None``.
    """
    values = np.asarray(net_worth, dtype=np.float64)
    months = int(values.shape[0])

    if months < 2:
        return _unavailable(months)

    try:
        path = compute_drawdown(
            values,
            external_cash_flows,
            flow_timing=flow_timing,
        )
    except ValueError:
        return _unavailable(months)

    return DrawdownResult(
        months=months,
        path=path.drawdowns,
        max_drawdown=path.max_drawdown,
    )


__all__ = [
    "DrawdownResult",
    "compute_optional_drawdown",
    "withdrawals_as_contribution_flows",
]
