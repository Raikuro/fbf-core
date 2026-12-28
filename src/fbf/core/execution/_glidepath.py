"""Shared glidepath equity-weight sequence calculation."""

from collections.abc import Sequence
from decimal import Decimal

from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy, GlidepathCadence


def equity_weight_sequence(
    policy: GlidepathAllocationPolicy,
    is_underwater: Sequence[bool],
    horizon: int,
) -> list[Decimal]:
    """Return weights after each month's rebalance.

    Annual cadence advances at month boundaries ``m // 12``. Monthly passive
    cadence advances every month; monthly active cadence advances only in
    underwater months, including the current month. Entry ``m`` is the weight
    after rebalancing at month ``m``.
    """
    weights: list[Decimal] = []
    underwater_months = 0
    for m in range(horizon):
        if policy.cadence is GlidepathCadence.ANNUAL:
            advancement = m // 12
        elif policy.mode == "passive":
            advancement = m
        else:
            underwater_months += is_underwater[m]
            advancement = underwater_months
        weights.append(min(policy.start_equity + policy.slope * advancement, policy.end_equity))
    return weights
