"""CAPE regime classification for retirement cohort analysis.

Classifies historical retirement start dates into CAPE regimes.

**Four-level classification** (ERN Part 3):
    CAPE < 15           -> BELOW_15
    15 <= CAPE < 20     -> MODERATE
    20 <= CAPE < 30     -> HIGH
    CAPE >= 30          -> EXTREME

**Binary classification** (ERN Part 20):
    CAPE > 20           -> HIGH
    CAPE <= 20          -> LOW

Boundary behaviour is explicit:
    - Four-level: CAPE exactly 20.00 falls in HIGH (min_inclusive=20)
    - Binary: CAPE exactly 20.00 falls in LOW (max_inclusive=20)

The classifier operates on the observation supplied by the caller.  Part 3
supplies the previous month's Shiller CAPE (``CAPE_{t-1}``), matching the
workbook's ``CAPE (lag 1M)`` convention, never a future CAPE value.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum, auto


class CapeRegime(Enum):
    """The four CAPE regimes used in the ERN Part 3 study."""

    BELOW_15 = auto()
    """CAPE < 15: low valuation regime"""

    MODERATE = auto()
    """15 <= CAPE < 20: moderate valuation regime"""

    HIGH = auto()
    """20 <= CAPE < 30: high valuation regime"""

    EXTREME = auto()
    """CAPE >= 30: extremely high valuation regime"""


def classify_cape_regime(cape: Decimal) -> CapeRegime:
    """Classify a CAPE value into one of the four regimes.

    Boundary behaviour:
        - CAPE < 15           -> BELOW_15
        - CAPE == 15          -> MODERATE (min_inclusive)
        - 15 < CAPE < 20     -> MODERATE
        - CAPE == 20          -> HIGH   (min_inclusive)
        - 20 < CAPE < 30     -> HIGH
        - CAPE == 30          -> EXTREME (min_inclusive)
        - CAPE > 30           -> EXTREME

    Args:
        cape: The CAPE observation to classify.  Part 3 callers pass the
            previous month's value.

    Returns:
        The corresponding CapeRegime enum value.

    Raises:
        ValueError: If cape is negative or otherwise invalid.
    """
    if cape < 0:
        raise ValueError(f"CAPE cannot be negative: {cape}")

    if cape < Decimal("15"):
        return CapeRegime.BELOW_15
    elif cape < Decimal("20"):
        return CapeRegime.MODERATE
    elif cape < Decimal("30"):
        return CapeRegime.HIGH
    else:
        return CapeRegime.EXTREME


# ---------------------------------------------------------------------------
# Binary CAPE classification (Part 20)
# ---------------------------------------------------------------------------


class CapeBinary(Enum):
    """Binary CAPE classification for ERN Part 20.

    Part 20 splits cohorts into exactly two populations:
    - HIGH: CAPE > 20 (expensive market)
    - LOW: CAPE <= 20 (cheap/moderate market)
    """

    HIGH = "HIGH"
    """CAPE > 20: expensive market regime."""

    LOW = "LOW"
    """CAPE <= 20: cheap/moderate market regime."""


def classify_cape_binary(cape: Decimal) -> CapeBinary:
    """Classify a CAPE value into the Part 20 binary regime.

    Boundary behaviour (deliberately different from four-level model):
        - CAPE <= 20  -> LOW  (20.00 is LOW, not HIGH)
        - CAPE > 20   -> HIGH

    Args:
        cape: The CAPE value at the retirement start date.

    Returns:
        The binary regime: HIGH or LOW.

    Raises:
        ValueError: If cape is negative or otherwise invalid.
    """
    if cape < 0:
        raise ValueError(f"CAPE cannot be negative: {cape}")

    if cape > Decimal("20"):
        return CapeBinary.HIGH
    return CapeBinary.LOW
