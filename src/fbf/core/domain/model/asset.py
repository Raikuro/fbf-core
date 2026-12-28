"""Asset model objects for the Engine domain.

Contains the asset class domain object.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AssetClass:
    """Immutable identifier for a financial asset category."""

    id: str
    name: str
    description: str
