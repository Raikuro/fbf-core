"""Shared glidepath equity-weight sequence calculation."""

from collections.abc import Sequence
from decimal import Decimal

from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.policies.glidepath import GlidepathAllocationPolicy, GlidepathCadence

# Rounded real returns times the CPI give the nominal index within 3e-10, so equal months
# such as August and September 1951 differ slightly. The smallest true fall is 6e-7.
_EQUAL_LEVELS = Decimal("1e-9")


def active_glidepath_underwater_flags(dataset: Dataset, months: int) -> list[bool]:
    """Tell which of the first *months* months close below the peak of an active glidepath.

    The peak is the highest nominal equity level since the first snapshot, which is the
    start of the cohort. The nominal level is the real level multiplied by the CPI. When
    every CPI level is zero, the dataset has no CPI and its index levels are used as they are.
    """
    snapshots = dataset.snapshots[:months]
    has_cpi = any(snapshot.inflation_cumulative != 0 for snapshot in snapshots)
    peak = Decimal("0")
    flags: list[bool] = []
    for snapshot in snapshots:
        level = next(
            value for asset, value in snapshot.index_levels.items() if asset.id == "equity"
        )
        if has_cpi:
            if snapshot.inflation_cumulative <= 0:
                raise ValueError(f"Invalid CPI level at {snapshot.date.isoformat()}")
            level *= snapshot.inflation_cumulative
        peak = max(peak, level)
        flags.append(level < peak * (1 - _EQUAL_LEVELS))
    return flags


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
