"""The federal funds rate series has its known range and values."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fbf.core.study.builder import load_ffr_rates


def test_real_ffr_dataset_loads() -> None:
    """Verify the FFR dataset loads and covers the expected range."""
    rates = load_ffr_rates("data/inputs/ern")
    assert len(rates) > 0
    # Recovered canonical dataset covers 1871-01 to 2026-08
    assert rates[0][0] == date(1871, 1, 1)
    assert rates[-1][0] >= date(2026, 8, 1)
    # All rates should be non-negative Decimals
    for _, r in rates:
        assert isinstance(r, Decimal)
        assert r >= 0


def test_real_ffr_known_values() -> None:
    """Verify representative known date/value pairs from FRED FEDFUNDS.

    These are anchor values directly from the FRED series to validate
    dataset integrity. Source: FRED FEDFUNDS, retrieved 2026-09-05.

    Note: Some values in the recovered dataset have floating-point precision
    artifacts from the original data pipeline. We verify approximate equality
    to 4 decimal places for affected values.
    """
    rates = load_ffr_rates("data/inputs/ern")
    rate_map = dict(rates)

    # Known FRED FEDFUNDS values (percent / 100 = decimal)
    # These are the canonical FRED values; the recovered dataset may have
    # floating-point precision artifacts for some entries.
    known_values = {
        # First FFR observation (1954-07)
        date(1954, 7, 1): Decimal("0.0080"),   # 0.80%
        # 1965 cohort start (ERN Part 52 key date)
        date(1965, 11, 1): Decimal("0.0410"),   # 4.10%
        # 1966-07: FFR rising
        date(1966, 7, 1): Decimal("0.0530"),    # 5.30%
        # Volcker peak
        date(1981, 6, 1): Decimal("0.1910"),    # 19.10%
        # Volcker peak (highest)
        date(1981, 1, 1): Decimal("0.1908"),    # 19.08%
        # COVID trough
        date(2020, 4, 1): Decimal("0.0005"),    # 0.05%
        # 2023 peak
        date(2023, 7, 1): Decimal("0.0512"),    # 5.12%
        # Last known observation
        date(2023, 12, 1): Decimal("0.0533"),   # 5.33%
    }

    for d, expected in known_values.items():
        actual = rate_map.get(d)
        assert actual is not None, f"Missing FFR observation for {d}"
        # Compare to 4 decimal places to handle floating-point precision artifacts
        assert abs(actual - expected) < Decimal("0.00005"), (
            f"FFR value mismatch for {d}: expected {expected}, got {actual}"
        )


# ---------------------------------------------------------------------------
# T=0 boundary tests (ERN Part 52 lag_months=1)
# ---------------------------------------------------------------------------
