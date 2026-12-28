"""Glidepath allocation policy — dynamic equity weight over time.

Implements both passive and active glidepath modes as described in
ERN Part 19. The policy is stateless: the equity weight at any period
is a deterministic function of the period index and the historical
market state.

Supports both monthly and annual cadence for glidepath advancement.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum

from fbf.core.domain.policies.allocation_policy import AllocationPolicy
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
    Active mode: only months when the nominal equity index is below its highest
    value since the cohort's first snapshot qualify (monthly cadence only;
    annual cadence with active mode is not supported and will raise an error).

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
        ``"active"`` — advancement only when the nominal equity index is below
        its peak since the cohort's first snapshot. Only valid with MONTHLY
        cadence.
    cadence:
        ``GlidepathCadence.MONTHLY`` (default) — advances monthly.
        ``GlidepathCadence.ANNUAL`` — advances annually at period boundaries.
    """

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
