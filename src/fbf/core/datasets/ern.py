"""ERN canonical dataset loader.

Reconstructs the runtime Dataset from canonical CSV sources:

- ``spx_tr_real.csv`` — S&P 500 TR real returns (ISO date format)
- ``bond_10y_tr_real.csv`` — 10-Year Bond Market real returns (ISO date format)
- ``cpi.csv`` — CPI levels (ISO date format, used for interest-rate inflation adjustment)

The author of the ERN articles compiled these series (see ``DATASETS.md``). The CSV
files are the single source of truth for production ERN data.

The loader owns all CSV-specific details: filenames, forward-projection
rules, the running all-time high, and the Shiller CAPE of each historical
month.  The dataset contains
raw ERN market/index data with no fee embedding; the 0.05% p.a. ERN
portfolio fee is applied at the portfolio/study level (expense_ratio).

The running all-time high is that of the real total-return equity index.
Active glidepaths calculate a cohort-relative peak from the nominal index. The
real-return equity levels are also used for portfolio simulation returns.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal

from fbf.core.datasets._monthly import add_months, normalize_dd_mm_yyyy
from fbf.core.domain.model.dataset import Dataset

# ---------------------------------------------------------------------------
# Canonical CSV filenames
# ---------------------------------------------------------------------------

_EQUITY_CSV = "spx_tr_real.csv"
_BOND_CSV = "bond_10y_tr_real.csv"
_CPI_CSV = "cpi.csv"
_CAPE_CSV = "cape_shiller.csv"
_FFR_CSV = "ffr.csv"

_SOURCE_FILES = (_EQUITY_CSV, _BOND_CSV, _CPI_CSV, _CAPE_CSV, _FFR_CSV)

# ---------------------------------------------------------------------------
# First data point constants (index 1, 1871-02-01)
# ---------------------------------------------------------------------------

_EQUITY_BASE = Decimal(100)
_BOND_BASE = Decimal(100)
_FIRST_HISTORICAL_RETURN_DATE = date(1871, 2, 1)

# The dataset is fee-free; expense ratios are applied by the execution layer.
# The base snapshot level is derived from the first historical return so the
# first interval reproduces the February 1871 return exactly.

# ---------------------------------------------------------------------------
# Forward projection constants (see docs/ERN_METHODOLOGY.md, "Forward projection")
# ---------------------------------------------------------------------------

_EQUITY_FORWARD_ANNUAL = Decimal("0.04")  # 4.0% real p.a. for first 120 months
_EQUITY_FORWARD_ANNUAL_AFTER = Decimal("0.055")  # 5.5% real p.a. after month 120
_BOND_FORWARD_ANNUAL = Decimal("0.025")  # 2.5% real p.a. for first 120 months
_BOND_FORWARD_ANNUAL_AFTER = Decimal("0.0225")  # 2.25% real p.a. after month 120
_FORWARD_PHASE_MONTHS = 120  # 10 years = 120 months
# Historical data boundary: actual observations through 2026-06.
# Projection begins at 2026-07.
_HISTORICAL_END = datetime(2026, 7, 1)  # first forward month
_PROJECTION_END = datetime(2075, 12, 1)

InflationMode = Literal["zero", "constant"]
FfrFutureMode = Literal["fail", "constant_rate", "last_observed_at_cutoff"]


@dataclass(frozen=True)
class InflationProjectionPolicy:
    """Runtime policy for inflation beyond the historical cutoff.

    CPI observations themselves remain historical-only.  ``zero`` keeps the
    cumulative inflation index flat; ``constant`` compounds the configured
    annual rate at runtime.
    """

    mode: InflationMode = "zero"
    annual_rate: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        if self.mode not in ("zero", "constant"):
            raise ValueError("inflation mode must be 'zero' or 'constant'")
        if self.mode == "zero" and self.annual_rate != Decimal(0):
            raise ValueError("zero inflation mode requires annual_rate == 0")
        if self.annual_rate <= Decimal(-1):
            raise ValueError("inflation annual_rate must be greater than -1")


@dataclass(frozen=True)
class FfrFuturePolicy:
    """Runtime policy for FFR when a study extends beyond the cutoff."""

    mode: FfrFutureMode = "last_observed_at_cutoff"
    constant_rate: Decimal | None = None

    def __post_init__(self) -> None:
        if self.mode not in ("fail", "constant_rate", "last_observed_at_cutoff"):
            raise ValueError(
                "ffr policy mode must be 'fail', 'constant_rate', or "
                "'last_observed_at_cutoff'"
            )
        if self.mode == "constant_rate" and self.constant_rate is None:
            raise ValueError("constant_rate FFR policy requires constant_rate")
        if self.mode != "constant_rate" and self.constant_rate is not None:
            raise ValueError(
                "constant_rate is only valid with the constant_rate FFR policy"
            )


_DATA_FILE_NAMES = ("equity", "bonds", "cpi", "cape", "ffr")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_LARGEST_EXPONENT = 30


@dataclass(frozen=True)
class DataFiles:
    """Hashes of the data files that a study brings instead of the current ones."""

    equity: str | None = None
    bonds: str | None = None
    cpi: str | None = None
    cape: str | None = None
    ffr: str | None = None

    def __post_init__(self) -> None:
        for name in _DATA_FILE_NAMES:
            value = getattr(self, name)
            if value is None:
                continue
            if not isinstance(value, str) or not _SHA256_RE.fullmatch(value):
                raise ValueError(
                    f"dataset.files.{name} must be the SHA-256 of a file, in "
                    "64 lowercase hexadecimal digits"
                )
        if not self.as_dict():
            raise ValueError("dataset.files must name at least one file")

    def as_dict(self) -> dict[str, str]:
        """Return the named files as ``series -> SHA-256``."""
        return {
            name: value
            for name in _DATA_FILE_NAMES
            if (value := getattr(self, name)) is not None
        }


@dataclass(frozen=True)
class ProjectionConfig:
    """Historical cutoff and runtime projection assumptions for ERN data.

    ``end_date``, when provided, must be the first day of a month.
    """

    historical_data_cutoff: date | None = None
    end_date: date | None = None
    phase_months: int = _FORWARD_PHASE_MONTHS
    equity_annual: Decimal = _EQUITY_FORWARD_ANNUAL
    equity_annual_after: Decimal = _EQUITY_FORWARD_ANNUAL_AFTER
    bond_annual: Decimal = _BOND_FORWARD_ANNUAL
    bond_annual_after: Decimal = _BOND_FORWARD_ANNUAL_AFTER
    inflation: InflationProjectionPolicy = field(default_factory=InflationProjectionPolicy)
    ffr: FfrFuturePolicy = field(default_factory=FfrFuturePolicy)

    def __post_init__(self) -> None:
        if self.phase_months < 0:
            raise ValueError("projection phase_months must be non-negative")
        for name, value in (
            ("equity_annual", self.equity_annual),
            ("equity_annual_after", self.equity_annual_after),
            ("bond_annual", self.bond_annual),
            ("bond_annual_after", self.bond_annual_after),
        ):
            if value <= Decimal(-1):
                raise ValueError(f"projection.{name} must be greater than -1")


@dataclass(frozen=True)
class PreparedDatasetMetadata:
    """Effective, auditable metadata for a runtime-prepared ERN dataset."""

    historical_data_cutoff: date
    projection_start: date
    projection_end: date
    historical_snapshot_count: int
    projected_snapshot_count: int
    snapshot_count: int
    phase_months: int
    equity_annual: Decimal
    equity_annual_after: Decimal
    bond_annual: Decimal
    bond_annual_after: Decimal
    inflation_mode: InflationMode
    inflation_annual_rate: Decimal
    ffr_policy: FfrFutureMode
    ffr_constant_rate: Decimal | None
    source_sha256: tuple[tuple[str, str], ...] = ()

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable representation for reporting."""
        return {
            "historical_data_cutoff": self.historical_data_cutoff.isoformat(),
            "projection_start": self.projection_start.isoformat(),
            "projection_end": self.projection_end.isoformat(),
            "historical_snapshot_count": self.historical_snapshot_count,
            "projected_snapshot_count": self.projected_snapshot_count,
            "snapshot_count": self.snapshot_count,
            "phase_months": self.phase_months,
            "equity_annual": str(self.equity_annual),
            "equity_annual_after": str(self.equity_annual_after),
            "bond_annual": str(self.bond_annual),
            "bond_annual_after": str(self.bond_annual_after),
            "inflation_mode": self.inflation_mode,
            "inflation_annual_rate": str(self.inflation_annual_rate),
            "ffr_policy": self.ffr_policy,
            "ffr_constant_rate": (
                str(self.ffr_constant_rate)
                if self.ffr_constant_rate is not None
                else None
            ),
            "source_sha256": dict(self.source_sha256),
        }


