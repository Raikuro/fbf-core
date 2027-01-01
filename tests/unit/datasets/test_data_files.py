"""Studies that bring their own data files: parsing, replacement, and identity."""

from __future__ import annotations

import hashlib
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fbf.core import check_data_file
from fbf.core.datasets.ern import (
    DataFiles,
    PreparedErnDataset,
    ProjectionConfig,
    deflate_again,
    prepare_ern_dataset,
)
from fbf.core.domain import Currency, Money
from fbf.core.study import StudyConfiguration, StudyDefinition
from fbf.core.study.builder import (
    build_study_plan,
    load_study_inputs,
    study_provenance,
)
from fbf.core.study.interest_rates import load_ffr_rates

_EQUITY = (
    ("1871-02-01", Decimal("0.01")),
    ("1871-03-01", Decimal("0.02")),
    ("1871-04-01", Decimal("-0.01")),
)
_BOND = (
    ("1871-02-01", Decimal("0.005")),
    ("1871-03-01", Decimal("0.006")),
    ("1871-04-01", Decimal("0.004")),
)
_CPI = (
    ("1871-01-01", Decimal(100)),
    ("1871-02-01", Decimal(101)),
    ("1871-03-01", Decimal(102)),
    ("1871-04-01", Decimal(103)),
)
_END = ProjectionConfig(end_date=date(1871, 6, 1))


def _csv(rows: tuple[tuple[str, Decimal], ...], header: str = "date,value") -> bytes:
    return ("\n".join([header, *(f"{day},{value}" for day, value in rows)]) + "\n").encode()


def _data_dir(tmp_path: Path) -> Path:
    data_dir = tmp_path / "ern"
    data_dir.mkdir()
    (data_dir / "spx_tr_real.csv").write_bytes(_csv(_EQUITY))
    (data_dir / "bond_10y_tr_real.csv").write_bytes(_csv(_BOND))
    (data_dir / "cpi.csv").write_bytes(_csv(_CPI))
    (data_dir / "cape_shiller.csv").write_bytes(
        _csv(
            (
                ("1871-02-01", Decimal(20)),
                ("1871-03-01", Decimal(21)),
                ("1871-04-01", Decimal(22)),
            )
        )
    )
    (data_dir / "ffr.csv").write_bytes(
        _csv(
            (
                ("1871-01-01", Decimal("0.05")),
                ("1871-02-01", Decimal("0.05")),
                ("1871-03-01", Decimal("0.04")),
            )
        )
    )
    return data_dir


def _prepare(data_dir: Path, files: dict[str, bytes] | None = None) -> PreparedErnDataset:
    return prepare_ern_dataset(data_dir, config=_END, files=files)


def _mapping(hashes: dict[str, str] | None = None) -> dict[str, object]:
    dataset: dict[str, object] = {
        "historical_data_cutoff": "1871-04-01",
        "projection": {"end_date": "1873-01-01"},
    }
    if hashes is not None:
        dataset["files"] = hashes
    return {
        "metadata": {"name": "Files", "description": "", "version": "v1"},
        "dataset": dataset,
        "allocation_policy": {
            "type": "ConstantAllocationPolicy",
            "equity_allocation": [0.5],
        },
        "withdrawal_policy": {
            "type": "FixedRealWithdrawalPolicy",
            "withdrawal_rate": [0.04],
        },
        "cohorts": {
            "horizon_years": [1],
            "start_date": "1871-02-01",
            "end_date": "1871-02-01",
        },
    }


def _config(hashes: dict[str, str] | None = None) -> StudyConfiguration:
    return StudyConfiguration.from_mapping(_mapping(hashes))


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_check_data_file_accepts_canonical_csv_and_skips_empty_values() -> None:
    check_data_file(
        b"date,value\n1871-02-01,0.01\n1871-03-01,\n1871-04-01,0.02\n"
    )
    check_data_file(b"DD-MM-YYYY,value\n01-02-1871,0.01\n")


@pytest.mark.parametrize(
    "content",
    [
        b"\xff",
        b"",
        b"wrong,header\n1871-02-01,0.01\n",
        b"date,value\n",
        b"date,value\n1871-02-01,0.01,extra\n",
        b"date,value\nnot-a-date,0.01\n",
        b"date,value\n1871-02-01,NaN\n",
        b"date,value\n1871-03-01,0.01\n1871-02-01,0.02\n",
        b"date,value\n1871-02-01,0.01\n1871-02-01,0.02\n",
        b"date,value\n1871-02-01,not-a-number\n",
        b"date,value\n18710201,0.01\n",
        b"date,value\n1871-02-15,0.01\n",
        b"date,value\n1871-02-01,1e999999\n",
        b"date,value\n1871-02-01," + b"1" * 200_000 + b"\n",
    ],
)
def test_check_data_file_rejects_damaged_content(content: bytes) -> None:
    with pytest.raises(ValueError):
        check_data_file(content)


