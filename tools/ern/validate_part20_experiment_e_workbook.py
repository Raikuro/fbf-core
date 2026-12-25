#!/usr/bin/env python3
"""Validate the generated Experiment E Excel verification workbook and manifest.

The validator checks formula presence, recalculates a copy in headless
LibreOffice, verifies all 18 published anchors classify as REPRODUCED at their
declared display precision, verifies funding/rebalancing reconciliations, and
checks the alternative interpretation candidate matrix. The default workbook
and manifest paths live under the ignored build tree; the workbook is a
transient verification instrument, not a repository deliverable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from openpyxl import load_workbook  # type: ignore[import-untyped]
from openpyxl.workbook.workbook import Workbook  # type: ignore[import-untyped]

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_WORKBOOK = (
    _REPO_ROOT
    / "build"
    / "ern"
    / "part20_experiment_e"
    / "Experiment-E-Reproduction.xlsx"
)
_DEFAULT_MANIFEST = _DEFAULT_WORKBOOK.with_name("manifest.json")
_SHEET_NAMES = (
    "Source",
    "Parameters",
    "Returns",
    "Simulation",
    "Withdrawals",
    "Comparison",
    "Alternatives",
)
_SHARE_ANCHOR_ROWS = tuple(range(15, 23))
_RECONCILIATION_TOLERANCE = 1e-6
_WEIGHT_TOLERANCE = 1e-8
_QUANTIZED_TOLERANCE = 1e-8


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _find_soffice(explicit: str | None) -> str:
    candidate = explicit or shutil.which("soffice") or shutil.which("libreoffice")
    if candidate is None:
        raise RuntimeError(
            "LibreOffice ('soffice' or 'libreoffice') is required to validate the workbook"
        )
    return candidate


def recalculate_with_libreoffice(
    workbook_path: Path,
    output_path: Path,
    *,
    soffice: str | None = None,
) -> None:
    """Recalculate *workbook_path* in headless LibreOffice into *output_path*."""
    executable = _find_soffice(soffice)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="experiment-e-validate-lo-") as tmp:
        tmp_path = Path(tmp)
        profile_dir = tmp_path / "profile"
        out_dir = tmp_path / "out"
        profile_dir.mkdir()
        out_dir.mkdir()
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
                f"LibreOffice recalculation failed: "
                f"{result.stderr.strip() or result.stdout.strip()}"
            )
        recalculated = out_dir / workbook_path.name
        if not recalculated.exists():
            raise RuntimeError(
                f"LibreOffice did not produce {recalculated}; output={result.stdout.strip()}"
            )
        shutil.copyfile(recalculated, output_path)


def _is_formula(value: object) -> bool:
    return isinstance(value, str) and value.startswith("=")


def _check_formulas(
    formula_wb: Workbook,
    errors: list[str],
) -> dict[str, int]:
    if tuple(formula_wb.sheetnames) != _SHEET_NAMES:
        errors.append(f"Unexpected sheet order/names: {formula_wb.sheetnames}")
        return {}

    expected_ranges: dict[str, tuple[tuple[str, str], ...]] = {
        "Simulation": tuple(
            (f"{column}{row}", "=")
            for row in range(5, 45)
            for column in (
                "E",
                "F",
                "G",
                "H",
                "I",
                "J",
                "K",
                "L",
                "M",
                "N",
                "O",
                "P",
                "Q",
                "R",
                "S",
                "T",
                "U",
                "V",
                "W",
                "X",
                "Y",
            )
        ),
        "Withdrawals": tuple(
            (f"{column}{row}", "=")
            for row in range(5, 45)
            for column in (
                "A",
                "B",
                "C",
                "D",
                "E",
                "F",
                "G",
                "H",
                "I",
                "J",
                "K",
                "L",
                "M",
                "N",
                "O",
                "P",
                "Q",
                "R",
                "S",
                "T",
                "U",
                "V",
                "W",
                "X",
                "Y",
                "Z",
                "AA",
                "AB",
                "AC",
            )
        ),
        "Comparison": tuple((f"J{row}", "=") for row in range(5, 23))
        + tuple((f"Q{row}", "=") for row in range(5, 23)),
        "Alternatives": tuple(
            (f"{column}{row}", "=")
            for row in range(5, 9)
            for column in ("D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P", "Q")
        )
        + tuple(
            (f"{column}{row}", "=")
            for row in range(12, 20)
            for column in ("D", "E", "F", "G", "H", "I", "J", "K", "L", "M", "N")
        )
        + tuple(
            (f"{column}{row}", "=") for row in range(23, 33) for column in ("B", "C", "D", "E")
        ),
    }
    for sheet_name, cell_specs in expected_ranges.items():
        ws = formula_wb[sheet_name]
        for coordinate, _prefix in cell_specs:
            value = ws[coordinate].value
            if not _is_formula(value):
                errors.append(f"{sheet_name}!{coordinate} is not a formula: {value!r}")

    calculation_no_source_refs = {
        "Simulation": [
            f"{column}{row}"
            for row in range(5, 45)
            for column in (
                "E",
                "F",
                "G",
                "H",
                "I",
                "J",
                "K",
                "L",
                "M",
                "N",
                "O",
                "P",
                "Q",
                "R",
                "S",
                "T",
                "U",
                "V",
                "W",
                "X",
                "Y",
            )
        ],
        "Withdrawals": [
            f"{column}{row}"
            for row in range(5, 45)
            for column in (
                "A",
                "B",
                "C",
                "D",
                "E",
                "F",
                "G",
                "H",
                "I",
                "J",
                "K",
                "L",
                "M",
                "N",
                "O",
                "P",
                "Q",
                "R",
                "S",
                "T",
                "U",
                "V",
                "W",
                "X",
                "Y",
                "Z",
                "AA",
                "AB",
                "AC",
            )
        ],
        "Comparison": [f"J{row}" for row in range(5, 23)],
    }
    for sheet_name, coordinates in calculation_no_source_refs.items():
        ws = formula_wb[sheet_name]
        for coordinate in coordinates:
            value = ws[coordinate].value
            if isinstance(value, str) and "Source!" in value:
                errors.append(
                    f"{sheet_name}!{coordinate} calculation formula references Source: {value}"
                )

    alt_ws = formula_wb["Alternatives"]
    candidate_cells = [
        f"{column}{row}"
        for row in range(5, 9)
        for column in ("F", "G", "H", "I", "J", "K", "L", "M", "N", "O", "P")
    ] + [
        f"{column}{row}"
        for row in range(12, 20)
        for column in ("E", "F", "G", "H", "I", "J", "K", "L", "M", "N")
    ]
    for coordinate in candidate_cells:
        value = alt_ws[coordinate].value
        if isinstance(value, str) and "Source!" in value:
            errors.append(f"Alternatives!{coordinate} candidate formula references Source: {value}")

    counts: dict[str, int] = {}
    for sheet_name in _SHEET_NAMES:
        ws = formula_wb[sheet_name]
        counts[sheet_name] = sum(
            1 for row in ws.iter_rows() for cell in row if _is_formula(cell.value)
        )
    return counts


def _check_no_errors(value_wb: Workbook, errors: list[str]) -> None:
    for sheet_name in value_wb.sheetnames:
        ws = value_wb[sheet_name]
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("#"):
                    errors.append(
                        f"{sheet_name}!{cell.coordinate} has spreadsheet error {cell.value!r}"
                    )


def _validate_comparison(value_wb: Workbook, errors: list[str]) -> dict[str, Any]:
    ws = value_wb["Comparison"]
    reproduced = 0
    within_half = 0
    max_usd_residual = 0.0
    max_percent_residual = 0.0
    max_quantized_residual = 0.0
    for row in range(5, 23):
        anchor_id = ws.cell(row=row, column=1).value
        unit = ws.cell(row=row, column=7).value
        published = ws.cell(row=row, column=8).value
        calculated = ws.cell(row=row, column=10).value
        residual = ws.cell(row=row, column=11).value
        half_quantum = ws.cell(row=row, column=13).value
        quantized = ws.cell(row=row, column=14).value
        quantized_residual = ws.cell(row=row, column=15).value
        within = ws.cell(row=row, column=16).value
        classification = ws.cell(row=row, column=17).value
        raw_abs = ws.cell(row=row, column=18).value
        if not all(
            isinstance(item, (int, float))
            for item in (
                published,
                calculated,
                residual,
                half_quantum,
                quantized,
                quantized_residual,
                raw_abs,
            )
        ):
            errors.append(f"Comparison row {row} has non-numeric values")
            continue
        if classification != "REPRODUCED":
            errors.append(f"Anchor {anchor_id} classification={classification!r}")
        else:
            reproduced += 1
        if within != "YES":
            errors.append(f"Anchor {anchor_id} outside half-quantum: within={within!r}")
        else:
            within_half += 1
        abs_residual = abs(float(raw_abs))
        if unit == "usd":
            max_usd_residual = max(max_usd_residual, abs_residual)
        elif unit == "percent_1dp":
            max_percent_residual = max(max_percent_residual, abs_residual)
        else:
            errors.append(f"Anchor {anchor_id} has unexpected unit {unit!r}")
        if abs(float(quantized_residual)) > _QUANTIZED_TOLERANCE:
            errors.append(
                f"Anchor {anchor_id} quantized residual={quantized_residual!r} "
                f"(published={published!r}, quantized={quantized!r})"
            )
        max_quantized_residual = max(max_quantized_residual, abs(float(quantized_residual)))
        if abs(float(residual) - (float(calculated) - float(published))) > 1e-6:
            errors.append(f"Anchor {anchor_id} raw residual mismatch")

    expected_summary = {
        25: ("Anchors compared", 18.0),
        26: ("REPRODUCED count", 18.0),
        27: ("DIFFERS count", 0.0),
        29: ("Within half-quantum count", 18.0),
        30: ("Max absolute USD residual", max_usd_residual),
        31: ("Max absolute percent_1dp residual (pp)", max_percent_residual),
        32: ("Max absolute quantized residual", max_quantized_residual),
    }
    for row, (label, expected) in expected_summary.items():
        actual = ws.cell(row=row, column=2).value
        if not isinstance(actual, (int, float)) or not math.isclose(
            float(actual), expected, rel_tol=0.0, abs_tol=1e-8
        ):
            errors.append(f"Comparison summary row {row} ({label})={actual!r}, expected {expected}")
    for row, label in (
        (28, "All classifications"),
        (33, "USD half-quantum"),
        (34, "Percent half-quantum"),
    ):
        if ws.cell(row=row, column=2).value != "YES":
            errors.append(f"Comparison summary row {row} ({label}) is not YES")
    return {
        "reproduced": reproduced,
        "within_half_quantum": within_half,
        "max_usd_residual": max_usd_residual,
        "max_percent_residual_pp": max_percent_residual,
        "max_quantized_residual": max_quantized_residual,
    }


def _validate_simulation_and_withdrawals(
    value_wb: Workbook,
    errors: list[str],
) -> dict[str, Any]:
    sim = value_wb["Simulation"]
    wd = value_wb["Withdrawals"]
    max_sim_recon = 0.0
    max_wd_recon = 0.0
    max_wd_post_check = 0.0
    max_wd_weight_check = 0.0
    target_values: dict[str, list[float]] = {}
    for row in range(5, 45):
        case_id = str(sim.cell(row=row, column=1).value)
        year = sim.cell(row=row, column=4).value
        target = sim.cell(row=row, column=7).value
        recon = sim.cell(row=row, column=24).value
        weight_check = sim.cell(row=row, column=25).value
        if not isinstance(target, (int, float)) or not isinstance(year, int):
            errors.append(f"Simulation row {row} has non-numeric target/year")
            continue
        target_values.setdefault(case_id, []).append(float(target))
        if not isinstance(recon, (int, float)) or abs(float(recon)) > _RECONCILIATION_TOLERANCE:
            errors.append(f"Simulation row {row} funding reconciliation failed: {recon!r}")
        else:
            max_sim_recon = max(max_sim_recon, abs(float(recon)))
        if (
            not isinstance(weight_check, (int, float))
            or abs(float(weight_check)) > _WEIGHT_TOLERANCE
        ):
            errors.append(f"Simulation row {row} post-weight check failed: {weight_check!r}")

        wd_recon = wd.cell(row=row, column=25).value
        wd_stock_check = wd.cell(row=row, column=26).value
        wd_bond_check = wd.cell(row=row, column=27).value
        wd_weight_check = wd.cell(row=row, column=29).value
        for label, item, tolerance in (
            ("funding reconciliation", wd_recon, _RECONCILIATION_TOLERANCE),
            ("post stock check", wd_stock_check, _WEIGHT_TOLERANCE),
            ("post bond check", wd_bond_check, _WEIGHT_TOLERANCE),
            ("target weight check", wd_weight_check, _WEIGHT_TOLERANCE),
        ):
            if not isinstance(item, (int, float)) or abs(float(item)) > tolerance:
                errors.append(f"Withdrawals row {row} {label} failed: {item!r}")
        if isinstance(wd_recon, (int, float)):
            max_wd_recon = max(max_wd_recon, abs(float(wd_recon)))
        if isinstance(wd_stock_check, (int, float)):
            max_wd_post_check = max(max_wd_post_check, abs(float(wd_stock_check)))
        if isinstance(wd_bond_check, (int, float)):
            max_wd_post_check = max(max_wd_post_check, abs(float(wd_bond_check)))
        if isinstance(wd_weight_check, (int, float)):
            max_wd_weight_check = max(max_wd_weight_check, abs(float(wd_weight_check)))

    expected_static = [0.8] * 10
    expected_glidepath = [0.70 + 0.02 * index for index in range(10)]
    for case_id, targets in target_values.items():
        expected = expected_static if case_id.endswith("STATIC") else expected_glidepath
        if len(targets) != 10 or any(
            not math.isclose(actual, wanted, rel_tol=0.0, abs_tol=1e-12)
            for actual, wanted in zip(targets, expected, strict=True)
        ):
            errors.append(f"Simulation targets for {case_id} differ: {targets}")

    for row in range(48, 52):
        recon = wd.cell(row=row, column=10).value
        if not isinstance(recon, (int, float)) or abs(float(recon)) > _RECONCILIATION_TOLERANCE:
            errors.append(f"Withdrawals summary row {row} reconciliation failed: {recon!r}")

    spreads = [wd.cell(row=row, column=8).value for row in range(98, 102)]
    if not all(isinstance(item, (int, float)) and float(item) > 0 for item in spreads):
        errors.append(f"Expected positive gross ordering spreads, got {spreads!r}")
    return {
        "max_simulation_reconciliation": max_sim_recon,
        "max_withdrawals_reconciliation": max_wd_recon,
        "max_withdrawals_post_balance_check": max_wd_post_check,
        "max_withdrawals_weight_check": max_wd_weight_check,
        "min_gross_ordering_spread_pp": min(
            float(item) for item in spreads if isinstance(item, (int, float))
        ),
    }


def _validate_alternatives(value_wb: Workbook, errors: list[str]) -> dict[str, Any]:
    ws = value_wb["Alternatives"]
    matches: list[dict[str, Any]] = []
    for row in range(23, 33):
        name = ws.cell(row=row, column=1).value
        stock = ws.cell(row=row, column=2).value
        bond = ws.cell(row=row, column=3).value
        total = ws.cell(row=row, column=4).value
        max_residual = ws.cell(row=row, column=5).value
        if not all(isinstance(item, (int, float)) for item in (stock, bond, total, max_residual)):
            errors.append(f"Alternatives candidate row {row} has non-numeric values")
            continue
        matches.append(
            {
                "candidate": name,
                "stock_matched": int(stock),
                "bond_matched": int(bond),
                "total_matched": int(total),
                "max_residual_pp": float(max_residual),
            }
        )
    if len(matches) != 10:
        errors.append(f"Expected 10 alternative candidates, found {len(matches)}")
    else:
        if matches[0]["total_matched"] != 8:
            errors.append(
                f"Net asset-funding candidate matched {matches[0]['total_matched']} anchors"
            )
        for candidate in matches[1:]:
            if candidate["total_matched"] != 0:
                errors.append(
                    f"Non-official candidate {candidate['candidate']!r} matched "
                    f"{candidate['total_matched']} anchors"
                )
        if matches[0]["max_residual_pp"] > 0.05:
            errors.append(
                f"Official candidate max residual exceeds half-quantum: "
                f"{matches[0]['max_residual_pp']}"
            )
    return {"candidate_matches": matches}


def _validate_manifest(
    manifest: dict[str, Any],
    workbook_path: Path,
    errors: list[str],
) -> None:
    expected_keys = {
        "schema_version",
        "artifact",
        "layout",
        "sources",
        "shared_source_dependencies",
        "generator",
        "validator",
    }
    missing = expected_keys - set(manifest)
    if missing:
        errors.append(f"Manifest missing keys: {sorted(missing)}")
    artifact = manifest.get("artifact", {})
    if artifact.get("workbook_sha256") != _sha256(workbook_path):
        errors.append("Manifest workbook_sha256 does not match workbook file")
    if artifact.get("sheets") != list(_SHEET_NAMES):
        errors.append("Manifest sheet list does not match workbook")
    article = manifest.get("sources", {}).get("article", {})
    article_path = _REPO_ROOT / str(article.get("path", ""))
    if not article_path.exists():
        errors.append(f"Manifest article source does not exist: {article_path}")
    elif article.get("sha256") != _sha256(article_path):
        errors.append("Manifest article source sha256 does not match fixture")
    workbooks = manifest.get("sources", {}).get("workbooks", {})
    for name in ("SWR_Toolbox_v2.0.xlsx", "Timing-Leverage-Calc.xlsx"):
        if name not in workbooks:
            errors.append(f"Manifest missing original workbook provenance for {name}")


def validate_workbook(
    workbook_path: Path = _DEFAULT_WORKBOOK,
    manifest_path: Path = _DEFAULT_MANIFEST,
    *,
    soffice: str | None = None,
) -> dict[str, Any]:
    """Validate formula workbook, recalculated values, and manifest."""
    errors: list[str] = []
    if not workbook_path.exists():
        raise FileNotFoundError(workbook_path)
    if not manifest_path.exists():
        raise FileNotFoundError(manifest_path)
    manifest: dict[str, Any] = json.loads(manifest_path.read_text(encoding="utf-8"))
    _validate_manifest(manifest, workbook_path, errors)

    formula_wb = load_workbook(workbook_path, data_only=False)
    formula_counts = _check_formulas(formula_wb, errors)
    manifest_counts = manifest.get("artifact", {}).get("formula_cell_counts")
    if formula_counts and manifest_counts != formula_counts:
        errors.append(
            f"Manifest formula counts differ: manifest={manifest_counts}, observed={formula_counts}"
        )

    with tempfile.TemporaryDirectory(prefix="experiment-e-validation-") as tmp:
        recalculated_path = Path(tmp) / workbook_path.name
        recalculate_with_libreoffice(workbook_path, recalculated_path, soffice=soffice)
        value_wb = load_workbook(recalculated_path, data_only=True)
        if tuple(value_wb.sheetnames) != _SHEET_NAMES:
            errors.append(f"Recalculated workbook sheets differ: {value_wb.sheetnames}")
        _check_no_errors(value_wb, errors)
        comparison = _validate_comparison(value_wb, errors)
        simulation = _validate_simulation_and_withdrawals(value_wb, errors)
        alternatives = _validate_alternatives(value_wb, errors)

    return {
        "passed": not errors,
        "errors": errors,
        "workbook": str(workbook_path),
        "workbook_sha256": _sha256(workbook_path),
        "prompt_formula_counts": formula_counts,
        "comparison": comparison,
        "reconciliations": simulation,
        "alternatives": alternatives,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workbook", type=Path, default=_DEFAULT_WORKBOOK)
    parser.add_argument("--manifest", type=Path, default=_DEFAULT_MANIFEST)
    parser.add_argument("--libreoffice", help="Path to soffice/libreoffice executable")
    args = parser.parse_args()
    result = validate_workbook(args.workbook, args.manifest, soffice=args.libreoffice)
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
