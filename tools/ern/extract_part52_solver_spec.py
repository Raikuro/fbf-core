"""Extract the Part 52 workbook Solver specification and cached trajectory.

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
import zipfile
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "tests" / "fixtures" / "ern"
FIXTURE_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1965_10.csv"
SPEC_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_spec.json"
TRAJECTORY_PATH = DEFAULT_OUTPUT_DIR / "part52_solver_workbook_1965_10_trajectory.csv"

EXPECTED_WORKBOOK_SHA256 = "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
EXPECTED_WORKBOOK_FILENAME = "Timing-Leverage-Calc.xlsx"
CALC_SHEET = "Calc"
RETURN_DATA_SHEET = "Return Data"
CALC_FIRST_DATA_ROW = 40
CALC_LAST_WITHDRAWAL_ROW = 399
CALC_TERMINAL_ROW = 400
RETURN_DATA_FIRST_ROW = 1141
RETURN_DATA_LAST_ROW = 1501
OBSERVATION_COUNT = 361
WITHDRAWAL_MONTHS = 360

ARTICLE_URL = (
    "https://earlyretirementnow.com/2022/03/21/timing-leverage-in-retirement-swr-series-part-52/"
)
ARTICLE_TITLE = "Timing Leverage in Retirement – SWR Series Part 52"
ARTICLE_PUBLISHED = "2022-03-21T08:00:00+00:00"
ARTICLE_MODIFIED = "2024-11-02T17:07:11+00:00"

_FIXTURE_COLUMNS = ("date", "cpi", "spx_tr", "bond_10y", "ffr", "spx")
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
    "B11",
    "B12",
    "B21",
    "B13",
    "B14",
    "B15",
    "B16",
    "B17",
    "B26",
    "B27",
    "B29",
)
_SECONDARY_CELLS = (
    "BH11",
    "BH12",
    "BH14",
    "BH15",
    "BH16",
    "BH17",
    "BH21",
    "BH26",
    "BH27",
    "BH29",
)
_FORMULA_CELLS = (
    "B12",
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
            "".join(
                child.text or ""
                for child in node.iter()
                if _local_name(child.tag) == "t"
            )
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
        for child in cell:
            name = _local_name(child.tag)
            if name == "v":
                raw_value = child.text
            elif name == "f":
                formula = child.text
                formula_type = child.get("t")
                shared_index = child.get("si")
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
) -> str:
    lines = [",".join(_FIXTURE_COLUMNS)]
    for row_number in range(RETURN_DATA_FIRST_ROW, RETURN_DATA_LAST_ROW + 1):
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
                    "When M36=1, M41 uses M35; otherwise M41 uses the "
                    "FFR/B20/CPI formula."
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
        "non_goals": [
            "Excel Solver/GRG iteration replay",
            "Proof of global optimality",
        ],
    }


def _extract(workbook_path: Path) -> tuple[dict[str, object], str]:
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
    return spec, trajectory


def _json_text(spec: dict[str, object]) -> str:
    return json.dumps(spec, indent=2, sort_keys=True) + "\n"


def _validate_existing(
    spec: dict[str, object],
    trajectory: str,
) -> bool:
    expected_spec = _json_text(spec).encode("utf-8")
    expected_trajectory = trajectory.encode("utf-8")
    checks = (
        (
            SPEC_PATH,
            expected_spec,
            "specification artifact",
        ),
        (
            TRAJECTORY_PATH,
            expected_trajectory,
            "trajectory artifact",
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


def _write_outputs(
    spec: dict[str, object],
    trajectory: str,
) -> None:
    TRAJECTORY_PATH.write_text(trajectory, encoding="utf-8")
    SPEC_PATH.write_text(_json_text(spec), encoding="utf-8")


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

    spec, trajectory = _extract(args.workbook)
    if args.validate_only:
        return 0 if _validate_existing(spec, trajectory) else 1
    _write_outputs(spec, trajectory)
    print(f"wrote {SPEC_PATH}")
    print(f"wrote {TRAJECTORY_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
