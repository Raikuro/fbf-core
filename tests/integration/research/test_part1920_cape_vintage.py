"""Tests for the publication-time Part 19/20 CAPE vintage fixtures."""

from __future__ import annotations

import csv
import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from fbf.core.domain.policies.cape_regime import CapeBinary, classify_cape_binary
from tests.support.ern.constants import CANONICAL_DATA_DIR
from tests.support.ern.part1920_cape_vintage import (
    PROVENANCE_PATH,
    VINTAGE_IDS,
    VINTAGE_ROOT,
    build_canonical_context,
    build_vintage_context,
    cape_series_for_dir,
    fixture_dir,
    high_cohorts,
    load_provenance,
    prepare_canonical_dataset,
)

_QUANTUM = Decimal("0.0001")


def _previous_month(value: date) -> date:
    if value.month == 1:
        return date(value.year - 1, 12, 1)
    return date(value.year, value.month - 1, 1)


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def test_publication_time_fixture_provenance_and_hashes() -> None:
    provenance = load_provenance()
    assert provenance["schema_version"] == 1
    assert PROVENANCE_PATH.is_file()

    snapshots = cast(list[dict[str, Any]], provenance["snapshots"])
    assert [snapshot["id"] for snapshot in snapshots] == list(VINTAGE_IDS)

    for snapshot in snapshots:
        raw_sha = snapshot["raw_xls_sha256"]
        assert isinstance(raw_sha, str)
        assert len(raw_sha) == 64
        assert snapshot["wayback_url"].startswith("http://web.archive.org/web/")

        csv_path = VINTAGE_ROOT / snapshot["csv_path"]
        assert csv_path.is_file()
        assert hashlib.sha256(csv_path.read_bytes()).hexdigest() == snapshot["csv_sha256"]

        rows = _csv_rows(csv_path)
        assert len(rows) == snapshot["observation_count"]
        dates = [row["date"] for row in rows]
        assert dates == sorted(dates)
        assert [dates[0], dates[-1]] == snapshot["date_range"]
        assert dates[0] == "1881-01-01"

    cross_checks = cast(list[dict[str, Any]], provenance["cross_checks"])
    assert cross_checks
    assert all(check["high_cape_cohort_count"] == 415 for check in cross_checks)
    assert all(
        check["high_cape_set_equal_to"] == VINTAGE_IDS[0] for check in cross_checks
    )


def test_recovered_high_cape_cohorts_and_provenance_differences() -> None:
    provenance = load_provenance()
    prepared = prepare_canonical_dataset()
    canonical_ctx = build_canonical_context()
    canonical_high = high_cohorts(canonical_ctx)
    assert len(canonical_high) == 416

    recovered_high: dict[str, set[str]] = {}
    for vintage_id in VINTAGE_IDS:
        ctx = build_vintage_context(vintage_id, prepared=prepared)
        recovered_high[vintage_id] = high_cohorts(ctx)
        assert len(recovered_high[vintage_id]) == 415

    first_vintage, second_vintage = VINTAGE_IDS
    assert recovered_high[first_vintage] == recovered_high[second_vintage]

    recovered = recovered_high[first_vintage]
    current_only = canonical_high - recovered
    vintage_only = recovered - canonical_high
    assert len(current_only) == 10
    assert len(vintage_only) == 9
    assert len(current_only) + len(vintage_only) == 19

    comparison = cast(dict[str, Any], provenance["high_cape_comparison"])
    assert comparison["canonical_high_cohort_count"] == 416
    assert comparison["recovered_high_cohort_count"] == 415
    assert comparison["symmetric_difference_count"] == 19
    assert comparison["current_only_count"] == 10
    assert comparison["vintage_only_count"] == 9

    canonical_cape = cape_series_for_dir(CANONICAL_DATA_DIR)
    recovered_cape = cape_series_for_dir(fixture_dir(first_vintage))

    expected_current_only = cast(list[dict[str, str]], comparison["current_only"])
    expected_vintage_only = cast(list[dict[str, str]], comparison["vintage_only"])
    assert [row["cohort"] for row in expected_current_only] == sorted(current_only)
    assert [row["cohort"] for row in expected_vintage_only] == sorted(vintage_only)

    for rows, expected_current_regime in (
        (expected_current_only, CapeBinary.HIGH),
        (expected_vintage_only, CapeBinary.LOW),
    ):
        for row in rows:
            cohort = row["cohort"]
            prior = _previous_month(date.fromisoformat(cohort)).isoformat()
            assert prior == row["prior_month"]
            current_value = canonical_cape[prior].quantize(_QUANTUM)
            vintage_value = recovered_cape[prior].quantize(_QUANTUM)
            assert current_value == Decimal(row["current_cape"])
            assert vintage_value == Decimal(row["vintage_cape"])
            assert classify_cape_binary(current_value) is expected_current_regime
            assert classify_cape_binary(vintage_value) is not expected_current_regime
