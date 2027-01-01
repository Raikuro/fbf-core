"""Prescribed deterministic returns, and the dataset built from them.

Only Experiment E of Part 20 uses them. ``part20_experiment_e.py`` places each published
annual return in the twelfth month of its twelve-month block, with zero returns in the
other eleven, to reproduce the annual published tables; that is not a claim about a
historical monthly path. ``ReturnSequence.reverse()`` reverses the stored monthly values.
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, DecimalException
from itertools import pairwise

from fbf.core.domain.model.asset import AssetClass
from fbf.core.domain.model.dataset import Dataset
from fbf.core.domain.model.market_snapshot import MarketSnapshot


def next_month(value: date) -> date:
    """Return the same day in the next calendar month.

    Days that do not exist in the next month are clamped to that month's last
    day. For example, January 31 advances to February 28/29, and February
    28/29 advances to March 28/29.
    """
    if value.month == 12:
        year = value.year + 1
        month = 1
    else:
        year = value.year
        month = value.month + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def validate_monthly_contiguity(
    dates: Sequence[date],
    *,
    context: str,
) -> None:
    """Reject dates that are not consecutive calendar months.

    A transition is valid when the later date equals :func:`next_month` applied
    to the earlier date. The error identifies the invalid transition and the
    expected next date.
    """
    for previous, current in pairwise(dates):
        expected = next_month(previous)
        if current != expected:
            raise ValueError(
                f"{context} dates must be contiguous calendar months: "
                f"{previous.isoformat()} -> {current.isoformat()} "
                f"(expected {expected.isoformat()})"
            )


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


def _validate_initial_level(level: object, asset_id: str) -> Decimal:
    """Validate an initial prescribed index level."""
    if not isinstance(level, Decimal):
        raise TypeError(f"Initial {asset_id} level must be a Decimal")
    if not level.is_finite():
        raise ValueError(f"Initial {asset_id} level must be finite")
    if level <= Decimal(0):
        raise ValueError(f"Initial {asset_id} level must be strictly positive")
    return level


def _validate_generated_level(
    level: Decimal,
    asset_id: str,
    snapshot_date: date,
    return_index: int,
) -> None:
    """Validate a compounded prescribed index level."""
    location = (
        f"at {snapshot_date.isoformat()} (return index {return_index})"
    )
    if not level.is_finite():
        raise ValueError(
            f"Prescribed dataset {asset_id} level must be finite {location}"
        )
    if level <= Decimal(0):
        raise ValueError(
            f"Prescribed dataset {asset_id} level must be strictly positive "
            f"{location}"
        )


def build_prescribed_dataset(
    seq: ReturnSequence,
    initial_equity_level: Decimal = Decimal(100),
    initial_bond_level: Decimal = Decimal(100),
) -> Dataset:
    """Build a Dataset from prescribed monthly returns.

    Compounds index levels from prescribed monthly returns.
    Computes ATH/underwater state from equity trajectory.

    Parameters
    ----------
    seq:
        ReturnSequence containing 120 monthly equity and bond returns.
    initial_equity_level:
        Starting index level for equity (default 100). Must be finite and
        strictly positive.
    initial_bond_level:
        Starting index level for bond (default 100). Must be finite and
        strictly positive.

    Returns
    -------
    Dataset
        Immutable dataset with 120 monthly snapshots ready for engine consumption.

    Notes
    -----
    The returned Dataset uses the same MarketSnapshot structure as the
    canonical ERN dataset, including ATH/underwater tracking derived
    from the prescribed equity trajectory.

    All generated equity and bond levels must remain finite and strictly
    positive because the execution engine consumes prices multiplicatively.

    Snapshot dates advance by one calendar month. Days that do not exist in the
    next month are clamped to that month's last day (for example,
    January 31 -> February 28/29). The completed snapshot sequence is validated
    for calendar-month contiguity before the dataset is returned.
    """
    if len(seq.equity_returns) != 120 or len(seq.bond_returns) != 120:
        raise ValueError("ReturnSequence must contain exactly 120 monthly returns")

    eq_asset = AssetClass(id="equity", name="", description="")
    bond_asset = AssetClass(id="bond", name="", description="")

    snapshots: list[MarketSnapshot] = []

    eq_level = _validate_initial_level(initial_equity_level, "equity")
    bond_level = _validate_initial_level(initial_bond_level, "bond")
    running_ath = eq_level

    current_date = seq.start_date

    for i in range(120):
        # Apply returns and validate the operational level path immediately.
        try:
            eq_level *= Decimal(1) + seq.equity_returns[i]
        except DecimalException as exc:
            raise ValueError(
                f"Prescribed dataset equity level must be finite "
                f"at {current_date.isoformat()} (return index {i})"
            ) from exc
        _validate_generated_level(eq_level, "equity", current_date, i)
        try:
            bond_level *= Decimal(1) + seq.bond_returns[i]
        except DecimalException as exc:
            raise ValueError(
                f"Prescribed dataset bond level must be finite "
                f"at {current_date.isoformat()} (return index {i})"
            ) from exc
        _validate_generated_level(bond_level, "bond", current_date, i)

        # Track the highest level of the equity trajectory
        running_ath = max(running_ath, eq_level)

        snapshots.append(
            MarketSnapshot(
                date=current_date,
                inflation_cumulative=Decimal(0),
                running_ath=running_ath,
                index_levels={
                    eq_asset: eq_level,
                    bond_asset: bond_level,
                },
            )
        )

        # Advance to the next calendar month.
        current_date = next_month(current_date)

    validate_monthly_contiguity(
        [snapshot.date for snapshot in snapshots],
        context="Prescribed dataset",
    )
    return Dataset(snapshots=tuple(snapshots), frequency="monthly")
