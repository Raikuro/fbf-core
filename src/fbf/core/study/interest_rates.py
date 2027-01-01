"""Federal funds rates and the debt interest schedules built from them."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal
from pathlib import Path

from fbf.core.datasets._monthly import add_months
from fbf.core.datasets.ern import FfrFuturePolicy, _parse_csv_content
from fbf.core.domain.model.rate_series import RateSeries


def load_ffr_rates(
    data_dir: str,
    content: bytes | None = None,
) -> tuple[tuple[date, Decimal], ...]:
    """Load an FFR (Federal Funds Rate) dataset from a canonical CSV file.

    The FFR dataset is a rate-only time series (not a ``MarketSnapshot``).
    It is loaded directly from the data directory, bypassing the standard
    ``Dataset`` loader.  *content* supplies the file contents instead of the
    canonical file in *data_dir*.

    Parameters
    ----------
    data_dir:
        Directory containing the FFR CSV file.
    content:
        Optional given FFR file contents.

    Returns
    -------
    tuple[tuple[date, Decimal], ...]
        Ordered (date, annual_rate) pairs from the FFR dataset.

    Raises
    ------
    FileNotFoundError
        If the FFR dataset file does not exist.
    ValueError
        If the file format is invalid.
    """
    if content is None:
        ffr_path = Path(data_dir) / "ffr.csv"
        if not ffr_path.exists():
            raise FileNotFoundError(
                f"FFR dataset not found: {ffr_path}"
            )
        rows = _parse_csv_content(
            ffr_path.read_bytes(), source=f"Canonical CSV {ffr_path}", strict=False
        )
        source = str(ffr_path)
    else:
        try:
            rows = _parse_csv_content(
                bytes(content), source="the file", strict=True
            )
        except ValueError as exc:
            raise ValueError(f"dataset.files.ffr: {exc}") from exc
        source = "dataset.files.ffr"
    if not rows:
        raise ValueError(f"FFR dataset {source} contains no rates")
    return tuple(
        (date.fromisoformat(raw_date), rate) for raw_date, rate in rows
    )


def _same_day(start: date, months: int) -> date:
    """Return *start* moved by *months*, on the last day if the month is shorter."""
    first = add_months(start, months)
    last_day = calendar.monthrange(first.year, first.month)[1]
    return first.replace(day=min(start.day, last_day))


def build_interest_rate_schedule(
    ffr_rates: tuple[tuple[date, Decimal], ...],
    spread: Decimal,
    start_date: date,
    horizon_months: int,
    *,
    lag_months: int = 0,
    inflation_adjustment: Decimal | None = None,
    forward_fill: bool = True,
    forward_rate: Decimal | None = None,
) -> RateSeries:
    """Build an interest rate schedule from FFR data + spread.

    Maps FFR rates to simulation periods by date alignment. When lag_months=1
    (ERN Part 52 convention), month T's interest uses the FFR observed at
    month T-1.

    For real-terms datasets (CPI=0), the CPI adjustment
    (CPI_prev/CPI_curr) collapses to 1. The nominal FFR must therefore be
    converted to real terms by subtracting expected inflation. When
    inflation_adjustment is provided, the schedule rate is
    max(0, FFR - inflation_adjustment + spread). When None, no adjustment
    is applied (nominal FFR + spread).

    Parameters
    ----------
    ffr_rates:
        Ordered (date, annual_rate) pairs from the FFR dataset.
    spread:
        Spread to add to each FFR rate (e.g. 0.0050 for FFR + 0.50%).
    start_date:
        Start date of the simulation cohort.
    horizon_months:
        Number of months in the simulation horizon.
    lag_months:
        Number of months to lag the FFR observation (default 0).
        ERN Part 52 uses lag_months=1: month T uses FFR from month T-1.
        At T=0, the rate at the cohort's start date is a filler because the
        path accrues no interest at T=0, so that rate is never consumed.
        The FFR dataset is dated on day 1 of each month.
    inflation_adjustment:
        Expected annual inflation to subtract from nominal FFR to obtain
        the real rate. Required for real-terms datasets where CPI=0.
        E.g., Decimal("0.02") for 2% expected inflation.

    Returns
    -------
    RateSeries
        Per-period annual interest rates (FFR + spread) for the simulation.

    Raises
    ------
    ValueError
        If the FFR dataset does not cover the required period (except at
        T=0 when lag_months>0, where the start-date rate is used as filler).
    """
    # Build date -> rate lookup
    rate_map: dict[date, Decimal] = dict(ffr_rates)
    available_dates = sorted(rate_map.keys())
    earliest = available_dates[0] if available_dates else None
    latest = available_dates[-1] if available_dates else None

    schedule: list[Decimal] = []
    # Counting months is several times faster than building a date for each one.
    monthly_rates = {
        when.year * 12 + when.month: rate for when, rate in ffr_rates if when.day == 1
    }
    first_month = start_date.year * 12 + start_date.month - lag_months
    for month_idx in range(horizon_months):
        rate = monthly_rates.get(first_month + month_idx)
        if rate is None:
            period_date = _same_day(start_date, month_idx)
            observation_date = _same_day(start_date, month_idx - lag_months)
            if latest is not None and observation_date > latest:
                if forward_rate is not None:
                    rate = forward_rate
                elif forward_fill:
                    rate = rate_map[latest]
                elif lag_months > 0:
                    raise ValueError(
                        "No FFR observation beyond "
                        f"{latest.isoformat()} and forward filling is disabled"
                    )
                else:
                    raise ValueError(
                        "No FFR observation for "
                        f"{period_date.isoformat()} and forward filling is disabled"
                    )
            elif lag_months > 0 and month_idx == 0 and earliest is not None:
                rate = rate_map.get(period_date, rate_map[earliest])
            elif lag_months > 0:
                raise ValueError(
                    f"No FFR rate available for lagged date {observation_date} "
                    f"(period {month_idx}, start={start_date}, lag={lag_months}). "
                    f"Available range: {earliest} to {latest}."
                )
            else:
                raise ValueError(
                    f"No FFR rate available for {period_date}. "
                    f"Available range: {earliest} to {latest}. "
                    f"Requested start_date={start_date}, horizon_months={horizon_months}, "
                    f"period_date={period_date}. "
                    f"Provide FFR data covering the full simulation period, or restrict "
                    f"cohorts to dates within the available rate dataset."
                )

        # Convert nominal FFR to real rate if inflation_adjustment provided
        if inflation_adjustment is not None:
            real_rate = rate - inflation_adjustment
            real_rate = max(real_rate, Decimal(0))
            schedule.append(real_rate + spread)
        else:
            schedule.append(rate + spread)

    return RateSeries(schedule)


def _prepare_ffr_rates(
    ffr_rates: tuple[tuple[date, Decimal], ...],
    *,
    cutoff: date | None,
    policy: FfrFuturePolicy,
) -> tuple[tuple[tuple[date, Decimal], ...], bool, Decimal | None]:
    """Apply cutoff and explicit future policy to FFR observations."""
    if cutoff is None:
        raise ValueError(
            "FFR historical cutoff is required when FFR rates are enabled; "
            "provide prepared dataset metadata or dataset.historical_data_cutoff"
        )

    filtered = tuple((when, rate) for when, rate in ffr_rates if when <= cutoff)
    if not filtered:
        raise ValueError(
            f"No FFR observation at or before historical cutoff {cutoff.isoformat()}"
        )
    if policy.mode == "fail":
        return filtered, False, None
    if policy.mode == "constant_rate":
        assert policy.constant_rate is not None
        return filtered, False, policy.constant_rate
    return filtered, True, None
