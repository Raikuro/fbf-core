"""Glidepath allocation policy — dynamic equity weight over time.

Implements both passive and active glidepath modes as described in
ERN Part 19.  The policy is stateless: the equity weight at any period
is a deterministic function of the period index and the historical
market state available through the DecisionContext.

Supports both monthly (legacy) and annual cadence for glidepath advancement.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum

from fbf.core.domain.model.allocation import AllocationTarget
from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.decision_context import DecisionContext
from fbf.core.domain.policies.allocation_policy import AllocationPolicy
from fbf.core.domain.policies.decisions import AllocationDecision
from fbf.core.domain.validation import (
    validate_non_negative_decimal,
    validate_unit_interval_decimal,
)


class GlidepathCadence(Enum):
    """Cadence at which the glidepath advances.

    MONTHLY (default) — advances every month (existing behavior).
    ANNUAL — advances once per year at period_index % 12 == 0 boundaries.
    """

    MONTHLY = "monthly"
    ANNUAL = "annual"


class GlidepathAllocationPolicy(AllocationPolicy):
    """Period-indexed glidepath allocation policy.

    The equity weight increases from *start_equity* toward *end_equity*
    at a rate of *slope* percentage points per qualifying period.

    The cadence parameter controls whether advancement happens monthly
    (existing behavior) or annually (new Experiment E behavior).

    Passive mode with MONTHLY cadence: every month qualifies.
    Passive mode with ANNUAL cadence: advances at period_index // 12.
    Active mode: only months where ``dataset[period_index].is_underwater``
    qualifies (monthly cadence only; annual cadence with active mode
    is not supported and will raise an error).

    Parameters
    ----------
    start_equity:
        Initial equity weight (0.0–1.0).
    end_equity:
        Target equity weight (0.0–1.0).  The weight never exceeds this value.
    slope:
        Increase as a **fraction** per qualifying period (e.g. ``Decimal("0.005")``
        for 0.5 percentage points per qualifying period).  The YAML/builder
        layer converts percentage-point values to fractions.
    mode:
        ``"passive"`` — advancement on every qualifying period.
        ``"active"`` — advancement only when the S&P 500 is below its
        all-time high (``is_underwater == True``).  Only valid with
        MONTHLY cadence.
    cadence:
        ``GlidepathCadence.MONTHLY`` (default) — advances monthly.
        ``GlidepathCadence.ANNUAL`` — advances annually at period boundaries.
    """

    _EQUITY = AssetClass(id="equity", name="", description="")
    _BOND = AssetClass(id="bond", name="", description="")

    def __init__(
        self,
        start_equity: Decimal,
        end_equity: Decimal,
        slope: Decimal,
        mode: str,
        cadence: GlidepathCadence = GlidepathCadence.MONTHLY,
    ) -> None:
        if mode not in ("passive", "active"):
            raise ValueError(
                f"GlidepathAllocationPolicy mode must be 'passive' or 'active', got {mode!r}"
            )
        validate_unit_interval_decimal(start_equity, field="start_equity")
        validate_unit_interval_decimal(end_equity, field="end_equity")
        validate_non_negative_decimal(slope, field="slope")
        if mode == "active" and cadence is GlidepathCadence.ANNUAL:
            raise ValueError("Active mode is not supported with ANNUAL cadence")

        self.start_equity = start_equity
        self.end_equity = end_equity
        self.slope = slope
        self.mode = mode
        self.cadence = cadence

    def decide(self, context: DecisionContext) -> AllocationDecision:
        advancement_count = self._count_advancements(context)
        raw = self.start_equity + self.slope * advancement_count
        equity = min(raw, self.end_equity)
        return AllocationDecision(
            reason="GlidepathAllocationPolicy",
            allocation_target=AllocationTarget(weights={
                self._EQUITY: equity,
                self._BOND: Decimal("1") - equity,
            }),
        )

    def _count_advancements(self, context: DecisionContext) -> int:
        if self.cadence is GlidepathCadence.ANNUAL:
            # Annual advancement: period_index // 12
            # period_index 0 -> 0 advancements (initial target)
            # period_index 11 -> 0 advancements (end of year 1)
            # period_index 12 -> 1 advancement (start of year 2)
            return context.period_index // 12

        if self.mode == "passive":
            return context.period_index
        return self._count_underwater_periods(context)

    def _count_underwater_periods(self, context: DecisionContext) -> int:
        snapshots = context.dataset.snapshots
        limit = min(context.period_index + 1, len(snapshots))
        return sum(1 for i in range(limit) if snapshots[i].is_underwater)
