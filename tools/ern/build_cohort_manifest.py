#!/usr/bin/env python3
"""Build the cohort manifest of the ERN articles from their input datasets.

The manifest is derived from the canonical monthly CAPE, real equity return,
and CPI series. The builder checks each CSV against its adjacent provenance
sidecar before using it, then applies the runtime preparation pipeline.

The manifest is projection-dependent and must not be committed as canonical
dataset data. The builder does not overwrite an existing file unless ``--force``
is supplied.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections.abc import Sequence
from dataclasses import asdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

_TOOL_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _TOOL_DIR.parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from fbf.core.datasets import ern as ern_loader  # noqa: E402
from tests.support.ern.cohort_manifest import (  # noqa: E402
    CohortManifest,
    build_effective_manifest,
)

_DEFAULT_DATA_DIR = _REPO_ROOT / "data" / "inputs" / "ern"

_FIRST_COHORT = "1871-02-01"
_LAST_COHORT = "2015-12-01"
_BASE_SNAPSHOT_DATE = "1871-01-31"
_FEE = Decimal("0.0005")


def _parse_month(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.day != 1:
        raise ValueError(f"Expected first-of-month date, got {value!r}")
    return parsed


def _add_months(value: date, months: int) -> date:
    total = value.year * 12 + (value.month - 1) + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


def _load_series(path: Path) -> tuple[tuple[str, Decimal], ...]:
    rows: list[tuple[str, Decimal]] = []
    with open(path, newline="", encoding="utf-8") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"{path} is empty") from exc
        if header != ["date", "value"]:
            raise ValueError(f"Unexpected header in {path}: {header}")
        for line_number, row in enumerate(reader, start=2):
            if len(row) != 2:
                raise ValueError(f"Malformed row {line_number} in {path}")
            raw_date = row[0].strip()
            raw_value = row[1].strip()
            if not raw_date or not raw_value:
                raise ValueError(f"Blank value at row {line_number} in {path}")
            parsed_date = _parse_month(raw_date)
            if parsed_date.isoformat() != raw_date:
                raise ValueError(
                    f"Date {raw_date!r} at row {line_number} in {path} is not canonical YYYY-MM-DD"
                )
            try:
                value = Decimal(raw_value)
            except InvalidOperation as exc:
                raise ValueError(
                    f"Invalid decimal {raw_value!r} at row {line_number} in {path}"
                ) from exc
            rows.append((raw_date, value))
    return tuple(rows)


def _load_provenance(data_dir: Path, csv_name: str) -> dict[str, Any]:
    provenance_path = data_dir / csv_name.replace(".csv", ".provenance.json")
    if not provenance_path.exists():
        raise ValueError(f"Missing provenance sidecar for {csv_name}: {provenance_path}")
    try:
        payload = json.loads(provenance_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid provenance sidecar for {csv_name}: {provenance_path}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"Invalid provenance object for {csv_name}: {provenance_path}")
    if payload.get("schema_version") != "3.0":
        raise ValueError(f"{csv_name} provenance schema_version must be '3.0'")
    return payload


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_provenance_series(
    data_dir: Path,
    provenance: dict[str, Any],
    rows: Sequence[tuple[str, Decimal]],
    *,
    csv_name: str,
) -> None:
    if provenance.get("artifact_sha256") != _sha256(data_dir / csv_name):
        raise ValueError(f"{csv_name} provenance artifact_sha256 does not match the CSV")
    if provenance.get("observation_count") != len(rows):
        raise ValueError(f"{csv_name} provenance observation_count does not match the CSV")
    expected_range = f"{rows[0][0]} to {rows[-1][0]}"
    if provenance.get("date_range") != expected_range:
        raise ValueError(f"{csv_name} provenance date_range does not match the CSV")


def manifest_to_dict(manifest: CohortManifest) -> dict[str, Any]:
    """Return the manifest in its JSON-compatible shape."""
    payload = asdict(manifest)
    for entry in payload["cohorts"]:
        if entry["cape_value"] is not None:
            entry["cape_value"] = float(entry["cape_value"])
    payload["cohorts"] = list(payload["cohorts"])
    return payload


def manifest_text(payload: dict[str, Any]) -> str:
    """Return the text that ``write_manifest`` writes."""
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _effective_manifest(
    data_dir: Path,
) -> tuple[CohortManifest, ern_loader.PreparedDatasetMetadata, dict[str, Any], dict[str, Any]]:
    """Check the inputs and build the manifest with the metadata that the file adds."""
    cape_rows = _load_series(data_dir / "cape_shiller.csv")
    market_rows = _load_series(data_dir / "spx_tr_real.csv")
    index_rows = _load_series(data_dir / "cpi.csv")

    cape_provenance = _load_provenance(data_dir, "cape_shiller.csv")
    market_provenance = _load_provenance(data_dir, "spx_tr_real.csv")
    index_provenance = _load_provenance(data_dir, "cpi.csv")

    for name, provenance, rows in (
        ("cape_shiller.csv", cape_provenance, cape_rows),
        ("spx_tr_real.csv", market_provenance, market_rows),
        ("cpi.csv", index_provenance, index_rows),
    ):
        _validate_provenance_series(data_dir, provenance, rows, csv_name=name)

    historical_cutoff = _parse_month(index_rows[-1][0])
    prepared = ern_loader.prepare_ern_dataset(
        data_dir,
        config=ern_loader.ProjectionConfig(historical_data_cutoff=historical_cutoff),
        required_through=_add_months(_parse_month(_LAST_COHORT), 60 * 12),
    )
    manifest = build_effective_manifest(
        dataset=prepared.dataset,
        metadata=prepared.metadata,
        cape_rows=cape_rows,
        cohort_start=_parse_month(_FIRST_COHORT),
        cohort_end=_parse_month(_LAST_COHORT),
        fee=_FEE,
        require_cape=True,
    )
    return manifest, prepared.metadata, market_provenance, cape_provenance


def build_manifest(data_dir: Path) -> CohortManifest:
    """Return the runtime effective manifest of the canonical inputs."""
    return _effective_manifest(data_dir)[0]


def _effective_manifest_payload(data_dir: Path) -> dict[str, Any]:
    """Build the runtime effective manifest and compatible top-level fields."""
    manifest, metadata, market_provenance, cape_provenance = _effective_manifest(data_dir)
    payload = manifest_to_dict(manifest)
    payload["cohort_range"] = {
        "first": _FIRST_COHORT,
        "last": _LAST_COHORT,
        "total": len(manifest.cohorts),
    }
    payload["snapshot_count"] = metadata.snapshot_count
    payload["market_artifact_sha256"] = cast(str, market_provenance["artifact_sha256"])
    payload["cape_artifact_sha256"] = cast(str, cape_provenance["artifact_sha256"])
    payload["horizon_note"] = (
        f"Runtime projection provides {metadata.snapshot_count} "
        f"snapshots ({_BASE_SNAPSHOT_DATE} to "
        f"{metadata.projection_end.isoformat()})."
    )
    payload["forward_projection"] = {
        "equity_annual_months_1_120": str(metadata.equity_annual),
        "equity_annual_months_121_plus": str(metadata.equity_annual_after),
        "bond_annual_months_1_120": str(metadata.bond_annual),
        "bond_annual_months_121_plus": str(metadata.bond_annual_after),
        "phase_months": metadata.phase_months,
        "historical_end": metadata.historical_data_cutoff.isoformat(),
        "projection_start": metadata.projection_start.isoformat(),
        "projection_end": metadata.projection_end.isoformat(),
        "monthly_formula": "(1 + annual_rate) ** (1 / 12) - 1",
    }
    return payload


def build_manifest_file(data_dir: Path) -> dict[str, Any]:
    """Load canonical formats and return the runtime effective manifest."""
    return _effective_manifest_payload(data_dir)


def write_manifest(manifest: dict[str, Any], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(manifest_text(manifest), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=_DEFAULT_DATA_DIR,
        help="Directory containing canonical ERN input CSVs",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Write the manifest here; omit to print it to stdout",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Allow replacing an existing --output file",
    )
    args = parser.parse_args(argv)

    manifest = build_manifest_file(args.data_dir)
    if args.output is None:
        print(json.dumps(manifest, indent=2, ensure_ascii=False))
        return 0

    if args.output.exists() and not args.force:
        parser.error(f"{args.output} already exists; pass --force to replace it deliberately")
    write_manifest(manifest, args.output)
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