@dataclass(frozen=True)
class PreparedErnDataset:
    """A runtime Dataset plus its effective preparation metadata."""

    dataset: Dataset
    metadata: PreparedDatasetMetadata


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_month_start(value: date, *, field: str) -> None:
    if value.day != 1:
        raise ValueError(
            f"Canonical {field} must be the first day of a month, "
            f"got {value.isoformat()}"
        )


def _validate_source_dates(
    rows: Sequence[tuple[str, Decimal]], *, label: str, date_label: str = "return"
) -> list[date]:
    parsed: list[date] = []
    for raw_date, _ in rows:
        try:
            parsed.append(date.fromisoformat(raw_date))
        except ValueError as exc:
            raise ValueError(
                f"Canonical {label} {date_label} date {raw_date!r} is not an ISO date"
            ) from exc
    for previous, current in pairwise(parsed):
        if current <= previous:
            raise ValueError(
                f"Canonical {label} {date_label} dates must be strictly increasing: "
                f"{previous.isoformat()} -> {current.isoformat()}"
            )
    return parsed


def _validate_required_historical_dates(
    dates: Sequence[date], *, cutoff: date, label: str
) -> None:
    required = [value for value in dates if value <= cutoff]
    if not required:
        raise ValueError(
            f"Canonical {label} return coverage is empty through "
            f"{cutoff.isoformat()}"
        )
    if required[0] != _FIRST_HISTORICAL_RETURN_DATE:
        raise ValueError(
            f"Canonical {label} return coverage must start at "
            f"{_FIRST_HISTORICAL_RETURN_DATE.isoformat()}, "
            f"got {required[0].isoformat()}"
        )
    for previous, current in pairwise(required):
        if current != add_months(previous, 1):
            raise ValueError(
                f"Canonical {label} return coverage must be contiguous monthly "
                f"dates: {previous.isoformat()} -> {current.isoformat()}"
            )
    if required[-1] != cutoff:
        raise ValueError(
            f"Canonical {label} return coverage must include historical cutoff "
            f"{cutoff.isoformat()}, got {required[-1].isoformat()}"
        )


