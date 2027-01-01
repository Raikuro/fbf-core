"""ReturnSequence domain model for prescribed deterministic returns.

This module provides the ReturnSequence abstraction that represents
prescribed deterministic return sequences at the domain layer.

Experiment E uses a separate, Experiment E-specific adapter in
`tests/support/ern/part20_experiment_e.py`. It constructs the 120 monthly values
directly from the published annual Part 20 tables by placing each annual
return in the twelfth month of its twelve-month block and using zero returns
in the other eleven months. That convention is used to reproduce the annual
published tables and is not a claim about a historical monthly return path.
Experiment E also uses a zero expense ratio for table reproduction; this is
Experiment E-specific and is not the general ERN expense-ratio assumption.

`ReturnSequence.reverse()` reverses the stored 120 monthly equity and bond
return values.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

_MIN_RETURN = Decimal(-1)


def _validate_return_value(
    value: object,
    *,
    context: str,
    field: str,
    index: int | None = None,
) -> None:
    """Validate one simple return against the supported mathematical domain."""
    location = f"{context} {field}" if index is None else f"{context} {field}[{index}]"
    if not isinstance(value, Decimal):
        raise TypeError(f"{location} must be a Decimal")
    if not value.is_finite():
        raise ValueError(f"{location} must be finite")
    if value < _MIN_RETURN:
        raise ValueError(
            f"{location} must be greater than or equal to -1"
        )


@dataclass(frozen=True, slots=True)
class ReturnSequence:
    """Prescribed deterministic return sequence (domain layer).

    Represents monthly equity and bond returns for deterministic simulations.
    The model is agnostic to how a caller derives monthly values from annual
    source data. Returns must be finite Decimal fractions greater than or
    equal to -1. A return of exactly -1 is a mathematically valid total loss.

    Attributes
    ----------
    equity_returns:
        120 monthly equity returns (Decimal fractions, e.g. 0.01 for 1%).
    bond_returns:
        120 monthly bond returns (Decimal fractions).
    start_date:
        The date of the first monthly return period.
    frequency:
        Return frequency, always "monthly" for engine consumption.
    name:
        Optional identifier for the sequence (e.g., "ERN_Table01_BearBull").
    """

    equity_returns: tuple[Decimal, ...]
    bond_returns: tuple[Decimal, ...]
    start_date: date
    frequency: str = "monthly"
    name: str = ""

    def __post_init__(self) -> None:
        if len(self.equity_returns) != 120:
            raise ValueError(
                "ReturnSequence must have exactly 120 equity returns, "
                f"got {len(self.equity_returns)}"
            )
        if len(self.bond_returns) != 120:
            raise ValueError(
                "ReturnSequence must have exactly 120 bond returns, "
                f"got {len(self.bond_returns)}"
            )
        if self.frequency != "monthly":
            raise ValueError(
                f"ReturnSequence frequency must be 'monthly', got {self.frequency!r}"
            )
        for index, value in enumerate(self.equity_returns):
            _validate_return_value(
                value,
                context="ReturnSequence",
                field="equity_returns",
                index=index,
            )
        for index, value in enumerate(self.bond_returns):
            _validate_return_value(
                value,
                context="ReturnSequence",
                field="bond_returns",
                index=index,
            )

    def reverse(self) -> ReturnSequence:
        """Return a new sequence with the stored monthly returns reversed.

        Returns
        -------
        ReturnSequence
            New sequence with reversed returns and updated name.
        """
        return ReturnSequence(
            equity_returns=tuple(reversed(self.equity_returns)),
            bond_returns=tuple(reversed(self.bond_returns)),
            start_date=self.start_date,
            frequency=self.frequency,
            name=f"{self.name}_reversed" if self.name else "reversed",
        )
