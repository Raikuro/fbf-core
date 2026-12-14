"""Focused tests for the Part 52 workbook specification extractor."""

from __future__ import annotations

import os
import shutil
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
    assert part52._validate_existing(spec, trajectory) is True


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