def _validate_canonical_cpi(
    dataset: Dataset, *, cutoff: date, cpi_levels: Mapping[str, Decimal]
) -> None:
    for snapshot in dataset.snapshots[1:]:
        if snapshot.date > cutoff:
            break
        date_key = snapshot.date.isoformat()
        if date_key not in cpi_levels:
            raise ValueError(
                f"Canonical historical snapshot {date_key} has no CPI observation"
            )


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------


def _parse_csv_content(
    content: bytes, *, source: str, strict: bool
) -> list[tuple[str, Decimal]]:
    """Return the observations of a date,value CSV; *source* names it in the errors.

    *strict* also checks what the files of ``data_dir`` are trusted with, or checked for later.
    """
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{source} is not valid UTF-8") from exc
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader, None)
        records = [(reader.line_num, row) for row in reader]
    except csv.Error as exc:
        raise ValueError(f"{source} is not valid CSV: {exc}") from exc
    if header is None:
        raise ValueError(f"{source} is empty")
    if header not in (
        ["date", "value"],
        ["DD-MM-YYYY", "value"],
    ):
        raise ValueError(f"Unexpected header in {source}: {header}")
    rows: list[tuple[str, Decimal]] = []
    previous = ""
    for line, row in records:
        if strict and len(row) != 2:
            raise ValueError(f"{source}, line {line}: expected two columns")
        if len(row) < 2:
            continue
        day = normalize_dd_mm_yyyy(row[0].strip())
        if strict:
            _check_month(day, previous, where=f"{source}, line {line}")
            previous = day
        raw_value = row[1].strip()
        if not raw_value:
            continue
        try:
            value = Decimal(raw_value)
        except InvalidOperation as exc:
            raise ValueError(
                f"{source}, line {line}: {raw_value!r} is not a decimal number"
            ) from exc
        if not value.is_finite():
            raise ValueError(f"{source}, line {line}: {raw_value!r} must be finite")
        # Far outside any series, and enough to overflow the calculations.
        if value and abs(value.adjusted()) > _LARGEST_EXPONENT:
            raise ValueError(f"{source}, line {line}: {raw_value!r} is out of range")
        rows.append((day, value))
    if strict and not rows:
        raise ValueError(f"{source} has no observations")
    return rows


