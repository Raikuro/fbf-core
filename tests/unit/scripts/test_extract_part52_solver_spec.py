"""Focused tests for the Part 52 workbook specification extractor."""

from __future__ import annotations

import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from tools.ern import extract_part52_solver_spec as part52


def test_renamed_workbook_validates_by_content(tmp_path: Path) -> None:
    raw_workbook = os.environ.get("ERN_TIMING_WORKBOOK")
    if not raw_workbook:
        pytest.skip("ERN_TIMING_WORKBOOK is not set; workbook validation skipped")
    workbook = Path(raw_workbook)
    if not workbook.exists():
        pytest.skip(f"ERN_TIMING_WORKBOOK does not exist: {workbook}")

    renamed = tmp_path / "renamed-Timing-Leverage-Calc.xlsx"
    shutil.copyfile(workbook, renamed)

    spec, trajectory = part52._extract(renamed)
    workbook_spec = cast(dict[str, object], spec["workbook"])
    assert workbook_spec["source_file"] == "Timing-Leverage-Calc.xlsx"
    assert workbook_spec["sha256"] == part52.EXPECTED_WORKBOOK_SHA256
    model_semantics = cast(dict[str, object], spec["model_semantics"])
    b25 = cast(dict[str, object], model_semantics["b25"])
    assert b25["label"] == "1=SPX, 2=SPX-TR, 3=SPX-TR-Real, 4=PortfOnTrack"
    models = cast(dict[str, dict[str, object]], b25["models"])
    assert {key: model["name"] for key, model in models.items()} == {
        "1": "SPX",
        "2": "SPX-TR",
        "3": "SPX-TR-Real",
        "4": "PortfOnTrack",
    }
    assert part52._validate_existing(spec, trajectory) is True


def test_model_names_are_derived_from_c25_label() -> None:
    changed = part52._model_names_from_label(
        "1=Nominal, 2=Nominal-TR, 3=Nominal-TR-Real, 4=Portfolio"
    )
    assert changed == {
        "1": "Nominal",
        "2": "Nominal-TR",
        "3": "Nominal-TR-Real",
        "4": "Portfolio",
    }
    assert changed["1"] != "SPX"

    with pytest.raises(ValueError, match="missing keys: 4"):
        part52._model_names_from_label("1=SPX, 2=SPX-TR, 3=SPX-TR-Real")


def test_changed_c25_label_propagates_to_model_semantics() -> None:
    label = "1=Nominal, 2=Nominal-TR, 3=Nominal-TR-Real, 4=Portfolio"
    calc_cells = {
        "B25": part52._Cell(
            raw_value="3",
            value=Decimal("3"),
            formula=None,
            formula_type=None,
            shared_index=None,
        ),
        "C25": part52._Cell(
            raw_value="62",
            value=Decimal("62"),
            formula=None,
            formula_type=None,
            shared_index=None,
            string_value=label,
        ),
    }

    semantics = part52._b25_model_semantics(calc_cells)
    assert semantics["label"] == label
    models = cast(dict[str, dict[str, object]], semantics["models"])
    assert {key: model["name"] for key, model in models.items()} == {
        "1": "Nominal",
        "2": "Nominal-TR",
        "3": "Nominal-TR-Real",
        "4": "Portfolio",
    }


def test_altered_workbook_is_rejected_by_content_integrity(tmp_path: Path) -> None:
    raw_workbook = os.environ.get("ERN_TIMING_WORKBOOK")
    if not raw_workbook:
        pytest.skip("ERN_TIMING_WORKBOOK is not set; workbook validation skipped")
    workbook = Path(raw_workbook)
    if not workbook.exists():
        pytest.skip(f"ERN_TIMING_WORKBOOK does not exist: {workbook}")

    altered = tmp_path / "altered-Timing-Leverage-Calc.xlsx"
    altered.write_bytes(workbook.read_bytes() + b"\x00")

    altered_sha256 = part52._sha256(altered)
    assert altered_sha256 != part52.EXPECTED_WORKBOOK_SHA256
    with pytest.raises(ValueError, match="does not match the authorized value") as excinfo:
        part52._extract(altered)
    assert altered_sha256 in str(excinfo.value)
    assert part52.EXPECTED_WORKBOOK_SHA256 in str(excinfo.value)
