"""Cadence of the rebalance of a deterministic trajectory."""

from __future__ import annotations

from enum import Enum


class StepCadence(Enum):
    """Cadence of the rebalance.

    EVERY_PERIOD — every monthly period
    ANNUAL — only at annual boundaries (period_index % 12 == 0)
    """

    EVERY_PERIOD = "every_period"
    ANNUAL = "annual"