def _check_month(day: str, previous: str, *, where: str) -> None:
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError(f"{where}: {day!r} is not an ISO date") from exc
    # Python also reads other ISO forms, such as 18710201, which would not match any month.
    if day != parsed.isoformat() or parsed.day != 1:
        raise ValueError(f"{where}: {day!r} is not the first day of a month, as YYYY-MM-01")
    if day <= previous:
        raise ValueError(f"{where}: dates must be strictly increasing: {previous} -> {day}")


def _load_csv(path: Path) -> list[tuple[str, Decimal]]:
    """Load a canonical date,value CSV.

    Accepts both YYYY-MM-DD and DD-MM-YYYY formats for backward
    compatibility.  Dates are normalised to ``YYYY-MM-DD`` on load.  The
    header is validated explicitly so malformed files are rejected under
    ``python -O`` as well.
    """
    return _parse_csv_content(path.read_bytes(), source=f"Canonical CSV {path}", strict=False)


def check_data_file(content: bytes) -> None:
    """Raise ``ValueError`` unless *content* is a monthly series that a study can bring.

    Whether its values suit the series it replaces is checked when a study loads it.
    """
    _parse_csv_content(content, source="the file", strict=True)


def deflate_again(
    returns: Sequence[tuple[str, Decimal]],
    old_cpi: Sequence[tuple[str, Decimal]],
    new_cpi: Sequence[tuple[str, Decimal]],
) -> list[tuple[str, Decimal]]:
    """Return real returns deflated with *new_cpi* instead of *old_cpi*.

    Months after the end of *new_cpi* are left out.
    """
    old_levels = dict(old_cpi)
    new_levels = dict(new_cpi)
    last_new = max(new_levels) if new_levels else None
    result: list[tuple[str, Decimal]] = []
    one = Decimal(1)
    with localcontext() as context:
        context.prec = 50
        for month, value in returns:
            if last_new is not None and month > last_new:
                continue
            previous = add_months(date.fromisoformat(month), -1).isoformat()
            if any(
                key not in levels
                for levels in (old_levels, new_levels)
                for key in (month, previous)
            ):
                raise ValueError(
                    f"the return of {month} needs the CPI of that month and of the one before, in "
                    "the current CPI and in the new one"
                )
            old_now = old_levels[month]
            old_previous = old_levels[previous]
            new_now = new_levels[month]
            new_previous = new_levels[previous]
            if old_now * new_previous == old_previous * new_now:
                deflated = value
            else:
                deflated = (
                    (one + value)
                    * (old_now / old_previous)
                    / (new_now / new_previous)
                    - one
                )
            result.append((month, deflated))
    return result


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _build_ern_dataset(
    equity_returns: Sequence[tuple[str, Decimal]],
    bond_returns: Sequence[tuple[str, Decimal]],
    *,
    historical_end: datetime,
    projection_end: datetime,
    equity_forward_annual: Decimal,
    equity_forward_annual_after: Decimal,
    bond_forward_annual: Decimal,
    bond_forward_annual_after: Decimal,
    forward_phase_months: int,
    cpi_levels: Mapping[str, Decimal] | None = None,
    inflation_policy: InflationProjectionPolicy | None = None,
    cape_by_month: Mapping[str, Decimal] | None = None,
) -> Dataset:
    """Build an ERN dataset from historical return rows and projection rules.

    The first return row must be February 1871.  The base snapshot
    (1871-01-31) is derived from that return, so the first interval reproduces
    the CSV value exactly.  Historical returns are consumed through the
    month before ``historical_end``; projection begins at ``historical_end``.

    The synthetic base snapshot uses the CPI observation dated 1871-01-01.
    The canonical equity and bond inputs are real returns.
    ``inflation_cumulative`` carries the observed CPI level used for nominal-rate
    deflation.  Projected snapshots compound it from the last historical CPI
    observation with the configured forward inflation.
    ``cape_by_month`` gives the CAPE by ``YYYY-MM``; a month without one has None.
    """
    from fbf.core.domain.model.asset import AssetClass
    from fbf.core.domain.model.market_snapshot import MarketSnapshot

    if len(equity_returns) != len(bond_returns):
        raise ValueError("Equity and bond return series must have equal length")
    if not equity_returns:
        raise ValueError("At least one historical return is required")
    if equity_returns[0][0] != "1871-02-01":
        raise ValueError(
            f"First historical return must be 1871-02-01, got {equity_returns[0][0]}"
        )

    eq_return_map: dict[str, Decimal] = dict(equity_returns)
    bond_return_map: dict[str, Decimal] = dict(bond_returns)
    cpi_map: Mapping[str, Decimal] = cpi_levels or {}
    cape_map: Mapping[str, Decimal] = cape_by_month or {}

    eq_asset = AssetClass(id="equity", name="", description="")
    bond_asset = AssetClass(id="bond", name="", description="")

    snapshots: list[MarketSnapshot] = []

    _ONE = Decimal(1)

    def _append(
        date_str: str,
        eq: Decimal,
        bond: Decimal,
        running_ath_val: Decimal,
        *,
        inflation_cumulative_value: Decimal | None = None,
    ) -> None:
        cpi_value = (
            inflation_cumulative_value
            if inflation_cumulative_value is not None
            else cpi_map.get(date_str, Decimal(0))
        )
        snapshots.append(
            MarketSnapshot(
                date=date.fromisoformat(date_str),
                inflation_cumulative=cpi_value,
                running_ath=running_ath_val,
                cape=cape_map.get(date_str[:7]),
                index_levels={
                    eq_asset: eq,
                    bond_asset: bond,
                },
            )
        )

    # Base snapshot (index 0, 1871-01-31), implied by the first historical return.
    with localcontext() as base_context:
        base_context.prec = 50
        equity_base_snapshot = _EQUITY_BASE / (_ONE + equity_returns[0][1])
        bond_base_snapshot = _BOND_BASE / (_ONE + bond_returns[0][1])

    _append(
        "1871-01-31",
        equity_base_snapshot,
        bond_base_snapshot,
        equity_base_snapshot,
        inflation_cumulative_value=cpi_map.get("1871-01-01", Decimal(0)),
    )

    # First data point (index 1, 1871-02-01)
    eq_level = _EQUITY_BASE
    bond_level = _BOND_BASE
    running_ath = max(equity_base_snapshot, eq_level)
    _append(
        "1871-02-01",
        eq_level,
        bond_level,
        running_ath,
    )

    # Historical period (1871-03 through the month before historical_end).
    # Each snapshot interval uses the return dated the same month as the
    # CSV row (e.g. the 1871-03-01 snapshot uses the 1871-03-01 return).
    current_date = datetime(1871, 3, 1)
    while current_date < historical_end:
        date_key = current_date.strftime("%Y-%m-%d")
        try:
            r_eq = eq_return_map[date_key]
            r_bond = bond_return_map[date_key]
        except KeyError as exc:
            raise ValueError(f"Missing ERN return for {date_key}") from exc

        eq_level *= (_ONE + r_eq)
        bond_level *= (_ONE + r_bond)

        running_ath = max(running_ath, eq_level)
        _append(date_key, eq_level, bond_level, running_ath)

        if current_date.month == 12:
            current_date = current_date.replace(year=current_date.year + 1, month=1)
        else:
            current_date = current_date.replace(month=current_date.month + 1)

    # Forward projection.  Use the same extended precision as the SWR grid
    # oracle so the two implementations agree.
    with localcontext() as _projection_context:
        _projection_context.prec = 50
        eq_monthly_forward = (
            (_ONE + equity_forward_annual) ** (Decimal(1) / Decimal(12)) - _ONE
        )
        eq_monthly_forward_after = (
            (_ONE + equity_forward_annual_after) ** (Decimal(1) / Decimal(12)) - _ONE
        )
        bond_monthly_forward = (
            (_ONE + bond_forward_annual) ** (Decimal(1) / Decimal(12)) - _ONE
        )
        bond_monthly_forward_after = (
            (_ONE + bond_forward_annual_after) ** (Decimal(1) / Decimal(12)) - _ONE
        )
        effective_inflation_policy = (
            inflation_policy
            if inflation_policy is not None
            else InflationProjectionPolicy()
        )
        if effective_inflation_policy.mode == "constant":
            monthly_inflation = (
                (_ONE + effective_inflation_policy.annual_rate)
                ** (Decimal(1) / Decimal(12))
                - _ONE
            )
        else:
            monthly_inflation = Decimal(0)

    projection_start = historical_end.date()
    last_historical_date = add_months(projection_start, -1)
    last_historical_cpi = cpi_map.get(last_historical_date.isoformat())
    if effective_inflation_policy.mode == "constant" and last_historical_cpi is None:
        raise ValueError(
            "Cannot apply constant inflation projection: no CPI observation at "
            f"historical cutoff {last_historical_date.isoformat()}"
        )
    projected_cpi_cumulative = last_historical_cpi or Decimal(0)

    months_into_projection = 0
    while current_date <= projection_end:
        if months_into_projection < forward_phase_months:
            eq_level *= (_ONE + eq_monthly_forward)
            bond_level *= (_ONE + bond_monthly_forward)
        else:
            eq_level *= (_ONE + eq_monthly_forward_after)
            bond_level *= (_ONE + bond_monthly_forward_after)

        projected_cpi_cumulative *= (_ONE + monthly_inflation)
        running_ath = max(running_ath, eq_level)

        _append(
            current_date.strftime("%Y-%m-%d"),
            eq_level,
            bond_level,
            running_ath,
            inflation_cumulative_value=projected_cpi_cumulative,
        )

        months_into_projection += 1
        if current_date.month == 12:
            current_date = current_date.replace(year=current_date.year + 1, month=1)
        else:
            current_date = current_date.replace(month=current_date.month + 1)

    return Dataset(snapshots=tuple(snapshots), frequency="monthly")


