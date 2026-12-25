"""Extract the Part 52 workbook Solver specification and workbook evidence.

The authoritative source is ``Timing-Leverage-Calc.xlsx``. This tool reads
cached workbook values, formulas, and shared strings directly from the XLSX
XML. It does not re-evaluate formulas or depend on the production Part 52
trajectory kernel. Numeric values are parsed and serialized through Python
binary floats; this preserves binary-double values but may reformat cached
workbook text. The ``B25`` model names are derived from the workbook ``C25``
label.

Outputs, relative to the repository root by default:

* ``tests/fixtures/ern/part52_solver_workbook_spec.json``
* ``tests/fixtures/ern/part52_solver_workbook_1965_10_trajectory.csv``
* ``tests/fixtures/ern/part52_solver_workbook_1929_08.csv``
* ``tests/fixtures/ern/part52_solver_workbook_1929_08.provenance.json``
* ``tests/fixtures/ern/part52_solver_workbook_1965_10_case_study.csv``
* ``tests/fixtures/ern/part52_solver_workbook_1929_08_case_study.csv``
* ``tests/fixtures/ern/part52_solver_workbook_evidence.json``

Usage:
    python tools/ern/extract_part52_solver_spec.py \
        --workbook /path/to/Timing-Leverage-Calc.xlsx

    python tools/ern/extract_part52_solver_spec.py \
        --workbook /path/to/Timing-Leverage-Calc.xlsx --validate-only
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import cast
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "tests" / "fixtures" / "ern"
FIXTURE_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1965_10.csv"
FIXTURE_1929_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1929_08.csv"
PROVENANCE_1929_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1929_08.provenance.json"
SPEC_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_spec.json"
TRAJECTORY_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1965_10_trajectory.csv"
CASE_STUDY_1965_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1965_10_case_study.csv"
CASE_STUDY_1929_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1929_08_case_study.csv"
EVIDENCE_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_evidence.json"

EXPECTED_WORKBOOK_SHA256 = "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
EXPECTED_WORKBOOK_FILENAME = "Timing-Leverage-Calc.xlsx"
CALC_SHEET = "Calc"
RETURN_DATA_SHEET = "Return Data"
CASE_STUDY_1965_SHEET = "1965 Case Study"
CASE_STUDY_1929_SHEET = "1929 Case Study"
CALC_FIRST_DATA_ROW = 40
CALC_LAST_WITHDRAWAL_ROW = 399
CALC_TERMINAL_ROW = 400
RETURN_DATA_FIRST_ROW = 1141
RETURN_DATA_LAST_ROW = 1501
RETURN_DATA_1929_FIRST_ROW = 707
RETURN_DATA_1929_LAST_ROW = 1067
CASE_STUDY_HEADER_ROW = 5
CASE_STUDY_FIRST_DATA_ROW = 6
CASE_STUDY_LAST_DATA_ROW = 366
OBSERVATION_COUNT = 361
WITHDRAWAL_MONTHS = 360

ARTICLE_URL = (
    "https://earlyretirementnow.com/2022/03/21/timing-leverage-in-retirement-swr-series-part-52/"
)
ARTICLE_TITLE = "Timing Leverage in Retirement – SWR Series Part 52"
ARTICLE_PUBLISHED = "2022-03-21T08:00:00+00:00"
ARTICLE_MODIFIED = "2024-11-02T17:07:11+00:00"
_NON_GOALS = (
    "Exact Frontline Systems GRG iteration-by-iteration replay",
    "Proof of global optimality",
)

_FIXTURE_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr", "spx")
_CASE_STUDY_COLUMNS = (
    ("A", "t", "month_index", None),
    ("B", "portfolio", "base_case_portfolio", None),
    (
        "C",
        "loan_0_5_over_ffr",
        "base_case_loan_balance",
        {
            "type": "ffr_spread",
            "interest_rate_spread_cell": "B20",
            "interest_rate_spread": "0.005",
            "m36": "0",
        },
    ),
    (
        "D",
        "loan_1_25_over_ffr",
        "base_case_loan_balance",
        {
            "type": "ffr_spread",
            "interest_rate_spread_cell": "B20",
            "interest_rate_spread": "0.0125",
            "m36": "0",
        },
    ),
    (
        "E",
        "loan_2_75_over_ffr",
        "base_case_loan_balance",
        {
            "type": "ffr_spread",
            "interest_rate_spread_cell": "B20",
            "interest_rate_spread": "0.0275",
            "m36": "0",
        },
    ),
    (
        "F",
        "loan_1_5_real",
        "base_case_loan_balance",
        {
            "type": "m36_rate",
            "m34_cell": "M34",
            "m34": "0.015",
            "m36": "1",
        },
    ),
    (
        "G",
        "ltv_0_5_over_ffr",
        "loan_to_portfolio_ratio",
        {"numerator": "C", "denominator": "B"},
    ),
    (
        "H",
        "ltv_1_25_over_ffr",
        "loan_to_portfolio_ratio",
        {"numerator": "D", "denominator": "B"},
    ),
    (
        "I",
        "ltv_2_75_over_ffr",
        "loan_to_portfolio_ratio",
        {"numerator": "E", "denominator": "B"},
    ),
    (
        "J",
        "ltv_1_5_real",
        "loan_to_portfolio_ratio",
        {"numerator": "F", "denominator": "B"},
    ),
)
_SCENARIO_FORMULA_REPRODUCED_ROWS = {
    "10": "baseline_swr ((O40-B6)/SUM(O40:O399)*12)",
    "12": "monthly_consumption",
    "13": "improvement (withdrawal_rate / baseline SWR - 1)",
    "14": "final_portfolio",
    "15": "final_debt",
    "16": "final_net_worth",
    "17": "min_net_worth",
    "18": "real_irr ((1+RATE(360,B12,-B5,B16,1,0.04))^12-1)",
    "26": "draw_months",
    "27": "repayment_months",
    "29": "actual_max_ltv",
}
_SCENARIO_CACHED_EVIDENCE_ONLY_ROWS: dict[str, str] = {}
_CASE_STUDY_TRAJECTORY_COLUMNS = ("t",) + tuple(item[1] for item in _CASE_STUDY_COLUMNS[1:])
_SCENARIO_BLOCKS = (
    (
        "calc_1965_scenarios",
        "1965-10",
        1965,
        "BD",
        ("BE", "BF", "BG", "BH", "BI", "BJ", "BK", "BL"),
    ),
    (
        "calc_1929_scenarios",
        "1929-08",
        1929,
        "BO",
        ("BP", "BQ", "BR", "BS", "BT", "BU", "BV", "BW"),
    ),
    (
        "calc_1965_loan_alternatives",
        "1965-10",
        1965,
        "CB",
        ("CC", "CD", "CE"),
    ),
)
_SCENARIO_ROW_ROLES = {
    1: "scenario_name",
    2: "input_month",
    3: "input_year",
    4: "blank_separator",
    5: "input_starting_value",
    6: "input_fv_target",
    7: "input_stock_share",
    8: "input_bond_share",
    9: "input_expense_ratio",
    10: "output_baseline_swr",
    11: "scenario_withdrawal_rate",
    12: "output_monthly_consumption",
    13: "output_improvement",
    14: "output_final_portfolio",
    15: "output_final_debt",
    16: "output_final_net_worth",
    17: "output_min_net_worth",
    18: "output_real_irr",
    19: "blank_separator",
    20: "input_interest_rate_spread",
    21: "scenario_borrow_pct",
    22: "input_payback_pct",
    23: "input_spx_dd_cut1_draw",
    24: "input_spx_dd_cut2_payback",
    25: "input_dd_model",
    26: "output_draw_months",
    27: "output_repayment_months",
    28: "input_max_loan_to_portfolio",
    29: "output_actual_max_ltv",
}
_STORE_RESULTS_TITLE_CELL = "U1"
_STORE_RESULTS_SUMMARY_FIRST_ROW = 2
_STORE_RESULTS_SUMMARY_LAST_ROW = 29
_STORE_RESULTS_SCRATCH_FIRST_ROW = 30
_STORE_RESULTS_SCRATCH_LAST_ROW = 38
_STORE_RESULTS_ACTIVE_FIRST_ROW = 39
_STORE_RESULTS_ACTIVE_LAST_ROW = 407
_STORE_RESULTS_TRAJECTORY_FIRST_ROW = 40
_STORE_RESULTS_TRAJECTORY_LAST_ROW = 400
_STORE_RESULTS_CONFIGURATION_ROWS = (
    "2",
    "3",
    "5",
    "6",
    "7",
    "8",
    "9",
    "11",
    "20",
    "21",
    "22",
    "23",
    "24",
    "25",
    "28",
)
_STORE_RESULTS_BLOCKS = (
    (
        "store_results_1929_batch",
        "1929-08",
        1929,
        "batch_summary",
        ("U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC"),
    ),
    (
        "store_results_1965_batch",
        "1965-10",
        1965,
        "batch_summary",
        ("AE", "AF", "AG", "AH", "AI", "AJ", "AK", "AL", "AM"),
    ),
    (
        "store_results_1965_loan_sensitivity",
        "1965-10",
        1965,
        "loan_sensitivity_summary",
        ("AT", "AU", "AV", "AW"),
    ),
    (
        "store_results_1929_loan_sensitivity",
        "1929-08",
        1929,
        "loan_sensitivity_summary",
        ("AY", "AZ", "BA", "BB"),
    ),
)
_STORE_RESULTS_FULLY_REPRODUCED_COLUMNS = ("U", "V")
_STORE_RESULTS_CLASSIFICATION = {
    "kind": "historical_cached_summary",
    "authority": "non_authoritative",
    "named": False,
    "unnamed": True,
    "solver_target": False,
    "promotion_status": "not_a_solver_target",
    "roles": [
        "historical_cached_summary",
        "unnamed",
        "non_authoritative",
        "not_a_solver_target",
    ],
    "note": (
        "Unnamed historical cached Store Results snapshot columns; evidence only, "
        "not named scenarios, Solver targets, or current-model acceptance targets."
    ),
}
_FORMULA_REFERENCE_RE = re.compile(
    r"(?:(?:'([^']+)'|([A-Za-z_][A-Za-z0-9_.]*))!)?"
    r"(\$?[A-Z]{1,3}\$?[0-9]+)(?::(\$?[A-Z]{1,3}\$?[0-9]+))?"
)

_TRAJECTORY_COLUMNS = (
    "row",
    "t",
    "date",
    "portfolio",
    "debt",
    "net_worth",
    "consumption",
    "withdraw",
    "loan_draw",
    "debt_after_draw",
    "portfolio_after_withdrawal",
    "net_worth_after",
    "ltv",
    "real_drawdown",
    "draw_threshold_hit",
    "draw_flag",
    "repay_signal",
    "repay_flag",
    "portfolio_real_return",
    "debt_real_rate",
    "spx_drawdown",
    "spx_tr_drawdown",
    "solvency_fv",
    "on_track",
    "spx_draw_flag",
    "spx_tr_draw_flag",
    "real_draw_flag",
    "portfolio_draw_flag",
    "spx_repay_flag",
    "spx_tr_repay_flag",
    "real_repay_flag",
    "portfolio_repay_flag",
)
_TRAJECTORY_CELLS = {
    "portfolio": "S",
    "debt": "T",
    "net_worth": "U",
    "consumption": "V",
    "withdraw": "W",
    "loan_draw": "X",
    "debt_after_draw": "Y",
    "portfolio_after_withdrawal": "Z",
    "net_worth_after": "AA",
    "ltv": "AB",
    "real_drawdown": "AK",
    # Legacy aliases intentionally follow the selected B25 branch (AP/AU).
    # They are not fixed AN/AS mappings; the branch-specific fields below keep
    # their actual workbook column mappings.
    "draw_threshold_hit": "AP",
    "draw_flag": "AP",
    "repay_signal": "AU",
    "repay_flag": "AU",
    "portfolio_real_return": "N",
    "debt_real_rate": "M",
    "spx_drawdown": "AI",
    "spx_tr_drawdown": "AJ",
    "solvency_fv": "AE",
    "on_track": "AF",
    "spx_draw_flag": "AL",
    "spx_tr_draw_flag": "AM",
    "real_draw_flag": "AN",
    "portfolio_draw_flag": "AO",
    "spx_repay_flag": "AQ",
    "spx_tr_repay_flag": "AR",
    "real_repay_flag": "AS",
    "portfolio_repay_flag": "AT",
}
_WORKBOOK_INPUT_CELLS = (
    "B2",
    "B3",
    "B5",
    "B6",
    "B7",
    "B8",
    "B9",
    "B10",
    "B20",
    "B22",
    "B23",
    "B24",
    "B25",
    "B28",
    "M34",
    "M36",
    "AE31",
    "AE32",
    "AE33",
)
_ACTIVE_CELLS = (
    "B10",
    "B11",
    "B12",
    "B21",
    "B13",
    "B14",
    "B15",
    "B16",
    "B17",
    "B18",
    "B26",
    "B27",
    "B29",
)
_SECONDARY_CELLS = (
    "BH10",
    "BH11",
    "BH12",
    "BH14",
    "BH15",
    "BH16",
    "BH17",
    "BH18",
    "BH21",
    "BH26",
    "BH27",
    "BH29",
)
_FORMULA_CELLS = (
    "B10",
    "B12",
    "B18",
    "B29",
    "S32",
    "S33",
    "V33",
    "M35",
    "AE35",
    "AF35",
    "AE36",
    "AF36",
    "S40",
    "U40",
    "V40",
    "W40",
    "X40",
    "Y40",
    "Z40",
    "AA40",
    "AB40",
    "AE40",
    "AF40",
    "AL40",
    "AM40",
    "AN40",
    "AO40",
    "AP40",
    "AQ40",
    "AR40",
    "AS40",
    "AT40",
    "AU40",
    "K41",
    "L41",
    "M41",
    "N41",
    "S41",
    "T41",
    "X41",
    "Y41",
    "Z41",
    "AA41",
    "AB41",
    "AE41",
    "AF41",
    "AI41",
    "AJ41",
    "AK41",
)

_RELATIONSHIPS_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_RELATION_CODES = {1: "<=", 2: "=", 3: ">="}
_ENGINE_CODES = {1: "GRG Nonlinear", 2: "Simplex LP", 3: "Evolutionary"}
_OBJECTIVE_SENSE_CODES = {
    1: "maximize",
    2: "minimize",
    3: "value_of",
}
_NON_NEGATIVE_CODES = {
    1: "assume_non_negative",
    2: "do_not_assume_non_negative",
}


@dataclass(frozen=True)
class _Cell:
    raw_value: str | None
    value: Decimal | None
    formula: str | None
    formula_type: str | None
    shared_index: str | None
    string_value: str | None = None
    shared_range: str | None = None


@dataclass(frozen=True)
class _Extraction:
    spec: dict[str, object]
    trajectory: str
    evidence: dict[str, object]
    fixture_1929: str
    provenance_1929: str
    case_study_1965: str
    case_study_1929: str


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(8192), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _format_number(raw: str) -> str:
    value = float(Decimal(raw))
    if value.is_integer():
        return str(int(value))
    return repr(value)


def _format_decimal(value: Decimal) -> str:
    if value == value.to_integral_value():
        return str(int(value))
    return repr(float(value))


def _sheet_paths(workbook: zipfile.ZipFile) -> dict[str, str]:
    workbook_root = ElementTree.fromstring(workbook.read("xl/workbook.xml"))
    rels_root = ElementTree.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))

    rel_targets: dict[str, str] = {}
    for rel in rels_root.iter():
        if _local_name(rel.tag) != "Relationship":
            continue
        rel_id = rel.get("Id")
        target = rel.get("Target")
        if rel_id is not None and target is not None:
            rel_targets[rel_id] = target.lstrip("/")

    paths: dict[str, str] = {}
    for node in workbook_root.iter():
        if _local_name(node.tag) != "sheet":
            continue
        name = node.get("name")
        rel_id = node.get(f"{{{_RELATIONSHIPS_NS}}}id")
        if name is None or rel_id is None or rel_id not in rel_targets:
            continue
        target = rel_targets[rel_id]
        paths[name] = target if target.startswith("xl/") else f"xl/{target}"
    return paths


def _defined_names(workbook: zipfile.ZipFile) -> dict[str, dict[str, object]]:
    root = ElementTree.fromstring(workbook.read("xl/workbook.xml"))
    names: dict[str, dict[str, object]] = {}
    for node in root.iter():
        if _local_name(node.tag) != "definedName":
            continue
        name = node.get("name")
        if name is None:
            continue
        local_sheet_id = node.get("localSheetId")
        names[name] = {
            "value": node.text or "",
            "local_sheet_id": (int(local_sheet_id) if local_sheet_id is not None else None),
            "hidden": node.get("hidden") == "1",
        }
    return names


def _core_properties(workbook: zipfile.ZipFile) -> dict[str, str]:
    if "docProps/core.xml" not in workbook.namelist():
        return {}
    root = ElementTree.fromstring(workbook.read("docProps/core.xml"))
    properties: dict[str, str] = {}
    for node in root.iter():
        name = _local_name(node.tag)
        if name in {"creator", "lastModifiedBy", "created", "modified"}:
            properties[name] = node.text or ""
    return properties


def _shared_strings(workbook: zipfile.ZipFile) -> tuple[str, ...]:
    if "xl/sharedStrings.xml" not in workbook.namelist():
        return ()
    root = ElementTree.fromstring(workbook.read("xl/sharedStrings.xml"))
    strings: list[str] = []
    for node in root.iter():
        if _local_name(node.tag) != "si":
            continue
        strings.append(
            "".join(child.text or "" for child in node.iter() if _local_name(child.tag) == "t")
        )
    return tuple(strings)


def _collect_cells(
    workbook: zipfile.ZipFile,
    sheet_path: str,
    shared_strings: tuple[str, ...],
) -> dict[str, _Cell]:
    root = ElementTree.fromstring(workbook.read(sheet_path))
    cells: dict[str, _Cell] = {}
    for cell in root.iter():
        if _local_name(cell.tag) != "c":
            continue
        ref = cell.get("r")
        if ref is None:
            continue
        cell_type = cell.get("t")
        raw_value: str | None = None
        formula: str | None = None
        formula_type: str | None = None
        shared_index: str | None = None
        shared_range: str | None = None
        for child in cell:
            name = _local_name(child.tag)
            if name == "v":
                raw_value = child.text
            elif name == "f":
                formula = child.text
                formula_type = child.get("t")
                shared_index = child.get("si")
                shared_range = child.get("ref")
        numeric_value: Decimal | None = None
        if raw_value is not None:
            try:
                numeric_value = Decimal(raw_value)
            except InvalidOperation:
                numeric_value = None
        string_value: str | None = None
        if cell_type == "s" and raw_value is not None:
            index = int(raw_value)
            if index < 0 or index >= len(shared_strings):
                raise ValueError(f"Workbook cell {ref} has invalid shared-string index {index}")
            string_value = shared_strings[index]
        cells[ref] = _Cell(
            raw_value=raw_value,
            value=numeric_value,
            formula=formula,
            formula_type=formula_type,
            shared_index=shared_index,
            string_value=string_value,
            shared_range=shared_range,
        )
    return cells


def _require_cell(cells: dict[str, _Cell], ref: str) -> _Cell:
    try:
        return cells[ref]
    except KeyError as exc:
        raise ValueError(f"Workbook is missing cell {ref}") from exc


def _numeric(cells: dict[str, _Cell], ref: str) -> Decimal:
    cell = _require_cell(cells, ref)
    if cell.value is None:
        raise ValueError(f"Workbook cell {ref} has no numeric cached value")
    return cell.value


def _cell_text(cells: dict[str, _Cell], ref: str) -> str:
    cell = _require_cell(cells, ref)
    if cell.string_value is not None:
        return cell.string_value
    if cell.raw_value is None:
        return ""
    return _format_number(cell.raw_value)


def _optional_cell_text(cells: dict[str, _Cell], ref: str) -> str:
    cell = cells.get(ref)
    if cell is None or cell.raw_value is None:
        return ""
    if cell.string_value is not None:
        return cell.string_value
    return _format_number(cell.raw_value)


def _referenced_cell(reference: str) -> str | None:
    if not reference.startswith("Calc!"):
        return None
    return reference.split("!", 1)[1].replace("$", "")


def _read_fixture_rows() -> list[dict[str, str]]:
    with FIXTURE_PATH.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != _FIXTURE_COLUMNS:
            raise ValueError(f"Unexpected input fixture columns: {reader.fieldnames!r}")
        rows = list(reader)
    if len(rows) != OBSERVATION_COUNT:
        raise ValueError(f"Input fixture has {len(rows)} rows; expected {OBSERVATION_COUNT}")
    return rows


def _canonical_input_text(
    return_cells: dict[str, _Cell],
    first_row: int = RETURN_DATA_FIRST_ROW,
    last_row: int = RETURN_DATA_LAST_ROW,
) -> str:
    lines = [",".join(_FIXTURE_COLUMNS)]
    for row_number in range(first_row, last_row + 1):
        year = int(_numeric(return_cells, f"A{row_number}"))
        month = int(_numeric(return_cells, f"B{row_number}"))
        lines.append(
            ",".join(
                (
                    f"{year:04d}-{month:02d}-01",
                    _cell_text(return_cells, f"C{row_number}"),
                    _cell_text(return_cells, f"E{row_number}"),
                    _cell_text(return_cells, f"F{row_number}"),
                    _cell_text(return_cells, f"K{row_number}"),
                    _cell_text(return_cells, f"D{row_number}"),
                )
            )
        )
    return "\n".join(lines) + "\n"


def _trajectory_text(
    calc_cells: dict[str, _Cell],
    return_cells: dict[str, _Cell],
) -> str:
    lines = [",".join(_TRAJECTORY_COLUMNS)]
    for row_number in range(CALC_FIRST_DATA_ROW, CALC_TERMINAL_ROW + 1):
        review_row = RETURN_DATA_FIRST_ROW + (row_number - CALC_FIRST_DATA_ROW)
        year = int(_numeric(return_cells, f"A{review_row}"))
        month = int(_numeric(return_cells, f"B{review_row}"))
        values = [
            str(row_number),
            str(row_number - CALC_FIRST_DATA_ROW),
            f"{year:04d}-{month:02d}-01",
        ]
        for column in _TRAJECTORY_COLUMNS[3:]:
            cell_column = _TRAJECTORY_CELLS[column]
            values.append(_optional_cell_text(calc_cells, f"{cell_column}{row_number}"))
        lines.append(",".join(values))
    return "\n".join(lines) + "\n"


def _cell_column(ref: str) -> str:
    return "".join(character for character in ref if character.isalpha())


def _cell_row(ref: str) -> int:
    return int("".join(character for character in ref if character.isdigit()))


def _cell_ref_key(ref: str) -> tuple[int, str]:
    return _cell_row(ref), _cell_column(ref)


def _cell_ranges(refs: list[str]) -> list[str]:
    by_column: dict[str, list[int]] = {}
    for ref in refs:
        by_column.setdefault(_cell_column(ref), []).append(_cell_row(ref))
    ranges: list[str] = []
    for column in sorted(by_column):
        rows = sorted(set(by_column[column]))
        if not rows:
            continue
        start = previous = rows[0]
        for row in rows[1:]:
            if row == previous + 1:
                previous = row
                continue
            ranges.append(
                f"{column}{start}" if start == previous else f"{column}{start}:{column}{previous}"
            )
            start = previous = row
        ranges.append(
            f"{column}{start}" if start == previous else f"{column}{start}:{column}{previous}"
        )
    return ranges


def _cell_evidence(ref: str, cell: _Cell) -> dict[str, object]:
    if cell.string_value is not None:
        value_type = "shared_string"
        cached_value: str | None = cell.string_value
    elif cell.value is not None:
        value_type = "number"
        cached_value = _format_number(cell.raw_value or "")
    elif cell.raw_value is not None:
        value_type = "text"
        cached_value = cell.raw_value
    else:
        value_type = "empty"
        cached_value = None
    return {
        "cell": ref,
        "raw_value": cell.raw_value,
        "cached_value": cached_value,
        "value_type": value_type,
        "formula": cell.formula,
        "formula_type": cell.formula_type,
    }


def _case_study_text(sheet_cells: dict[str, _Cell]) -> str:
    lines = [",".join(_CASE_STUDY_TRAJECTORY_COLUMNS)]
    for row_number in range(CASE_STUDY_FIRST_DATA_ROW, CASE_STUDY_LAST_DATA_ROW + 1):
        values = [
            _optional_cell_text(sheet_cells, f"{column}{row_number}")
            for column, _field, _role, _interpretation in _CASE_STUDY_COLUMNS
        ]
        lines.append(",".join(values))
    return "\n".join(lines) + "\n"


def _is_formula_cell(cell: _Cell) -> bool:
    return (
        cell.formula is not None
        or cell.formula_type is not None
        or cell.shared_index is not None
    )


def _case_study_formula_provenance(sheet_cells: dict[str, _Cell]) -> dict[str, object]:
    formula_refs = sorted(
        (ref for ref, cell in sheet_cells.items() if _is_formula_cell(cell)),
        key=_cell_ref_key,
    )
    master_refs = [ref for ref in formula_refs if sheet_cells[ref].formula is not None]
    dependents_by_index: dict[str, list[str]] = {}
    for ref in formula_refs:
        cell = sheet_cells[ref]
        if cell.formula is not None:
            continue
        if cell.formula_type != "shared" or cell.shared_index is None:
            raise ValueError(f"Case-study formula cell {ref} has no stored formula text")
        dependents_by_index.setdefault(cell.shared_index, []).append(ref)

    master_definitions: list[dict[str, object]] = []
    seen_shared_indices: set[str] = set()
    shared_master_count = 0
    shared_dependent_count = 0
    normal_formula_count = 0
    for ref in master_refs:
        cell = sheet_cells[ref]
        dependents: list[str] = []
        if cell.formula_type == "shared":
            if cell.shared_index is None:
                raise ValueError(f"Shared formula master {ref} has no shared index")
            if cell.shared_index in seen_shared_indices:
                raise ValueError(f"Duplicate shared formula index {cell.shared_index}")
            seen_shared_indices.add(cell.shared_index)
            dependents = dependents_by_index.get(cell.shared_index, [])
            shared_master_count += 1
            shared_dependent_count += len(dependents)
        else:
            normal_formula_count += 1
        master_definitions.append(
            {
                "cell": ref,
                "formula": cell.formula,
                "formula_type": cell.formula_type,
                "shared_index": cell.shared_index,
                "declared_shared_range": cell.shared_range,
                "dependent_cell_count": len(dependents),
                "dependent_cell_ranges": _cell_ranges(dependents),
            }
        )
    orphan_indices = sorted(set(dependents_by_index) - seen_shared_indices)
    if orphan_indices:
        raise ValueError(
            "Case-study shared formula dependents lack masters: " + ", ".join(orphan_indices)
        )
    return {
        "total_formula_cell_count": len(formula_refs),
        "formula_cell_ranges": _cell_ranges(formula_refs),
        "master_formula_definition_count": len(master_definitions),
        "shared_formula_master_definition_count": shared_master_count,
        "shared_formula_dependent_cell_count": shared_dependent_count,
        "normal_formula_cell_count": normal_formula_count,
        "master_formula_definitions": master_definitions,
        "note": (
            "Columns B:F contain static cached values with no formulas. "
            "Columns G:J contain formulas in every data row 6..366; "
            "formula_cell_ranges identifies all formula cells. "
            "master_formula_definitions records only formula text explicitly "
            "stored in the workbook XML. Shared-formula dependent cells carry a "
            "shared index but no formula text in the XML and are represented by "
            "their master definitions and dependent ranges, not fabricated "
            "expanded formulas."
        ),
    }


def _case_study_evidence(
    sheet_name: str,
    cohort: str,
    sheet_cells: dict[str, _Cell],
    fixture_path: Path,
    fixture_text: str,
) -> dict[str, object]:
    columns: list[dict[str, object]] = []
    for column, field, role, interpretation in _CASE_STUDY_COLUMNS:
        entry: dict[str, object] = {
            "column": column,
            "header": _optional_cell_text(sheet_cells, f"{column}{CASE_STUDY_HEADER_ROW}"),
            "field": field,
            "role": role,
        }
        if interpretation is not None:
            entry["interpretation"] = interpretation
        columns.append(entry)
    return {
        "cohort": cohort,
        "sheet": sheet_name,
        "header_row": CASE_STUDY_HEADER_ROW,
        "first_data_row": CASE_STUDY_FIRST_DATA_ROW,
        "last_data_row": CASE_STUDY_LAST_DATA_ROW,
        "row_count": OBSERVATION_COUNT,
        "columns": columns,
        "formula_provenance": _case_study_formula_provenance(sheet_cells),
        "trajectory_fixture": {
            "path": str(fixture_path.relative_to(REPO_ROOT)),
            "sha256": _sha256_text(fixture_text),
            "row_count": OBSERVATION_COUNT,
            "columns": list(_CASE_STUDY_TRAJECTORY_COLUMNS),
            "value_serialization": (
                "Cached binary-double values serialized through Python "
                "shortest round-trip formatting; no formula re-evaluation."
            ),
        },
    }


def _scenario_block_evidence(
    block_id: str,
    cohort: str,
    cohort_year: int,
    label_column: str,
    columns: tuple[str, ...],
    calc_cells: dict[str, _Cell],
) -> dict[str, object]:
    row_labels: dict[str, str] = {}
    for row_number in range(2, 30):
        label = _optional_cell_text(calc_cells, f"{label_column}{row_number}")
        if label:
            row_labels[str(row_number)] = label

    scenarios: list[dict[str, object]] = []
    formula_cells: list[dict[str, object]] = []
    for column in columns:
        name_cell = calc_cells.get(f"{column}1")
        if name_cell is None or name_cell.string_value is None:
            raise ValueError(f"Scenario block {block_id} column {column} is missing row-1 name")
        cells: dict[str, object] = {}
        for row_number in range(1, 30):
            ref = f"{column}{row_number}"
            cell = calc_cells.get(ref)
            if cell is None or cell.raw_value is None:
                continue
            cells[str(row_number)] = _cell_evidence(ref, cell)
            if cell.formula is not None:
                formula_cells.append(
                    {
                        "cell": ref,
                        "formula": cell.formula,
                        "formula_type": cell.formula_type,
                    }
                )
        scenarios.append(
            {
                "column": column,
                "name": name_cell.string_value,
                "cells": cells,
            }
        )

    return {
        "id": block_id,
        "sheet": CALC_SHEET,
        "cohort": cohort,
        "cohort_year": cohort_year,
        "label_column": label_column,
        "columns": list(columns),
        "row_roles": {str(row): role for row, role in sorted(_SCENARIO_ROW_ROLES.items())},
        "row_labels": row_labels,
        "formula_cells": formula_cells,
        "scenarios": scenarios,
        "note": (
            "Cells are cached workbook values copied into summary blocks; no "
            "formulas are present in the scenario columns. These blocks are "
            "recorded scenario results, not Solver target definitions."
        ),
    }


def _scenario_output_row_coverage(calc_cells: dict[str, _Cell]) -> dict[str, object]:
    blank_by_scenario: dict[str, list[str]] = {}
    scenario_count = 0
    for block_id, _cohort, _cohort_year, _label_column, columns in _SCENARIO_BLOCKS:
        for column in columns:
            scenario_count += 1
            name_cell = _require_cell(calc_cells, f"{column}1")
            if name_cell.string_value is None:
                raise ValueError(f"Scenario column {column} is missing row-1 name")
            missing = sorted(
                (
                    row
                    for row in _SCENARIO_FORMULA_REPRODUCED_ROWS
                    if (cell := calc_cells.get(f"{column}{row}")) is None
                    or cell.raw_value is None
                ),
                key=int,
            )
            blank_by_scenario[f"{block_id}/{name_cell.string_value}"] = missing
    return {
        "recovered_scenario_count": scenario_count,
        "formula_reproduced_rows": dict(_SCENARIO_FORMULA_REPRODUCED_ROWS),
        "cached_evidence_only_rows": dict(_SCENARIO_CACHED_EVIDENCE_ONLY_ROWS),
        "blank_or_inapplicable_rows_by_scenario": blank_by_scenario,
        "note": (
            "All 19 recovered scenario summaries preserve cached workbook "
            "values. Formula reproduction covers rows 10, 12, 13, 14, 15, 16, "
            "17, 18, 26, 27, and 29 where the scenario contains a value. "
            "Rows 10 and 18 reproduce the workbook baseline-SWR and Excel "
            "RATE formulas respectively. Row 27 is absent only where the "
            "workbook scenario cell is blank."
        ),
    }


def _column_index(column: str) -> int:
    index = 0
    for character in column:
        index = index * 26 + (ord(character) - ord("A") + 1)
    return index


def _parse_cell_reference(token: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"\$?([A-Z]{1,3})\$?([0-9]+)", token)
    if match is None:
        return None
    return _column_index(match.group(1)), int(match.group(2))


def _reference_sheet_and_cells(reference: str) -> tuple[str | None, str]:
    if "!" in reference:
        sheet, _, cells = reference.rpartition("!")
        return sheet.strip("'"), cells
    return None, reference


def _reference_intersects_summary(
    reference: str,
    summary_columns: tuple[str, ...],
    first_row: int,
    last_row: int,
) -> bool:
    sheet, cells = _reference_sheet_and_cells(reference)
    if sheet is not None and sheet != CALC_SHEET:
        return False
    endpoints = cells.split(":", 1)
    parsed = [_parse_cell_reference(endpoint) for endpoint in endpoints]
    if any(item is None for item in parsed):
        return False
    start = parsed[0]
    end = parsed[-1]
    if start is None or end is None:
        return False
    start_column, start_row = start
    end_column, end_row = end
    if max(start_row, end_row) < first_row or min(start_row, end_row) > last_row:
        return False
    summary_column_indices = {_column_index(column) for column in summary_columns}
    column_first = min(start_column, end_column)
    column_last = max(start_column, end_column)
    return any(column_first <= index <= column_last for index in summary_column_indices)


def _formula_references_to_summary(
    calc_cells: dict[str, _Cell],
    summary_columns: tuple[str, ...],
) -> list[dict[str, object]]:
    references: list[dict[str, object]] = []
    for ref in sorted(calc_cells, key=_cell_ref_key):
        cell = calc_cells[ref]
        if cell.formula is None:
            continue
        for match in _FORMULA_REFERENCE_RE.finditer(cell.formula):
            sheet = match.group(1) or match.group(2)
            if sheet is not None and sheet != CALC_SHEET:
                continue
            start = match.group(3)
            end = match.group(4)
            token = start if end is None else f"{start}:{end}"
            if _reference_intersects_summary(
                token,
                summary_columns,
                _STORE_RESULTS_SUMMARY_FIRST_ROW,
                _STORE_RESULTS_SUMMARY_LAST_ROW,
            ):
                references.append(
                    {
                        "cell": ref,
                        "formula": cell.formula,
                        "reference": token,
                    }
                )
    return references


def _chart_references(workbook: zipfile.ZipFile) -> list[dict[str, object]]:
    charts: list[dict[str, object]] = []
    for name in sorted(workbook.namelist()):
        if not re.fullmatch(r"xl/charts/chart[0-9]+\.xml", name):
            continue
        root = ElementTree.fromstring(workbook.read(name))
        references = sorted(
            {
                node.text
                for node in root.iter()
                if _local_name(node.tag) == "f" and node.text is not None
            }
        )
        charts.append({"chart": name, "references": references})
    return charts


def _store_results_column_signature(
    calc_cells: dict[str, _Cell],
    column: str,
) -> tuple[tuple[str, object, object], ...]:
    signature: list[tuple[str, object, object]] = []
    for row in range(
        _STORE_RESULTS_SUMMARY_FIRST_ROW,
        _STORE_RESULTS_SUMMARY_LAST_ROW + 1,
    ):
        ref = f"{column}{row}"
        cell = calc_cells.get(ref)
        if cell is None or cell.raw_value is None:
            signature.append((str(row), None, None))
        else:
            cell_data = _cell_evidence(ref, cell)
            signature.append(
                (str(row), cell_data["cached_value"], cell_data["formula"])
            )
    return tuple(signature)


def _store_results_column_evidence(
    column: str,
    calc_cells: dict[str, _Cell],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    cells: dict[str, dict[str, object]] = {}
    formula_cells: list[dict[str, object]] = []
    for row in range(
        _STORE_RESULTS_SUMMARY_FIRST_ROW,
        _STORE_RESULTS_SUMMARY_LAST_ROW + 1,
    ):
        ref = f"{column}{row}"
        cell = calc_cells.get(ref)
        if cell is None:
            continue
        if cell.raw_value is not None:
            cells[str(row)] = _cell_evidence(ref, cell)
        if _is_formula_cell(cell):
            formula_cells.append(
                {
                    "cell": ref,
                    "formula": cell.formula,
                    "formula_type": cell.formula_type,
                }
            )
    configuration = {
        row: (cells[row].get("cached_value") if row in cells else None)
        for row in _STORE_RESULTS_CONFIGURATION_ROWS
    }
    reproduction_status = (
        "fully_reproduced"
        if column in _STORE_RESULTS_FULLY_REPRODUCED_COLUMNS
        else "partially_reproduced"
    )
    return (
        {
            "column": column,
            "cells": cells,
            "configuration": configuration,
            "classification": dict(_STORE_RESULTS_CLASSIFICATION),
            "reproduction_status": reproduction_status,
        },
        formula_cells,
    )


def _defined_name_references_to_summary(
    defined_names: dict[str, dict[str, object]],
    summary_columns: tuple[str, ...],
) -> list[dict[str, object]]:
    references: list[dict[str, object]] = []
    for name, evidence in sorted(defined_names.items()):
        value = str(evidence.get("value", ""))
        for match in _FORMULA_REFERENCE_RE.finditer(value):
            sheet = match.group(1) or match.group(2)
            if sheet is not None and sheet != CALC_SHEET:
                continue
            start = match.group(3)
            end = match.group(4)
            token = start if end is None else f"{start}:{end}"
            if _reference_intersects_summary(
                token,
                summary_columns,
                _STORE_RESULTS_SUMMARY_FIRST_ROW,
                _STORE_RESULTS_SUMMARY_LAST_ROW,
            ):
                references.append(
                    {
                        "name": name,
                        "value": value,
                        "reference": token,
                    }
                )
    return references


def _historical_store_results_evidence(
    calc_cells: dict[str, _Cell],
    chart_references: list[dict[str, object]],
    defined_names: dict[str, dict[str, object]],
) -> dict[str, object]:
    blocks: list[dict[str, object]] = []
    all_columns: list[str] = []
    summary_formula_cells: list[dict[str, object]] = []
    for block_id, cohort, cohort_year, block_kind, store_columns in _STORE_RESULTS_BLOCKS:
        column_entries: list[dict[str, object]] = []
        for column in store_columns:
            entry, column_formula_cells = _store_results_column_evidence(column, calc_cells)
            column_entries.append(entry)
            summary_formula_cells.extend(column_formula_cells)
        all_columns.extend(store_columns)
        blocks.append(
            {
                "id": block_id,
                "sheet": CALC_SHEET,
                "cohort": cohort,
                "cohort_year": cohort_year,
                "block_kind": block_kind,
                "range": (
                    f"{store_columns[0]}{_STORE_RESULTS_SUMMARY_FIRST_ROW}:"
                    f"{store_columns[-1]}{_STORE_RESULTS_SUMMARY_LAST_ROW}"
                ),
                "columns": list(store_columns),
                "column_count": len(store_columns),
                "row_range": {
                    "first_row": _STORE_RESULTS_SUMMARY_FIRST_ROW,
                    "last_row": _STORE_RESULTS_SUMMARY_LAST_ROW,
                    "row_count": (
                        _STORE_RESULTS_SUMMARY_LAST_ROW
                        - _STORE_RESULTS_SUMMARY_FIRST_ROW
                        + 1
                    ),
                },
                "formula_cells": column_formula_cells,
                "columns_evidence": column_entries,
                "note": (
                    "Unnamed historical Store Results cached summary block; "
                    "cached values only, with no column headers or summary-row "
                    "formulas, and not a Solver target or current-model "
                    "acceptance target."
                ),
            }
        )

    summary_columns = tuple(all_columns)
    signatures = {
        column: _store_results_column_signature(calc_cells, column)
        for column in summary_columns
    }
    grouped_columns: dict[tuple[tuple[str, object, object], ...], list[str]] = {}
    for column, signature in signatures.items():
        grouped_columns.setdefault(signature, []).append(column)
    duplicate_columns = [
        column_group
        for column_group in grouped_columns.values()
        if len(column_group) > 1
    ]

    named_columns: list[str] = []
    named_matches: list[dict[str, object]] = []
    for block_id, _cohort, _year, _label_column, scenario_columns in _SCENARIO_BLOCKS:
        for column in scenario_columns:
            named_columns.append(column)
            name_cell = _require_cell(calc_cells, f"{column}1")
            named_signature = _store_results_column_signature(calc_cells, column)
            for store_column, store_signature in signatures.items():
                if store_signature == named_signature:
                    named_matches.append(
                        {
                            "store_result_column": store_column,
                            "named_scenario_block": block_id,
                            "named_scenario": name_cell.string_value,
                            "named_scenario_column": column,
                        }
                    )

    row_labels = {
        str(row): label
        for row in range(
            _STORE_RESULTS_SUMMARY_FIRST_ROW,
            _STORE_RESULTS_SUMMARY_LAST_ROW + 1,
        )
        if (label := _optional_cell_text(calc_cells, f"A{row}"))
    }
    formula_references = _formula_references_to_summary(
        calc_cells,
        summary_columns,
    )
    defined_name_references = _defined_name_references_to_summary(
        defined_names,
        summary_columns,
    )
    chart_references_to_summary: list[dict[str, object]] = []
    for chart in chart_references:
        for reference in cast(list[str], chart["references"]):
            if _reference_intersects_summary(
                reference,
                summary_columns,
                _STORE_RESULTS_SUMMARY_FIRST_ROW,
                _STORE_RESULTS_SUMMARY_LAST_ROW,
            ):
                chart_references_to_summary.append(
                    {"chart": chart["chart"], "reference": reference}
                )

    active_formula_refs = sorted(
        (
            ref
            for ref, cell in calc_cells.items()
            if _STORE_RESULTS_ACTIVE_FIRST_ROW
            <= _cell_row(ref)
            <= _STORE_RESULTS_ACTIVE_LAST_ROW
            and _is_formula_cell(cell)
        ),
        key=_cell_ref_key,
    )
    partially_reproduced = [
        column
        for column in summary_columns
        if column not in _STORE_RESULTS_FULLY_REPRODUCED_COLUMNS
    ]
    return {
        "schema_version": "1.0",
        "sheet": CALC_SHEET,
        "title_cell": _STORE_RESULTS_TITLE_CELL,
        "title": _optional_cell_text(calc_cells, _STORE_RESULTS_TITLE_CELL),
        "summary_rows": {
            "first_row": _STORE_RESULTS_SUMMARY_FIRST_ROW,
            "last_row": _STORE_RESULTS_SUMMARY_LAST_ROW,
            "row_count": (
                _STORE_RESULTS_SUMMARY_LAST_ROW
                - _STORE_RESULTS_SUMMARY_FIRST_ROW
                + 1
            ),
        },
        "scratch_rows": {
            "first_row": _STORE_RESULTS_SCRATCH_FIRST_ROW,
            "last_row": _STORE_RESULTS_SCRATCH_LAST_ROW,
            "note": (
                "Loose scratch labels and values between Store Results and the "
                "active model region; not part of Store Results."
            ),
        },
        "active_region": {
            "sheet": CALC_SHEET,
            "first_row": _STORE_RESULTS_ACTIVE_FIRST_ROW,
            "last_row": _STORE_RESULTS_ACTIVE_LAST_ROW,
            "trajectory_first_row": _STORE_RESULTS_TRAJECTORY_FIRST_ROW,
            "trajectory_last_row": _STORE_RESULTS_TRAJECTORY_LAST_ROW,
            "formula_cell_count": len(active_formula_refs),
            "formula_cell_ranges": _cell_ranges(active_formula_refs),
            "note": (
                "Active Calc headers, model trajectory, and auxiliary analysis "
                "formulas begin on row 39 and occupy rows 39:407; trajectory "
                "data occupy rows 40:400. Chart references target this active "
                "region, not the Store Results summaries on rows 2:29."
            ),
        },
        "row_roles": {
            str(row): role
            for row, role in sorted(_SCENARIO_ROW_ROLES.items())
            if _STORE_RESULTS_SUMMARY_FIRST_ROW <= row <= _STORE_RESULTS_SUMMARY_LAST_ROW
        },
        "row_labels": row_labels,
        "configuration_rows": list(_STORE_RESULTS_CONFIGURATION_ROWS),
        "blocks": blocks,
        "summary": {
            "block_count": len(blocks),
            "column_count": len(summary_columns),
            "columns": list(summary_columns),
            "distinct_column_count": len(grouped_columns),
            "duplicate_columns": duplicate_columns,
            "all_columns_distinct": not duplicate_columns,
            "named_scenario_column_count": len(named_columns),
            "named_scenario_columns": named_columns,
            "named_scenario_matches": named_matches,
            "exact_match_to_named_scenario_count": len(named_matches),
            "unnamed": True,
        },
        "classification": dict(_STORE_RESULTS_CLASSIFICATION),
        "reference_separation": {
            "summary_columns": list(summary_columns),
            "summary_rows_formula_cells": summary_formula_cells,
            "summary_rows_formula_free": not summary_formula_cells,
            "formula_references_to_summary_cells": formula_references,
            "defined_name_references_to_summary_cells": defined_name_references,
            "chart_references": chart_references,
            "chart_references_to_summary_cells": chart_references_to_summary,
            "no_formula_references_to_summary_cells": not formula_references,
            "no_defined_name_references_to_summary_cells": not defined_name_references,
            "no_chart_references_to_summary_cells": not chart_references_to_summary,
            "note": (
                "Store Results cells on rows 2:29 contain no formulas and are "
                "not referenced by Calc formulas, defined names, or chart "
                "series. The active model and charts use rows 39:407 "
                "(trajectory 40:400)."
            ),
        },
        "reproduction_status": {
            "basis": (
                "Observed under the current test-only workbook formula "
                "evaluator at recorded inputs; not an acceptance target."
            ),
            "tolerances": {
                "cash": "1e-6",
                "rate": "1e-12",
                "ltv": "1e-9",
            },
            "fully_reproduced_columns": list(
                _STORE_RESULTS_FULLY_REPRODUCED_COLUMNS
            ),
            "partially_reproduced_columns": partially_reproduced,
            "note": (
                "U and V reproduce every available reproduced formula row "
                "within tolerance. Every other Store Results column reproduces "
                "some rows but diverges on others, so its cached historical "
                "values remain evidence only and are not promoted to "
                "current-model acceptance targets."
            ),
        },
    }


def _date_range_from_fixture_text(fixture_text: str) -> str:
    rows = fixture_text.splitlines()
    if len(rows) < 2:
        raise ValueError("Fixture text is missing data rows")
    first_date = rows[1].split(",", 1)[0]
    last_date = rows[-1].split(",", 1)[0]
    return f"{first_date} to {last_date}"


def _provenance_1929_text(workbook_sha256: str, fixture_text: str) -> str:
    data = {
        "schema_version": "1.0",
        "source_file": EXPECTED_WORKBOOK_FILENAME,
        "source_sha256": workbook_sha256,
        "source_sheet": RETURN_DATA_SHEET,
        "source_rows": f"{RETURN_DATA_1929_FIRST_ROW}:{RETURN_DATA_1929_LAST_ROW}",
        "source_columns": {
            "date": "A (year) and B (month)",
            "cpi": "C",
            "spx_tr": "E",
            "bond_10y": "F",
            "ffr": "K",
            "spx": "D",
        },
        "date_range": _date_range_from_fixture_text(fixture_text),
        "observation_count": OBSERVATION_COUNT,
        "extraction_method": (
            "Direct cached-value extraction from XLSX XML; no formula "
            "re-evaluation. Numeric values are parsed and serialized through "
            "Python binary floats, preserving binary-double values while "
            "possibly reformatting cached text."
        ),
        "cohort_note": (
            "The 1929 scenario block records month 9 and year 1929 (BP2=9, "
            "BP3=1929). Following the same one-month workbook OFFSET "
            "convention as the 1965 block (B2=11, B3=1965 -> 1965-10), the "
            "effective 1929 cohort is 1929-08 through 1959-08: 360 withdrawal "
            "months plus a terminal valuation month. The 1929 scenario block "
            "does not store a separate offset cell; dates are recovered from "
            "the Return Data rows."
        ),
        "artifact_sha256": _sha256_text(fixture_text),
    }
    return json.dumps(data, indent=2) + "\n"


def _build_evidence(
    workbook_path: Path,
    workbook_sha256: str,
    calc_cells: dict[str, _Cell],
    return_cells: dict[str, _Cell],
    defined_names: dict[str, dict[str, object]],
    core_properties: dict[str, str],
    sheet_names: tuple[str, ...],
    case_study_1965_cells: dict[str, _Cell],
    case_study_1929_cells: dict[str, _Cell],
    chart_references: list[dict[str, object]],
    fixture_1929_text: str,
    provenance_1929_text: str,
    case_study_1965_text: str,
    case_study_1929_text: str,
    spec_text: str,
) -> dict[str, object]:
    constraints, unique_count = _constraints(calc_cells, defined_names)
    limits = _limits(calc_cells)
    defined = dict(sorted(defined_names.items()))
    historical_cached_summaries = _historical_store_results_evidence(
        calc_cells,
        chart_references,
        defined_names,
    )
    scenario_blocks = [
        _scenario_block_evidence(
            block_id,
            cohort,
            cohort_year,
            label_column,
            columns,
            calc_cells,
        )
        for block_id, cohort, cohort_year, label_column, columns in _SCENARIO_BLOCKS
    ]
    scenario_output_row_coverage = _scenario_output_row_coverage(calc_cells)
    existing_fixture_rows = _read_fixture_rows()
    fixture_1965_sha = _sha256(FIXTURE_PATH)
    fixture_1929_sha = _sha256_text(fixture_1929_text)
    cohorts: dict[str, object] = {
        "1965_10": {
            "cohort": "1965-10",
            "source_sheet": RETURN_DATA_SHEET,
            "return_data_first_row": RETURN_DATA_FIRST_ROW,
            "return_data_last_row": RETURN_DATA_LAST_ROW,
            "source_columns": {
                "date": "A (year) and B (month)",
                "cpi": "C",
                "spx_tr": "E",
                "bond_10y": "F",
                "ffr": "K",
                "spx": "D",
            },
            "date_range": (
                f"{existing_fixture_rows[0]['date']} to " f"{existing_fixture_rows[-1]['date']}"
            ),
            "observation_count": OBSERVATION_COUNT,
            "withdrawal_months": WITHDRAWAL_MONTHS,
            "input_fixture": {
                "path": str(FIXTURE_PATH.relative_to(REPO_ROOT)),
                "sha256": fixture_1965_sha,
                "provenance_path": str(
                    FIXTURE_PATH.with_name(
                        "part52_solver_workbook_1965_10.provenance.json"
                    ).relative_to(REPO_ROOT)
                ),
            },
            "case_study_sheet": CASE_STUDY_1965_SHEET,
            "case_study_fixture": {
                "path": str(CASE_STUDY_1965_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256_text(case_study_1965_text),
            },
            "scenario_block_ids": [
                "calc_1965_scenarios",
                "calc_1965_loan_alternatives",
            ],
            "cohort_note": (
                "The workbook OFFSET base maps Calc row 40 to Return Data "
                "row 1141 (1965-10). This is one month before the canonical "
                "A3 1965-11 anchor and must remain distinct."
            ),
        },
        "1929_08": {
            "cohort": "1929-08",
            "source_sheet": RETURN_DATA_SHEET,
            "return_data_first_row": RETURN_DATA_1929_FIRST_ROW,
            "return_data_last_row": RETURN_DATA_1929_LAST_ROW,
            "source_columns": {
                "date": "A (year) and B (month)",
                "cpi": "C",
                "spx_tr": "E",
                "bond_10y": "F",
                "ffr": "K",
                "spx": "D",
            },
            "date_range": _date_range_from_fixture_text(fixture_1929_text),
            "observation_count": OBSERVATION_COUNT,
            "withdrawal_months": WITHDRAWAL_MONTHS,
            "input_fixture": {
                "path": str(FIXTURE_1929_PATH.relative_to(REPO_ROOT)),
                "sha256": fixture_1929_sha,
                "provenance_path": str(PROVENANCE_1929_PATH.relative_to(REPO_ROOT)),
                "provenance_sha256": _sha256_text(provenance_1929_text),
            },
            "case_study_sheet": CASE_STUDY_1929_SHEET,
            "case_study_fixture": {
                "path": str(CASE_STUDY_1929_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256_text(case_study_1929_text),
            },
            "scenario_block_ids": ["calc_1929_scenarios"],
            "cohort_note": (
                "The 1929 scenario block records BP2=9 and BP3=1929. Following "
                "the same one-month OFFSET convention as the 1965 block, the "
                "effective cohort is 1929-08 through 1959-08 (360 withdrawal "
                "months plus a terminal valuation month), one month before "
                "the canonical 1929-09 anchor. The block does not store a "
                "separate offset cell."
            ),
        },
    }
    case_study_sheets = [
        _case_study_evidence(
            CASE_STUDY_1965_SHEET,
            "1965-10",
            case_study_1965_cells,
            CASE_STUDY_1965_PATH,
            case_study_1965_text,
        ),
        _case_study_evidence(
            CASE_STUDY_1929_SHEET,
            "1929-08",
            case_study_1929_cells,
            CASE_STUDY_1929_PATH,
            case_study_1929_text,
        ),
    ]
    return {
        "schema_version": "1.0",
        "workbook": {
            "source_file": EXPECTED_WORKBOOK_FILENAME,
            "sha256": workbook_sha256,
            "expected_sha256": EXPECTED_WORKBOOK_SHA256,
            "size_bytes": workbook_path.stat().st_size,
            "sheet_names": list(sheet_names),
            "core_properties": core_properties,
        },
        "extraction": {
            "tool": "tools/ern/extract_part52_solver_spec.py",
            "method": (
                "Direct cached-value and formula extraction from XLSX XML; "
                "no formula re-evaluation. Numeric values are serialized via "
                "Python binary float formatting."
            ),
            "numeric_serialization": (
                "Cached XML numeric text is preserved as raw_value and also "
                "parsed to binary floats for cached_value. Binary-double "
                "values are preserved, but some numeric cells may differ "
                "textually from the workbook's cached strings."
            ),
            "spec_fixture": {
                "path": str(SPEC_PATH.relative_to(REPO_ROOT)),
                "sha256": _sha256_text(spec_text),
                "research_metadata_note": (
                    "Legitimate research metadata that cannot be derived from "
                    "the workbook is preserved separately in "
                    "tests/fixtures/ern/part52_solver_grg_research_metadata.json."
                ),
            },
        },
        "cohorts": cohorts,
        "case_study_sheets": case_study_sheets,
        "historical_cached_summaries": historical_cached_summaries,
        "scenario_blocks": scenario_blocks,
        "solver_evidence": {
            "active_target": {
                "objective_cell": "B12",
                "objective_expression": "B5*B11/12",
                "decision_variables": ["B11", "B21"],
                "defined_names": defined,
                "constraints": constraints,
                "unique_constraint_count": unique_count,
                "duplicate_constraint_indices": [
                    int(str(item["stored_index"]))
                    for item in constraints
                    if item["duplicate_of"] is not None
                ],
                "limits": limits,
                "note": (
                    "The workbook stores one Solver target in Calc hidden "
                    "defined names; see part52_solver_workbook_spec.json for "
                    "decoded settings and residuals."
                ),
            },
            "additional_solver_targets": [],
            "additional_solver_target_note": (
                "No additional Solver defined names, objective cells, "
                "decision-variable bindings, or constraint definitions exist "
                "for the 1929/1965 scenario blocks, loan alternatives, or "
                "historical Store Results summary columns. Those blocks "
                "contain cached scenario results only; they do not establish "
                "independent Solver optimization targets."
            ),
        },
        "reproduction_evidence": {
            "scenario_formula_reproduction_assumptions": {
                "blank_input_defaults": {
                    "B22": "0",
                    "B23": "0",
                    "B24": "0",
                    "B25": "3",
                },
                "b25_display_label_codes": {
                    "Real SPX-TR": "3",
                    "PortfOnTrack": "4",
                },
                "notes": [
                    (
                        "Scenario summary cells are evaluated at the recorded "
                        "WR (row 11) and Borrow% (row 21) values."
                    ),
                    (
                        "Blank scenario input cells are interpreted with the "
                        "listed defaults because the workbook block omits "
                        "them; base cases draw every month under B23=0 and "
                        "B25=3."
                    ),
                    (
                        "Scenario reproduction is formula evaluation at "
                        "recorded inputs, not Solver optimization "
                        "reproduction."
                    ),
                ],
            },
            "scenario_output_row_coverage": scenario_output_row_coverage,
            "case_study_reproduction_assumptions": {
                "withdrawal_rate": "0.04",
                "borrow_pct": "0.25",
                "B22": "0",
                "B23": "0",
                "B24": "0",
                "B25": "3",
                "M34": "0.015",
                "rate_columns": {
                    "loan_0_5_over_ffr": {"B20": "0.005", "M36": "0"},
                    "loan_1_25_over_ffr": {"B20": "0.0125", "M36": "0"},
                    "loan_2_75_over_ffr": {"B20": "0.0275", "M36": "0"},
                    "loan_1_5_real": {"B20": "0.005", "M36": "1"},
                },
                "notes": [
                    (
                        "Case-study columns B:F are static cached workbook "
                        "values; the formula evaluator reproduces them from "
                        "the cohort inputs and these base-case assumptions."
                    ),
                    (
                        "Columns G:J are loan-to-portfolio ratios (numerator "
                        "loan column divided by portfolio column B); all G:J "
                        "cells in data rows 6..366 are formula cells, "
                        "represented in case_study_sheets[].formula_provenance "
                        "by shared-formula master definitions and dependent "
                        "cell ranges."
                    ),
                ],
            },
            "supported": {
                "active_solver_optimum": (
                    "Reproduced by the existing formula evaluator and "
                    "scan-and-refine/GRG-style solver support; see existing "
                    "Part 52 integration tests."
                ),
                "case_study_base_case_trajectories": (
                    "Both 1929-08..1959-08 and 1965-10..1995-10 case-study "
                    "sheets reproduce from the Return Data cohort inputs and "
                    "the formula evaluator at base-case WR 0.04 and Borrow "
                    "0.25 for the 0.5%/1.25%/2.75% over FFR and 1.5% M36 "
                    "rate assumptions."
                ),
                "scenario_summary_formula_evaluation": (
                    "All 19 recovered scenario summaries (8 1965 scenarios, 8 "
                    "1929 scenarios, and 3 1965 loan alternatives) preserve "
                    "their cached values. Formula evaluation reproduces rows "
                    "10, 12, 13, 14, 15, 16, 17, 18, 26, 27, and 29 where "
                    "present at recorded WR/Borrow% inputs using documented "
                    "blank-cell defaults, including baseline SWR (row 10) and "
                    "real IRR via Excel RATE (row 18). This is formula "
                    "reproduction, not Solver optimization reproduction."
                ),
            },
            "unsupported": [
                {
                    "target": "scenario_solver_optimization",
                    "reason": (
                        "Scenario blocks contain cached values only; no "
                        "per-scenario Solver defined names, decision-variable "
                        "bindings, constraints, or starting points exist."
                    ),
                },
                {
                    "target": "exact_frontline_grg_replay",
                    "reason": (
                        "The workbook has no iteration trail or starting "
                        "point; Frontline GRG internals are proprietary."
                    ),
                },
            ],
        },
        "non_goals": list(_NON_GOALS),
    }


def _constraints(
    calc_cells: dict[str, _Cell],
    defined_names: dict[str, dict[str, object]],
) -> tuple[list[dict[str, object]], int]:
    count = int(str(defined_names["solver_num"]["value"]))
    constraints: list[dict[str, object]] = []
    seen: dict[tuple[str, str, str], int] = {}
    for index in range(1, count + 1):
        lhs_reference = str(defined_names[f"solver_lhs{index}"]["value"])
        relation_code = int(str(defined_names[f"solver_rel{index}"]["value"]))
        rhs_reference = str(defined_names[f"solver_rhs{index}"]["value"])
        lhs_cell = _referenced_cell(lhs_reference)
        if lhs_cell is None:
            raise ValueError(f"Unexpected Solver LHS reference: {lhs_reference!r}")
        rhs_cell = _referenced_cell(rhs_reference)
        if rhs_cell is not None:
            rhs_value = _numeric(calc_cells, rhs_cell)
            rhs_label = rhs_cell
        else:
            rhs_value = Decimal(rhs_reference)
            rhs_label = rhs_reference
        relation = _RELATION_CODES[relation_code]
        key = (lhs_cell, relation, rhs_label)
        duplicate_of = seen.get(key)
        seen.setdefault(key, index)
        constraints.append(
            {
                "stored_index": index,
                "lhs_cell": lhs_cell,
                "lhs_value": _format_decimal(_numeric(calc_cells, lhs_cell)),
                "relation": relation,
                "rhs_cell": rhs_cell,
                "rhs_value": _format_decimal(rhs_value),
                "effective": (f"{lhs_cell} {relation} {rhs_label} ({rhs_value})"),
                "duplicate_of": duplicate_of,
            }
        )
    unique_count = len(
        {(item["lhs_cell"], item["relation"], item["rhs_cell"]) for item in constraints}
    )
    return constraints, unique_count


def _limits(
    calc_cells: dict[str, _Cell],
) -> dict[str, dict[str, str]]:
    return {
        "min_net_worth": {
            "cell": "V32",
            "value": _format_decimal(_numeric(calc_cells, "V32")),
        },
        "terminal_net_worth": {
            "cell": "V33",
            "value": _format_decimal(_numeric(calc_cells, "V33")),
        },
        "max_ltv": {
            "cell": "B28",
            "value": _format_decimal(_numeric(calc_cells, "B28")),
        },
        "borrow_pct_upper": {
            "cell": "solver_rhs5",
            "value": "1",
        },
    }


def _constraint_residuals(
    active: dict[str, str],
    secondary: dict[str, str],
    limits: dict[str, dict[str, str]],
    solver_precision: Decimal,
) -> dict[str, object]:
    active_wr = Decimal(active["B11"])
    secondary_wr = Decimal(secondary["BH11"])
    active_borrow = Decimal(active["B21"])
    secondary_borrow = Decimal(secondary["BH21"])
    terminal_target = Decimal(limits["terminal_net_worth"]["value"])
    min_net_worth_target = Decimal(limits["min_net_worth"]["value"])
    max_ltv = Decimal(limits["max_ltv"]["value"])
    active_terminal = Decimal(active["B16"])
    active_minimum = Decimal(active["B17"])
    active_ltv = Decimal(active["B29"])
    terminal_shortfall = terminal_target - active_terminal
    ltv_excess = active_ltv - max_ltv
    strictly_feasible = (
        active_terminal >= terminal_target
        and active_minimum >= min_net_worth_target
        and active_ltv <= max_ltv
        and active_borrow <= Decimal("1")
    )
    return {
        "solver_precision": _format_decimal(solver_precision),
        "solver_precision_interpretation": "unknown",
        "solver_precision_note": (
            "Available Frontline Solver documentation describes Constraint "
            "Precision as a tolerance on the difference between a constraint's "
            "calculated left-hand side and right-hand side. The workbook also "
            "enables automatic scaling (solver_scl=1), and the available "
            "sources do not establish the effective tolerance after scaling "
            "for these constraints. The interpretation is therefore recorded "
            "as unknown."
        ),
        "withdrawal_rate_delta_active_minus_secondary": _format_decimal(active_wr - secondary_wr),
        "borrow_pct_delta_active_minus_secondary": _format_decimal(
            active_borrow - secondary_borrow
        ),
        "monthly_consumption_delta_active_minus_secondary": (
            _format_decimal(Decimal(active["B12"]) - Decimal(secondary["BH12"]))
        ),
        "active_terminal_net_worth_shortfall": _format_decimal(terminal_shortfall),
        "active_max_ltv_excess": _format_decimal(ltv_excess),
        "active_is_strictly_feasible": strictly_feasible,
    }


def _model_names_from_label(label: str) -> dict[str, str]:
    names: dict[str, str] = {}
    for item in label.split(","):
        key, separator, value = item.partition("=")
        key = key.strip()
        value = value.strip()
        if not separator or key not in {"1", "2", "3", "4"} or not value:
            raise ValueError(f"Invalid B25 model label entry: {item!r}")
        if key in names:
            raise ValueError(f"Duplicate B25 model label key: {key!r}")
        names[key] = value
    missing = sorted({"1", "2", "3", "4"} - names.keys())
    if missing:
        raise ValueError(f"B25 model label is missing keys: {', '.join(missing)}")
    return names


def _b25_model_semantics(calc_cells: dict[str, _Cell]) -> dict[str, object]:
    label = _cell_text(calc_cells, "C25")
    names = _model_names_from_label(label)
    return {
        "cell": "B25",
        "label_cell": "C25",
        "label": label,
        "value": _cell_text(calc_cells, "B25"),
        "models": {
            "1": {
                "name": names["1"],
                "drawdown_cell": "AI",
                "draw_flag_cell": "AL",
                "repay_flag_cell": "AQ",
            },
            "2": {
                "name": names["2"],
                "drawdown_cell": "AJ",
                "draw_flag_cell": "AM",
                "repay_flag_cell": "AR",
            },
            "3": {
                "name": names["3"],
                "drawdown_cell": "AK",
                "draw_flag_cell": "AN",
                "repay_flag_cell": "AS",
            },
            "4": {
                "name": names["4"],
                "drawdown_cell": None,
                "draw_flag_cell": "AO",
                "repay_flag_cell": "AT",
                "solvency_cell": "AE",
                "on_track_cell": "AF",
            },
        },
        "selected_draw_cell": "AP",
        "selected_repay_cell": "AU",
        "selected_draw_alias_fields": ["draw_threshold_hit", "draw_flag"],
        "selected_repay_alias_fields": ["repay_signal", "repay_flag"],
    }


def _build_spec(
    workbook_path: Path,
    workbook_sha256: str,
    calc_cells: dict[str, _Cell],
    return_cells: dict[str, _Cell],
    defined_names: dict[str, dict[str, object]],
    core_properties: dict[str, str],
    sheet_names: tuple[str, ...],
    trajectory_sha256: str,
) -> dict[str, object]:
    input_rows = _read_fixture_rows()
    canonical_input = _canonical_input_text(return_cells)
    if canonical_input.encode("utf-8") != FIXTURE_PATH.read_bytes():
        raise ValueError("Input fixture does not match the workbook cached-value slice")
    active = {ref: _cell_text(calc_cells, ref) for ref in _ACTIVE_CELLS}
    secondary = {ref: _cell_text(calc_cells, ref) for ref in _SECONDARY_CELLS}
    constraints, unique_count = _constraints(calc_cells, defined_names)
    limits = _limits(calc_cells)
    solver_precision = Decimal(str(defined_names["solver_pre"]["value"]))
    formulas = {
        ref: _require_cell(calc_cells, ref).formula
        for ref in _FORMULA_CELLS
        if _require_cell(calc_cells, ref).formula is not None
    }
    defined = dict(sorted(defined_names.items()))
    workbook_inputs = {ref: _cell_text(calc_cells, ref) for ref in _WORKBOOK_INPUT_CELLS}
    return {
        "schema_version": "1.0",
        "article": {
            "title": ARTICLE_TITLE,
            "url": ARTICLE_URL,
            "published": ARTICLE_PUBLISHED,
            "modified": ARTICLE_MODIFIED,
        },
        "workbook": {
            "source_file": EXPECTED_WORKBOOK_FILENAME,
            "sha256": workbook_sha256,
            "expected_sha256": EXPECTED_WORKBOOK_SHA256,
            "size_bytes": workbook_path.stat().st_size,
            "sheet_names": list(sheet_names),
            "core_properties": core_properties,
        },
        "cohort": {
            "calc_first_data_row": CALC_FIRST_DATA_ROW,
            "calc_last_withdrawal_row": CALC_LAST_WITHDRAWAL_ROW,
            "calc_terminal_row": CALC_TERMINAL_ROW,
            "return_data_first_row": RETURN_DATA_FIRST_ROW,
            "return_data_last_row": RETURN_DATA_LAST_ROW,
            "offset_cell": "O3",
            "offset_value": _format_decimal(_numeric(calc_cells, "O3")),
            "start_date": input_rows[0]["date"],
            "end_date": input_rows[-1]["date"],
            "withdrawal_months": WITHDRAWAL_MONTHS,
            "observation_count": OBSERVATION_COUNT,
            "terminal_row_has_no_withdrawal": True,
            "note": (
                "The workbook OFFSET base maps Calc row 40 to Return Data "
                "row 1141 (1965-10). This is one month before the canonical "
                "A3 1965-11 anchor and must remain distinct."
            ),
        },
        "solver": {
            "defined_names": defined,
            "decoded": {
                "engine": {
                    "code": int(str(defined_names["solver_eng"]["value"])),
                    "name": _ENGINE_CODES[int(str(defined_names["solver_eng"]["value"]))],
                },
                "objective_sense": {
                    "code": int(str(defined_names["solver_typ"]["value"])),
                    "name": _OBJECTIVE_SENSE_CODES[int(str(defined_names["solver_typ"]["value"]))],
                },
                "non_negative": {
                    "code": int(str(defined_names["solver_neg"]["value"])),
                    "name": _NON_NEGATIVE_CODES[int(str(defined_names["solver_neg"]["value"]))],
                },
                "precision": _format_decimal(solver_precision),
                "convergence": _format_decimal(Decimal(str(defined_names["solver_cvg"]["value"]))),
                "max_iterations": str(defined_names["solver_itr"]["value"]),
                "max_time": str(defined_names["solver_tim"]["value"]),
            },
            "objective_cell": "B12",
            "objective_expression": "B5*B11/12",
            "decision_variables": ["B11", "B21"],
            "constraint_count": int(str(defined_names["solver_num"]["value"])),
            "unique_constraint_count": unique_count,
            "duplicate_constraint_indices": [
                int(str(item["stored_index"]))
                for item in constraints
                if item["duplicate_of"] is not None
            ],
            "constraints": constraints,
        },
        "workbook_inputs": workbook_inputs,
        "model_semantics": {
            "b25": _b25_model_semantics(calc_cells),
            "m34": {
                "cell": "M34",
                "value": _format_decimal(_numeric(calc_cells, "M34")),
            },
            "m35": {
                "cell": "M35",
                "formula": _require_cell(calc_cells, "M35").formula,
                "cached_value": _format_decimal(_numeric(calc_cells, "M35")),
            },
            "m36": {
                "cell": "M36",
                "value": _format_decimal(_numeric(calc_cells, "M36")),
                "role": (
                    "When M36=1, M41 uses M35; otherwise M41 uses the " "FFR/B20/CPI formula."
                ),
            },
            "solvency": {
                "annual_rate_inputs": {
                    "AE31": _format_decimal(_numeric(calc_cells, "AE31")),
                    "AE32": _format_decimal(_numeric(calc_cells, "AE32")),
                    "AE33": _format_decimal(_numeric(calc_cells, "AE33")),
                },
                "monthly_rate_cells": {
                    "AF35": _format_decimal(_numeric(calc_cells, "AF35")),
                    "AF36": _format_decimal(_numeric(calc_cells, "AF36")),
                },
                "fv_cell": "AE40",
                "on_track_cell": "AF40",
                "portfolio_draw_cell": "AO40",
                "portfolio_repay_cell": "AT40",
            },
        },
        "limits": limits,
        "recorded_active": active,
        "recorded_secondary_summary": secondary,
        "published": {
            "withdrawal_rate_display": "3.91%",
            "borrow_pct_display": "41.08%",
            "draw_months": 125,
            "repayment_months": 47,
        },
        "precision_comparison": _constraint_residuals(
            active,
            secondary,
            limits,
            solver_precision,
        ),
        "implementation_domain": {
            "withdrawal_rate_lower": "0",
            "withdrawal_rate_upper": "0.06",
            "borrow_pct_lower": "0",
            "borrow_pct_upper": "1",
            "note": (
                "The lower bounds are economic domain choices and the WR "
                "upper bound is an implementation search bound. They are "
                "not workbook constraints. The workbook has no lower bounds "
                "on B11 or B21 because Solver non-negativity is unchecked."
            ),
        },
        "formula_semantics": formulas,
        "input_fixture": {
            "path": str(FIXTURE_PATH.relative_to(REPO_ROOT)),
            "sha256": _sha256(FIXTURE_PATH),
            "canonical_source_slice_sha256": _sha256_text(canonical_input),
            "observation_count": len(input_rows),
            "date_range": (f"{input_rows[0]['date']} to {input_rows[-1]['date']}"),
            "columns": list(_FIXTURE_COLUMNS),
            "validation": "PASS",
        },
        "trajectory_fixture": {
            "path": str(TRAJECTORY_PATH.relative_to(REPO_ROOT)),
            "sha256": trajectory_sha256,
            "row_count": OBSERVATION_COUNT,
            "columns": list(_TRAJECTORY_COLUMNS),
        },
        "extraction": {
            "tool": "tools/ern/extract_part52_solver_spec.py",
            "method": (
                "Direct cached-value and formula extraction from XLSX XML; "
                "no formula re-evaluation. Numeric values are serialized via "
                "Python binary float formatting."
            ),
            "numeric_serialization": (
                "Cached XML numeric text is parsed to binary floats and "
                "serialized with Python's shortest round-trip representation. "
                "Binary-double values are preserved, but some numeric cells "
                "may differ textually from the workbook's cached strings."
            ),
            "input_fixture_validation": "PASS",
        },
        "non_goals": list(_NON_GOALS),
    }


def _extract(workbook_path: Path) -> _Extraction:
    workbook_sha256 = _sha256(workbook_path)
    if workbook_sha256 != EXPECTED_WORKBOOK_SHA256:
        raise ValueError(
            f"Workbook SHA-256 {workbook_sha256} does not match the "
            f"authorized value {EXPECTED_WORKBOOK_SHA256}"
        )
    with zipfile.ZipFile(workbook_path) as workbook:
        paths = _sheet_paths(workbook)
        defined_names = _defined_names(workbook)
        core_properties = _core_properties(workbook)
        shared_strings = _shared_strings(workbook)
        calc_cells = _collect_cells(workbook, paths[CALC_SHEET], shared_strings)
        return_cells = _collect_cells(workbook, paths[RETURN_DATA_SHEET], shared_strings)
        case_study_1965_cells = _collect_cells(
            workbook, paths[CASE_STUDY_1965_SHEET], shared_strings
        )
        case_study_1929_cells = _collect_cells(
            workbook, paths[CASE_STUDY_1929_SHEET], shared_strings
        )
        chart_references = _chart_references(workbook)
    trajectory = _trajectory_text(calc_cells, return_cells)
    trajectory_sha256 = _sha256_text(trajectory)
    spec = _build_spec(
        workbook_path,
        workbook_sha256,
        calc_cells,
        return_cells,
        defined_names,
        core_properties,
        tuple(paths),
        trajectory_sha256,
    )
    spec_text = _json_text(spec)
    fixture_1929_text = _canonical_input_text(
        return_cells,
        RETURN_DATA_1929_FIRST_ROW,
        RETURN_DATA_1929_LAST_ROW,
    )
    provenance_1929_text = _provenance_1929_text(
        workbook_sha256,
        fixture_1929_text,
    )
    case_study_1965_text = _case_study_text(case_study_1965_cells)
    case_study_1929_text = _case_study_text(case_study_1929_cells)
    evidence = _build_evidence(
        workbook_path,
        workbook_sha256,
        calc_cells,
        return_cells,
        defined_names,
        core_properties,
        tuple(paths),
        case_study_1965_cells,
        case_study_1929_cells,
        chart_references,
        fixture_1929_text,
        provenance_1929_text,
        case_study_1965_text,
        case_study_1929_text,
        spec_text,
    )
    return _Extraction(
        spec=spec,
        trajectory=trajectory,
        evidence=evidence,
        fixture_1929=fixture_1929_text,
        provenance_1929=provenance_1929_text,
        case_study_1965=case_study_1965_text,
        case_study_1929=case_study_1929_text,
    )


def _json_text(data: dict[str, object]) -> str:
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def _validate_existing(extraction: _Extraction) -> bool:
    checks = (
        (
            SPEC_PATH,
            _json_text(extraction.spec).encode("utf-8"),
            "specification artifact",
        ),
        (
            TRAJECTORY_PATH,
            extraction.trajectory.encode("utf-8"),
            "trajectory artifact",
        ),
        (
            FIXTURE_1929_PATH,
            extraction.fixture_1929.encode("utf-8"),
            "1929 cohort input fixture",
        ),
        (
            PROVENANCE_1929_PATH,
            extraction.provenance_1929.encode("utf-8"),
            "1929 cohort input provenance",
        ),
        (
            CASE_STUDY_1965_PATH,
            extraction.case_study_1965.encode("utf-8"),
            "1965 case-study trajectory fixture",
        ),
        (
            CASE_STUDY_1929_PATH,
            extraction.case_study_1929.encode("utf-8"),
            "1929 case-study trajectory fixture",
        ),
        (
            EVIDENCE_PATH,
            _json_text(extraction.evidence).encode("utf-8"),
            "workbook evidence fixture",
        ),
    )
    valid = True
    for path, expected, label in checks:
        if not path.exists():
            print(f"{label}: MISSING ({path})")
            valid = False
        elif path.read_bytes() != expected:
            print(f"{label}: FAIL ({path})")
            valid = False
        else:
            print(f"{label}: PASS ({path})")
    return valid


def _write_outputs(extraction: _Extraction) -> None:
    TRAJECTORY_PATH.write_text(extraction.trajectory, encoding="utf-8")
    SPEC_PATH.write_text(_json_text(extraction.spec), encoding="utf-8")
    FIXTURE_1929_PATH.write_text(extraction.fixture_1929, encoding="utf-8")
    PROVENANCE_1929_PATH.write_text(extraction.provenance_1929, encoding="utf-8")
    CASE_STUDY_1965_PATH.write_text(extraction.case_study_1965, encoding="utf-8")
    CASE_STUDY_1929_PATH.write_text(extraction.case_study_1929, encoding="utf-8")
    EVIDENCE_PATH.write_text(_json_text(extraction.evidence), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workbook",
        type=Path,
        required=True,
        help="Path to a Timing-Leverage-Calc.xlsx copy with the authorized SHA-256",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate the repository artifacts without writing anything",
    )
    args = parser.parse_args(argv)

    extraction = _extract(args.workbook)
    if args.validate_only:
        return 0 if _validate_existing(extraction) else 1
    _write_outputs(extraction)
    print(f"wrote {SPEC_PATH}")
    print(f"wrote {TRAJECTORY_PATH}")
    print(f"wrote {FIXTURE_1929_PATH}")
    print(f"wrote {PROVENANCE_1929_PATH}")
    print(f"wrote {CASE_STUDY_1965_PATH}")
    print(f"wrote {CASE_STUDY_1929_PATH}")
    print(f"wrote {EVIDENCE_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
