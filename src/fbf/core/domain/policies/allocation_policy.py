"""Allocation policy abstractions for the Engine domain."""

from __future__ import annotations

from .policy import Policy


class AllocationPolicy(Policy):
    """Policy that decides the allocation target for a simulation."""