def load_cape_rows(data_dir: Path) -> list[tuple[str, Decimal]]:
    """Load historical Shiller CAPE observations for runtime manifest use."""
    return _load_csv(data_dir / _CAPE_CSV)


def _default_historical_cutoff(
    equity_dates: Sequence[date],
    bond_dates: Sequence[date],
    cpi_dates: Sequence[date],
) -> date:
    """Return the earliest latest observation across validated source series.

    The input dates have already passed strict ordering validation.  Taking the
    maximum of each series rather than trusting its final physical row keeps the
    cutoff correct even if a source file is reordered in the future.
    """
    return min(max(equity_dates), max(bond_dates), max(cpi_dates))


def _given_file_rows(
    name: str, content: bytes
) -> list[tuple[str, Decimal]]:
    try:
        rows = _parse_csv_content(content, source="the file", strict=True)
    except ValueError as exc:
        raise ValueError(f"dataset.files.{name}: {exc}") from exc
    if name in ("equity", "bonds"):
        for day, value in rows:
            if value <= Decimal(-1):
                raise ValueError(
                    f"dataset.files.{name}: return at {day} must be greater than -1"
                )
    elif name == "cpi":
        for day, value in rows:
            if value <= 0:
                raise ValueError(
                    f"dataset.files.cpi: CPI at {day} must be above 0"
                )
    return rows


