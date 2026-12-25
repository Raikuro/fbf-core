"""Focused tests for the Part 52 workbook specification extractor."""

from __future__ import annotations

import json
import os
import shutil
from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from tools.ern import extract_part52_solver_spec as part52


def test_research_metadata_is_preserved_outside_generated_spec() -> None:
    spec = json.loads(part52.SPEC_PATH.read_text(encoding="utf-8"))
    assert "grg_replay" not in spec
    assert spec["non_goals"] == [
        "Exact Frontline Systems GRG iteration-by-iteration replay",
        "Proof of global optimality",
    ]

    metadata_path = part52.DEFAULT_OUTPUT_DIR / "part52_solver_grg_research_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    grg_replay = metadata["grg_replay"]
    assert grg_replay["exact_frontline_replay"] is False
    assert grg_replay["grg_solver_reproduces_recorded_optimum"] is True


def test_renamed_workbook_validates_by_content(tmp_path: Path) -> None:
    raw_workbook = os.environ.get("ERN_TIMING_WORKBOOK")
    if not raw_workbook:
        pytest.skip("ERN_TIMING_WORKBOOK is not set; workbook validation skipped")
    workbook = Path(raw_workbook)
    if not workbook.exists():
        pytest.skip(f"ERN_TIMING_WORKBOOK does not exist: {workbook}")

    renamed = tmp_path / "renamed-Timing-Leverage-Calc.xlsx"
    shutil.copyfile(workbook, renamed)

    extraction = part52._extract(renamed)
    spec = extraction.spec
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
    evidence = extraction.evidence
    cohorts = cast(dict[str, dict[str, object]], evidence["cohorts"])
    assert set(cohorts) == {"1929_08", "1965_10"}
    scenario_blocks = cast(list[dict[str, object]], evidence["scenario_blocks"])
    assert [block["id"] for block in scenario_blocks] == [
        "calc_1965_scenarios",
        "calc_1929_scenarios",
        "calc_1965_loan_alternatives",
    ]
    blocks = {str(block["id"]): block for block in scenario_blocks}
    assert blocks["calc_1965_scenarios"]["label_column"] == "BD"
    assert blocks["calc_1929_scenarios"]["label_column"] == "BO"
    assert blocks["calc_1965_loan_alternatives"]["label_column"] == "CB"
    assert cast(dict[str, object], blocks["calc_1965_scenarios"]["row_labels"])["10"] == (
        "SWR w/ zero leverage"
    )

    case_study_sheets = cast(list[dict[str, object]], evidence["case_study_sheets"])
    provenance_by_cohort = {
        str(sheet["cohort"]): cast(dict[str, object], sheet["formula_provenance"])
        for sheet in case_study_sheets
    }
    expected_provenance = {
        "1965-10": (26, 25, 1418),
        "1929-08": (10, 9, 1434),
    }
    for cohort, (masters, shared_masters, dependents) in expected_provenance.items():
        provenance = provenance_by_cohort[cohort]
        assert provenance["total_formula_cell_count"] == 1444
        assert provenance["formula_cell_ranges"] == [
            "G6:G366",
            "H6:H366",
            "I6:I366",
            "J6:J366",
        ]
        assert provenance["master_formula_definition_count"] == masters
        assert provenance["shared_formula_master_definition_count"] == shared_masters
        assert provenance["shared_formula_dependent_cell_count"] == dependents
        assert provenance["normal_formula_cell_count"] == 1

    reproduction = cast(dict[str, object], evidence["reproduction_evidence"])
    coverage = cast(dict[str, object], reproduction["scenario_output_row_coverage"])
    assert set(cast(dict[str, object], coverage["formula_reproduced_rows"])) == {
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
    assert cast(dict[str, object], coverage["cached_evidence_only_rows"]) == {}
    assert coverage["recovered_scenario_count"] == 19
    unsupported = {
        str(item["target"])
        for item in cast(list[dict[str, object]], reproduction["unsupported"])
    }
    assert unsupported == {
        "scenario_solver_optimization",
        "exact_frontline_grg_replay",
    }
    formulas = cast(dict[str, object], spec["formula_semantics"])
    assert formulas["B10"] == "(O40-B6)/SUM(O40:O399)*12"
    assert formulas["B18"] == "(1+RATE(360,B12,-B5,B16,1,0.04))^12-1"
    historical = cast(dict[str, object], evidence["historical_cached_summaries"])
    historical_summary = cast(dict[str, object], historical["summary"])
    assert historical_summary["block_count"] == 4
    assert historical_summary["column_count"] == 26
    assert historical_summary["all_columns_distinct"] is True
    assert historical_summary["named_scenario_matches"] == []
    reference_separation = cast(
        dict[str, object], historical["reference_separation"]
    )
    assert reference_separation["summary_rows_formula_free"] is True
    assert reference_separation["no_formula_references_to_summary_cells"] is True
    assert reference_separation["no_defined_name_references_to_summary_cells"] is True
    assert reference_separation["no_chart_references_to_summary_cells"] is True
    solver_evidence = cast(dict[str, object], evidence["solver_evidence"])
    assert solver_evidence["additional_solver_targets"] == []
    assert part52._validate_existing(extraction) is True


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
