"""Withdrawal policy abstractions for the Engine domain."""

from __future__ import annotations

from .frequency import WithdrawalFrequency
from .policy import Policy


class WithdrawalPolicy(Policy):
    """Policy that decides the withdrawal amount for a simulation.

    Parameters
    ----------
    frequency:
        Cadence at which the policy produces withdrawals.
        ``MONTHLY`` (default) preserves existing behaviour exactly.
        ``ANNUAL`` produces one event per year (``period_index % 12 == 0``).
    """

    def __init__(self, *, frequency: WithdrawalFrequency = WithdrawalFrequency.MONTHLY) -> None:
        self.frequency = frequency
