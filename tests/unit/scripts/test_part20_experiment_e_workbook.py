"""Structural tests for the on-demand Experiment E Excel verification workbook.

These tests never calculate the workbook. The 18 published anchors are verified
by ``tests/unit/research/test_part20_experiment_e.py``.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook  # type: ignore[import-untyped]

from tools.ern import (
    build_part20_experiment_e_workbook as builder,
    extract_workbook_returns as swr_tool,
    validate_part20_experiment_e_workbook as validator,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PRIMARY_SOURCE_PATH = (
    _REPO_ROOT / "tests" / "fixtures" / "ern" / "part20_experiment_e_primary_source.json"
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _timing_workbook_sha256() -> str:
    provenance = json.loads(
        (_REPO_ROOT / "tests/fixtures/ern/part52_solver_workbook_1965_10.provenance.json")
        .read_text(encoding="utf-8")
    )
    return str(provenance["source_sha256"])


@pytest.fixture(scope="module")
def generated_paths(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    directory = tmp_path_factory.mktemp("experiment-e-workbook")
    workbook_path = directory / "Experiment-E-Reproduction.xlsx"
    manifest_path = directory / "manifest.json"
    builder.build(workbook_path, manifest_path)
    return workbook_path, manifest_path


def test_manifest_provenance_and_hashes(
    generated_paths: tuple[Path, Path],
) -> None:
    workbook_path, manifest_path = generated_paths
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 1
    artifact = manifest["artifact"]
    assert artifact["workbook"] == workbook_path.name
    assert artifact["workbook_sha256"] == _sha256(workbook_path)
    assert artifact["workbook_bytes"] == workbook_path.stat().st_size
    assert artifact["sheets"] == list(validator._SHEET_NAMES)
    assert artifact["formula_cell_counts"] == (
        validator.validate_workbook(*generated_paths)["prompt_formula_counts"]
    )

    article = manifest["sources"]["article"]
    assert article["sha256"] == _sha256(_PRIMARY_SOURCE_PATH)
    assert article["path"] == "tests/fixtures/ern/part20_experiment_e_primary_source.json"

    workbooks = manifest["sources"]["workbooks"]
    swr = workbooks["SWR_Toolbox_v2.0.xlsx"]
    timing = workbooks["Timing-Leverage-Calc.xlsx"]
    assert swr["sha256"] == swr_tool.AUTHORIZED_SWR_WORKBOOK_SHA256
    assert timing["sha256"] == _timing_workbook_sha256()
    assert swr["original_modified"] is False
    assert timing["original_modified"] is False
    assert "conceptual foundation" in swr["role"].lower()
    assert "not an experiment e foundation" in timing["role"].lower()

    shared = manifest["shared_source_dependencies"]
    assert "independent calculation engines" in shared["description"]
    assert "not independent evidence" in shared["description"]
    assert manifest["generator"]["tool"] == "tools/ern/build_part20_experiment_e_workbook.py"
    assert manifest["validator"]["tool"] == "tools/ern/validate_part20_experiment_e_workbook.py"


def test_generated_workbook_passes_structural_validation(
    generated_paths: tuple[Path, Path],
) -> None:
    result = validator.validate_workbook(*generated_paths)
    assert result["errors"] == []
    assert result["passed"] is True
    assert result["values_checked"] is False


def test_validator_rejects_a_copy_without_calculated_values(
    generated_paths: tuple[Path, Path],
) -> None:
    result = validator.validate_workbook(*generated_paths, recalculated_path=generated_paths[0])
    assert result["passed"] is False
    assert result["values_checked"] is False
    assert "without calculated values" in result["errors"][0]


def test_source_sheet_matches_primary_source_fixture(generated_paths: tuple[Path, Path]) -> None:
    raw: dict[str, Any] = json.loads(_PRIMARY_SOURCE_PATH.read_text(encoding="utf-8"))
    ws = load_workbook(generated_paths[0])["Source"]
    assert ws.max_row >= 22
    for index, raw_anchor in enumerate(raw["anchors"]):
        row = 5 + index
        published = Decimal(str(raw_anchor["published"]))
        source = raw_anchor["source"]
        assert ws.cell(row=row, column=1).value == f"E{index + 1:02d}"
        assert Decimal(str(ws.cell(row=row, column=7).value)).quantize(Decimal("1e-9")) == published
        assert ws.cell(row=row, column=8).value == source["printed"]
        assert ws.cell(row=row, column=9).value == raw_anchor["unit"]
        assert ws.cell(row=row, column=12).value == source["table"]
        assert ws.cell(row=row, column=13).value == source["panel"]
        assert ws.cell(row=row, column=14).value == source["row"]
        assert ws.cell(row=row, column=15).value == source["column"]


def test_calculation_sheets_have_live_formulas_and_no_anchor_literals(
    generated_paths: tuple[Path, Path],
) -> None:
    formula_wb = load_workbook(generated_paths[0])
    errors: list[str] = []
    counts = validator._check_formulas(formula_wb, errors)
    assert errors == []
    assert counts["Simulation"] == 840
    assert counts["Withdrawals"] == 1676
    assert counts["Comparison"] == 334
    assert counts["Alternatives"] == 208

    raw: dict[str, Any] = json.loads(_PRIMARY_SOURCE_PATH.read_text(encoding="utf-8"))
    published_values = {float(Decimal(str(anchor["published"]))) for anchor in raw["anchors"]}
    for sheet_name in ("Simulation", "Withdrawals", "Comparison", "Alternatives"):
        ws = formula_wb[sheet_name]
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool):
                    assert float(cell.value) not in published_values, (
                        f"Calculation sheet {sheet_name}!{cell.coordinate} contains a "
                        f"published anchor literal {cell.value!r}"
                    )
