"""Canonical loader consistency invariants.

These tests exercise canonical-loader-specific validation of damaged source files.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

import pytest

from fbf.core.datasets import ern
from fbf.core.datasets.ern import (
    InflationProjectionPolicy,
    PreparedErnDataset,
    ProjectionConfig,
    prepare_ern_dataset,
)
from fbf.core.domain.model.market_snapshot import MarketSnapshot

_END_DATE = date(1871, 6, 1)
_EXTENDED_END_DATE = date(1871, 7, 1)
_DEFAULT_EQUITY = (
    ("1871-02-01", Decimal("0.01")),
    ("1871-03-01", Decimal("0.02")),
    ("1871-04-01", Decimal("-0.01")),
)
_DEFAULT_BOND = (
    ("1871-02-01", Decimal("0.005")),
    ("1871-03-01", Decimal("0.006")),
    ("1871-04-01", Decimal("0.004")),
)
_DEFAULT_CPI = (
    ("1871-02-01", Decimal("100.1")),
    ("1871-03-01", Decimal("100.2")),
    ("1871-04-01", Decimal("100.3")),
)


def _write_csv(path: Path, rows: tuple[tuple[str, Decimal], ...]) -> None:
    lines = ["date,value", *(f"{raw_date},{value}" for raw_date, value in rows)]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _make_data_dir(
    tmp_path: Path,
    *,
    equity: tuple[tuple[str, Decimal], ...] = _DEFAULT_EQUITY,
    bond: tuple[tuple[str, Decimal], ...] = _DEFAULT_BOND,
    cpi: tuple[tuple[str, Decimal], ...] = _DEFAULT_CPI,
) -> Path:
    data_dir = tmp_path / "ern"
    data_dir.mkdir()
    _write_csv(data_dir / "spx_tr_real.csv", equity)
    _write_csv(data_dir / "bond_10y_tr_real.csv", bond)
    _write_csv(data_dir / "cpi.csv", cpi)
    return data_dir


def _prepare(
    data_dir: Path, *, end_date: date = _END_DATE
) -> PreparedErnDataset:
    return prepare_ern_dataset(
        data_dir,
        config=ProjectionConfig(end_date=end_date),
    )


def _asset_ids(snapshot: MarketSnapshot) -> set[str]:
    return {asset.id for asset in snapshot.index_levels}


def test_valid_synthetic_canonical_dataset_passes(tmp_path: Path) -> None:
    prepared = _prepare(_make_data_dir(tmp_path))

    assert prepared.dataset.end_date == _END_DATE
    assert prepared.metadata.projection_end == _END_DATE
    assert prepared.metadata.snapshot_count == len(prepared.dataset) == 6
    assert prepared.metadata.historical_snapshot_count == 4
    assert prepared.metadata.projected_snapshot_count == 2
    assert all(_asset_ids(snapshot) == {"equity", "bond"} for snapshot in prepared.dataset)


def test_missing_first_historical_return_date_is_rejected(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, equity=_DEFAULT_EQUITY[1:])

    with pytest.raises(ValueError, match="return coverage must start at 1871-02-01"):
        _prepare(data_dir)


def test_discontinuous_historical_return_dates_are_rejected(tmp_path: Path) -> None:
    equity = tuple(
        row for row in _DEFAULT_EQUITY if row[0] != "1871-03-01"
    )
    data_dir = _make_data_dir(tmp_path, equity=equity)

    with pytest.raises(ValueError, match="return coverage must be contiguous monthly"):
        _prepare(data_dir)


def test_duplicate_historical_return_dates_are_rejected(tmp_path: Path) -> None:
    equity = (
        _DEFAULT_EQUITY[0],
        _DEFAULT_EQUITY[1],
        _DEFAULT_EQUITY[1],
        _DEFAULT_EQUITY[2],
    )
    data_dir = _make_data_dir(tmp_path, equity=equity)

    with pytest.raises(ValueError, match="return dates must be strictly increasing"):
        _prepare(data_dir)


def test_unsorted_historical_return_dates_are_rejected(tmp_path: Path) -> None:
    equity = (
        _DEFAULT_EQUITY[1],
        _DEFAULT_EQUITY[0],
        _DEFAULT_EQUITY[2],
    )
    data_dir = _make_data_dir(tmp_path, equity=equity)

    with pytest.raises(ValueError, match="return dates must be strictly increasing"):
        _prepare(data_dir)


def test_missing_cpi_for_historical_return_month_is_rejected(tmp_path: Path) -> None:
    cpi = tuple(row for row in _DEFAULT_CPI if row[0] != "1871-03-01")
    data_dir = _make_data_dir(tmp_path, cpi=cpi)

    with pytest.raises(
        ValueError,
        match="Canonical historical snapshot 1871-03-01 has no CPI observation",
    ):
        _prepare(data_dir)


def test_synthetic_base_snapshot_cpi_exception_is_accepted(tmp_path: Path) -> None:
    prepared = _prepare(_make_data_dir(tmp_path))

    base = prepared.dataset.snapshots[0]
    assert base.date == date(1871, 1, 31)
    assert base.inflation_cumulative == Decimal(0)


def test_ath_tie_is_accepted(tmp_path: Path) -> None:
    equity = (
        ("1871-02-01", Decimal("0.01")),
        ("1871-03-01", Decimal("0.02")),
        ("1871-04-01", Decimal(0)),
    )
    prepared = _prepare(_make_data_dir(tmp_path, equity=equity))
    snapshots = {snapshot.date: snapshot for snapshot in prepared.dataset}

    march = snapshots[date(1871, 3, 1)]
    april = snapshots[date(1871, 4, 1)]
    assert april.running_ath == march.running_ath
    equity_level = next(v for a, v in april.index_levels.items() if a.id == "equity")
    assert equity_level == april.running_ath


def test_non_month_start_projection_end_is_rejected(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path)

    with pytest.raises(ValueError, match=r"projection.end_date must be the first day"):
        prepare_ern_dataset(
            data_dir,
            config=ProjectionConfig(end_date=date(1871, 6, 15)),
        )


def test_non_month_start_required_through_is_rejected(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path)

    with pytest.raises(ValueError, match="required_through must be the first day"):
        prepare_ern_dataset(data_dir, required_through=date(1871, 6, 15))


def test_malformed_csv_header_is_rejected(tmp_path: Path) -> None:
    csv_path = tmp_path / "malformed.csv"
    csv_path.write_text("unexpected,header\n1871-02-01,0.01\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Unexpected header"):
        ern._load_csv(csv_path)


def test_empty_csv_is_rejected(tmp_path: Path) -> None:
    csv_path = tmp_path / "empty.csv"
    csv_path.write_text("", encoding="utf-8")

    with pytest.raises(ValueError, match="is empty"):
        ern._load_csv(csv_path)


def test_malformed_header_is_rejected_under_optimized_python(tmp_path: Path) -> None:
    csv_path = tmp_path / "malformed.csv"
    csv_path.write_text("unexpected,header\n1871-02-01,0.01\n", encoding="utf-8")
    script = (
        "import sys\n"
        "from pathlib import Path\n"
        "from fbf.core.datasets.ern import _load_csv\n"
        "try:\n"
        "    _load_csv(Path(sys.argv[1]))\n"
        "except ValueError as exc:\n"
        "    print(str(exc))\n"
        "else:\n"
        "    raise SystemExit('header validation did not raise')\n"
    )
    repo_root = Path(__file__).resolve().parents[3]
    env = os.environ.copy()
    python_path = os.pathsep.join(
        (str(repo_root / "src"), env.get("PYTHONPATH", ""))
    )
    env["PYTHONPATH"] = python_path.rstrip(os.pathsep)

    result = subprocess.run(
        [sys.executable, "-O", "-c", script, str(csv_path)],
        capture_output=True,
        text=True,
        cwd=repo_root,
        env=env,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "Unexpected header" in result.stdout


def test_duplicate_cpi_dates_are_rejected(tmp_path: Path) -> None:
    cpi = (
        _DEFAULT_CPI[0],
        _DEFAULT_CPI[1],
        _DEFAULT_CPI[1],
    )
    data_dir = _make_data_dir(tmp_path, cpi=cpi)

    with pytest.raises(
        ValueError, match="Canonical CPI level dates must be strictly increasing"
    ):
        _prepare(data_dir)


def test_unsorted_cpi_dates_are_rejected(tmp_path: Path) -> None:
    cpi = (
        _DEFAULT_CPI[1],
        _DEFAULT_CPI[0],
        _DEFAULT_CPI[2],
    )
    data_dir = _make_data_dir(tmp_path, cpi=cpi)

    with pytest.raises(
        ValueError, match="Canonical CPI level dates must be strictly increasing"
    ):
        _prepare(data_dir)


def test_default_cutoff_uses_earliest_validated_series_maximum(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, cpi=_DEFAULT_CPI[:2])

    prepared = _prepare(data_dir)

    assert prepared.metadata.historical_data_cutoff == date(1871, 3, 1)
    assert prepared.metadata.projection_start == date(1871, 4, 1)


def test_historical_cumulative_inflation_is_the_cpi_level(
    tmp_path: Path,
) -> None:
    prepared = _prepare(_make_data_dir(tmp_path))
    snapshots = {snapshot.date: snapshot for snapshot in prepared.dataset}
    cpi_by_date = {
        date.fromisoformat(raw_date): value for raw_date, value in _DEFAULT_CPI
    }

    for snapshot_date, cpi_value in cpi_by_date.items():
        snapshot = snapshots[snapshot_date]
        assert snapshot.inflation_cumulative == cpi_value


def test_zero_inflation_projection_keeps_cumulative_cpi_flat(tmp_path: Path) -> None:
    prepared = _prepare(_make_data_dir(tmp_path))
    snapshots = {snapshot.date: snapshot for snapshot in prepared.dataset}

    may = snapshots[date(1871, 5, 1)]
    june = snapshots[date(1871, 6, 1)]

    assert may.inflation_cumulative == Decimal("100.3")
    assert june.inflation_cumulative == Decimal("100.3")


def test_constant_inflation_projection_compounds_from_last_historical_cpi(
    tmp_path: Path,
) -> None:
    data_dir = _make_data_dir(tmp_path)
    prepared = prepare_ern_dataset(
        data_dir,
        config=ProjectionConfig(
            end_date=_END_DATE,
            inflation=InflationProjectionPolicy(
                mode="constant", annual_rate=Decimal("0.06")
            ),
        ),
    )
    with localcontext() as ctx:
        ctx.prec = 50
        monthly = (
            Decimal("1.06") ** (Decimal(1) / Decimal(12)) - Decimal(1)
        )
    first_cumulative = Decimal("100.3") * (Decimal(1) + monthly)
    second_cumulative = first_cumulative * (Decimal(1) + monthly)

    snapshots = {snapshot.date: snapshot for snapshot in prepared.dataset}
    may = snapshots[date(1871, 5, 1)]
    june = snapshots[date(1871, 6, 1)]

    assert may.inflation_cumulative == first_cumulative
    assert june.inflation_cumulative == second_cumulative
