"""Reproduction checks for recovered Part 52 workbook evidence.

These tests consume deterministic fixtures extracted from
``Timing-Leverage-Calc.xlsx``. They verify the recovered 1929/1965 case-study
trajectories and cached scenario summaries with the independent formula
evaluator. Scenario checks reproduce recorded formula outcomes at recorded
WR/Borrow% inputs; they do not claim Solver optimization reproduction or
Frontline GRG iteration replay.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from tests.support.ern import (
    part52_workbook_evidence as evidence,
    part52_workbook_formula as formula,
)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "ern"
_SPEC_PATH = _FIXTURE_DIR / "part52_solver_workbook_spec.json"
_CASE_STUDY_COLUMNS = (
    "t",
    "portfolio",
    "loan_0_5_over_ffr",
    "loan_1_25_over_ffr",
    "loan_2_75_over_ffr",
    "loan_1_5_real",
    "ltv_0_5_over_ffr",
    "ltv_1_25_over_ffr",
    "ltv_2_75_over_ffr",
    "ltv_1_5_real",
)
_CASH_TOLERANCE = Decimal("1e-6")
_LTV_TOLERANCE = Decimal("1e-9")
_EXPECTED_SCENARIO_FORMULA_ROWS = {
    "10",
    "12",
    "13",
    "14",
    "15",
    "16",
    "17",
    "18",
    "26",
    "27",
    "29",
}
_EXPECTED_SCENARIO_EVIDENCE_ONLY_ROWS: set[str] = set()
_EXPECTED_RATE_TOLERANCE = Decimal("1e-12")
_EXPECTED_STORE_RESULT_BLOCKS = (
    ("store_results_1929_batch", "1929-08", ("U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC")),
    (
        "store_results_1965_batch",
        "1965-10",
        ("AE", "AF", "AG", "AH", "AI", "AJ", "AK", "AL", "AM"),
    ),
    (
        "store_results_1965_loan_sensitivity",
        "1965-10",
        ("AT", "AU", "AV", "AW"),
    ),
    (
        "store_results_1929_loan_sensitivity",
        "1929-08",
        ("AY", "AZ", "BA", "BB"),
    ),
)
_EXPECTED_STORE_RESULT_COLUMNS = tuple(
    column for _block_id, _cohort, columns in _EXPECTED_STORE_RESULT_BLOCKS for column in columns
)
_EXPECTED_STORE_RESULT_FULLY_REPRODUCED = {"U", "V"}
_EXPECTED_BLANK_ROW_27_SCENARIOS = {
    "calc_1965_scenarios/Base Case",
    "calc_1965_scenarios/Base case (50% LTV)",
    "calc_1965_scenarios/Timing Leverage",
    "calc_1929_scenarios/Base Case",
    "calc_1929_scenarios/Base case (50% LTV)",
    "calc_1929_scenarios/Timing Leverage",
}
_CASE_STUDY_FORMULA_EXPECTATIONS = {
    "1965-10": {
        "total": 1444,
        "master_count": 26,
        "shared_master_count": 25,
        "shared_dependent_count": 1418,
        "normal_count": 1,
    },
    "1929-08": {
        "total": 1444,
        "master_count": 10,
        "shared_master_count": 9,
        "shared_dependent_count": 1434,
        "normal_count": 1,
    },
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    assert (
        abs(actual - expected) <= tolerance
    ), f"{label}: {actual} != {expected} (tolerance {tolerance})"


def _blocks_by_id(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    blocks = cast(list[dict[str, Any]], manifest["scenario_blocks"])
    return {str(block["id"]): block for block in blocks}


def test_evidence_manifest_records_workbook_and_recovered_blocks() -> None:
    manifest = evidence.load_evidence()
    assert manifest["schema_version"] == "1.0"
    workbook = cast(dict[str, Any], manifest["workbook"])
    assert workbook["sha256"] == (
        "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
    )
    assert workbook["sheet_names"] == [
        "Calc",
        "Chart-Main",
        "1929 Case Study",
        "1965 Case Study",
        "Return Data",
        "Disclaimers",
    ]

    cohorts = cast(dict[str, dict[str, Any]], manifest["cohorts"])
    assert cohorts["1965_10"]["date_range"] == "1965-10-01 to 1995-10-01"
    assert cohorts["1929_08"]["date_range"] == "1929-08-01 to 1959-08-01"
    assert cohorts["1929_08"]["return_data_first_row"] == 707
    assert cohorts["1929_08"]["return_data_last_row"] == 1067
    assert cohorts["1965_10"]["observation_count"] == 361
    assert cohorts["1929_08"]["observation_count"] == 361

    blocks = _blocks_by_id(manifest)
    assert list(blocks) == [
        "calc_1965_scenarios",
        "calc_1929_scenarios",
        "calc_1965_loan_alternatives",
    ]
    assert [scenario["name"] for scenario in blocks["calc_1965_scenarios"]["scenarios"]] == [
        "Base Case",
        "Base case (50% LTV)",
        "Timing Leverage",
        "Loan repay",
        "25% DD cutoff",
        "30% DD cutoff",
        "35% DD cutoff",
        "PortfOnTrack",
    ]
    assert [scenario["name"] for scenario in blocks["calc_1929_scenarios"]["scenarios"]] == [
        "Base Case",
        "Base case (50% LTV)",
        "Timing Leverage",
        "Loan repay",
        "25% DD cutoff",
        "30% DD cutoff",
        "35% DD cutoff",
        "PortfOnTrack",
    ]
    assert [
        scenario["name"] for scenario in blocks["calc_1965_loan_alternatives"]["scenarios"]
    ] == [
        'Loan through "Box Spread"',
        "IB Margin Loan",
        "HELOC",
    ]

    assert blocks["calc_1965_scenarios"]["label_column"] == "BD"
    assert blocks["calc_1965_scenarios"]["row_labels"]["10"] == "SWR w/ zero leverage"
    assert blocks["calc_1929_scenarios"]["label_column"] == "BO"
    assert blocks["calc_1929_scenarios"]["row_labels"]["10"] == "SWR w/ zero leverage"
    assert blocks["calc_1965_loan_alternatives"]["label_column"] == "CB"
    assert blocks["calc_1965_loan_alternatives"]["row_labels"]["10"] == "Zero-Leverage SWR"

    solver_evidence = cast(dict[str, Any], manifest["solver_evidence"])
    assert solver_evidence["additional_solver_targets"] == []
    active = cast(dict[str, Any], solver_evidence["active_target"])
    assert active["objective_cell"] == "B12"
    assert active["objective_expression"] == "B5*B11/12"
    assert active["decision_variables"] == ["B11", "B21"]
    assert active["unique_constraint_count"] == 6
    assert active["duplicate_constraint_indices"] == [4, 8]

    reproduction = cast(dict[str, Any], manifest["reproduction_evidence"])
    unsupported = {
        str(item["target"]) for item in cast(list[dict[str, Any]], reproduction["unsupported"])
    }
    assert unsupported == {
        "scenario_solver_optimization",
        "exact_frontline_grg_replay",
    }
    supported = cast(dict[str, Any], reproduction["supported"])
    scenario_text = str(supported["scenario_summary_formula_evaluation"])
    assert "baseline SWR (row 10)" in scenario_text
    assert "Excel RATE (row 18)" in scenario_text


def test_evidence_fixture_hashes_and_provenance_are_consistent() -> None:
    manifest = evidence.load_evidence()
    cohorts = cast(dict[str, dict[str, Any]], manifest["cohorts"])

    fixture_1929 = _FIXTURE_DIR / "part52_solver_workbook_1929_08.csv"
    provenance_1929 = _FIXTURE_DIR / "part52_solver_workbook_1929_08.provenance.json"
    provenance = json.loads(provenance_1929.read_text(encoding="utf-8"))
    assert cohorts["1929_08"]["input_fixture"]["sha256"] == _sha256(fixture_1929)
    assert provenance["artifact_sha256"] == _sha256(fixture_1929)
    assert provenance["source_rows"] == "707:1067"
    assert provenance["date_range"] == "1929-08-01 to 1959-08-01"
    assert provenance["source_sha256"] == manifest["workbook"]["sha256"]

    for cohort, path in (
        ("1965_10", _FIXTURE_DIR / "part52_solver_workbook_1965_10_case_study.csv"),
        ("1929_08", _FIXTURE_DIR / "part52_solver_workbook_1929_08_case_study.csv"),
    ):
        assert cohorts[cohort]["case_study_fixture"]["sha256"] == _sha256(path)

    extraction = cast(dict[str, Any], manifest["extraction"])
    spec_fixture = cast(dict[str, Any], extraction["spec_fixture"])
    assert spec_fixture["sha256"] == _sha256(_SPEC_PATH)

    spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
    assert "grg_replay" not in spec
    metadata = json.loads(
        (_FIXTURE_DIR / "part52_solver_grg_research_metadata.json").read_text(encoding="utf-8")
    )
    assert metadata["grg_replay"]["exact_frontline_replay"] is False


def test_scenario_label_columns_match_adjacent_workbook_labels() -> None:
    manifest = evidence.load_evidence()
    blocks = _blocks_by_id(manifest)
    assert blocks["calc_1965_scenarios"]["label_column"] == "BD"
    assert blocks["calc_1965_scenarios"]["row_labels"]["10"] == "SWR w/ zero leverage"
    assert blocks["calc_1929_scenarios"]["label_column"] == "BO"
    assert blocks["calc_1929_scenarios"]["row_labels"]["10"] == "SWR w/ zero leverage"
    assert blocks["calc_1965_loan_alternatives"]["label_column"] == "CB"
    assert blocks["calc_1965_loan_alternatives"]["row_labels"]["10"] == "Zero-Leverage SWR"


def test_case_study_formula_provenance_covers_all_formula_cells() -> None:
    manifest = evidence.load_evidence()
    sheets = {
        str(sheet["cohort"]): sheet
        for sheet in cast(list[dict[str, Any]], manifest["case_study_sheets"])
    }
    assert set(sheets) == set(_CASE_STUDY_FORMULA_EXPECTATIONS)
    for cohort, expected in _CASE_STUDY_FORMULA_EXPECTATIONS.items():
        provenance = cast(dict[str, Any], sheets[cohort]["formula_provenance"])
        assert provenance["total_formula_cell_count"] == expected["total"]
        assert provenance["formula_cell_ranges"] == [
            "G6:G366",
            "H6:H366",
            "I6:I366",
            "J6:J366",
        ]
        assert provenance["master_formula_definition_count"] == expected["master_count"]
        assert provenance["shared_formula_master_definition_count"] == expected[
            "shared_master_count"
        ]
        assert provenance["shared_formula_dependent_cell_count"] == expected[
            "shared_dependent_count"
        ]
        assert provenance["normal_formula_cell_count"] == expected["normal_count"]

        masters = cast(list[dict[str, Any]], provenance["master_formula_definitions"])
        assert len(masters) == expected["master_count"]
        normal = [master for master in masters if master["formula_type"] is None]
        shared = [master for master in masters if master["formula_type"] == "shared"]
        assert len(normal) == expected["normal_count"]
        assert normal[0]["cell"] == "G6"
        assert normal[0]["formula"] == "C6/$B6"
        assert normal[0]["shared_index"] is None
        assert normal[0]["declared_shared_range"] is None
        assert normal[0]["dependent_cell_count"] == 0
        assert normal[0]["dependent_cell_ranges"] == []
        assert len(shared) == expected["shared_master_count"]
        assert len({master["shared_index"] for master in shared}) == len(shared)
        assert all(
            master["shared_index"] is not None
            and master["declared_shared_range"] is not None
            and master["dependent_cell_count"] > 0
            and master["dependent_cell_ranges"]
            for master in shared
        )
        assert sum(
            int(master["dependent_cell_count"]) for master in shared
        ) == expected["shared_dependent_count"]
        assert "every data row 6..366" in str(provenance["note"])
        assert "not fabricated expanded formulas" in str(provenance["note"])


def test_scenario_formula_rows_reproduce_with_explicit_coverage() -> None:
    manifest = evidence.load_evidence()
    reproduction = cast(dict[str, Any], manifest["reproduction_evidence"])
    coverage = cast(dict[str, Any], reproduction["scenario_output_row_coverage"])
    assert coverage["recovered_scenario_count"] == 19
    assert set(cast(dict[str, Any], coverage["formula_reproduced_rows"])) == (
        _EXPECTED_SCENARIO_FORMULA_ROWS
    )
    assert set(cast(dict[str, Any], coverage["cached_evidence_only_rows"])) == (
        _EXPECTED_SCENARIO_EVIDENCE_ONLY_ROWS
    )
    assert set(evidence.SCENARIO_FORMULA_REPRODUCED_ROWS) == _EXPECTED_SCENARIO_FORMULA_ROWS
    assert set(evidence.SCENARIO_CACHED_EVIDENCE_ONLY_ROWS) == (
        _EXPECTED_SCENARIO_EVIDENCE_ONLY_ROWS
    )
    blank_by_scenario = cast(
        dict[str, list[str]], coverage["blank_or_inapplicable_rows_by_scenario"]
    )

    scenarios = evidence.load_scenarios(manifest)
    assert len(scenarios) == 19
    assert set(blank_by_scenario) == {
        f"{scenario.block_id}/{scenario.name}" for scenario in scenarios
    }
    for scenario in scenarios:
        label = f"{scenario.block_id}/{scenario.name}"
        evaluation = evidence.evaluate_scenario(scenario)
        outputs = evidence.scenario_output_values(evaluation)
        assert set(outputs) == _EXPECTED_SCENARIO_FORMULA_ROWS
        assert "10" in outputs
        assert "13" in outputs
        assert "18" in outputs
        expected_blank = (
            {"27"} if label in _EXPECTED_BLANK_ROW_27_SCENARIOS else set()
        )
        assert set(blank_by_scenario[label]) == expected_blank
        expected_present = _EXPECTED_SCENARIO_FORMULA_ROWS - expected_blank
        assert expected_present <= set(scenario.cells)
        assert expected_blank.isdisjoint(scenario.cells)
        for row in _EXPECTED_SCENARIO_EVIDENCE_ONLY_ROWS:
            assert row in scenario.cells
            assert scenario.cached_decimal(row) is not None
            assert row not in outputs
        for row in sorted(expected_present, key=int):
            if row in {"10", "18"}:
                tolerance = _EXPECTED_RATE_TOLERANCE
            elif row == "29":
                tolerance = _LTV_TOLERANCE
            else:
                tolerance = _CASH_TOLERANCE
            _assert_decimal_close(
                outputs[row],
                scenario.cached_decimal(row),
                tolerance,
                f"{label} row {row}",
            )


@pytest.mark.parametrize(
    ("cohort", "path"),
    (
        ("1965-10", evidence.CASE_STUDY_1965_PATH),
        ("1929-08", evidence.CASE_STUDY_1929_PATH),
    ),
)
def test_case_study_trajectories_reproduce_for_both_cohorts(
    cohort: str,
    path: Path,
) -> None:
    evaluated = evidence.evaluate_case_study_columns(cohort)
    rows = evidence.load_case_study_rows(path)
    assert len(rows) == 361

    for index, row in enumerate(rows):
        for column in _CASE_STUDY_COLUMNS:
            expected = Decimal(row[column])
            actual = evaluated[column][index]
            tolerance = _LTV_TOLERANCE if column.startswith("ltv_") else _CASH_TOLERANCE
            _assert_decimal_close(
                actual,
                expected,
                tolerance,
                f"{cohort} row {index} column {column}",
            )

    base_scenario = next(
        scenario
        for scenario in evidence.load_scenarios()
        if scenario.cohort == cohort and scenario.name == "Base Case"
    )
    _assert_decimal_close(
        evaluated["portfolio"][-1],
        base_scenario.cached_decimal("14"),
        _CASH_TOLERANCE,
        f"{cohort} base-case final portfolio",
    )
    _assert_decimal_close(
        evaluated["loan_0_5_over_ffr"][-1],
        base_scenario.cached_decimal("15"),
        _CASH_TOLERANCE,
        f"{cohort} base-case final debt",
    )


def test_historical_store_results_blocks_are_classified_cached_evidence() -> None:
    manifest = evidence.load_evidence()
    historical = cast(dict[str, Any], manifest["historical_cached_summaries"])
    assert historical["schema_version"] == "1.0"
    assert historical["sheet"] == "Calc"
    assert historical["title_cell"] == "U1"
    assert historical["title"] == "Store Results"
    assert historical["summary_rows"] == {
        "first_row": 2,
        "last_row": 29,
        "row_count": 28,
    }
    assert historical["scratch_rows"]["first_row"] == 30
    assert historical["scratch_rows"]["last_row"] == 38
    active_region = cast(dict[str, Any], historical["active_region"])
    assert active_region["first_row"] == 39
    assert active_region["last_row"] == 407
    assert active_region["trajectory_first_row"] == 40
    assert active_region["trajectory_last_row"] == 400
    assert active_region["formula_cell_count"] > 0
    for expected_range in ("O40:O399", "U40:U400", "AB40:AB400"):
        assert expected_range in active_region["formula_cell_ranges"]

    blocks = cast(list[dict[str, Any]], historical["blocks"])
    assert [
        (block["id"], block["cohort"], tuple(block["columns"])) for block in blocks
    ] == list(_EXPECTED_STORE_RESULT_BLOCKS)
    for block in blocks:
        assert block["sheet"] == "Calc"
        assert block["column_count"] == len(block["columns"])
        assert block["formula_cells"] == []
        assert block["row_range"] == {"first_row": 2, "last_row": 29, "row_count": 28}
        for column_entry in block["columns_evidence"]:
            assert column_entry["classification"]["kind"] == "historical_cached_summary"
            assert column_entry["classification"]["authority"] == "non_authoritative"
            assert column_entry["classification"]["unnamed"] is True
            assert column_entry["classification"]["solver_target"] is False
            assert column_entry["classification"]["promotion_status"] == "not_a_solver_target"
            assert set(column_entry["configuration"]) == set(
                historical["configuration_rows"]
            )

    summary = cast(dict[str, Any], historical["summary"])
    assert summary["block_count"] == 4
    assert summary["column_count"] == 26
    assert tuple(summary["columns"]) == _EXPECTED_STORE_RESULT_COLUMNS
    assert summary["distinct_column_count"] == 26
    assert summary["duplicate_columns"] == []
    assert summary["all_columns_distinct"] is True
    assert summary["named_scenario_column_count"] == 19
    assert summary["named_scenario_matches"] == []
    assert summary["exact_match_to_named_scenario_count"] == 0
    assert summary["unnamed"] is True
    classification = cast(dict[str, Any], historical["classification"])
    assert classification["kind"] == "historical_cached_summary"
    assert classification["authority"] == "non_authoritative"
    assert classification["solver_target"] is False

    reference_separation = cast(dict[str, Any], historical["reference_separation"])
    assert reference_separation["summary_rows_formula_cells"] == []
    assert reference_separation["summary_rows_formula_free"] is True
    assert reference_separation["formula_references_to_summary_cells"] == []
    assert reference_separation["no_formula_references_to_summary_cells"] is True
    assert reference_separation["defined_name_references_to_summary_cells"] == []
    assert reference_separation["no_defined_name_references_to_summary_cells"] is True
    assert reference_separation["chart_references_to_summary_cells"] == []
    assert reference_separation["no_chart_references_to_summary_cells"] is True
    charts = cast(list[dict[str, Any]], reference_separation["chart_references"])
    assert len(charts) == 7
    chart1 = next(chart for chart in charts if chart["chart"] == "xl/charts/chart1.xml")
    assert "Calc!$AB$39" in chart1["references"]
    assert "Calc!$AB$40:$AB$400" in chart1["references"]

    store_results = evidence.load_historical_store_results(manifest)
    assert len(store_results) == 26
    assert {item.column for item in store_results} == set(_EXPECTED_STORE_RESULT_COLUMNS)
    for item in store_results:
        assert item.classification["kind"] == "historical_cached_summary"
        assert item.classification["solver_target"] is False
        expected_month = "9" if item.cohort == "1929-08" else "11"
        expected_year = "1929" if item.cohort == "1929-08" else "1965"
        assert item.cells["2"]["cached_value"] == expected_month
        assert item.cells["3"]["cached_value"] == expected_year
        if item.block_id.endswith("loan_sensitivity"):
            assert "22" not in item.cells
            assert "24" not in item.cells
            assert item.cells["25"]["cached_value"] == "3"
            assert "27" not in item.cells
        else:
            assert "27" in item.cells


def test_recorded_active_baseline_swr_and_real_irr_reproduce() -> None:
    spec = formula.load_spec()
    active = cast(dict[str, Any], spec["recorded_active"])
    evaluation = formula.evaluate_part52_workbook(
        spec,
        formula.load_input_rows(),
        withdrawal_rate=Decimal(active["B11"]),
        borrow_pct=Decimal(active["B21"]),
    )
    outputs = evidence.scenario_output_values(evaluation, spec=spec)
    _assert_decimal_close(
        outputs["10"],
        Decimal(active["B10"]),
        _EXPECTED_RATE_TOLERANCE,
        "recorded active baseline SWR",
    )
    _assert_decimal_close(
        outputs["18"],
        Decimal(active["B18"]),
        _EXPECTED_RATE_TOLERANCE,
        "recorded active real IRR",
    )


def test_excel_rate_helper_handles_zero_rate_and_expands_bracket() -> None:
    assert (
        formula.excel_rate(
            1,
            Decimal("0"),
            Decimal("-100"),
            Decimal("100"),
            payment_at_start=False,
        )
        == Decimal("0")
    )
    rate = formula.excel_rate(
        1,
        Decimal("0"),
        Decimal("-100"),
        Decimal("200"),
        payment_at_start=False,
        guess=Decimal("0.01"),
    )
    _assert_decimal_close(rate, Decimal("1"), Decimal("1e-20"), "rate")


def test_historical_store_results_reproduction_status_is_observed() -> None:
    manifest = evidence.load_evidence()
    historical = cast(dict[str, Any], manifest["historical_cached_summaries"])
    reproduction_status = cast(dict[str, Any], historical["reproduction_status"])
    assert reproduction_status["tolerances"] == {
        "cash": "1e-6",
        "rate": "1e-12",
        "ltv": "1e-9",
    }
    fully_reproduced: set[str] = set()
    partially_reproduced: list[str] = []
    for item in evidence.load_historical_store_results(manifest):
        evaluation = evidence.evaluate_historical_store_result(item)
        outputs = evidence.scenario_output_values(evaluation)
        assert set(outputs) == _EXPECTED_SCENARIO_FORMULA_ROWS
        mismatches: list[str] = []
        for row in evidence.SCENARIO_FORMULA_REPRODUCED_ROWS:
            if row not in item.cells:
                continue
            if row in {"10", "18"}:
                tolerance = _EXPECTED_RATE_TOLERANCE
            elif row == "29":
                tolerance = _LTV_TOLERANCE
            else:
                tolerance = _CASH_TOLERANCE
            if abs(outputs[row] - item.cached_decimal(row)) > tolerance:
                mismatches.append(row)
        expected_status = (
            "partially_reproduced" if mismatches else "fully_reproduced"
        )
        assert item.reproduction_status == expected_status
        if expected_status == "fully_reproduced":
            fully_reproduced.add(item.column)
        else:
            partially_reproduced.append(item.column)
    assert fully_reproduced == _EXPECTED_STORE_RESULT_FULLY_REPRODUCED
    assert tuple(reproduction_status["fully_reproduced_columns"]) == ("U", "V")
    assert set(reproduction_status["partially_reproduced_columns"]) == set(
        partially_reproduced
    )
    assert len(partially_reproduced) == 24


def test_scenario_blocks_are_cached_evidence_not_solver_targets() -> None:
    manifest = evidence.load_evidence()
    blocks = _blocks_by_id(manifest)
    for block in blocks.values():
        assert block["formula_cells"] == []
        assert "cached" in str(block["note"]).lower()
    solver_evidence = cast(dict[str, Any], manifest["solver_evidence"])
    assert solver_evidence["additional_solver_targets"] == []
    assert "cached scenario results only" in str(solver_evidence["additional_solver_target_note"])