def _source_hashes(
    data_dir: Path,
    given_hashes: Mapping[str, str],
    *,
    deflated_again: bool,
) -> tuple[tuple[str, str], ...]:
    names_by_file = {
        _EQUITY_CSV: "equity",
        _BOND_CSV: "bonds",
        _CPI_CSV: "cpi",
        _CAPE_CSV: "cape",
        _FFR_CSV: "ffr",
    }
    hashes: list[tuple[str, str]] = []
    for filename in _SOURCE_FILES:
        name = names_by_file[filename]
        if name in given_hashes:
            hashes.append((filename, given_hashes[name]))
        elif (data_dir / filename).is_file():
            hashes.append((filename, _sha256(data_dir / filename)))
    if deflated_again:
        hashes.append(("cpi.csv (current)", _sha256(data_dir / _CPI_CSV)))
    return tuple(hashes)


def prepare_ern_dataset(
    data_dir: Path,
    *,
    config: ProjectionConfig | None = None,
    required_through: date | None = None,
    files: Mapping[str, bytes] | None = None,
) -> PreparedErnDataset:
    """Prepare an in-memory ERN dataset from historical sources.

    Historical observations remain in the canonical CSVs.  The cutoff is
    inclusive, projection starts in the following month, and the projection
    end is derived from ``required_through`` when it is supplied.  An explicit
    configured end may be later than required but never earlier.  Explicit
    projection end dates and required-through dates must be the first day of a
    month.  *files* replaces whole series by name before the checks and any
    CPI re-deflation run.
    """
    supplied = dict(files or {})
    unknown = set(supplied) - set(_DATA_FILE_NAMES)
    if unknown:
        names = ", ".join(sorted(str(name) for name in unknown))
        raise ValueError(f"dataset.files has unknown keys: {names}")
    given_hashes: dict[str, str] = {}
    given_rows: dict[str, list[tuple[str, Decimal]]] = {}
    for name in _DATA_FILE_NAMES:
        if name not in supplied:
            continue
        content = supplied[name]
        if not isinstance(content, (bytes, bytearray)):
            raise ValueError(f"dataset.files.{name}: expected file content as bytes")
        payload = bytes(content)
        given_hashes[name] = hashlib.sha256(payload).hexdigest()
        given_rows[name] = _given_file_rows(name, payload)

    cpi_levels = (
        given_rows["cpi"]
        if "cpi" in given_rows
        else _load_csv(data_dir / _CPI_CSV)
    )
    equity_returns = (
        given_rows["equity"]
        if "equity" in given_rows
        else _load_csv(data_dir / _EQUITY_CSV)
    )
    bond_returns = (
        given_rows["bonds"]
        if "bonds" in given_rows
        else _load_csv(data_dir / _BOND_CSV)
    )
    if not equity_returns or not bond_returns or not cpi_levels:
        raise ValueError("ERN historical source series must not be empty")

    deflated_again = False
    if "cpi" in given_rows and (
        "equity" not in given_rows or "bonds" not in given_rows
    ):
        old_cpi_rows = _load_csv(data_dir / _CPI_CSV)
        _validate_source_dates(old_cpi_rows, label="CPI", date_label="level")
        if "equity" not in given_rows:
            try:
                equity_returns = deflate_again(
                    equity_returns, old_cpi_rows, cpi_levels
                )
            except ValueError as exc:
                raise ValueError(f"dataset.files.cpi: {exc}") from exc
        if "bonds" not in given_rows:
            try:
                bond_returns = deflate_again(
                    bond_returns, old_cpi_rows, cpi_levels
                )
            except ValueError as exc:
                raise ValueError(f"dataset.files.cpi: {exc}") from exc
        deflated_again = True
    if not equity_returns or not bond_returns or not cpi_levels:
        raise ValueError("ERN historical source series must not be empty")

    effective_config = config or ProjectionConfig()

    if effective_config.end_date is not None:
        _require_month_start(effective_config.end_date, field="projection.end_date")
    if required_through is not None:
        _require_month_start(required_through, field="required_through")

    equity_dates = _validate_source_dates(equity_returns, label="equity")
    bond_dates = _validate_source_dates(bond_returns, label="bond")
    cpi_dates = _validate_source_dates(cpi_levels, label="CPI", date_label="level")

    default_cutoff = _default_historical_cutoff(
        equity_dates, bond_dates, cpi_dates
    )
    cutoff = effective_config.historical_data_cutoff or default_cutoff
    if cutoff > default_cutoff:
        raise ValueError(
            f"Historical data cutoff {cutoff.isoformat()} exceeds the latest "
            f"available historical observation {default_cutoff.isoformat()}"
        )
    if cutoff < date(1871, 2, 1):
        raise ValueError(
            "Historical data cutoff must be at least 1871-02-01 "
            "(the first return month)"
        )

    equity_map = dict(equity_returns)
    bond_map = dict(bond_returns)
    cpi_map = dict(cpi_levels)
    cutoff_key = cutoff.isoformat()
    if cutoff_key not in equity_map:
        message = f"No equity return at historical cutoff {cutoff_key}"
        if "equity" in given_rows:
            message = f"dataset.files.equity: {message}"
        raise ValueError(message)
    if cutoff_key not in bond_map:
        message = f"No bond return at historical cutoff {cutoff_key}"
        if "bonds" in given_rows:
            message = f"dataset.files.bonds: {message}"
        raise ValueError(message)
    if cutoff_key not in cpi_map:
        message = f"No CPI observation at historical cutoff {cutoff_key}"
        if "cpi" in given_rows:
            message = f"dataset.files.cpi: {message}"
        raise ValueError(message)

    try:
        _validate_required_historical_dates(
            equity_dates, cutoff=cutoff, label="equity"
        )
    except ValueError as exc:
        if "equity" in given_rows:
            raise ValueError(f"dataset.files.equity: {exc}") from exc
        raise
    try:
        _validate_required_historical_dates(bond_dates, cutoff=cutoff, label="bond")
    except ValueError as exc:
        if "bonds" in given_rows:
            raise ValueError(f"dataset.files.bonds: {exc}") from exc
        raise

    projection_start = add_months(cutoff, 1)
    if effective_config.end_date is not None:
        projection_end = effective_config.end_date
        if required_through is not None and projection_end < required_through:
            raise ValueError(
                "Configured projection.end_date does not cover the requested "
                f"study horizon: end={projection_end.isoformat()}, "
                f"required={required_through.isoformat()}"
            )
    else:
        default_end = _PROJECTION_END.date()
        projection_end = (
            max(default_end, required_through)
            if required_through is not None
            else default_end
        )

    if projection_end < projection_start:
        raise ValueError(
            "Projection end must not precede the first projected month "
            f"({projection_start.isoformat()})"
        )

    historical_end = datetime(
        projection_start.year, projection_start.month, projection_start.day
    )
    projection_end_dt = datetime(
        projection_end.year, projection_end.month, projection_end.day
    )
    cape_rows = (
        given_rows["cape"]
        if "cape" in given_rows
        else (
            load_cape_rows(data_dir)
            if (data_dir / _CAPE_CSV).is_file()
            else ()
        )
    )
    dataset = _build_ern_dataset(
        equity_returns,
        bond_returns,
        historical_end=historical_end,
        projection_end=projection_end_dt,
        equity_forward_annual=effective_config.equity_annual,
        equity_forward_annual_after=effective_config.equity_annual_after,
        bond_forward_annual=effective_config.bond_annual,
        bond_forward_annual_after=effective_config.bond_annual_after,
        forward_phase_months=effective_config.phase_months,
        cpi_levels=cpi_map,
        inflation_policy=effective_config.inflation,
        # Only up to the cutoff: projected months have no CAPE.
        cape_by_month={
            day[:7]: value
            for day, value in cape_rows
            if day <= cutoff_key
        },
    )

    historical_snapshot_count = sum(
        1 for snapshot in dataset if snapshot.date <= cutoff
    )
    projected_snapshot_count = len(dataset) - historical_snapshot_count
    metadata = PreparedDatasetMetadata(
        historical_data_cutoff=cutoff,
        projection_start=projection_start,
        projection_end=projection_end,
        historical_snapshot_count=historical_snapshot_count,
        projected_snapshot_count=projected_snapshot_count,
        snapshot_count=len(dataset),
        phase_months=effective_config.phase_months,
        equity_annual=effective_config.equity_annual,
        equity_annual_after=effective_config.equity_annual_after,
        bond_annual=effective_config.bond_annual,
        bond_annual_after=effective_config.bond_annual_after,
        inflation_mode=effective_config.inflation.mode,
        inflation_annual_rate=effective_config.inflation.annual_rate,
        ffr_policy=effective_config.ffr.mode,
        ffr_constant_rate=effective_config.ffr.constant_rate,
        source_sha256=_source_hashes(
            data_dir, given_hashes, deflated_again=deflated_again
        ),
    )
    try:
        _validate_canonical_cpi(dataset, cutoff=cutoff, cpi_levels=cpi_map)
    except ValueError as exc:
        if "cpi" in given_rows:
            raise ValueError(f"dataset.files.cpi: {exc}") from exc
        raise
    return PreparedErnDataset(dataset=dataset, metadata=metadata)
