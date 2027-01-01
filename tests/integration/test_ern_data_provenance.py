"""Pin ERN CSV artifacts and verify their provenance sidecars."""

from __future__ import annotations

import csv
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest

from fbf.core.datasets.ern import load_cape_rows, prepare_ern_dataset
from tests.support.ern.cohort_manifest import build_effective_manifest
from tools.ern.compare_published_tables import load_series, month_index, month_label

_ROOT = Path(__file__).resolve().parents[2]
_DATA = _ROOT / "data" / "inputs" / "ern"
_ARTICLES = _ROOT / "data" / "inputs" / "articles"
_FIXTURES = _ROOT / "tests" / "fixtures" / "ern"

# Their provenance is described in another file: ``ffr.provenance.json`` for FEDFUNDS, and
# ``part52_author_scenarios.json`` or ``DATASETS.md`` for the rest.
_WITHOUT_SIDECAR = {
    "extraction/FEDFUNDS.csv",
    "part52_author_1929_08_monthly.csv",
    "part52_author_1965_10_monthly.csv",
    "part52_author_1965_10_trajectory.csv",
    "swr_grid_oracle.csv",
}

# Folder, SHA-256, observation count, and first and last value of the first column.
_ARTIFACTS: dict[str, tuple[Path, str, int, str, str]] = {
    "bond_10y_tr_real.csv": (
        _DATA,
        "253d7633e51cbbe5bcb2a4dc30514c9bc0acdbcd6be80f4dfa6d17efa9f52f45",
        1865,
        "1871-02-01",
        "2026-06-01",
    ),
    "cape_shiller.csv": (
        _DATA,
        "8b486b95f4ec332923c71a8abef306b89d5d0eddc2dd1755541c66fddd9d8c59",
        1866,
        "1871-01-01",
        "2026-06-01",
    ),
    "cpi.csv": (
        _DATA,
        "6ee118c2c3d3101304fa72cc386228aea02fe43efd71bcba5b79ebc4a11d5c47",
        1866,
        "1871-01-01",
        "2026-06-01",
    ),
    "extraction/FEDFUNDS.csv": (
        _DATA,
        "4c3a0f601abf9db0a8298f9e972ae6627876c4232cda79b0bc43d3230aa0450d",
        866,
        "1954-07-01",
        "2026-08-01",
    ),
    "extraction/bm10.csv": (
        _DATA,
        "1abbfa14b87564a1eaf43b1ab39dfe89dfe970c555240b4bf8c2727cef8c7a98",
        1866,
        "1871-01-01",
        "2026-06-01",
    ),
    "extraction/spx_tr.csv": (
        _DATA,
        "f0b3650e47f1c420fff9a1bcbfa5c027884ef6bb5a529c473f5ce9a71d8c20bb",
        1866,
        "1871-01-01",
        "2026-06-01",
    ),
    "ffr.csv": (
        _DATA,
        "98591457d5d03867bd81992d43b57a6cabc4ce967f3ec9324676216abbf2f5f1",
        1868,
        "1871-01-01",
        "2026-08-01",
    ),
    "spx_tr_real.csv": (
        _DATA,
        "b3e9054e2744f2db773476058fa7d94d2dbc075a573328bbe8ae55bfe158d04e",
        1865,
        "1871-02-01",
        "2026-06-01",
    ),
    "part52_author_1929_08.csv": (
        _FIXTURES,
        "31b79bb8f5d796888986e5f58c1ba36afde33c3b5586ec52d7b9e3f3fe4729a3",
        361,
        "1929-08-01",
        "1959-08-01",
    ),
    "part52_author_1929_08_monthly.csv": (
        _FIXTURES,
        "90e3fcf91dc050917be65d66c2f67adbb8a707a556c9aff61c602aab139f5b30",
        361,
        "0",
        "360",
    ),
    "part52_author_1965_10.csv": (
        _FIXTURES,
        "5cc4b8da24a85c510c136589b943da529554064c8e4fe28214843ad95db3e272",
        361,
        "1965-10-01",
        "1995-10-01",
    ),
    "part52_author_1965_10_monthly.csv": (
        _FIXTURES,
        "ce605e05706f7052a60fb38ffdf24ffe1897f63838855c25c23361c54ff2399f",
        361,
        "0",
        "360",
    ),
    "part52_author_1965_10_trajectory.csv": (
        _FIXTURES,
        "87011dab13c8392b934f8616b0dca55829c66cf1e21d717269c0c82d1840fbcc",
        361,
        "1965-10-01",
        "1995-10-01",
    ),
    "reference_returns.csv": (
        _FIXTURES,
        "30e175de7f9b6dce52c91cace47a8acefdfdbaf1ad7e13715dd15716424e6855",
        1865,
        "1871-02-01",
        "2026-06-01",
    ),
    "swr_grid_oracle.csv": (
        _FIXTURES,
        "c48e2c5ce82b7f46e47bb454f8d3eb67517d7ed329be5e9b9464953770afb7be",
        20,
        "1.0",
        "0.0",
    ),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def _dates(rows: list[dict[str, str]]) -> tuple[str, str]:
    key = (
        "date"
        if "date" in rows[0]
        else "observation_date"
        if "observation_date" in rows[0]
        else next(iter(rows[0]))
    )
    first, last = rows[0][key], rows[-1][key]
    if key == "DD-MM-YYYY":

        def iso(raw: str) -> str:
            day, month, year = raw.split("-")
            return f"{year}-{month}-{day}"

        return iso(first), iso(last)
    return first, last


def test_csv_artifacts_are_pinned_and_sidecars_match() -> None:
    for name, (directory, digest, count, first, last) in _ARTIFACTS.items():
        path = directory / name
        rows = _rows(path)
        assert _sha256(path) == digest, name
        assert len(rows) == count, name
        assert _dates(rows) == (first, last), name
        sidecar = path.with_suffix(".provenance.json")
        assert sidecar.exists() == (name not in _WITHOUT_SIDECAR), name
        if sidecar.exists():
            provenance = cast(dict[str, Any], json.loads(sidecar.read_text(encoding="utf-8")))
            assert provenance["schema_version"] == "3.0", name
            assert provenance["artifact_sha256"] == _sha256(path), name
            assert provenance["observation_count"] == len(rows), name
            assert provenance["date_range"] == f"{first} to {last}", name


@pytest.mark.parametrize("cutoff", ["2016-09", "2017-07", "2020-12"])
def test_the_data_of_an_article_is_what_its_provenance_says(cutoff: str) -> None:
    """The author's returns of 2022, deflated again with the CPI of the date of the article."""
    directory = _ARTICLES / cutoff
    cpi = load_series(directory / "cpi.csv")
    for series, source, column in (
        ("equity", "spx_tr_real.csv", "equity"),
        ("bonds", "bond_10y_tr_real.csv", "bond"),
        ("cpi", "", ""),
    ):
        path = directory / f"{series}.csv"
        provenance = json.loads(path.with_suffix(".provenance.json").read_text(encoding="utf-8"))
        rows = _rows(path)
        assert provenance["artifact_sha256"] == _sha256(path)
        assert provenance["observation_count"] == len(rows)
        first = "1871-01-01" if series == "cpi" else "1871-02-01"
        assert _dates(rows) == (first, f"{cutoff}-01")
        if series == "cpi":
            continue
        old_values = {k: float(v) for k, v in provenance.get("old_cpi_values", {}).items()}
        old = load_series(_DATA / "cpi.csv") | old_values
        returns = load_series(_DATA / source) | load_series(
            _FIXTURES / "author_returns_2022.csv", column
        )
        for month, value in load_series(path).items():
            before = month_label(month_index(month) - 1)
            inflation = (old[month] / old[before]) / (cpi[month] / cpi[before])
            assert value == pytest.approx((1 + returns[month]) * inflation - 1, abs=1e-11), month


def test_cape_samples_are_preserved() -> None:
    rows = _rows(_DATA / "cape_shiller.csv")
    assert rows[0] == {"date": "1871-01-01", "value": "11.09725"}
    assert rows[6] == {"date": "1871-07-01", "value": "12.28616144"}
    assert rows[-1] == {"date": "2026-06-01", "value": "40.62325499"}
    assert next(row for row in rows if row["date"] == "1881-01-01")["value"] == "18.48021972"


def test_ffr_segments_are_contiguous_and_pinned() -> None:
    path = _DATA / "ffr.csv"
    provenance = json.loads(path.with_suffix(".provenance.json").read_text(encoding="utf-8"))
    rows = _rows(path)
    historical_count = provenance["historical"]["observation_count"]
    assert provenance["schema_version"] == "3.0"
    assert rows[historical_count - 1]["DD-MM-YYYY"] == "01-12-2021"
    assert rows[historical_count]["DD-MM-YYYY"] == "01-01-2022"
    assert provenance["historical"]["date_range"] == "1871-01-01 to 2021-12-01"

    extension = provenance["extension"]
    raw_path = _DATA / "extraction" / "FEDFUNDS.csv"
    raw_rows = _rows(raw_path)
    assert _ROOT / extension["source_file"] == raw_path
    assert extension["source_series_id"] == "FEDFUNDS"
    assert extension["source_url"] == "https://fred.stlouisfed.org/series/FEDFUNDS"
    assert extension["source_sha256"] == _sha256(raw_path)
    assert extension["source_observation_count"] == len(raw_rows)
    assert extension["source_date_range"] == (
        f"{raw_rows[0]['observation_date']} to {raw_rows[-1]['observation_date']}"
    )
    assert extension["source_revision_status"]
    assert historical_count + extension["observation_count"] == len(rows)


def test_part3_effective_metadata_retains_all_source_fingerprints() -> None:
    prepared = prepare_ern_dataset(_DATA)
    fingerprints = dict(prepared.metadata.source_sha256)
    expected = {"spx_tr_real.csv", "bond_10y_tr_real.csv", "cpi.csv", "cape_shiller.csv", "ffr.csv"}
    assert set(fingerprints) == expected
    for source_name in expected:
        assert fingerprints[source_name] == _sha256(_DATA / source_name)
    manifest = build_effective_manifest(
        dataset=prepared.dataset,
        metadata=prepared.metadata,
        cape_rows=load_cape_rows(_DATA),
        cohort_start=date(1871, 2, 1),
        cohort_end=date(2015, 12, 1),
        require_cape=True,
    )
    source_metadata = manifest.statistics["source_metadata"]
    assert source_metadata["source_sha256"] == fingerprints
    assert source_metadata["historical_data_cutoff"] == "2026-06-01"
    assert source_metadata["projection_end"] == "2075-12-01"
    assert "legacy_mode" not in source_metadata
