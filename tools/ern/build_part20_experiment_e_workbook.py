#!/usr/bin/env python3
"""Build the independently reproducible Experiment E Excel workbook.

The workbook uses article-derived inputs and live Excel formulas to calculate
all 18 published Experiment E anchors.  Published anchors live only on the
``Source`` sheet; ``Comparison`` references them only for matching.  Calculation
sheets (``Simulation``, ``Withdrawals``, ``Alternatives`` candidates) must not
depend on the published anchor values.

The authorized SWR_Toolbox_v2.0.xlsx workbook is the conceptual foundation for
the annual withdrawal-before-return recurrence and asset-level rebalancing
representation.  The original workbooks are never modified or redistributed by
this tool.

After writing formulas with openpyxl, the workbook is recalculated with a
headless LibreOffice process so the generated workbook carries cached values
while retaining its formulas. The output is a transient verification
instrument; it is not a repository deliverable or project dependency. The
default output and manifest live under the ignored build tree.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from openpyxl import Workbook  # type: ignore[import-untyped]
from openpyxl.styles import (  # type: ignore[import-untyped]
    Alignment,
    Border,
    Font,
    PatternFill,
    Side,
)
from openpyxl.workbook.defined_name import DefinedName  # type: ignore[import-untyped]
from openpyxl.worksheet.worksheet import Worksheet  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_OUTPUT = (
    _REPO_ROOT
    / "build"
    / "ern"
    / "part20_experiment_e"
    / "Experiment-E-Reproduction.xlsx"
)
_DEFAULT_MANIFEST = _DEFAULT_OUTPUT.with_name("manifest.json")
_PRIMARY_SOURCE = (
    _REPO_ROOT / "tests" / "fixtures" / "ern" / "part20_experiment_e_primary_source.json"
)

_SWR_WORKBOOK_SHA256 = "d393e898a918e179d381768b187c8d5b54f58050500190b9e69403321acdf2c6"
_TIMING_WORKBOOK_SHA256 = "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"

_SHEET_NAMES = (
    "Source",
    "Parameters",
    "Returns",
    "Simulation",
    "Withdrawals",
    "Comparison",
    "Alternatives",
)

_CASE_ORDER = ("E_BB_GP", "E_BB_STATIC", "E_BR_GP", "E_BR_STATIC")
_CASE_INFO = {
    "E_BB_GP": ("bear_bull", "gp_070_090_annual", "Bear→Bull", "Glidepath 70→90%"),
    "E_BB_STATIC": ("bear_bull", "static_080", "Bear→Bull", "Static 80%"),
    "E_BR_GP": ("bull_bear", "gp_070_090_annual", "Bull→Bear", "Glidepath 70→90%"),
    "E_BR_STATIC": ("bull_bear", "static_080", "Bull→Bear", "Static 80%"),
}

_BEAR_BULL_EQUITY = (
    Decimal("-0.30"),
    Decimal("-0.05"),
    Decimal("0.20"),
    Decimal("0.15"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
    Decimal("0.10"),
)
_BEAR_BULL_BONDS = (
    Decimal("0.08"),
    Decimal("0.05"),
    Decimal("-0.01"),
    Decimal("0.01"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
    Decimal("0.02"),
)
_SHARE_ANCHOR_METRICS = ("withdrawal_source_stock", "withdrawal_source_bond")
_WITHDRAWAL_ORDERINGS = ("ProRata", "StockFirst", "BondFirst", "RebalanceFirst")

_HEADER_FILL = PatternFill("solid", fgColor="D9E2F3")
_TITLE_FILL = PatternFill("solid", fgColor="1F4E78")
_SUBTITLE_FILL = PatternFill("solid", fgColor="DDEBF7")
_INPUT_FILL = PatternFill("solid", fgColor="FFF2CC")
_SOURCE_FILL = PatternFill("solid", fgColor="FCE4D6")
_CHECK_FILL = PatternFill("solid", fgColor="E2EFDA")
_THIN = Side(style="thin", color="BFBFBF")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


@dataclass(frozen=True, slots=True)
class _AnchorRecord:
    anchor_id: str
    case_id: str
    scenario: str
    strategy: str
    metric: str
    asset: str
    published: Decimal
    published_display: str
    unit: str
    quantum: Decimal
    half_quantum: Decimal
    table: str
    panel: str
    row_label: str
    column_label: str


def _anchor_case_id(scenario: str, strategy: str) -> str:
    mapping = {
        ("bear_bull", "gp_070_090_annual"): "E_BB_GP",
        ("bear_bull", "static_080"): "E_BB_STATIC",
        ("bull_bear", "gp_070_090_annual"): "E_BR_GP",
        ("bull_bear", "static_080"): "E_BR_STATIC",
    }
    return mapping[(scenario, strategy)]


def _anchor_asset(metric: str) -> str:
    return {
        "portfolio_y2": "Portfolio",
        "portfolio_y10": "Portfolio",
        "total_withdrawals": "Total",
        "withdrawal_source_stock": "Stock",
        "withdrawal_source_bond": "Bond",
    }[metric]


def _load_anchors() -> tuple[dict[str, Any], list[_AnchorRecord]]:
    raw: dict[str, Any] = json.loads(_PRIMARY_SOURCE.read_text(encoding="utf-8"))
    anchors: list[_AnchorRecord] = []
    for index, raw_anchor in enumerate(raw["anchors"], start=1):
        metric = str(raw_anchor["metric"])
        unit = str(raw_anchor["unit"])
        quantum = Decimal("1") if unit == "usd" else Decimal("0.1")
        source = raw_anchor["source"]
        anchors.append(
            _AnchorRecord(
                anchor_id=f"E{index:02d}",
                case_id=_anchor_case_id(str(raw_anchor["scenario"]), str(raw_anchor["strategy"])),
                scenario=str(raw_anchor["scenario"]),
                strategy=str(raw_anchor["strategy"]),
                metric=metric,
                asset=_anchor_asset(metric),
                published=Decimal(str(raw_anchor["published"])),
                published_display=str(source["printed"]),
                unit=unit,
                quantum=quantum,
                half_quantum=quantum / Decimal("2"),
                table=str(source["table"]),
                panel=str(source["panel"]),
                row_label=str(source["row"]),
                column_label=str(source["column"]),
            )
        )
    if len(anchors) != 18:
        raise ValueError(f"Expected 18 published anchors, found {len(anchors)}")
    return raw, anchors


def _title(ws: Worksheet, title: str, note: str, max_col: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    cell = ws.cell(row=1, column=1, value=title)
    cell.font = Font(bold=True, size=14, color="FFFFFF")
    cell.fill = _TITLE_FILL
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    note_cell = ws.cell(row=2, column=1, value=note)
    note_cell.font = Font(italic=True, color="404040")
    note_cell.fill = _SUBTITLE_FILL
    note_cell.alignment = Alignment(wrap_text=True, vertical="center")
    ws.row_dimensions[2].height = 36


def _header(ws: Worksheet, row: int, values: list[str]) -> None:
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.font = Font(bold=True)
        cell.fill = _HEADER_FILL
        cell.border = _BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 34


def _style_range(
    ws: Worksheet,
    min_row: int,
    max_row: int,
    min_col: int,
    max_col: int,
    *,
    number_formats: dict[int, str] | None = None,
    fill: PatternFill | None = None,
) -> None:
    for row in ws.iter_rows(min_row=min_row, max_row=max_row, min_col=min_col, max_col=max_col):
        for cell in row:
            cell.border = _BORDER
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if fill is not None:
                cell.fill = fill
            if number_formats and cell.column in number_formats:
                cell.number_format = number_formats[cell.column]


def _set_widths(ws: Worksheet, widths: dict[str, float]) -> None:
    for column, width in widths.items():
        ws.column_dimensions[column].width = width


def _add_name(wb: Workbook, name: str, reference: str) -> None:
    wb.defined_names.add(DefinedName(name, attr_text=reference))


def _build_source_sheet(
    wb: Workbook, raw_source: dict[str, Any], anchors: list[_AnchorRecord]
) -> None:
    ws = wb.create_sheet("Source")
    _title(
        ws,
        "Experiment E — Published Source Anchors (ERN Part 20 Tables 01/05)",
        "External published reference values only. Calculation sheets must not "
        "use these cells except matching in Comparison/Alternatives.",
        15,
    )
    _header(
        ws,
        4,
        [
            "Anchor ID",
            "Case ID",
            "Scenario",
            "Strategy",
            "Metric",
            "Asset",
            "Published Value",
            "Published Display",
            "Unit",
            "Display Quantum",
            "Half Quantum",
            "Source Table",
            "Source Panel",
            "Source Row",
            "Source Column",
        ],
    )
    for offset, anchor in enumerate(anchors):
        row = 5 + offset
        values: list[object] = [
            anchor.anchor_id,
            anchor.case_id,
            anchor.scenario,
            anchor.strategy,
            anchor.metric,
            anchor.asset,
            float(anchor.published),
            anchor.published_display,
            anchor.unit,
            float(anchor.quantum),
            float(anchor.half_quantum),
            anchor.table,
            anchor.panel,
            anchor.row_label,
            anchor.column_label,
        ]
        for col, value in enumerate(values, start=1):
            ws.cell(row=row, column=col, value=value)
    _style_range(
        ws,
        5,
        22,
        1,
        15,
        number_formats={7: "#,##0.00", 10: "0.00", 11: "0.00"},
        fill=_SOURCE_FILL,
    )
    for row in range(5, 23):
        ws.cell(row=row, column=7).number_format = "#,##0.00"
        if ws.cell(row=row, column=9).value == "usd":
            ws.cell(row=row, column=7).number_format = "#,##0"
    _set_widths(
        ws,
        {
            "A": 11,
            "B": 15,
            "C": 13,
            "D": 21,
            "E": 26,
            "F": 11,
            "G": 16,
            "H": 17,
            "I": 14,
            "J": 15,
            "K": 13,
            "L": 13,
            "M": 13,
            "N": 13,
            "O": 38,
        },
    )
    ws.freeze_panes = "A5"

    source = raw_source["source"]
    tables = source["tables"]
    notes = [
        (
            "Primary source",
            f"{source['title']} — {source['publisher']}, {source['published_date']}",
        ),
        ("Article URL", source["url"]),
        (
            "Table 01 image",
            f"{tables['Table 01']['image_url']} (SHA-256 {tables['Table 01']['image_sha256']})",
        ),
        (
            "Table 05 image",
            f"{tables['Table 05']['image_url']} (SHA-256 {tables['Table 05']['image_sha256']})",
        ),
        (
            "Reconciliation",
            "Table 01 Year 1 glidepath source row is recorded in "
            "tests/fixtures/ern/part20_experiment_e_primary_source.json.",
        ),
        (
            "Workbook provenance",
            "Original workbooks remain unmodified; the generated manifest "
            "accompanies the transient workbook.",
        ),
    ]
    for offset, (label, value) in enumerate(notes):
        row = 25 + offset
        ws.cell(row=row, column=1, value=label).font = Font(bold=True)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=15)
        ws.cell(row=row, column=2, value=value).alignment = Alignment(wrap_text=True)


def _build_parameters_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Parameters")
    _title(
        ws,
        "Experiment E — Parameters and Case Definitions",
        "Yellow cells are editable inputs. Article assumptions drive the "
        "published-table reproduction; the ordering selector changes gross-sale "
        "mechanics only.",
        4,
    )
    _header(ws, 4, ["Assumption / Parameter", "Value", "Unit", "Source / role"])
    parameters: list[tuple[str, object, str, str]] = [
        ("Initial portfolio value", 1000000, "USD", "Article case assumptions; initial wealth"),
        (
            "Initial annual withdrawal",
            35000,
            "USD",
            "Article case assumptions; beginning of Year 1",
        ),
        ("Annual withdrawal escalation", 0.02, "rate", "Article case assumptions; 2% per year"),
        ("Horizon", 10, "years", "Article case assumptions; 10 annual periods"),
        ("Withdrawal timing", "Beginning of year", "text", "Article case assumptions"),
        ("Rebalance timing", "Annual at withdrawal", "text", "Article rebalancing statement"),
        (
            "Expense ratio (table convention)",
            0,
            "rate",
            "Fee-free Experiment E Table 01/05 reproduction",
        ),
        ("Static equity allocation", 0.80, "weight", "Table 01/05 static strategy"),
        ("Glidepath starting equity", 0.70, "weight", "Table 01/05 glidepath strategy"),
        (
            "Glidepath annual equity step",
            0.02,
            "weight/year",
            "2 percentage points per annual rebalance",
        ),
        ("Glidepath equity cap", 0.90, "weight", "Glidepath target endpoint / cap"),
        ("USD display quantum", 1, "USD", "Canonical unit usd"),
        ("Percent display quantum", 0.1, "percentage points", "Canonical unit percent_1dp"),
        ("USD half-quantum", 0.5, "USD", "Classification threshold for usd"),
        (
            "Percent half-quantum",
            0.05,
            "percentage points",
            "Classification threshold for percent_1dp",
        ),
        (
            "Selected withdrawal ordering",
            "ProRata",
            "choice",
            "Gross-sale mechanics: ProRata, StockFirst, BondFirst, or RebalanceFirst",
        ),
    ]
    for offset, (name, value, unit, source) in enumerate(parameters):
        row = 5 + offset
        ws.cell(row=row, column=1, value=name)
        ws.cell(row=row, column=2, value=value)
        ws.cell(row=row, column=3, value=unit)
        ws.cell(row=row, column=4, value=source)
    _style_range(
        ws,
        5,
        20,
        1,
        4,
        number_formats={2: "0.0000"},
    )
    for row in range(5, 21):
        cell = ws.cell(row=row, column=2)
        cell.fill = _INPUT_FILL
        if row in (5,) or row == 6:
            cell.number_format = "#,##0"
        elif row in (7, 11, 12, 13, 14, 15):
            cell.number_format = "0.00%"
        elif row == 16:
            cell.number_format = "0"
        elif row in (17, 19) or row == 18:
            cell.number_format = "0.00"
    ws.cell(row=20, column=2).fill = _INPUT_FILL
    from openpyxl.worksheet.datavalidation import (  # type: ignore[import-untyped]
        DataValidation,
    )

    ordering_validation = DataValidation(
        type="list",
        formula1='"ProRata,StockFirst,BondFirst,RebalanceFirst"',
        allow_blank=False,
    )
    ordering_validation.error = "Choose ProRata, StockFirst, BondFirst, or RebalanceFirst"
    ordering_validation.errorTitle = "Invalid withdrawal ordering"
    ws.add_data_validation(ordering_validation)
    ordering_validation.add("B20")

    for name, row, col in (
        ("InitialWealth", 5, "B"),
        ("InitialWithdrawal", 6, "B"),
        ("WithdrawalEscalation", 7, "B"),
        ("HorizonYears", 8, "B"),
        ("ExpenseRatio", 11, "B"),
        ("StaticEquity", 12, "B"),
        ("GlidepathStart", 13, "B"),
        ("GlidepathStep", 14, "B"),
        ("GlidepathCap", 15, "B"),
        ("UsdQuantum", 16, "B"),
        ("PercentQuantum", 17, "B"),
        ("UsdHalfQuantum", 18, "B"),
        ("PercentHalfQuantum", 19, "B"),
        ("SelectedOrdering", 20, "B"),
    ):
        _add_name(wb, name, f"Parameters!${col}${row}")

    ws.cell(row=22, column=1, value="Case definitions").font = Font(bold=True, size=12)
    _header(ws, 23, ["Case ID", "Scenario Code", "Strategy Code", "Human-readable case"])
    for offset, case_id in enumerate(_CASE_ORDER):
        row = 24 + offset
        scenario, strategy, scenario_label, strategy_label = _CASE_INFO[case_id]
        ws.cell(row=row, column=1, value=case_id)
        ws.cell(row=row, column=2, value=scenario)
        ws.cell(row=row, column=3, value=strategy)
        ws.cell(row=row, column=4, value=f"{scenario_label} — {strategy_label}")
    _style_range(ws, 24, 27, 1, 4)
    ws.cell(row=29, column=1, value="Glidepath target schedule by simulation year").font = Font(
        bold=True, size=12
    )
    ws.cell(
        row=30,
        column=1,
        value=(
            "Target equity = IF(strategy=static_080, StaticEquity, "
            "MIN(GlidepathCap, GlidepathStart + GlidepathStep*(Year-1))). "
            "Over the 10-year horizon the glidepath rows are 70%, 72%, ..., 88%; "
            "the 90% cap becomes binding only after the published horizon."
        ),
    )
    ws.merge_cells(start_row=30, start_column=1, end_row=30, end_column=4)
    ws.cell(row=30, column=1).alignment = Alignment(wrap_text=True)
    ws.row_dimensions[30].height = 48
    _set_widths(ws, {"A": 34, "B": 20, "C": 18, "D": 70})
    ws.freeze_panes = "A5"


def _build_returns_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Returns")
    _title(
        ws,
        "Experiment E — Annual Return Inputs (Article Tables 01 and 05)",
        "Article-derived stylized annual returns. Table 05 reverses the Table 01 "
        "annual return order; years are annual periods.",
        6,
    )
    _header(
        ws,
        4,
        [
            "Simulation Year",
            "Bear→Bull Equity",
            "Bear→Bull Bonds",
            "Bull→Bear Equity",
            "Bull→Bear Bonds",
            "Direction / source note",
        ],
    )
    for year in range(1, 11):
        row = 4 + year
        ws.cell(row=row, column=1, value=year)
        ws.cell(row=row, column=2, value=float(_BEAR_BULL_EQUITY[year - 1]))
        ws.cell(row=row, column=3, value=float(_BEAR_BULL_BONDS[year - 1]))
        ws.cell(
            row=row,
            column=4,
            value=f"=INDEX($B$5:$B$14,11-$A{row})",
        )
        ws.cell(
            row=row,
            column=5,
            value=f"=INDEX($C$5:$C$14,11-$A{row})",
        )
        ws.cell(
            row=row,
            column=6,
            value=(
                "Table 01 Bear→Bull annual returns"
                if year == 1
                else "Table 05 uses the same annual return tuple reversed" if year == 10 else ""
            ),
        )
    _style_range(ws, 5, 14, 1, 6, number_formats={2: "0.00%", 3: "0.00%", 4: "0.00%", 5: "0.00%"})
    for row in range(5, 15):
        ws.cell(row=row, column=2).fill = _INPUT_FILL
        ws.cell(row=row, column=3).fill = _INPUT_FILL
    _set_widths(ws, {"A": 16, "B": 18, "C": 18, "D": 18, "E": 18, "F": 56})
    ws.freeze_panes = "A5"


def _build_simulation_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Simulation")
    _title(
        ws,
        "Experiment E — Annual Portfolio Simulation",
        "Beginning-of-year withdrawal, rebalance to that year's target, then annual "
        "returns. All monetary/result cells are live formulas.",
        25,
    )
    _header(
        ws,
        4,
        [
            "Case ID",
            "Scenario",
            "Strategy",
            "Year",
            "Equity Return",
            "Bond Return",
            "Target Equity Weight",
            "Target Bond Weight",
            "Pre-Withdrawal Stock",
            "Pre-Withdrawal Bond",
            "Pre-Withdrawal Total",
            "Withdrawal",
            "Fee Deduction",
            "Post-Withdrawal Total",
            "Post-Rebalance Stock",
            "Post-Rebalance Bond",
            "Net Stock Funding",
            "Net Bond Funding",
            "End Stock",
            "End Bond",
            "End Portfolio",
            "Actual Pre-Withdrawal Equity Weight",
            "Actual Pre-Withdrawal Bond Weight",
            "Funding Reconciliation",
            "Post-Rebalance Weight Check",
        ],
    )
    row = 5
    for case_id in _CASE_ORDER:
        scenario, strategy, _scenario_label, _strategy_label = _CASE_INFO[case_id]
        for year in range(1, 11):
            ws.cell(row=row, column=1, value=case_id)
            ws.cell(row=row, column=2, value=scenario)
            ws.cell(row=row, column=3, value=strategy)
            ws.cell(row=row, column=4, value=year)
            ws.cell(
                row=row,
                column=5,
                value=(
                    f'=IF($B{row}="bear_bull",'
                    f"INDEX(Returns!$B$5:$B$14,$D{row}),"
                    f"INDEX(Returns!$D$5:$D$14,$D{row}))"
                ),
            )
            ws.cell(
                row=row,
                column=6,
                value=(
                    f'=IF($B{row}="bear_bull",'
                    f"INDEX(Returns!$C$5:$C$14,$D{row}),"
                    f"INDEX(Returns!$E$5:$E$14,$D{row}))"
                ),
            )
            ws.cell(
                row=row,
                column=7,
                value=(
                    f'=IF($C{row}="static_080",StaticEquity,'
                    f"MIN(GlidepathCap,GlidepathStart+GlidepathStep*($D{row}-1)))"
                ),
            )
            ws.cell(row=row, column=8, value=f"=1-$G{row}")
            if year == 1:
                ws.cell(row=row, column=9, value=f"=InitialWealth*$G{row}")
                ws.cell(row=row, column=10, value=f"=InitialWealth*$H{row}")
            else:
                ws.cell(row=row, column=9, value=f"=$S{row - 1}")
                ws.cell(row=row, column=10, value=f"=$T{row - 1}")
            ws.cell(row=row, column=11, value=f"=$I{row}+$J{row}")
            ws.cell(
                row=row,
                column=12,
                value=f"=InitialWithdrawal*(1+WithdrawalEscalation)^($D{row}-1)",
            )
            ws.cell(row=row, column=13, value=f"=$K{row}*ExpenseRatio")
            ws.cell(row=row, column=14, value=f"=$K{row}-$L{row}-$M{row}")
            ws.cell(row=row, column=15, value=f"=$N{row}*$G{row}")
            ws.cell(row=row, column=16, value=f"=$N{row}*$H{row}")
            ws.cell(row=row, column=17, value=f"=$I{row}-$O{row}")
            ws.cell(row=row, column=18, value=f"=$J{row}-$P{row}")
            ws.cell(row=row, column=19, value=f"=$O{row}*(1+$E{row})")
            ws.cell(row=row, column=20, value=f"=$P{row}*(1+$F{row})")
            ws.cell(row=row, column=21, value=f"=$S{row}+$T{row}")
            ws.cell(row=row, column=22, value=f"=IF($K{row}=0,0,$I{row}/$K{row})")
            ws.cell(row=row, column=23, value=f"=IF($K{row}=0,0,$J{row}/$K{row})")
            ws.cell(row=row, column=24, value=f"=$Q{row}+$R{row}-$L{row}-$M{row}")
            ws.cell(row=row, column=25, value=f"=IF($N{row}=0,0,$O{row}/$N{row})-$G{row}")
            row += 1
    _style_range(
        ws,
        5,
        44,
        1,
        25,
        number_formats={
            5: "0.00%",
            6: "0.00%",
            7: "0.00%",
            8: "0.00%",
            9: "#,##0.00",
            10: "#,##0.00",
            11: "#,##0.00",
            12: "#,##0.00",
            13: "#,##0.00",
            14: "#,##0.00",
            15: "#,##0.00",
            16: "#,##0.00",
            17: "#,##0.00",
            18: "#,##0.00",
            19: "#,##0.00",
            20: "#,##0.00",
            21: "#,##0.00",
            22: "0.0000%",
            23: "0.0000%",
            24: "0.00000000",
            25: "0.00000000",
        },
    )
    for row in range(5, 45):
        ws.cell(row=row, column=24).fill = _CHECK_FILL
        ws.cell(row=row, column=25).fill = _CHECK_FILL
    _set_widths(
        ws,
        {
            "A": 15,
            "B": 12,
            "C": 19,
            "D": 7,
            "E": 12,
            "F": 12,
            "G": 12,
            "H": 12,
            "I": 16,
            "J": 16,
            "K": 16,
            "L": 13,
            "M": 12,
            "N": 16,
            "O": 16,
            "P": 16,
            "Q": 15,
            "R": 15,
            "S": 15,
            "T": 15,
            "U": 15,
            "V": 17,
            "W": 17,
            "X": 18,
            "Y": 19,
        },
    )
    ws.freeze_panes = "E5"


def _build_withdrawals_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Withdrawals")
    _title(
        ws,
        "Experiment E — Withdrawals, Rebalancing, and Funding Sources",
        "Asset-level sequencing honors the selected gross-withdrawal ordering. "
        "Net asset funding is pre-withdrawal value minus post-withdrawal target "
        "value and is invariant to ordering.",
        29,
    )
    _header(
        ws,
        4,
        [
            "Case ID",
            "Year",
            "Pre-Withdrawal Stock",
            "Pre-Withdrawal Bond",
            "Pre-Withdrawal Total",
            "Withdrawal",
            "Fee",
            "Total Outflow",
            "Target Equity Weight",
            "Target Bond Weight",
            "Pre-Withdrawal Rebalance Stock Adj",
            "Pre-Withdrawal Rebalance Bond Adj",
            "Stock After Pre-Rebalance",
            "Bond After Pre-Rebalance",
            "Gross Stock Sale",
            "Gross Bond Sale",
            "Stock After Sale",
            "Bond After Sale",
            "Post-Withdrawal Rebalance Stock Adj",
            "Post-Withdrawal Rebalance Bond Adj",
            "Post-Rebalance Stock",
            "Post-Rebalance Bond",
            "Net Stock Funding",
            "Net Bond Funding",
            "Funding Reconciliation",
            "Post-Rebalance Stock Check",
            "Post-Rebalance Bond Check",
            "Ordering Applied",
            "Target Stock Weight Check",
        ],
    )
    for row in range(5, 45):
        ws.cell(row=row, column=1, value=f"=Simulation!A{row}")
        ws.cell(row=row, column=2, value=f"=Simulation!D{row}")
        ws.cell(row=row, column=3, value=f"=Simulation!I{row}")
        ws.cell(row=row, column=4, value=f"=Simulation!J{row}")
        ws.cell(row=row, column=5, value=f"=Simulation!K{row}")
        ws.cell(row=row, column=6, value=f"=Simulation!L{row}")
        ws.cell(row=row, column=7, value=f"=Simulation!M{row}")
        ws.cell(row=row, column=8, value=f"=$F{row}+$G{row}")
        ws.cell(row=row, column=9, value=f"=Simulation!G{row}")
        ws.cell(row=row, column=10, value=f"=Simulation!H{row}")
        ws.cell(
            row=row,
            column=11,
            value=f'=IF(SelectedOrdering="RebalanceFirst",$E{row}*$I{row}-$C{row},0)',
        )
        ws.cell(
            row=row,
            column=12,
            value=f'=IF(SelectedOrdering="RebalanceFirst",$E{row}*$J{row}-$D{row},0)',
        )
        ws.cell(row=row, column=13, value=f"=$C{row}+$K{row}")
        ws.cell(row=row, column=14, value=f"=$D{row}+$L{row}")
        ws.cell(
            row=row,
            column=15,
            value=(
                f'=IF(SelectedOrdering="RebalanceFirst",$H{row}*$I{row},'
                f'IF(SelectedOrdering="ProRata",$H{row}*$M{row}/$E{row},'
                f'IF(SelectedOrdering="StockFirst",MIN($M{row},$H{row}),'
                f"$H{row}-MIN($N{row},$H{row}))))"
            ),
        )
        ws.cell(row=row, column=16, value=f"=$H{row}-$O{row}")
        ws.cell(row=row, column=17, value=f"=$M{row}-$O{row}")
        ws.cell(row=row, column=18, value=f"=$N{row}-$P{row}")
        ws.cell(
            row=row,
            column=19,
            value=(
                f'=IF(SelectedOrdering="RebalanceFirst",0,' f"($E{row}-$H{row})*$I{row}-$Q{row})"
            ),
        )
        ws.cell(
            row=row,
            column=20,
            value=(
                f'=IF(SelectedOrdering="RebalanceFirst",0,' f"($E{row}-$H{row})*$J{row}-$R{row})"
            ),
        )
        ws.cell(row=row, column=21, value=f"=$Q{row}+$S{row}")
        ws.cell(row=row, column=22, value=f"=$R{row}+$T{row}")
        ws.cell(row=row, column=23, value=f"=$C{row}-$U{row}")
        ws.cell(row=row, column=24, value=f"=$D{row}-$V{row}")
        ws.cell(row=row, column=25, value=f"=$W{row}+$X{row}-$H{row}")
        ws.cell(row=row, column=26, value=f"=$U{row}-Simulation!O{row}")
        ws.cell(row=row, column=27, value=f"=$V{row}-Simulation!P{row}")
        ws.cell(row=row, column=28, value="=SelectedOrdering")
        ws.cell(
            row=row,
            column=29,
            value=f"=IF($E{row}-$H{row}=0,0,$U{row}/($E{row}-$H{row})-$I{row})",
        )
    _style_range(
        ws,
        5,
        44,
        1,
        29,
        number_formats={
            3: "#,##0.00",
            4: "#,##0.00",
            5: "#,##0.00",
            6: "#,##0.00",
            7: "#,##0.00",
            8: "#,##0.00",
            9: "0.00%",
            10: "0.00%",
            11: "#,##0.00",
            12: "#,##0.00",
            13: "#,##0.00",
            14: "#,##0.00",
            15: "#,##0.00",
            16: "#,##0.00",
            17: "#,##0.00",
            18: "#,##0.00",
            19: "#,##0.00",
            20: "#,##0.00",
            21: "#,##0.00",
            22: "#,##0.00",
            23: "#,##0.00",
            24: "#,##0.00",
            25: "0.00000000",
            26: "0.00000000",
            27: "0.00000000",
            29: "0.00000000",
        },
    )
    for row in range(5, 45):
        for col in (25, 26, 27, 29):
            ws.cell(row=row, column=col).fill = _CHECK_FILL

    ws.cell(row=46, column=1, value="Cumulative totals by case (selected ordering)").font = Font(
        bold=True, size=12
    )
    _header(
        ws,
        47,
        [
            "Case ID",
            "Scenario",
            "Strategy",
            "Total Withdrawals",
            "Total Fees",
            "Net Stock Funding",
            "Net Bond Funding",
            "Net Stock Share %",
            "Net Bond Share %",
            "Funding Reconciliation",
            "Gross Stock Sale",
            "Gross Bond Sale",
            "Gross Stock Share %",
            "Gross Bond Share %",
            "Ordering Applied",
        ],
    )
    for offset, case_id in enumerate(_CASE_ORDER):
        row = 48 + offset
        scenario, strategy, _scenario_label, _strategy_label = _CASE_INFO[case_id]
        ws.cell(row=row, column=1, value=case_id)
        ws.cell(row=row, column=2, value=scenario)
        ws.cell(row=row, column=3, value=strategy)
        ws.cell(row=row, column=4, value=f"=SUMIFS($F$5:$F$44,$A$5:$A$44,$A{row})")
        ws.cell(row=row, column=5, value=f"=SUMIFS($G$5:$G$44,$A$5:$A$44,$A{row})")
        ws.cell(row=row, column=6, value=f"=SUMIFS($W$5:$W$44,$A$5:$A$44,$A{row})")
        ws.cell(row=row, column=7, value=f"=SUMIFS($X$5:$X$44,$A$5:$A$44,$A{row})")
        ws.cell(row=row, column=8, value=f"=IF($D{row}=0,0,$F{row}/$D{row}*100)")
        ws.cell(row=row, column=9, value=f"=IF($D{row}=0,0,$G{row}/$D{row}*100)")
        ws.cell(row=row, column=10, value=f"=$F{row}+$G{row}-$D{row}-$E{row}")
        ws.cell(row=row, column=11, value=f"=SUMIFS($O$5:$O$44,$A$5:$A$44,$A{row})")
        ws.cell(row=row, column=12, value=f"=SUMIFS($P$5:$P$44,$A$5:$A$44,$A{row})")
        ws.cell(
            row=row,
            column=13,
            value=f"=IF(($D{row}+$E{row})=0,0,$K{row}/($D{row}+$E{row})*100)",
        )
        ws.cell(
            row=row,
            column=14,
            value=f"=IF(($D{row}+$E{row})=0,0,$L{row}/($D{row}+$E{row})*100)",
        )
        ws.cell(row=row, column=15, value="=SelectedOrdering")
    _style_range(
        ws,
        48,
        51,
        1,
        15,
        number_formats={
            4: "#,##0.00",
            5: "#,##0.00",
            6: "#,##0.00",
            7: "#,##0.00",
            8: "0.0000",
            9: "0.0000",
            10: "0.00000000",
            11: "#,##0.00",
            12: "#,##0.00",
            13: "0.0000",
            14: "0.0000",
        },
    )
    for row in range(48, 52):
        ws.cell(row=row, column=10).fill = _CHECK_FILL

    ws.cell(
        row=53,
        column=1,
        value="All gross-withdrawal ordering alternatives (per year)",
    ).font = Font(bold=True, size=12)
    _header(
        ws,
        54,
        [
            "Case ID",
            "Year",
            "Pre-Withdrawal Stock",
            "Pre-Withdrawal Bond",
            "Pre-Withdrawal Total",
            "Total Outflow",
            "Target Equity Weight",
            "Gross Stock Sale ProRata",
            "Gross Stock Sale StockFirst",
            "Gross Stock Sale BondFirst",
            "Gross Stock Sale RebalanceFirst",
        ],
    )
    for offset in range(40):
        helper_row = 55 + offset
        sim_row = 5 + offset
        ws.cell(row=helper_row, column=1, value=f"=Simulation!A{sim_row}")
        ws.cell(row=helper_row, column=2, value=f"=Simulation!D{sim_row}")
        ws.cell(row=helper_row, column=3, value=f"=Simulation!I{sim_row}")
        ws.cell(row=helper_row, column=4, value=f"=Simulation!J{sim_row}")
        ws.cell(row=helper_row, column=5, value=f"=Simulation!K{sim_row}")
        ws.cell(row=helper_row, column=6, value=f"=Simulation!L{sim_row}+Simulation!M{sim_row}")
        ws.cell(row=helper_row, column=7, value=f"=Simulation!G{sim_row}")
        ws.cell(row=helper_row, column=8, value=f"=$F{helper_row}*$C{helper_row}/$E{helper_row}")
        ws.cell(row=helper_row, column=9, value=f"=MIN($C{helper_row},$F{helper_row})")
        ws.cell(
            row=helper_row, column=10, value=f"=$F{helper_row}-MIN($D{helper_row},$F{helper_row})"
        )
        ws.cell(row=helper_row, column=11, value=f"=$F{helper_row}*$G{helper_row}")
    _style_range(
        ws,
        55,
        94,
        1,
        11,
        number_formats={
            3: "#,##0.00",
            4: "#,##0.00",
            5: "#,##0.00",
            6: "#,##0.00",
            7: "0.00%",
            8: "#,##0.00",
            9: "#,##0.00",
            10: "#,##0.00",
            11: "#,##0.00",
        },
    )

    ws.cell(row=96, column=1, value="Cumulative gross-stock-sale shares by ordering").font = Font(
        bold=True, size=12
    )
    _header(
        ws,
        97,
        [
            "Case ID",
            "Total Outflow",
            "ProRata Stock Sale",
            "ProRata Stock Share %",
            "StockFirst Stock Share %",
            "BondFirst Stock Share %",
            "RebalanceFirst Stock Share %",
            "Gross Stock Share Spread (pp)",
        ],
    )
    for offset, case_id in enumerate(_CASE_ORDER):
        row = 98 + offset
        ws.cell(row=row, column=1, value=case_id)
        ws.cell(row=row, column=2, value=f"=SUMIFS($F$55:$F$94,$A$55:$A$94,$A{row})")
        ws.cell(row=row, column=3, value=f"=SUMIFS($H$55:$H$94,$A$55:$A$94,$A{row})")
        ws.cell(row=row, column=4, value=f"=IF($B{row}=0,0,$C{row}/$B{row}*100)")
        ws.cell(
            row=row,
            column=5,
            value=f"=IF($B{row}=0,0,SUMIFS($I$55:$I$94,$A$55:$A$94,$A{row})/$B{row}*100)",
        )
        ws.cell(
            row=row,
            column=6,
            value=f"=IF($B{row}=0,0,SUMIFS($J$55:$J$94,$A$55:$A$94,$A{row})/$B{row}*100)",
        )
        ws.cell(
            row=row,
            column=7,
            value=f"=IF($B{row}=0,0,SUMIFS($K$55:$K$94,$A$55:$A$94,$A{row})/$B{row}*100)",
        )
        ws.cell(row=row, column=8, value=f"=MAX($D{row}:$G{row})-MIN($D{row}:$G{row})")
    _style_range(
        ws,
        98,
        101,
        1,
        8,
        number_formats={
            2: "#,##0.00",
            3: "#,##0.00",
            4: "0.0000",
            5: "0.0000",
            6: "0.0000",
            7: "0.0000",
            8: "0.0000",
        },
    )
    _set_widths(
        ws,
        {
            "A": 15,
            "B": 10,
            "C": 16,
            "D": 16,
            "E": 16,
            "F": 14,
            "G": 13,
            "H": 16,
            "I": 15,
            "J": 15,
            "K": 18,
            "L": 18,
            "M": 16,
            "N": 16,
            "O": 16,
            "P": 16,
            "Q": 16,
            "R": 16,
            "S": 19,
            "T": 19,
            "U": 16,
            "V": 16,
            "W": 16,
            "X": 16,
            "Y": 17,
            "Z": 18,
            "AA": 18,
            "AB": 18,
            "AC": 19,
        },
    )
    ws.freeze_panes = "C5"


def _comparison_calculation_formula(anchor: _AnchorRecord, row: int) -> str:
    metric = anchor.metric
    case_ref = f"$B{row}"
    if metric == "portfolio_y2":
        return (
            f"=SUMIFS(Simulation!$U$5:$U$44,Simulation!$A$5:$A$44,{case_ref},"
            f"Simulation!$D$5:$D$44,2)"
        )
    if metric == "portfolio_y10":
        return (
            f"=SUMIFS(Simulation!$U$5:$U$44,Simulation!$A$5:$A$44,{case_ref},"
            f"Simulation!$D$5:$D$44,10)"
        )
    if metric == "total_withdrawals":
        return f"=SUMIFS(Simulation!$L$5:$L$44,Simulation!$A$5:$A$44,{case_ref})"
    if metric in _SHARE_ANCHOR_METRICS:
        funding_col = "W" if metric == "withdrawal_source_stock" else "X"
        return (
            f"=SUMIFS(Withdrawals!${funding_col}$5:${funding_col}$44,"
            f"Withdrawals!$A$5:$A$44,{case_ref})/"
            f"SUMIFS(Withdrawals!$F$5:$F$44,Withdrawals!$A$5:$A$44,{case_ref})*100"
        )
    raise ValueError(f"Unsupported anchor metric: {metric}")


def _build_comparison_sheet(wb: Workbook, anchors: list[_AnchorRecord]) -> None:
    ws = wb.create_sheet("Comparison")
    _title(
        ws,
        "Experiment E — Published Anchor Comparison",
        "Calculated values are live formulas. Published values link to Source and "
        "are used only for matching, never as calculation inputs.",
        19,
    )
    _header(
        ws,
        4,
        [
            "Anchor ID",
            "Case ID",
            "Scenario",
            "Strategy",
            "Metric",
            "Source Row",
            "Unit",
            "Published Value",
            "Published Display",
            "Calculated Raw",
            "Raw Residual",
            "Display Quantum",
            "Half Quantum",
            "Quantized Calculated",
            "Quantized Residual",
            "Within Half Quantum?",
            "Classification",
            "Absolute Raw Residual",
            "Absolute Quantized Residual",
        ],
    )
    for offset, anchor in enumerate(anchors):
        row = 5 + offset
        source_row = row
        ws.cell(row=row, column=1, value=f"=Source!A{source_row}")
        ws.cell(row=row, column=2, value=f"=Source!B{source_row}")
        ws.cell(row=row, column=3, value=f"=Source!C{source_row}")
        ws.cell(row=row, column=4, value=f"=Source!D{source_row}")
        ws.cell(row=row, column=5, value=f"=Source!E{source_row}")
        ws.cell(row=row, column=6, value=source_row)
        ws.cell(row=row, column=7, value=f"=Source!I{source_row}")
        ws.cell(row=row, column=8, value=f"=Source!G{source_row}")
        ws.cell(row=row, column=9, value=f"=Source!H{source_row}")
        ws.cell(row=row, column=10, value=_comparison_calculation_formula(anchor, row))
        ws.cell(row=row, column=11, value=f"=$J{row}-$H{row}")
        ws.cell(row=row, column=12, value=f"=Source!J{source_row}")
        ws.cell(row=row, column=13, value=f"=Source!K{source_row}")
        ws.cell(row=row, column=14, value=f"=ROUND($J{row}/$L{row},0)*$L{row}")
        ws.cell(row=row, column=15, value=f"=$N{row}-$H{row}")
        ws.cell(row=row, column=16, value=f'=IF(ABS($K{row})<=$M{row},"YES","NO")')
        ws.cell(row=row, column=17, value=f'=IF(ABS($O{row})<=1E-8,"REPRODUCED","DIFFERS")')
        ws.cell(row=row, column=18, value=f"=ABS($K{row})")
        ws.cell(row=row, column=19, value=f"=ABS($O{row})")
    _style_range(
        ws,
        5,
        22,
        1,
        19,
        number_formats={
            8: "#,##0.00",
            10: "#,##0.000000",
            11: "#,##0.000000",
            12: "0.00",
            13: "0.00",
            14: "#,##0.000000",
            15: "0.000000",
            18: "#,##0.000000",
            19: "0.000000",
        },
    )
    for offset, anchor in enumerate(anchors):
        row = 5 + offset
        if anchor.unit == "usd":
            ws.cell(row=row, column=8).number_format = "#,##0"
            ws.cell(row=row, column=10).number_format = "#,##0.00"
            ws.cell(row=row, column=11).number_format = "#,##0.00"
            ws.cell(row=row, column=14).number_format = "#,##0"
        else:
            ws.cell(row=row, column=8).number_format = "0.0"
            ws.cell(row=row, column=10).number_format = "0.000000"
            ws.cell(row=row, column=11).number_format = "0.000000"
            ws.cell(row=row, column=14).number_format = "0.0"
        ws.cell(row=row, column=16).fill = _CHECK_FILL
        ws.cell(row=row, column=17).fill = _CHECK_FILL

    ws.cell(row=24, column=1, value="Comparison summary").font = Font(bold=True, size=12)
    usd_residual_refs = ",".join(
        f"ABS($R${5 + i})" for i, anchor in enumerate(anchors) if anchor.unit == "usd"
    )
    percent_residual_refs = ",".join(
        f"ABS($R${5 + i})" for i, anchor in enumerate(anchors) if anchor.unit == "percent_1dp"
    )
    summary_rows: list[tuple[str, str]] = [
        ("Anchors compared", "=COUNTA($A$5:$A$22)"),
        ("REPRODUCED count", '=COUNTIF($Q$5:$Q$22,"REPRODUCED")'),
        ("DIFFERS count", '=COUNTIF($Q$5:$Q$22,"DIFFERS")'),
        ("All classifications REPRODUCED?", '=IF($B$26=$B$25,"YES","NO")'),
        ("Within half-quantum count", '=COUNTIF($P$5:$P$22,"YES")'),
        ("Max absolute USD residual", f"=MAX({usd_residual_refs})"),
        (
            "Max absolute percent_1dp residual (pp)",
            f"=MAX({percent_residual_refs})",
        ),
        ("Max absolute quantized residual", "=MAX($S$5:$S$22)"),
        ("USD residuals within half-quantum?", '=IF($B$30<=UsdHalfQuantum,"YES","NO")'),
        (
            "Percent residuals within half-quantum?",
            '=IF($B$31<=PercentHalfQuantum,"YES","NO")',
        ),
    ]
    for offset, (label, formula) in enumerate(summary_rows):
        row = 25 + offset
        ws.cell(row=row, column=1, value=label)
        ws.cell(row=row, column=2, value=formula)
    _style_range(ws, 25, 34, 1, 2, number_formats={2: "#,##0.000000"})
    for row in range(25, 35):
        ws.cell(row=row, column=2).fill = _CHECK_FILL
    _set_widths(
        ws,
        {
            "A": 11,
            "B": 15,
            "C": 12,
            "D": 21,
            "E": 26,
            "F": 10,
            "G": 13,
            "H": 15,
            "I": 16,
            "J": 18,
            "K": 18,
            "L": 13,
            "M": 12,
            "N": 18,
            "O": 16,
            "P": 18,
            "Q": 15,
            "R": 18,
            "S": 21,
        },
    )
    ws.freeze_panes = "A5"


def _build_alternatives_sheet(wb: Workbook) -> None:
    ws = wb.create_sheet("Alternatives")
    _title(
        ws,
        "Experiment E — Alternative Interpretations and Withdrawal Orderings",
        "Candidate allocation weights, gross-sale orderings, and net "
        "pre-minus-post funding are calculated independently. Only net "
        "asset-funding shares match all eight published share anchors.",
        17,
    )
    _header(
        ws,
        4,
        [
            "Case ID",
            "Scenario",
            "Strategy",
            "Published Stock Share %",
            "Published Bond Share %",
            "Net Funding Stock %",
            "Net Funding Bond %",
            "Initial Target Equity %",
            "Final Target Equity %",
            "Average Target Equity %",
            "Average Actual Pre-Withdrawal Equity %",
            "Dollar-Weighted Actual Equity %",
            "Gross ProRata Stock Share %",
            "Gross StockFirst Stock Share %",
            "Gross BondFirst Stock Share %",
            "Gross RebalanceFirst Stock Share %",
            "Gross Ordering Spread (pp)",
        ],
    )
    source_share_rows = {
        "E_BB_GP": (15, 16),
        "E_BB_STATIC": (17, 18),
        "E_BR_GP": (19, 20),
        "E_BR_STATIC": (21, 22),
    }
    for offset, case_id in enumerate(_CASE_ORDER):
        row = 5 + offset
        summary_row = 48 + offset
        ordering_row = 98 + offset
        stock_source_row, bond_source_row = source_share_rows[case_id]
        scenario, strategy, _scenario_label, _strategy_label = _CASE_INFO[case_id]
        ws.cell(row=row, column=1, value=case_id)
        ws.cell(row=row, column=2, value=scenario)
        ws.cell(row=row, column=3, value=strategy)
        ws.cell(row=row, column=4, value=f"=Source!G{stock_source_row}")
        ws.cell(row=row, column=5, value=f"=Source!G{bond_source_row}")
        ws.cell(row=row, column=6, value=f"=Withdrawals!H{summary_row}")
        ws.cell(row=row, column=7, value=f"=Withdrawals!I{summary_row}")
        ws.cell(
            row=row,
            column=8,
            value=(
                f"=SUMIFS(Simulation!$G$5:$G$44,Simulation!$A$5:$A$44,$A{row},"
                f"Simulation!$D$5:$D$44,1)*100"
            ),
        )
        ws.cell(
            row=row,
            column=9,
            value=(
                f"=SUMIFS(Simulation!$G$5:$G$44,Simulation!$A$5:$A$44,$A{row},"
                f"Simulation!$D$5:$D$44,10)*100"
            ),
        )
        ws.cell(
            row=row,
            column=10,
            value=f"=AVERAGEIFS(Simulation!$G$5:$G$44,Simulation!$A$5:$A$44,$A{row})*100",
        )
        ws.cell(
            row=row,
            column=11,
            value=f"=AVERAGEIFS(Simulation!$V$5:$V$44,Simulation!$A$5:$A$44,$A{row})*100",
        )
        ws.cell(
            row=row,
            column=12,
            value=(
                f"=SUMIFS(Simulation!$I$5:$I$44,Simulation!$A$5:$A$44,$A{row})/"
                f"SUMIFS(Simulation!$K$5:$K$44,Simulation!$A$5:$A$44,$A{row})*100"
            ),
        )
        ws.cell(row=row, column=13, value=f"=Withdrawals!D{ordering_row}")
        ws.cell(row=row, column=14, value=f"=Withdrawals!E{ordering_row}")
        ws.cell(row=row, column=15, value=f"=Withdrawals!F{ordering_row}")
        ws.cell(row=row, column=16, value=f"=Withdrawals!G{ordering_row}")
        ws.cell(row=row, column=17, value=f"=MAX($M{row}:$P{row})-MIN($M{row}:$P{row})")
    _style_range(
        ws,
        5,
        8,
        1,
        17,
        number_formats={
            4: "0.0000",
            5: "0.0000",
            6: "0.0000",
            7: "0.0000",
            8: "0.0000",
            9: "0.0000",
            10: "0.0000",
            11: "0.0000",
            12: "0.0000",
            13: "0.0000",
            14: "0.0000",
            15: "0.0000",
            16: "0.0000",
            17: "0.0000",
        },
    )

    ws.cell(row=10, column=1, value="Published share anchors by candidate (%)").font = Font(
        bold=True, size=12
    )
    _header(
        ws,
        11,
        [
            "Anchor ID",
            "Case ID",
            "Asset",
            "Published Share %",
            "Net Asset-Funding",
            "Initial Target",
            "Final Target",
            "Average Target",
            "Average Actual",
            "Dollar-Weighted Actual",
            "Gross ProRata",
            "Gross StockFirst",
            "Gross BondFirst",
            "Gross RebalanceFirst",
        ],
    )
    for offset in range(8):
        row = 12 + offset
        source_row = 15 + offset
        ws.cell(row=row, column=1, value=f"=Source!A{source_row}")
        ws.cell(row=row, column=2, value=f"=Source!B{source_row}")
        ws.cell(row=row, column=3, value=f"=Source!F{source_row}")
        ws.cell(row=row, column=4, value=f"=Source!G{source_row}")
        ws.cell(
            row=row,
            column=5,
            value=(
                f'=IF($C{row}="Stock",VLOOKUP($B{row},$A$5:$P$8,6,FALSE),'
                f"VLOOKUP($B{row},$A$5:$P$8,7,FALSE))"
            ),
        )
        for candidate_col, table_col in (
            (6, 8),
            (7, 9),
            (8, 10),
            (9, 11),
            (10, 12),
            (11, 13),
            (12, 14),
            (13, 15),
            (14, 16),
        ):
            formula = (
                f'=IF($C{row}="Stock",VLOOKUP($B{row},$A$5:$P$8,{table_col},FALSE),'
                f"100-VLOOKUP($B{row},$A$5:$P$8,{table_col},FALSE))"
            )
            ws.cell(row=row, column=candidate_col, value=formula)
    _style_range(
        ws,
        12,
        19,
        1,
        14,
        number_formats={
            4: "0.0000",
            5: "0.0000",
            6: "0.0000",
            7: "0.0000",
            8: "0.0000",
            9: "0.0000",
            10: "0.0000",
            11: "0.0000",
            12: "0.0000",
            13: "0.0000",
            14: "0.0000",
        },
    )

    ws.cell(
        row=21,
        column=1,
        value="Candidate match across all eight published share anchors",
    ).font = Font(bold=True, size=12)
    _header(
        ws,
        22,
        [
            "Candidate",
            "Stock Anchors Matched (of 4)",
            "Bond Anchors Matched (of 4)",
            "Total Anchors Matched (of 8)",
            "Max Absolute Residual (pp)",
        ],
    )
    candidate_names = (
        "Net Asset-Funding (pre minus post target)",
        "Initial Target Equity Weight",
        "Final Target Equity Weight",
        "Average Target Equity Weight",
        "Average Actual Pre-Withdrawal Equity Weight",
        "Dollar-Weighted Actual Equity Weight",
        "Gross Withdrawal Sales: ProRata",
        "Gross Withdrawal Sales: StockFirst",
        "Gross Withdrawal Sales: BondFirst",
        "Gross Withdrawal Sales: RebalanceFirst",
    )
    for offset, candidate_name in enumerate(candidate_names):
        row = 23 + offset
        col = 5 + offset
        col_letter = ws.cell(row=row, column=col).column_letter
        ws.cell(row=row, column=1, value=candidate_name)
        stock_formula = "=" + "+".join(
            f"(ABS({col_letter}{anchor_row}-$D${anchor_row})<=0.05)"
            for anchor_row in (12, 14, 16, 18)
        )
        bond_formula = "=" + "+".join(
            f"(ABS({col_letter}{anchor_row}-$D${anchor_row})<=0.05)"
            for anchor_row in (13, 15, 17, 19)
        )
        max_formula = (
            "=MAX("
            + ",".join(
                f"ABS({col_letter}{anchor_row}-$D${anchor_row})" for anchor_row in range(12, 20)
            )
            + ")"
        )
        ws.cell(row=row, column=2, value=stock_formula)
        ws.cell(row=row, column=3, value=bond_formula)
        ws.cell(row=row, column=4, value=f"=$B{row}+$C{row}")
        ws.cell(row=row, column=5, value=max_formula)
    _style_range(ws, 23, 32, 1, 5, number_formats={5: "0.0000"})
    for row in range(23, 33):
        for col in (2, 3, 4):
            ws.cell(row=row, column=col).fill = _CHECK_FILL

    ws.cell(
        row=35,
        column=1,
        value=(
            "Ordering note: net asset-funding shares are defined as "
            "pre-withdrawal asset value minus post-withdrawal target asset value. "
            "Gross-sale ordering mechanics affect gross sales but not that net "
            "attribution once post-withdrawal holdings equal target weights."
        ),
    ).alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=35, start_column=1, end_row=35, end_column=14)
    ws.row_dimensions[35].height = 42
    ws.cell(
        row=37,
        column=1,
        value=(
            "Shared-source note: Python and Excel calculations use independent "
            "engines, but both use the same article-derived annual return "
            "assumptions and published anchors; this workbook is not "
            "independent evidence of the article tables themselves."
        ),
    ).alignment = Alignment(wrap_text=True)
    ws.merge_cells(start_row=37, start_column=1, end_row=37, end_column=14)
    ws.row_dimensions[37].height = 42

    _set_widths(
        ws,
        {
            "A": 38,
            "B": 16,
            "C": 16,
            "D": 18,
            "E": 18,
            "F": 16,
            "G": 16,
            "H": 16,
            "I": 16,
            "J": 16,
            "K": 18,
            "L": 18,
            "M": 18,
            "N": 18,
            "O": 18,
            "P": 18,
            "Q": 18,
        },
    )
    ws.freeze_panes = "B5"


def _build_formula_workbook(raw_source: dict[str, Any], anchors: list[_AnchorRecord]) -> Workbook:
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.title = "Experiment E — Independently Reproducible Workbook"
    wb.properties.creator = "fbf-core tools/ern/build_part20_experiment_e_workbook.py"
    wb.properties.description = (
        "Formula-driven reproduction of ERN Part 20 Experiment E Tables 01/05."
    )
    wb.calculation.calcMode = "auto"
    wb.calculation.fullCalcOnLoad = True
    wb.calculation.forceFullCalc = True

    _build_source_sheet(wb, raw_source, anchors)
    _build_parameters_sheet(wb)
    _build_returns_sheet(wb)
    _build_simulation_sheet(wb)
    _build_withdrawals_sheet(wb)
    _build_comparison_sheet(wb, anchors)
    _build_alternatives_sheet(wb)
    return wb


def _count_formulas(wb: Workbook) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name in _SHEET_NAMES:
        ws = wb[name]
        counts[name] = sum(
            1
            for row in ws.iter_rows()
            for cell in row
            if isinstance(cell.value, str) and cell.value.startswith("=")
        )
    return counts


def _find_soffice(explicit: str | None) -> str:
    candidate = explicit or shutil.which("soffice") or shutil.which("libreoffice")
    if candidate is None:
        raise RuntimeError(
            "LibreOffice ('soffice' or 'libreoffice') is required to recalculate the workbook"
        )
    return candidate


def recalc_with_libreoffice(
    workbook_path: Path,
    output_path: Path,
    *,
    soffice: str | None = None,
) -> None:
    """Recalculate *workbook_path* with headless LibreOffice and save to *output_path*."""
    executable = _find_soffice(soffice)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="experiment-e-lo-") as tmp:
        tmp_path = Path(tmp)
        profile_dir = tmp_path / "profile"
        out_dir = tmp_path / "out"
        out_dir.mkdir()
        profile_dir.mkdir()
        result = subprocess.run(
            [
                executable,
                "--headless",
                f"-env:UserInstallation=file://{profile_dir}",
                "--convert-to",
                "xlsx",
                "--outdir",
                str(out_dir),
                str(workbook_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "LibreOffice recalculation failed: "
                f"{result.stderr.strip() or result.stdout.strip()}"
            )
        recalculated = out_dir / workbook_path.name
        if not recalculated.exists():
            raise RuntimeError(
                f"LibreOffice did not produce {recalculated}; output={result.stdout.strip()}"
            )
        shutil.copyfile(recalculated, output_path)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _manifest(
    workbook_path: Path,
    raw_source: dict[str, Any],
    formula_counts: dict[str, int],
) -> dict[str, Any]:
    source_hash = _sha256(_PRIMARY_SOURCE)
    workbook_hash = _sha256(workbook_path)
    return {
        "schema_version": 1,
        "artifact": {
            "id": "part20-experiment-e-reproduction",
            "workbook": workbook_path.name,
            "workbook_sha256": workbook_hash,
            "workbook_bytes": workbook_path.stat().st_size,
            "sheets": list(_SHEET_NAMES),
            "formula_cell_counts": formula_counts,
        },
        "layout": {
            "Source": {"anchor_rows": "5:22", "columns": "A:O"},
            "Parameters": {"assumptions": "A5:D20", "cases": "A24:D27", "ordering_cell": "B20"},
            "Returns": {"annual_returns": "A5:E14"},
            "Simulation": {"rows": "5:44", "result_columns": "E:Y"},
            "Withdrawals": {
                "selected_rows": "5:44",
                "summary_rows": "48:51",
                "ordering_helper_rows": "55:94",
                "ordering_summary_rows": "98:101",
            },
            "Comparison": {
                "rows": "5:22",
                "calculated_raw_column": "J",
                "classification_column": "Q",
            },
            "Alternatives": {
                "candidate_rows": "5:8",
                "published_anchor_comparison_rows": "12:19",
                "candidate_match_rows": "23:32",
            },
        },
        "sources": {
            "article": {
                "path": "tests/fixtures/ern/part20_experiment_e_primary_source.json",
                "sha256": source_hash,
                "title": raw_source["source"]["title"],
                "url": raw_source["source"]["url"],
                "published_date": raw_source["source"]["published_date"],
                "retrieved_date": raw_source["source"]["retrieved_date"],
            },
            "workbooks": {
                "SWR_Toolbox_v2.0.xlsx": {
                    "sha256": _SWR_WORKBOOK_SHA256,
                    "role": (
                        "Conceptual foundation: inspected Asset Returns and Case Study sheets; "
                        "the generated Experiment E workbook adopts a "
                        "beginning-of-year withdrawal, rebalance, end-of-period "
                        "return recurrence and asset-level funding layout. "
                        "No workbook file content is embedded or modified."
                    ),
                    "original_modified": False,
                },
                "Timing-Leverage-Calc.xlsx": {
                    "sha256": _TIMING_WORKBOOK_SHA256,
                    "role": (
                        "Inspected Part 52 leveraged/timing solver workbook; not an Experiment E "
                        "foundation and not used for Experiment E values."
                    ),
                    "original_modified": False,
                },
            },
        },
        "shared_source_dependencies": {
            "description": (
                "Python and Excel use independent calculation engines (Decimal adapter vs Excel "
                "formulas), but both consume the same article-derived stylized annual returns, "
                "assumptions, and published anchors. The workbook is an independent calculation "
                "check, not independent evidence of the article's tables."
            ),
            "article_inputs": [
                "Table 01/05 stylized annual equity and bond returns",
                "1,000,000 initial portfolio; 35,000 initial withdrawal; 2% annual escalation",
                "10-year annual beginning-of-year withdrawals and annual rebalancing",
                "Zero expense ratio table convention",
                "Static 80% and 70→90% glidepath target strategies",
            ],
            "published_anchors_usage": (
                "Published anchor values occur only on Source. Comparison and Alternatives link to "
                "them solely for residual/classification reporting; no calculation "
                "sheet depends on "
                "those cells."
            ),
        },
        "generator": {
            "tool": "tools/ern/build_part20_experiment_e_workbook.py",
            "recalculation": "LibreOffice headless Calc Office Open XML conversion",
            "default_output": (
                "build/ern/part20_experiment_e/Experiment-E-Reproduction.xlsx"
            ),
        },
        "validator": {
            "tool": "tools/ern/validate_part20_experiment_e_workbook.py",
            "test": "tests/unit/scripts/test_part20_experiment_e_workbook.py",
            "report": "docs/EXPERIMENT_E_WORKBOOK.md",
        },
    }


def build(
    output_path: Path,
    manifest_path: Path,
    *,
    soffice: str | None = None,
) -> dict[str, Any]:
    raw_source, anchors = _load_anchors()
    wb = _build_formula_workbook(raw_source, anchors)
    formula_counts = _count_formulas(wb)
    with tempfile.TemporaryDirectory(prefix="experiment-e-build-") as tmp:
        formula_path = Path(tmp) / "Experiment-E-Reproduction.xlsx"
        wb.save(formula_path)
        recalc_with_libreoffice(formula_path, output_path, soffice=soffice)
    manifest = _manifest(output_path, raw_source, formula_counts)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=_DEFAULT_OUTPUT)
    parser.add_argument("--manifest", type=Path, default=_DEFAULT_MANIFEST)
    parser.add_argument("--libreoffice", help="Path to soffice/libreoffice executable")
    args = parser.parse_args()
    manifest = build(args.output, args.manifest, soffice=args.libreoffice)
    print(
        f"Wrote {args.output} ({manifest['artifact']['workbook_bytes']} bytes, "
        f"sha256={manifest['artifact']['workbook_sha256']})"
    )
    print(f"Wrote {args.manifest}")


if __name__ == "__main__":
    main()
