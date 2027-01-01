"""Focused tests for the runtime effective Part 3 manifest builder."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from tools.ern import build_cohort_manifest as manifest_builder


def _months(start: date, count: int) -> list[str]:
    total = start.year * 12 + start.month - 1
    return [date((total + i) // 12, (total + i) % 12 + 1, 1).isoformat() for i in range(count)]


def _write_series(path: Path, rows: list[tuple[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.writer(target, lineterminator="\n")
        writer.writerow(["date", "value"])
        writer.writerows(rows)


def _write_canonical_inputs(directory: Path) -> None:
    dates = _months(date(1871, 1, 1), 1866)
    rows = [(value, str(Decimal(10) + Decimal(i % 30))) for i, value in enumerate(dates)]
    for name, series in (
        ("cpi.csv", rows),
        ("cape_shiller.csv", rows),
        ("spx_tr_real.csv", rows[1:]),
    ):
        path = directory / name
        _write_series(path, series)
        payload: dict[str, Any] = {
            "schema_version": "3.0",
            "description": "monthly series",
            "source": "Compiled by the article author.",
            "artifact_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "observation_count": len(series),
            "date_range": f"{series[0][0]} to {series[-1][0]}",
        }
        path.with_suffix(".provenance.json").write_text(json.dumps(payload), encoding="utf-8")
    _write_series(directory / "bond_10y_tr_real.csv", rows[1:])


def test_build_manifest_file_builds_effective_manifest(tmp_path: Path) -> None:
    _write_canonical_inputs(tmp_path)
    manifest = manifest_builder.build_manifest_file(tmp_path)
    assert manifest["version"] == "2.0"
    assert manifest["cohort_range"]["total"] == 1739
    assert manifest["snapshot_count"] == 2460
    assert manifest["statistics"]["market_available"] == 1739
    assert manifest["statistics"]["cape_available"] == 1739
    assert manifest["cohorts"][0]["cohort_date"] == "1871-02-01"
    assert manifest["cohorts"][-1]["cohort_date"] == "2015-12-01"
    assert manifest["market_artifact_sha256"]
    assert manifest["cape_artifact_sha256"]


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("schema_version", "2.0", "schema_version"),
        ("artifact_sha256", "0" * 64, "artifact_sha256"),
        ("observation_count", 999, "observation_count"),
        ("date_range", "wrong", "date_range"),
    ],
)
def test_build_manifest_rejects_mismatched_sidecar_fields(
    tmp_path: Path, field: str, value: object, message: str
) -> None:
    _write_canonical_inputs(tmp_path)
    path = tmp_path / "cpi.provenance.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload[field] = value
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        manifest_builder.build_manifest_file(tmp_path)


def test_build_manifest_rejects_missing_sidecar(tmp_path: Path) -> None:
    _write_canonical_inputs(tmp_path)
    (tmp_path / "cpi.provenance.json").unlink()
    with pytest.raises(ValueError, match="Missing provenance sidecar"):
        manifest_builder.build_manifest_file(tmp_path)


def test_build_manifest_rejects_non_object_sidecar(tmp_path: Path) -> None:
    _write_canonical_inputs(tmp_path)
    (tmp_path / "cpi.provenance.json").write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid provenance object"):
        manifest_builder.build_manifest_file(tmp_path)




@pytest.mark.parametrize(
    "script",
    [
        "benchmark_split.py",
        "ern/build_cohort_manifest.py",
        "ern/build_part20_market_first_counterfactual.py",
        "ern/compare_part1920_cape_vintages.py",
    ],
)
def test_tool_finds_the_test_support_when_run_as_a_script(script: str, tmp_path: Path) -> None:
    """Run as documented: only the Core sources are on the path, not the repository root."""
    root = Path(__file__).resolve().parents[3]
    completed = subprocess.run(
        [sys.executable, str(root / "tools" / script), "--help"],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(root / "src")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