def test_data_files_validates_hashes_and_requires_one() -> None:
    files = DataFiles(equity="a" * 64, cpi="b" * 64)
    assert files.as_dict() == {"equity": "a" * 64, "cpi": "b" * 64}

    with pytest.raises(
        ValueError,
        match=r"dataset\.files\.equity must be the SHA-256 of a file",
    ):
        DataFiles(equity="A" * 64)
    with pytest.raises(ValueError, match=r"dataset\.files"):
        DataFiles()


def test_preparing_without_files_keeps_the_source_hashes(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    prepared = _prepare(data_dir)
    hashes = dict(prepared.metadata.source_sha256)
    assert hashes == {
        name: _digest((data_dir / name).read_bytes())
        for name in (
            "spx_tr_real.csv",
            "bond_10y_tr_real.csv",
            "cpi.csv",
            "cape_shiller.csv",
            "ffr.csv",
        )
    }


def test_each_series_can_be_replaced_and_changes_its_metadata(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    baseline = _prepare(data_dir)
    replacements: dict[str, bytes] = {
        "equity": _csv(
            (
                ("1871-02-01", Decimal("0.02")),
                ("1871-03-01", Decimal("0.02")),
                ("1871-04-01", Decimal("-0.01")),
            )
        ),
        "bonds": _csv(
            (
                ("1871-02-01", Decimal("0.005")),
                ("1871-03-01", Decimal("0.02")),
                ("1871-04-01", Decimal("0.004")),
            )
        ),
        "cpi": _csv(
            (
                ("1871-01-01", Decimal(100)),
                ("1871-02-01", Decimal(102)),
                ("1871-03-01", Decimal(104)),
                ("1871-04-01", Decimal(106)),
            )
        ),
        "cape": _csv(
            (
                ("1871-02-01", Decimal(25)),
                ("1871-03-01", Decimal(26)),
                ("1871-04-01", Decimal(27)),
            )
        ),
        "ffr": _csv(
            (
                ("1871-01-01", Decimal("0.02")),
                ("1871-02-01", Decimal("0.02")),
                ("1871-03-01", Decimal("0.02")),
            )
        ),
    }
    canonical = {
        "equity": "spx_tr_real.csv",
        "bonds": "bond_10y_tr_real.csv",
        "cpi": "cpi.csv",
        "cape": "cape_shiller.csv",
        "ffr": "ffr.csv",
    }
    for name, content in replacements.items():
        prepared = _prepare(data_dir, {name: content})
        hashes = dict(prepared.metadata.source_sha256)
        assert hashes[canonical[name]] == _digest(content)
        assert prepared.metadata.snapshot_count > 0
        if name in {"equity", "bonds"}:
            assert prepared.dataset != baseline.dataset
        elif name == "cpi":
            assert prepared.dataset != baseline.dataset
            assert ("cpi.csv (current)", _digest((data_dir / "cpi.csv").read_bytes())) in (
                prepared.metadata.source_sha256
            )
        elif name == "cape":
            assert prepared.dataset != baseline.dataset
        else:
            assert prepared.dataset == baseline.dataset
            assert load_ffr_rates(str(data_dir), content)[0] == (
                date(1871, 1, 1),
                Decimal("0.02"),
            )


def test_deflate_again_uses_the_ratio_and_keeps_equal_ratios_exactly() -> None:
    old = (("1871-01-01", Decimal(100)), ("1871-02-01", Decimal(110)))
    new = (("1871-01-01", Decimal(100)), ("1871-02-01", Decimal(121)))
    returns = (("1871-02-01", Decimal("0.21")),)
    assert deflate_again(returns, old, new) == [
        ("1871-02-01", Decimal("0.1"))
    ]

    same_ratio_old = (
        ("1871-01-01", Decimal(100)),
        ("1871-02-01", Decimal(110)),
    )
    same_ratio_new = (
        ("1871-01-01", Decimal(200)),
        ("1871-02-01", Decimal(220)),
    )
    exact = Decimal("0.123456789012345678901234567890")
    result = deflate_again((("1871-02-01", exact),), same_ratio_old, same_ratio_new)
    assert result == [("1871-02-01", exact)]
    assert result[0][1] is exact

    after = deflate_again(
        (
            ("1871-02-01", Decimal("0.21")),
            ("1871-03-01", Decimal("0.02")),
        ),
        old,
        new,
    )
    assert after == [("1871-02-01", Decimal("0.1"))]
    # The new CPI requires the previous month too.
    missing_previous = (
        ("1871-02-01", Decimal(100)),
        ("1871-03-01", Decimal(101)),
    )
    with pytest.raises(ValueError, match="1871-02-01"):
        deflate_again((("1871-02-01", Decimal("0.01")),), old, missing_previous)


def test_only_cpi_replaces_the_deflated_returns(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    new_cpi_rows = (
        ("1871-01-01", Decimal(100)),
        ("1871-02-01", Decimal(102)),
        ("1871-03-01", Decimal(104)),
        ("1871-04-01", Decimal(106)),
    )
    new_cpi = _csv(new_cpi_rows)
    only_cpi = _prepare(data_dir, {"cpi": new_cpi})

    expected_equity = deflate_again(_EQUITY, _CPI, new_cpi_rows)
    expected_bonds = deflate_again(_BOND, _CPI, new_cpi_rows)
    explicit = _prepare(
        data_dir,
        {
            "cpi": new_cpi,
            "equity": _csv(tuple(expected_equity)),
            "bonds": _csv(tuple(expected_bonds)),
        },
    )
    assert only_cpi.dataset == explicit.dataset

    same_cpi = _prepare(data_dir, {"cpi": _csv(_CPI)})
    baseline = _prepare(data_dir)
    assert same_cpi.dataset == baseline.dataset
    assert dict(same_cpi.metadata.source_sha256)["cpi.csv (current)"] == _digest(
        (data_dir / "cpi.csv").read_bytes()
    )


def test_given_equity_is_used_and_bonds_are_still_deflated(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    new_cpi_rows = (
        ("1871-01-01", Decimal(100)),
        ("1871-02-01", Decimal(102)),
        ("1871-03-01", Decimal(104)),
        ("1871-04-01", Decimal(106)),
    )
    new_cpi = _csv(new_cpi_rows)
    custom_equity = (
        ("1871-02-01", Decimal("0.05")),
        ("1871-03-01", Decimal("-0.03")),
        ("1871-04-01", Decimal("0.04")),
    )
    expected_bonds = deflate_again(_BOND, _CPI, new_cpi_rows)
    mixed = _prepare(
        data_dir,
        {"cpi": new_cpi, "equity": _csv(custom_equity)},
    )
    explicit = _prepare(
        data_dir,
        {
            "cpi": new_cpi,
            "equity": _csv(custom_equity),
            "bonds": _csv(tuple(expected_bonds)),
        },
    )
    assert mixed.dataset == explicit.dataset


@pytest.mark.parametrize("name", ["equity", "bonds", "cpi"])
@pytest.mark.parametrize("cutoff", [None, date(1871, 3, 1)])
def test_a_series_that_ends_before_the_others_sets_the_cutoff(
    tmp_path: Path, name: str, cutoff: date | None
) -> None:
    data_dir = _data_dir(tmp_path)
    shorter = {"equity": _EQUITY, "bonds": _BOND, "cpi": _CPI}[name][:-1]
    config = ProjectionConfig(historical_data_cutoff=cutoff, end_date=date(1871, 6, 1))
    at_march = ProjectionConfig(
        historical_data_cutoff=date(1871, 3, 1), end_date=date(1871, 6, 1)
    )

    given = prepare_ern_dataset(data_dir, config=config, files={name: _csv(shorter)})

    assert given.metadata.historical_data_cutoff == date(1871, 3, 1)
    assert given.dataset == prepare_ern_dataset(data_dir, config=at_march).dataset


def test_a_gap_of_the_cpi_matters_only_up_to_the_cutoff(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    gap = _csv((*_CPI[:3], ("1871-06-01", Decimal(105))))
    config = ProjectionConfig(
        historical_data_cutoff=date(1871, 3, 1), end_date=date(1871, 6, 1)
    )
    prepare_ern_dataset(data_dir, config=config, files={"cpi": gap})

    with pytest.raises(ValueError, match=r"dataset\.files\.cpi: .*1871-04-01"):
        prepare_ern_dataset(data_dir, config=_END, files={"cpi": gap})


def test_the_cpi_must_have_the_first_month(tmp_path: Path) -> None:
    files = {"cpi": _csv(_CPI[1:]), "equity": _csv(_EQUITY), "bonds": _csv(_BOND)}
    with pytest.raises(ValueError, match=r"dataset\.files\.cpi: .*1871-01-01"):
        _prepare(_data_dir(tmp_path), files)


def test_damaged_given_content_names_the_setting_not_a_path(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    with pytest.raises(ValueError, match=r"dataset\.files\.cpi: .*Unexpected header"):
        _prepare(data_dir, {"cpi": b"date,other\n1871-02-01,100\n"})
    with pytest.raises(ValueError, match=r"dataset\.files\.equity: .*greater than -1"):
        _prepare(
            data_dir,
            {
                "equity": _csv(
                    (
                        ("1871-02-01", Decimal(-1)),
                        ("1871-03-01", Decimal("0.02")),
                        ("1871-04-01", Decimal("0.01")),
                    )
                )
            },
        )
    with pytest.raises(ValueError, match=r"dataset\.files\.cpi: .*above 0"):
        _prepare(
            data_dir,
            {
                "cpi": _csv(
                    (
                        ("1871-01-01", Decimal(100)),
                        ("1871-02-01", Decimal(0)),
                        ("1871-03-01", Decimal(102)),
                    )
                )
            },
        )
    with pytest.raises(ValueError, match="unknown keys"):
        _prepare(data_dir, {"unknown": b"date,value\n"})


def test_the_engine_resolves_files_by_hash_and_ignores_extra_files(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    content = _csv(_EQUITY)
    digest = _digest(content)
    config = _config({"equity": digest})

    inputs = load_study_inputs(config, str(data_dir), files={digest: content, "b" * 64: b"x"})
    assert len(inputs.dataset) > 0

    with pytest.raises(
        ValueError,
        match=rf"dataset\.files\.equity: the file {digest} is not available",
    ):
        load_study_inputs(config, str(data_dir), files={"b" * 64: b"x"})

    with pytest.raises(
        ValueError,
        match=rf"dataset\.files\.equity: the file {digest} does not have its SHA-256",
    ):
        load_study_inputs(config, str(data_dir), files={digest: b"other"})

    baseline = _prepare(data_dir)
    with pytest.raises(ValueError, match="cannot be combined"):
        build_study_plan(
            config,
            str(data_dir),
            Money(Decimal(1000000), Currency.EUR),
            dataset=baseline.dataset,
            files={digest: content},
        )


def test_study_definition_build_and_provenance_take_files(tmp_path: Path) -> None:
    data_dir = _data_dir(tmp_path)
    content = _csv(_EQUITY)
    digest = _digest(content)
    definition = StudyDefinition(
        _config({"equity": digest}),
        Money(Decimal(1000000), Currency.EUR),
    )
    built = definition.build(str(data_dir), files={digest: content})

    assert built.provenance is not None
    assert built.dataset_metadata is not None
    assert dict(built.dataset_metadata.source_sha256)["spx_tr_real.csv"] == digest
    assert built.provenance.data_hash == study_provenance(
        definition, built.dataset_metadata
    ).data_hash

    other = _digest(_csv(_BOND))
    assert (
        _config({"equity": digest}).data_files
        != _config({"equity": other}).data_files
    )
    assert (
        study_provenance(definition, built.dataset_metadata).data_hash
        != study_provenance(
            StudyDefinition(
                _config({"equity": other}),
                Money(Decimal(1000000), Currency.EUR),
            ),
            _prepare(data_dir, {"equity": _csv(_BOND)}).metadata,
        ).data_hash
    )


def test_load_ffr_rates_accepts_given_content(tmp_path: Path) -> None:
    content = _csv(
        (
            ("2020-01-01", Decimal("0.02")),
            ("2020-02-01", Decimal("0.03")),
        )
    )
    rates = load_ffr_rates(str(tmp_path), content)
    assert rates == (
        (date(2020, 1, 1), Decimal("0.02")),
        (date(2020, 2, 1), Decimal("0.03")),
    )
    with pytest.raises(ValueError, match=r"dataset\.files\.ffr"):
        load_ffr_rates(str(tmp_path), b"wrong,header\n2020-01-01,0.02\n")
    with pytest.raises(ValueError, match=r"dataset\.files\.ffr: .*no observations"):
        load_ffr_rates(str(tmp_path), b"date,value\n")
