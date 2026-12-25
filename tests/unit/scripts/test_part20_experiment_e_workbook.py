"""Tests for the on-demand Experiment E Excel verification workbook."""

from __future__ import annotations

import hashlib
import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from openpyxl import load_workbook  # type: ignore[import-untyped]

from fbf.core.execution.pipeline.simulation import MonthlyResult
from fbf.core.research.part20_experiment_e import (
    ExperimentECase,
    _withdrawal_source_totals,
    execute_experiment_e,
)
from tools.ern import (
    build_part20_experiment_e_workbook as builder,
    extract_part52_solver_spec as timing_tool,
    extract_workbook_returns as swr_tool,
    validate_part20_experiment_e_workbook as validator,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_PRIMARY_SOURCE_PATH = (
    _REPO_ROOT / "tests" / "fixtures" / "ern" / "part20_experiment_e_primary_source.json"
)
_CASE_KEYS = {
    "E_BB_GP": ExperimentECase(sequence="bear_bull", strategy="glidepath_070_090"),
    "E_BB_STATIC": ExperimentECase(sequence="bear_bull", strategy="static_080"),
    "E_BR_GP": ExperimentECase(sequence="bull_bear", strategy="glidepath_070_090"),
    "E_BR_STATIC": ExperimentECase(sequence="bull_bear", strategy="static_080"),
}
_ORDERING_COLUMNS = {
    "ProRata": 4,
    "StockFirst": 5,
    "BondFirst": 6,
    "RebalanceFirst": 7,
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_data(path: Path) -> Any:
    return load_workbook(path, data_only=True)


def _load_formulas(path: Path) -> Any:
    return load_workbook(path, data_only=False)


def _recalc_copy(source: Path, destination_dir: Path) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    output = destination_dir / source.name
    builder.recalc_with_libreoffice(source, output)
    return output


def _numeric_range(
    ws: Any, min_row: int, max_row: int, min_col: int, max_col: int
) -> tuple[float, ...]:
    values: list[float] = []
    for row in ws.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            value = cell.value
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise AssertionError(
                    f"Expected numeric value at {ws.title}!{cell.coordinate}, got {value!r}"
                )
            values.append(float(value))
    return tuple(values)


def _calculation_snapshot(wb: Any) -> dict[str, tuple[float, ...]]:
    sim = wb["Simulation"]
    wd = wb["Withdrawals"]
    comparison = wb["Comparison"]
    alternatives = wb["Alternatives"]
    return {
        "simulation": _numeric_range(sim, 5, 44, 5, 25),
        "withdrawals_rows": _numeric_range(wd, 5, 44, 3, 25),
        "withdrawals_summary": _numeric_range(wd, 48, 51, 4, 14),
        "comparison_calculated_raw": _numeric_range(comparison, 5, 22, 10, 10),
        "alternatives_candidates": _numeric_range(alternatives, 5, 8, 6, 16)
        + _numeric_range(alternatives, 12, 19, 5, 14),
    }


def _portfolio_value(monthly_result: MonthlyResult) -> Decimal:
    return sum(
        (
            holding.units * monthly_result.market_snapshot.index_levels[holding.asset_class]
            for holding in monthly_result.portfolio.holdings
        ),
        Decimal("0"),
    )


def _python_reference_values() -> dict[tuple[str, str], Decimal]:
    executed = execute_experiment_e()
    values: dict[tuple[str, str], Decimal] = {}
    for case_id, case in _CASE_KEYS.items():
        result = executed.get_result(case)
        trajectory = executed.cases[case]
        totals = _withdrawal_source_totals(trajectory, result)
        values[(case_id, "portfolio_y2")] = _portfolio_value(result.checkpoints[23])
        values[(case_id, "portfolio_y10")] = _portfolio_value(result.checkpoints[119])
        values[(case_id, "total_withdrawals")] = totals.total_withdrawals
        values[(case_id, "withdrawal_source_stock")] = totals.stock_share_percent
        values[(case_id, "withdrawal_source_bond")] = totals.bond_share_percent
    return values


@pytest.fixture(scope="module")
def generated_paths(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    directory = tmp_path_factory.mktemp("experiment-e-workbook")
    workbook_path = directory / "Experiment-E-Reproduction.xlsx"
    manifest_path = directory / "manifest.json"
    builder.build(workbook_path, manifest_path)
    return workbook_path, manifest_path


@pytest.fixture(scope="module")
def baseline_validation(generated_paths: tuple[Path, Path]) -> dict[str, Any]:
    return validator.validate_workbook(*generated_paths)


@pytest.fixture(scope="module")
def cached_workbook(generated_paths: tuple[Path, Path]) -> Any:
    return _load_data(generated_paths[0])


@pytest.fixture(scope="module")
def python_values() -> dict[tuple[str, str], Decimal]:
    return _python_reference_values()


def test_manifest_provenance_and_hashes(
    baseline_validation: dict[str, Any],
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
    assert artifact["formula_cell_counts"] == baseline_validation["prompt_formula_counts"]

    article = manifest["sources"]["article"]
    assert article["sha256"] == _sha256(_PRIMARY_SOURCE_PATH)
    assert article["path"] == "tests/fixtures/ern/part20_experiment_e_primary_source.json"

    workbooks = manifest["sources"]["workbooks"]
    swr = workbooks["SWR_Toolbox_v2.0.xlsx"]
    timing = workbooks["Timing-Leverage-Calc.xlsx"]
    assert swr["sha256"] == swr_tool.AUTHORIZED_SWR_WORKBOOK_SHA256
    assert timing["sha256"] == timing_tool.EXPECTED_WORKBOOK_SHA256
    assert swr["original_modified"] is False
    assert timing["original_modified"] is False
    assert "conceptual foundation" in swr["role"].lower()
    assert "not an experiment e foundation" in timing["role"].lower()

    shared = manifest["shared_source_dependencies"]
    assert "independent calculation engines" in shared["description"]
    assert "not independent evidence" in shared["description"]
    assert manifest["generator"]["tool"] == "tools/ern/build_part20_experiment_e_workbook.py"
    assert manifest["validator"]["tool"] == "tools/ern/validate_part20_experiment_e_workbook.py"


def test_generated_workbook_validates_all_anchors(
    baseline_validation: dict[str, Any],
) -> None:
    assert baseline_validation["passed"] is True
    assert baseline_validation["errors"] == []
    comparison = baseline_validation["comparison"]
    assert comparison["reproduced"] == 18
    assert comparison["within_half_quantum"] == 18
    assert comparison["max_quantized_residual"] <= 1e-8
    assert comparison["max_usd_residual"] <= 0.5
    assert comparison["max_percent_residual_pp"] <= 0.05
    reconciliations = baseline_validation["reconciliations"]
    assert reconciliations["max_simulation_reconciliation"] <= 1e-6
    assert reconciliations["max_withdrawals_reconciliation"] <= 1e-6
    assert reconciliations["max_withdrawals_post_balance_check"] <= 1e-8
    assert reconciliations["max_withdrawals_weight_check"] <= 1e-8
    assert reconciliations["min_gross_ordering_spread_pp"] > 1.0
    candidate_matches = baseline_validation["alternatives"]["candidate_matches"]
    assert candidate_matches[0]["total_matched"] == 8
    assert all(candidate["total_matched"] == 0 for candidate in candidate_matches[1:])


def test_source_sheet_matches_primary_source_fixture(cached_workbook: Any) -> None:
    raw: dict[str, Any] = json.loads(_PRIMARY_SOURCE_PATH.read_text(encoding="utf-8"))
    ws = cached_workbook["Source"]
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
    formula_wb = _load_formulas(generated_paths[0])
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


def test_comparison_values_match_python_research_adapter(
    cached_workbook: Any,
    python_values: dict[tuple[str, str], Decimal],
) -> None:
    ws = cached_workbook["Comparison"]
    compared = 0
    for row in range(5, 23):
        case_id = str(ws.cell(row=row, column=2).value)
        metric = str(ws.cell(row=row, column=5).value)
        workbook_value = float(ws.cell(row=row, column=10).value)
        python_value = float(python_values[(case_id, metric)])
        assert math.isclose(
            workbook_value, python_value, rel_tol=0.0, abs_tol=1e-6
        ), f"{case_id}/{metric}: workbook={workbook_value}, python={python_value}"
        assert ws.cell(row=row, column=17).value == "REPRODUCED"
        compared += 1
    assert compared == 18


def test_published_anchor_mutation_does_not_change_calculated_outputs(
    tmp_path: Path,
    cached_workbook: Any,
    generated_paths: tuple[Path, Path],
) -> None:
    baseline = _calculation_snapshot(cached_workbook)
    formula_wb = _load_formulas(generated_paths[0])
    source = formula_wb["Source"]
    for row in range(5, 23):
        source.cell(row=row, column=7, value=1234567)
    formula_wb.calculation.fullCalcOnLoad = True
    mutated_path = tmp_path / "mutated-source.xlsx"
    formula_wb.save(mutated_path)
    recalculated = _load_data(_recalc_copy(mutated_path, tmp_path / "recalc"))
    mutated = _calculation_snapshot(recalculated)
    for key, baseline_values in baseline.items():
        for old, new in zip(baseline_values, mutated[key], strict=True):
            assert math.isclose(old, new, rel_tol=0.0, abs_tol=1e-9), key
    comparison = recalculated["Comparison"]
    classifications = [comparison.cell(row=row, column=17).value for row in range(5, 23)]
    assert classifications.count("DIFFERS") == 18
    assert classifications.count("REPRODUCED") == 0


def test_input_sensitivity_updates_dependent_formulas(
    tmp_path: Path,
    cached_workbook: Any,
    generated_paths: tuple[Path, Path],
) -> None:
    baseline_comparison = cached_workbook["Comparison"]
    baseline_total_withdrawals = float(cached_workbook["Withdrawals"]["D48"].value)

    withdrawal_wb = _load_formulas(generated_paths[0])
    withdrawal_wb["Parameters"]["B6"] = 40000
    withdrawal_wb.calculation.fullCalcOnLoad = True
    withdrawal_path = tmp_path / "withdrawal-sensitivity.xlsx"
    withdrawal_wb.save(withdrawal_path)
    withdrawal_result = _load_data(_recalc_copy(withdrawal_path, tmp_path / "recalc-withdrawal"))
    withdrawal_comparison = withdrawal_result["Comparison"]
    for row in range(48, 52):
        new_total = float(withdrawal_result["Withdrawals"].cell(row=row, column=4).value)
        assert new_total > baseline_total_withdrawals
    for row in range(11, 15):
        assert withdrawal_comparison.cell(row=row, column=17).value == "DIFFERS"
    assert withdrawal_result["Withdrawals"]["D48"].value != baseline_total_withdrawals

    return_wb = _load_formulas(generated_paths[0])
    return_wb["Returns"]["B5"] = -0.20
    return_wb.calculation.fullCalcOnLoad = True
    return_path = tmp_path / "return-sensitivity.xlsx"
    return_wb.save(return_path)
    return_result = _load_data(_recalc_copy(return_path, tmp_path / "recalc-return"))
    return_comparison = return_result["Comparison"]
    assert return_comparison["J5"].value != baseline_comparison["J5"].value
    assert return_comparison["Q5"].value == "DIFFERS"
    assert math.isclose(
        float(return_result["Withdrawals"]["D48"].value),
        baseline_total_withdrawals,
        rel_tol=0.0,
        abs_tol=1e-9,
    )
    assert return_result["Comparison"]["Q11"].value == "REPRODUCED"


def test_ordering_selector_changes_gross_sales_but_not_net_funding(
    tmp_path: Path,
    cached_workbook: Any,
    generated_paths: tuple[Path, Path],
) -> None:
    baseline_wd = cached_workbook["Withdrawals"]
    baseline_net = [
        (
            float(baseline_wd.cell(row=row, column=8).value),
            float(baseline_wd.cell(row=row, column=9).value),
        )
        for row in range(48, 52)
    ]
    gross_by_ordering: dict[str, list[float]] = {}
    for ordering in builder._WITHDRAWAL_ORDERINGS:
        formula_wb = _load_formulas(generated_paths[0])
        formula_wb["Parameters"]["B20"] = ordering
        formula_wb.calculation.fullCalcOnLoad = True
        path = tmp_path / f"ordering-{ordering}.xlsx"
        formula_wb.save(path)
        result = _load_data(_recalc_copy(path, tmp_path / f"recalc-{ordering}"))
        comparison = result["Comparison"]
        assert [comparison.cell(row=row, column=17).value for row in range(5, 23)] == [
            "REPRODUCED"
        ] * 18
        wd = result["Withdrawals"]
        net = [
            (
                float(wd.cell(row=row, column=8).value),
                float(wd.cell(row=row, column=9).value),
            )
            for row in range(48, 52)
        ]
        for old, new in zip(baseline_net, net, strict=True):
            assert math.isclose(old[0], new[0], rel_tol=0.0, abs_tol=1e-9)
            assert math.isclose(old[1], new[1], rel_tol=0.0, abs_tol=1e-9)

        ordering_col = _ORDERING_COLUMNS[ordering]
        gross: list[float] = []
        for offset in range(4):
            summary_row = 48 + offset
            ordering_row = 98 + offset
            selected_gross = float(wd.cell(row=summary_row, column=13).value)
            expected_gross = float(wd.cell(row=ordering_row, column=ordering_col).value)
            assert math.isclose(selected_gross, expected_gross, rel_tol=0.0, abs_tol=1e-9)
            assert math.isclose(
                selected_gross + float(wd.cell(row=summary_row, column=14).value),
                100.0,
                rel_tol=0.0,
                abs_tol=1e-9,
            )
            gross.append(selected_gross)
        gross_by_ordering[ordering] = gross
        max_check = max(
            abs(float(wd.cell(row=row, column=col).value))
            for row in range(5, 45)
            for col in (26, 27, 29)
        )
        assert max_check <= 1e-8

    assert gross_by_ordering["StockFirst"] == pytest.approx([100.0] * 4, abs=1e-9)
    assert gross_by_ordering["BondFirst"] == pytest.approx([0.0] * 4, abs=1e-9)
    first_case_values = [
        gross_by_ordering[ordering][0] for ordering in builder._WITHDRAWAL_ORDERINGS
    ]
    assert max(first_case_values) - min(first_case_values) > 20.0


def test_builder_regenerates_equivalent_workbook(
    tmp_path: Path,
    cached_workbook: Any,
    generated_paths: tuple[Path, Path],
) -> None:
    output = tmp_path / "regenerated.xlsx"
    manifest_path = tmp_path / "regenerated-manifest.json"
    manifest = builder.build(output, manifest_path)
    assert output.exists()
    assert manifest["artifact"]["workbook_sha256"] == _sha256(output)
    baseline_manifest: dict[str, Any] = json.loads(
        generated_paths[1].read_text(encoding="utf-8")
    )
    assert (
        manifest["artifact"]["formula_cell_counts"]
        == baseline_manifest["artifact"]["formula_cell_counts"]
    )
    regenerated = _load_data(output)
    comparison = regenerated["Comparison"]
    baseline_comparison = cached_workbook["Comparison"]
    assert [comparison.cell(row=row, column=17).value for row in range(5, 23)] == [
        "REPRODUCED"
    ] * 18
    for row in range(5, 23):
        assert math.isclose(
            float(comparison.cell(row=row, column=10).value),
            float(baseline_comparison.cell(row=row, column=10).value),
            rel_tol=0.0,
            abs_tol=1e-6,
        )
