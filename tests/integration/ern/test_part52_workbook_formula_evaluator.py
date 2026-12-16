"""Independent formula-level reproduction of the Part 52 workbook.

These tests exercise the workbook recurrence directly from the recovered
specification and cached input fixture. They do not import or call the
production Part 52 trajectory kernel.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pytest

from tests.support.ern import part52_workbook_formula as formula

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FIXTURE_PROVENANCE = formula.FIXTURE_PATH.with_name(
    "part52_solver_workbook_1965_10.provenance.json"
)
_EXPECTED_WORKBOOK_SHA256 = "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
_CASH_TOLERANCE = Decimal("1e-6")
_LTV_TOLERANCE = Decimal("1e-9")
_RATE_TOLERANCE = Decimal("1e-12")
_ZERO = Decimal("0")
_ONE = Decimal("1")
_LTV_FLOOR = Decimal("1.01")
_FULL_GRID_WR_UPPER = Decimal("0.06")
_FULL_GRID_WR_STEPS = 120
_FULL_GRID_BORROW_UPPER = Decimal("1")
_FULL_GRID_BORROW_STEPS = 40


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _assert_decimal_close(
    actual: Decimal,
    expected: Decimal,
    tolerance: Decimal,
    label: str,
) -> None:
    assert abs(actual - expected) <= tolerance, (
        f"{label}: {actual} != {expected} (tolerance {tolerance})"
    )


def _assert_optional_decimal_close(
    actual: Decimal | None,
    expected: str,
    tolerance: Decimal,
    label: str,
) -> None:
    if expected == "":
        assert actual is None, f"{label}: expected blank, got {actual}"
        return
    assert actual is not None, f"{label}: expected {expected}, got blank"
    _assert_decimal_close(
        actual,
        Decimal(expected),
        tolerance,
        label,
    )


def _assert_optional_int(
    actual: int | None,
    expected: str,
    label: str,
) -> None:
    if expected == "":
        assert actual is None, f"{label}: expected blank, got {actual}"
        return
    assert actual == int(expected), f"{label}: {actual} != {expected}"


def _evaluate_recorded_active() -> formula.Part52WorkbookEvaluation:
    spec = formula.load_spec()
    active = spec["recorded_active"]
    return formula.evaluate_part52_workbook(
        spec,
        formula.load_input_rows(),
        withdrawal_rate=Decimal(active["B11"]),
        borrow_pct=Decimal(active["B21"]),
    )


def _grid_values(upper: Decimal, steps: int) -> tuple[Decimal, ...]:
    return tuple(upper * Decimal(index) / Decimal(steps) for index in range(steps + 1))


def _synthetic_spec(
    *,
    observation_count: int,
    b23: str = "-0.2",
    b24: str = "0",
) -> dict[str, Any]:
    spec = copy.deepcopy(formula.load_spec())
    spec["cohort"]["observation_count"] = observation_count
    spec["workbook_inputs"]["B23"] = b23
    spec["workbook_inputs"]["B24"] = b24
    return spec


def _branch_spec(
    b25: str,
    *,
    b23: str = "-0.1",
    b24: str = "-0.05",
) -> dict[str, Any]:
    spec = _synthetic_spec(observation_count=4, b23=b23, b24=b24)
    spec["workbook_inputs"]["B25"] = b25
    return spec


def _branch_rows() -> tuple[dict[str, str], ...]:
    return _synthetic_rows(
        ("100", "95", "100", "100"),
        ("100", "100", "100", "100"),
        spx=("100", "80", "95", "95"),
    )


def _synthetic_rows(
    spx_tr: tuple[str, ...],
    bond_10y: tuple[str, ...],
    cpi: tuple[str, ...] | None = None,
    *,
    spx: tuple[str, ...] | None = None,
    ffr: tuple[str, ...] | None = None,
) -> tuple[dict[str, str], ...]:
    if len(spx_tr) != len(bond_10y):
        raise ValueError("Synthetic spx_tr and bond_10y lengths must match")
    count = len(spx_tr)
    cpi_values = cpi if cpi is not None else ("1",) * count
    spx_values = spx if spx is not None else spx_tr
    ffr_values = ffr if ffr is not None else ("0",) * count
    if len(cpi_values) != count or len(spx_values) != count or len(ffr_values) != count:
        raise ValueError("Synthetic series lengths must match")
    return tuple(
        {
            "date": f"2000-{index + 1:02d}-01",
            "cpi": cpi_values[index],
            "spx_tr": spx_tr[index],
            "bond_10y": bond_10y[index],
            "ffr": ffr_values[index],
            "spx": spx_values[index],
        }
        for index in range(count)
    )


def _test_monthly_rate(annual_rate: Decimal) -> Decimal:
    return (_ONE + annual_rate) ** (_ONE / Decimal("12")) - _ONE


def _test_future_value(
    rate: Decimal,
    periods: int,
    payment: Decimal,
    present_value: Decimal,
) -> Decimal:
    if rate == _ZERO:
        return -(present_value + payment * Decimal(periods))
    growth = (_ONE + rate) ** periods
    return -(
        present_value * growth
        + payment * (_ONE + rate) * (growth - _ONE) / rate
    )


def _expected_ltv(debt: Decimal, portfolio: Decimal) -> Decimal:
    if portfolio > _ZERO:
        return debt / portfolio
    return _LTV_FLOOR


def _assert_month_formula_identities(
    evaluation: formula.Part52WorkbookEvaluation,
    spec: dict[str, Any],
    cpi: tuple[Decimal, ...],
    spx_tr: tuple[Decimal, ...],
    bond_10y: tuple[Decimal, ...],
    ffr: tuple[Decimal, ...],
) -> None:
    inputs = spec["workbook_inputs"]
    b5 = Decimal(str(inputs["B5"]))
    b7 = Decimal(str(inputs["B7"]))
    b8 = Decimal(str(inputs["B8"]))
    b9 = Decimal(str(inputs["B9"]))
    b20 = Decimal(str(inputs["B20"]))
    b22 = Decimal(str(inputs["B22"]))
    b23 = Decimal(str(inputs["B23"]))
    b24 = Decimal(str(inputs["B24"]))
    m35 = _test_monthly_rate(Decimal(str(inputs["M34"])))
    m36 = int(Decimal(str(inputs["M36"])))
    consumption = evaluation.monthly_consumption
    previous: formula.Part52WorkbookMonth | None = None

    for month in evaluation.months:
        assert month.row == 40 + month.t
        assert month.net_worth == month.portfolio - month.debt
        if previous is None:
            assert month.portfolio == b5
            assert month.debt == _ZERO
            assert month.real_drawdown == _ZERO
            assert month.portfolio_real_return is None
            assert month.debt_real_rate is None
        else:
            assert month.portfolio_real_return is not None
            assert month.debt_real_rate is not None
            cpi_ratio = cpi[month.t] / cpi[month.t - 1]
            spx_real_return = spx_tr[month.t] / spx_tr[month.t - 1] / cpi_ratio - _ONE
            bond_real_return = bond_10y[month.t] / bond_10y[month.t - 1] / cpi_ratio - _ONE
            expected_portfolio_real_return = (
                spx_real_return * b7 + bond_real_return * b8 - b9 / Decimal("12")
            )
            expected_debt_real_rate = (
                m35
                if m36 == 1
                else (
                    _ONE + ffr[month.t - 1] / Decimal("12") + b20 / Decimal("12")
                )
                / cpi_ratio
                - _ONE
            )
            assert month.portfolio_real_return == expected_portfolio_real_return
            assert month.debt_real_rate == expected_debt_real_rate
            assert month.portfolio == previous.portfolio_after_withdrawal * (
                _ONE + month.portfolio_real_return
            )
            assert month.debt == previous.debt_after_draw * (_ONE + month.debt_real_rate)
            if month.t != evaluation.withdrawal_months:
                assert previous.real_drawdown is not None
                expected_drawdown = min(
                    _ZERO,
                    (_ONE + previous.real_drawdown)
                    * spx_tr[month.t]
                    / spx_tr[month.t - 1]
                    / cpi_ratio
                    - _ONE,
                )
                assert month.real_drawdown == expected_drawdown

        if month.t == evaluation.withdrawal_months:
            assert month.consumption is None
            assert month.withdraw is None
            assert month.loan_draw is None
            assert month.real_drawdown is None
            assert month.draw_threshold_hit is None
            assert month.draw_flag is None
            assert month.repay_signal is None
            assert month.repay_flag is None
            assert month.debt_after_draw == month.debt
            assert month.portfolio_after_withdrawal == month.portfolio
            assert month.net_worth_after == month.net_worth
        else:
            assert month.consumption == consumption
            assert month.withdraw is not None
            assert month.loan_draw is not None
            assert month.real_drawdown is not None
            assert month.draw_threshold_hit is not None
            assert month.draw_flag is not None
            assert month.repay_signal is not None
            assert month.repay_flag is not None
            expected_draw_threshold_hit = 1 if month.real_drawdown <= b23 else 0
            expected_repay_signal = (
                1
                if (
                    expected_draw_threshold_hit == 0
                    and month.debt > _ZERO
                    and month.real_drawdown >= b24
                )
                else 0
            )
            assert month.draw_threshold_hit == expected_draw_threshold_hit
            assert month.draw_flag == expected_draw_threshold_hit
            assert month.repay_signal == expected_repay_signal
            assert month.repay_flag == expected_repay_signal
            assert month.loan_draw == (
                consumption * evaluation.borrow_pct * month.draw_flag
                - month.repay_flag * min(month.debt, consumption * b22)
            )
            assert month.withdraw == consumption - month.loan_draw
            assert month.debt_after_draw == month.loan_draw + month.debt
            assert month.portfolio_after_withdrawal == month.portfolio - month.withdraw
            assert month.net_worth_after == (
                month.portfolio_after_withdrawal - month.debt_after_draw
            )

        assert month.ltv == _expected_ltv(month.debt_after_draw, month.portfolio_after_withdrawal)
        previous = month


def test_spec_provenance_is_traceable() -> None:
    spec = formula.load_spec()
    assert spec["schema_version"] == "1.0"

    article = spec["article"]
    assert article["url"].endswith("/timing-leverage-in-retirement-swr-series-part-52/")
    assert article["published"] == "2022-03-21T08:00:00+00:00"
    assert article["modified"] == "2024-11-02T17:07:11+00:00"

    workbook = spec["workbook"]
    assert workbook["source_file"] == "Timing-Leverage-Calc.xlsx"
    assert workbook["sha256"] == _EXPECTED_WORKBOOK_SHA256
    assert workbook["expected_sha256"] == _EXPECTED_WORKBOOK_SHA256
    assert "Calc" in workbook["sheet_names"]
    assert "Return Data" in workbook["sheet_names"]
    assert workbook["core_properties"]["creator"] == "Admin"

    input_fixture = spec["input_fixture"]
    input_path = _REPO_ROOT / input_fixture["path"]
    assert input_fixture["sha256"] == _sha256(input_path)
    assert input_fixture["canonical_source_slice_sha256"] == _sha256(input_path)
    assert input_fixture["observation_count"] == 361
    assert input_fixture["date_range"] == "1965-10-01 to 1995-10-01"
    assert input_fixture["validation"] == "PASS"
    assert spec["extraction"]["input_fixture_validation"] == "PASS"
    assert "binary float" in spec["extraction"]["method"]
    assert "textually" in spec["extraction"]["numeric_serialization"]

    provenance = json.loads(_FIXTURE_PROVENANCE.read_text(encoding="utf-8"))
    assert provenance["source_sha256"] == _EXPECTED_WORKBOOK_SHA256
    assert provenance["artifact_sha256"] == input_fixture["sha256"]
    assert provenance["observation_count"] == 361

    trajectory_fixture = spec["trajectory_fixture"]
    trajectory_path = _REPO_ROOT / trajectory_fixture["path"]
    assert trajectory_fixture["sha256"] == _sha256(trajectory_path)
    assert trajectory_fixture["row_count"] == 361

    rows = formula.load_input_rows()
    assert len(rows) == 361
    assert rows[0]["date"] == "1965-10-01"
    assert rows[-1]["date"] == "1995-10-01"


def test_cohort_mapping_is_explicit() -> None:
    cohort = formula.load_spec()["cohort"]

    assert cohort["offset_cell"] == "O3"
    assert cohort["offset_value"] == "1138"
    assert cohort["return_data_first_row"] == 1141
    assert cohort["return_data_last_row"] == 1501
    assert cohort["calc_first_data_row"] == 40
    assert cohort["calc_last_withdrawal_row"] == 399
    assert cohort["calc_terminal_row"] == 400
    assert cohort["observation_count"] == 361
    assert cohort["withdrawal_months"] == 360
    assert cohort["terminal_row_has_no_withdrawal"] is True
    assert cohort["start_date"] == "1965-10-01"
    assert cohort["end_date"] == "1995-10-01"
    assert cohort["return_data_last_row"] - cohort["return_data_first_row"] + 1 == 361
    assert cohort["calc_terminal_row"] - cohort["calc_first_data_row"] + 1 == 361
    assert "1965-10" in cohort["note"]
    assert "1965-11" in cohort["note"]
    assert "must remain distinct" in cohort["note"]


def test_active_path_formula_semantics_are_recovered() -> None:
    formulas = formula.load_spec()["formula_semantics"]
    expected = {
        "B12": "B5*B11/12",
        "B29": "MAX(AB40:AB400)",
        "S32": "MIN(U40:U400)",
        "S33": "S400-T400",
        "V33": "B5*B6",
        "M35": "(1+M34)^(1/12)-1",
        "AE35": "SUMPRODUCT(B7:B8,AE31:AE32)",
        "AF35": "(1+AE35)^(1/12)-1",
        "AE36": "AE33",
        "AF36": "(1+AE36)^(1/12)-1",
        "S40": "$B$5",
        "U40": "S40-T40",
        "X40": "V40*$B$21*AP40 - AU40*MIN(T40,V40*$B$22)",
        "Y40": "X40+T40",
        "Z40": "S40-W40",
        "AA40": "Z40-Y40",
        "AB40": "IF(Z40>0,  Y40/Z40, 1.01)",
        "AE40": (
            "IF($B$25=4,   FV($AF$35,360-A40,$B$12,-S40,1), 0)"
            "-T40*(1+$AF$36)^(360-A40)"
        ),
        "AF40": "IF(AE40>$V$33,1,0)",
        "AL40": "IF(AI40<=$B$23,1,0)",
        "AM40": "IF(AJ40<=$B$23,1,0)",
        "AN40": "IF(AK40<=$B$23,1,0)",
        "AO40": "1-AF40",
        "AP40": "OFFSET(AL40,0,$B$25-1)",
        "AQ40": "IF(  AND(AL40=0,$T40>0,AI40>=$B$24), 1,0)",
        "AR40": "IF(  AND(AM40=0,$T40>0,AJ40>=$B$24), 1,0)",
        "AS40": "IF(  AND(AN40=0,$T40>0,AK40>=$B$24), 1,0)",
        "AT40": "IF(  AND(AO40=0,$T40>0), 1,0)",
        "AU40": "OFFSET(AQ40,0,$B$25-1)",
        "K41": "G41/G40/$D41*$D40-1",
        "M41": "IF($M$36=1,$M$35,  (1+I40/12+$B$20/12)/D41*D40-1)",
        "N41": "MMULT(K41:L41,$B$7:$B$8)-$B$9/12",
        "S41": "Z40*(1+N41)",
        "T41": "Y40*(1+M41)",
        "AI41": "MIN(0,(1+AI40)*E41/E40-1)",
        "AJ41": "MIN(0,(1+AJ40)*G41/G40-1)",
        "AK41": "MIN(0,(1+AK40)*G41/G40/D41*D40-1)",
    }
    for cell, expression in expected.items():
        assert formulas[cell] == expression, cell


def test_workbook_model_semantics_and_recovered_inputs() -> None:
    spec = formula.load_spec()
    inputs = spec["workbook_inputs"]
    assert inputs["M34"] == "0.015"
    assert inputs["M36"] == "0"
    assert inputs["AE31"] == "0.05"
    assert inputs["AE32"] == "0.01"
    assert inputs["AE33"] == "0.01"
    assert spec["input_fixture"]["columns"] == [
        "date",
        "cpi",
        "spx_tr",
        "bond_10y",
        "ffr",
        "spx",
    ]
    assert spec["trajectory_fixture"]["columns"][-12:] == [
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
    ]

    model = spec["model_semantics"]
    assert model["b25"]["label_cell"] == "C25"
    assert (
        model["b25"]["label"]
        == "1=SPX, 2=SPX-TR, 3=SPX-TR-Real, 4=PortfOnTrack"
    )
    assert model["b25"]["value"] == "3"
    assert model["b25"]["selected_draw_cell"] == "AP"
    assert model["b25"]["selected_repay_cell"] == "AU"
    assert model["b25"]["selected_draw_alias_fields"] == [
        "draw_threshold_hit",
        "draw_flag",
    ]
    assert model["b25"]["selected_repay_alias_fields"] == [
        "repay_signal",
        "repay_flag",
    ]
    assert model["b25"]["models"] == {
        "1": {
            "name": "SPX",
            "drawdown_cell": "AI",
            "draw_flag_cell": "AL",
            "repay_flag_cell": "AQ",
        },
        "2": {
            "name": "SPX-TR",
            "drawdown_cell": "AJ",
            "draw_flag_cell": "AM",
            "repay_flag_cell": "AR",
        },
        "3": {
            "name": "SPX-TR-Real",
            "drawdown_cell": "AK",
            "draw_flag_cell": "AN",
            "repay_flag_cell": "AS",
        },
        "4": {
            "name": "PortfOnTrack",
            "drawdown_cell": None,
            "draw_flag_cell": "AO",
            "repay_flag_cell": "AT",
            "solvency_cell": "AE",
            "on_track_cell": "AF",
        },
    }
    assert model["m34"] == {"cell": "M34", "value": "0.015"}
    assert model["m35"]["cell"] == "M35"
    assert model["m35"]["formula"] == "(1+M34)^(1/12)-1"
    _assert_decimal_close(
        Decimal(model["m35"]["cached_value"]),
        _test_monthly_rate(Decimal(inputs["M34"])),
        _RATE_TOLERANCE,
        "M35 monthly real rate",
    )
    assert model["m36"]["cell"] == "M36"
    assert model["m36"]["value"] == "0"
    assert "M36=1" in model["m36"]["role"]
    assert model["solvency"] == {
        "annual_rate_inputs": {
            "AE31": "0.05",
            "AE32": "0.01",
            "AE33": "0.01",
        },
        "monthly_rate_cells": {
            "AF35": "0.0032737397821989145",
            "AF36": "0.0008295381143461622",
        },
        "fv_cell": "AE40",
        "on_track_cell": "AF40",
        "portfolio_draw_cell": "AO40",
        "portfolio_repay_cell": "AT40",
    }


def test_solver_spec_preserves_raw_configuration_and_constraint_rows() -> None:
    spec = formula.load_spec()
    solver = spec["solver"]
    names = solver["defined_names"]

    assert names["solver_adj"]["value"] == "Calc!$B$11,Calc!$B$21"
    assert names["solver_opt"]["value"] == "Calc!$B$12"
    assert names["solver_eng"]["value"] == "1"
    assert names["solver_typ"]["value"] == "1"
    assert names["solver_neg"]["value"] == "2"
    assert names["solver_pre"]["value"] == "0.000001"
    assert names["solver_cvg"]["value"] == "0.0001"
    assert names["solver_num"]["value"] == "8"
    assert all(item["hidden"] for item in names.values())
    assert all(item["local_sheet_id"] == 0 for item in names.values())

    decoded = solver["decoded"]
    assert decoded["engine"] == {"code": 1, "name": "GRG Nonlinear"}
    assert decoded["objective_sense"] == {
        "code": 1,
        "name": "maximize",
    }
    assert decoded["non_negative"] == {
        "code": 2,
        "name": "do_not_assume_non_negative",
    }
    assert decoded["precision"] == "1e-06"
    assert decoded["convergence"] == "0.0001"

    constraints = solver["constraints"]
    assert len(constraints) == 8
    assert solver["constraint_count"] == 8
    assert solver["unique_constraint_count"] == 6
    assert solver["duplicate_constraint_indices"] == [4, 8]
    assert constraints[0]["effective"] == "S32 >= V32 (1000)"
    assert constraints[1]["effective"] == "S33 >= V33 (250000)"
    assert constraints[2]["effective"] == "B7 <= 1 (1)"
    assert constraints[3]["duplicate_of"] == 3
    assert constraints[4]["effective"] == "B21 <= 1 (1)"
    assert constraints[5]["effective"] == "B23 <= 0 (0)"
    assert constraints[6]["effective"] == "B29 <= B28 (0.5)"
    assert constraints[7]["duplicate_of"] == 7


def test_workbook_constraints_and_implementation_domain_are_separate() -> None:
    spec = formula.load_spec()
    constraints = spec["solver"]["constraints"]
    lhs_cells = {item["lhs_cell"] for item in constraints}

    assert "B11" not in lhs_cells
    assert "B21" in lhs_cells
    assert not any(item["lhs_cell"] == "B21" and item["relation"] == ">=" for item in constraints)
    assert not any(
        item["lhs_cell"] == "B11" and item["relation"] in {">=", "<="} for item in constraints
    )

    domain = spec["implementation_domain"]
    assert domain["withdrawal_rate_lower"] == "0"
    assert domain["withdrawal_rate_upper"] == "0.06"
    assert domain["borrow_pct_lower"] == "0"
    assert domain["borrow_pct_upper"] == "1"
    assert "not workbook constraints" in domain["note"]
    assert "non-negativity is unchecked" in domain["note"]
    assert spec["solver"]["decoded"]["non_negative"]["name"] == "do_not_assume_non_negative"


def test_active_and_secondary_summary_are_documented_separately() -> None:
    spec = formula.load_spec()
    active = spec["recorded_active"]
    secondary = spec["recorded_secondary_summary"]

    assert active != secondary
    assert active["B11"] != secondary["BH11"]
    assert active["B21"] != secondary["BH21"]
    assert active["B26"] == secondary["BH26"] == "125"
    assert active["B27"] == secondary["BH27"] == "47"

    assert Decimal(active["B11"]).quantize(Decimal("0.0001")) == Decimal("0.0391")
    assert Decimal(secondary["BH11"]).quantize(Decimal("0.0001")) == Decimal("0.0391")
    assert Decimal(active["B21"]).quantize(Decimal("0.0001")) == Decimal("0.4108")
    assert Decimal(secondary["BH21"]).quantize(Decimal("0.0001")) == Decimal("0.4108")

    precision = spec["precision_comparison"]
    assert precision["solver_precision"] == "1e-06"
    assert precision["solver_precision_interpretation"] == "unknown"
    assert "automatic scaling" in precision["solver_precision_note"]
    assert "effective tolerance" in precision["solver_precision_note"]
    assert precision["active_is_strictly_feasible"] is False
    assert "active_is_feasible_within_solver_precision" not in precision
    _assert_decimal_close(
        Decimal(precision["active_terminal_net_worth_shortfall"]),
        Decimal("0.22429620166"),
        _CASH_TOLERANCE,
        "active terminal net worth shortfall",
    )
    _assert_decimal_close(
        Decimal(precision["active_max_ltv_excess"]),
        Decimal("2.015300957e-07"),
        _LTV_TOLERANCE,
        "active maximum LTV excess",
    )


def test_formula_evaluator_has_no_production_part52_imports() -> None:
    source = Path(formula.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported_modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            imported_modules.add(node.module)

    assert not any(name == "fbf" or name.startswith("fbf.") for name in imported_modules)
    assert "part52_numba_executor" not in source
    assert "evaluate_part52_feasibility" not in source


def test_evaluator_reproduces_full_active_workbook_trajectory() -> None:
    expected_rows = formula.load_trajectory_rows()
    evaluation = _evaluate_recorded_active()

    assert len(evaluation.months) == len(expected_rows) == 361
    assert evaluation.months[0].date.isoformat() == "1965-10-01"
    assert evaluation.months[-1].date.isoformat() == "1995-10-01"

    for actual, expected in zip(evaluation.months, expected_rows, strict=True):
        row = actual.row
        assert row == int(expected["row"])
        assert actual.t == int(expected["t"])
        assert actual.date.isoformat() == expected["date"]

        _assert_decimal_close(
            actual.portfolio,
            Decimal(expected["portfolio"]),
            _CASH_TOLERANCE,
            f"row {row} portfolio",
        )
        _assert_decimal_close(
            actual.debt,
            Decimal(expected["debt"]),
            _CASH_TOLERANCE,
            f"row {row} debt",
        )
        _assert_decimal_close(
            actual.net_worth,
            Decimal(expected["net_worth"]),
            _CASH_TOLERANCE,
            f"row {row} net worth",
        )
        _assert_optional_decimal_close(
            actual.consumption,
            expected["consumption"],
            _CASH_TOLERANCE,
            f"row {row} consumption",
        )
        _assert_optional_decimal_close(
            actual.withdraw,
            expected["withdraw"],
            _CASH_TOLERANCE,
            f"row {row} withdraw",
        )
        _assert_optional_decimal_close(
            actual.loan_draw,
            expected["loan_draw"],
            _CASH_TOLERANCE,
            f"row {row} loan draw",
        )
        _assert_decimal_close(
            actual.debt_after_draw,
            Decimal(expected["debt_after_draw"]),
            _CASH_TOLERANCE,
            f"row {row} debt after draw",
        )
        _assert_decimal_close(
            actual.portfolio_after_withdrawal,
            Decimal(expected["portfolio_after_withdrawal"]),
            _CASH_TOLERANCE,
            f"row {row} portfolio after withdrawal",
        )
        _assert_decimal_close(
            actual.net_worth_after,
            Decimal(expected["net_worth_after"]),
            _CASH_TOLERANCE,
            f"row {row} net worth after",
        )
        _assert_decimal_close(
            actual.ltv,
            Decimal(expected["ltv"]),
            _LTV_TOLERANCE,
            f"row {row} LTV",
        )
        _assert_optional_decimal_close(
            actual.real_drawdown,
            expected["real_drawdown"],
            _RATE_TOLERANCE,
            f"row {row} real drawdown",
        )
        _assert_optional_int(
            actual.draw_threshold_hit,
            expected["draw_threshold_hit"],
            f"row {row} draw threshold hit",
        )
        _assert_optional_int(
            actual.draw_flag,
            expected["draw_flag"],
            f"row {row} draw flag",
        )
        _assert_optional_int(
            actual.repay_signal,
            expected["repay_signal"],
            f"row {row} repay signal",
        )
        _assert_optional_int(
            actual.repay_flag,
            expected["repay_flag"],
            f"row {row} repay flag",
        )
        _assert_optional_decimal_close(
            actual.portfolio_real_return,
            expected["portfolio_real_return"],
            _RATE_TOLERANCE,
            f"row {row} portfolio real return",
        )
        _assert_optional_decimal_close(
            actual.debt_real_rate,
            expected["debt_real_rate"],
            _RATE_TOLERANCE,
            f"row {row} debt real rate",
        )
        for field in ("spx_drawdown", "spx_tr_drawdown"):
            _assert_optional_decimal_close(
                getattr(actual, field),
                expected[field],
                _RATE_TOLERANCE,
                f"row {row} {field}",
            )
        _assert_optional_decimal_close(
            actual.solvency_fv,
            expected["solvency_fv"],
            _CASH_TOLERANCE,
            f"row {row} solvency FV",
        )
        for field in (
            "on_track",
            "spx_draw_flag",
            "spx_tr_draw_flag",
            "real_draw_flag",
            "portfolio_draw_flag",
            "spx_repay_flag",
            "spx_tr_repay_flag",
            "real_repay_flag",
            "portfolio_repay_flag",
        ):
            _assert_optional_int(
                getattr(actual, field),
                expected[field],
                f"row {row} {field}",
            )


def test_evaluator_reproduces_active_point_metrics_and_constraints() -> None:
    spec = formula.load_spec()
    active = spec["recorded_active"]
    evaluation = _evaluate_recorded_active()

    _assert_decimal_close(
        evaluation.monthly_consumption,
        Decimal(active["B12"]),
        _CASH_TOLERANCE,
        "monthly consumption",
    )
    _assert_decimal_close(
        evaluation.final_portfolio,
        Decimal(active["B14"]),
        _CASH_TOLERANCE,
        "final portfolio",
    )
    _assert_decimal_close(
        evaluation.final_debt,
        Decimal(active["B15"]),
        _CASH_TOLERANCE,
        "final debt",
    )
    _assert_decimal_close(
        evaluation.final_net_worth,
        Decimal(active["B16"]),
        _CASH_TOLERANCE,
        "final net worth",
    )
    _assert_decimal_close(
        evaluation.min_net_worth,
        Decimal(active["B17"]),
        _CASH_TOLERANCE,
        "minimum net worth",
    )
    _assert_decimal_close(
        evaluation.max_ltv,
        Decimal(active["B29"]),
        _LTV_TOLERANCE,
        "maximum LTV",
    )
    assert evaluation.draw_months == int(active["B26"]) == 125
    assert evaluation.repayment_months == int(active["B27"]) == 47
    assert evaluation.withdrawal_months == 360

    assert evaluation.min_net_worth_ok is True
    assert evaluation.terminal_net_worth_ok is False
    assert evaluation.max_ltv_ok is False
    assert evaluation.borrow_pct_ok is True
    assert evaluation.strictly_feasible is False

    terminal_shortfall = evaluation.terminal_net_worth_target - evaluation.final_net_worth
    ltv_excess = evaluation.max_ltv - evaluation.max_ltv_limit
    assert terminal_shortfall > 0
    assert ltv_excess > 0
    _assert_decimal_close(
        terminal_shortfall,
        Decimal("0.22429620166"),
        _CASH_TOLERANCE,
        "terminal net worth shortfall",
    )
    _assert_decimal_close(
        ltv_excess,
        Decimal("2.015300957e-07"),
        _LTV_TOLERANCE,
        "maximum LTV excess",
    )


def test_evaluator_is_deterministic() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    active = spec["recorded_active"]
    arguments = {
        "withdrawal_rate": Decimal(active["B11"]),
        "borrow_pct": Decimal(active["B21"]),
    }
    first = formula.evaluate_part52_workbook(spec, rows, **arguments)
    second = formula.evaluate_part52_workbook(spec, rows, **arguments)
    assert first == second


@pytest.mark.slow
def test_full_wr_borrow_grid_matches_formula_identities() -> None:
    """Exercise all 4,961 pairs in the documented 121 x 41 WR/Borrow grid.

    Each evaluation checks the workbook cash, debt, LTV, trigger, and recurrence
    identities for all 361 rows. The full grid is materially slower than the
    sampled response tests and is marked slow.
    """
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    cpi = tuple(Decimal(row["cpi"]) for row in rows)
    spx_tr = tuple(Decimal(row["spx_tr"]) for row in rows)
    bond_10y = tuple(Decimal(row["bond_10y"]) for row in rows)
    ffr = tuple(Decimal(row["ffr"]) for row in rows)
    b5 = Decimal(str(spec["workbook_inputs"]["B5"]))
    expected_draw_months = int(spec["recorded_active"]["B26"])
    withdrawal_rates = _grid_values(_FULL_GRID_WR_UPPER, _FULL_GRID_WR_STEPS)
    borrow_pcts = _grid_values(_FULL_GRID_BORROW_UPPER, _FULL_GRID_BORROW_STEPS)
    final_net_worth_at_zero_borrow: list[Decimal] = []

    for withdrawal_rate in withdrawal_rates:
        zero_borrow_evaluation: formula.Part52WorkbookEvaluation | None = None
        for borrow_pct in borrow_pcts:
            evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=withdrawal_rate,
                borrow_pct=borrow_pct,
            )
            assert evaluation.withdrawal_rate == withdrawal_rate
            assert evaluation.borrow_pct == borrow_pct
            assert evaluation.monthly_consumption == b5 * withdrawal_rate / Decimal("12")
            assert evaluation.withdrawal_months == 360
            assert evaluation.draw_months == expected_draw_months
            assert evaluation.final_net_worth == evaluation.final_portfolio - evaluation.final_debt
            _assert_month_formula_identities(evaluation, spec, cpi, spx_tr, bond_10y, ffr)
            if borrow_pct == _ZERO:
                zero_borrow_evaluation = evaluation

        assert zero_borrow_evaluation is not None
        final_net_worth_at_zero_borrow.append(zero_borrow_evaluation.final_net_worth)

    assert all(
        current < previous
        for previous, current in zip(
            final_net_worth_at_zero_borrow[:-1],
            final_net_worth_at_zero_borrow[1:],
            strict=True,
        )
    )


def test_ab40_ltv_fallback_at_zero_and_negative_portfolio() -> None:
    formulas = formula.load_spec()["formula_semantics"]
    assert formulas["AB40"] == "IF(Z40>0,  Y40/Z40, 1.01)"

    assert formula._ltv(Decimal("10"), Decimal("20")) == Decimal("0.5")
    assert formula._ltv(Decimal("10"), Decimal("0")) == _LTV_FLOOR
    assert formula._ltv(Decimal("10"), Decimal("-0.0001")) == _LTV_FLOOR
    assert formula._ltv(Decimal("0"), Decimal("0")) == _LTV_FLOOR


def test_synthetic_nonpositive_portfolio_uses_ltv_fallback() -> None:
    spec = _synthetic_spec(observation_count=3)
    rows = _synthetic_rows(
        ("1", "0.000001", "0.000001"),
        ("1", "0.000001", "0.000001"),
    )

    evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.04"),
        borrow_pct=Decimal("0.5"),
    )

    assert evaluation.months[1].portfolio_after_withdrawal < _ZERO
    assert evaluation.months[1].ltv == _LTV_FLOOR
    assert evaluation.months[2].portfolio_after_withdrawal < _ZERO
    assert evaluation.months[2].ltv == _LTV_FLOOR
    assert evaluation.max_ltv == _LTV_FLOOR


@pytest.mark.parametrize(
    ("b23", "expected_draw_threshold_hit"),
    (("-0.2", 0), ("0", 1), ("0.1", 1)),
)
@pytest.mark.parametrize("b24", ("-1", "0", "1"))
def test_initial_row_trigger_uses_documented_b23_b24_formulas(
    b23: str,
    b24: str,
    expected_draw_threshold_hit: int,
) -> None:
    spec = _synthetic_spec(observation_count=3, b23=b23, b24=b24)
    rows = _synthetic_rows(("1", "1", "1"), ("1", "1", "1"))

    evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    first = evaluation.months[0]

    assert first.real_drawdown == _ZERO
    assert first.draw_threshold_hit == expected_draw_threshold_hit
    assert first.draw_flag == expected_draw_threshold_hit
    assert first.repay_signal == 0
    assert first.repay_flag == 0
    expected_loan_draw = (
        evaluation.monthly_consumption * Decimal("0.5") * expected_draw_threshold_hit
    )
    assert first.loan_draw == expected_loan_draw
    assert first.debt_after_draw == expected_loan_draw


def test_m36_one_uses_m35_for_debt_real_rate() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["cohort"]["observation_count"] = 4
    rows = _synthetic_rows(
        ("1", "1", "1", "1"),
        ("1", "1", "1", "1"),
        cpi=("1", "1.01", "1.02", "1.03"),
        ffr=("0.05", "0.05", "0.05", "0.05"),
    )
    zero_spec = copy.deepcopy(spec)
    zero_spec["workbook_inputs"]["M36"] = "0"
    one_spec = copy.deepcopy(spec)
    one_spec["workbook_inputs"]["M36"] = "1"

    zero = formula.evaluate_part52_workbook(
        zero_spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    one = formula.evaluate_part52_workbook(
        one_spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    m35 = _test_monthly_rate(Decimal(one_spec["workbook_inputs"]["M34"]))
    b20 = Decimal(one_spec["workbook_inputs"]["B20"])
    ffr = tuple(Decimal(row["ffr"]) for row in rows)
    cpi = tuple(Decimal(row["cpi"]) for row in rows)

    assert one.months[0].debt_real_rate is None
    for month in one.months[1:]:
        assert month.debt_real_rate is not None
        _assert_decimal_close(
            month.debt_real_rate,
            m35,
            _RATE_TOLERANCE,
            f"row {month.row} M36=1 debt real rate",
        )
    for month in zero.months[1:]:
        expected = (
            _ONE + ffr[month.t - 1] / Decimal("12") + b20 / Decimal("12")
        ) / (cpi[month.t] / cpi[month.t - 1]) - _ONE
        assert month.debt_real_rate is not None
        _assert_decimal_close(
            month.debt_real_rate,
            expected,
            _RATE_TOLERANCE,
            f"row {month.row} M36=0 debt real rate",
        )
    assert one.months[1].debt_real_rate != zero.months[1].debt_real_rate


def test_nominal_drawdown_and_repayment_use_b25_1_branch() -> None:
    evaluation = formula.evaluate_part52_workbook(
        _branch_spec("1"),
        _branch_rows(),
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    first, second, third = evaluation.months[:3]

    assert first.spx_drawdown == first.spx_tr_drawdown == first.real_drawdown == _ZERO
    assert first.spx_draw_flag == first.spx_tr_draw_flag == first.real_draw_flag == 0
    assert first.portfolio_draw_flag == 1
    assert first.draw_flag == 0
    assert first.repay_flag == 0
    assert first.loan_draw == _ZERO

    assert second.spx_drawdown == Decimal("-0.2")
    assert second.spx_tr_drawdown == Decimal("-0.05")
    assert second.real_drawdown == Decimal("-0.05")
    assert second.spx_draw_flag == 1
    assert second.spx_tr_draw_flag == 0
    assert second.real_draw_flag == 0
    assert second.portfolio_draw_flag == 1
    assert second.draw_flag == 1
    assert second.repay_flag == 0
    assert second.loan_draw == evaluation.monthly_consumption * Decimal("0.5")

    assert third.spx_drawdown == Decimal("-0.05")
    assert third.spx_draw_flag == 0
    assert third.spx_repay_flag == 1
    assert third.draw_flag == 0
    assert third.repay_flag == 1
    assert third.loan_draw == -min(
        third.debt,
        evaluation.monthly_consumption * Decimal("1"),
    )


@pytest.mark.parametrize(
    ("b25", "draw_field", "repay_field"),
    (
        ("1", "spx_draw_flag", "spx_repay_flag"),
        ("2", "spx_tr_draw_flag", "spx_tr_repay_flag"),
        ("3", "real_draw_flag", "real_repay_flag"),
        ("4", "portfolio_draw_flag", "portfolio_repay_flag"),
    ),
)
def test_b25_offset_selects_documented_branch(
    b25: str,
    draw_field: str,
    repay_field: str,
) -> None:
    spec = _branch_spec(b25)
    b23 = Decimal(spec["workbook_inputs"]["B23"])
    b24 = Decimal(spec["workbook_inputs"]["B24"])
    evaluation = formula.evaluate_part52_workbook(
        spec,
        _branch_rows(),
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    for month in evaluation.months[:-1]:
        assert month.spx_drawdown is not None
        assert month.spx_tr_drawdown is not None
        assert month.real_drawdown is not None
        assert month.on_track is not None
        assert month.spx_draw_flag == (1 if month.spx_drawdown <= b23 else 0)
        assert month.spx_tr_draw_flag == (1 if month.spx_tr_drawdown <= b23 else 0)
        assert month.real_draw_flag == (1 if month.real_drawdown <= b23 else 0)
        assert month.portfolio_draw_flag == 1 - month.on_track
        assert month.spx_repay_flag == (
            1
            if (
                month.spx_draw_flag == 0
                and month.debt > _ZERO
                and month.spx_drawdown >= b24
            )
            else 0
        )
        assert month.spx_tr_repay_flag == (
            1
            if (
                month.spx_tr_draw_flag == 0
                and month.debt > _ZERO
                and month.spx_tr_drawdown >= b24
            )
            else 0
        )
        assert month.real_repay_flag == (
            1
            if (
                month.real_draw_flag == 0
                and month.debt > _ZERO
                and month.real_drawdown >= b24
            )
            else 0
        )
        assert month.portfolio_repay_flag == (
            1 if month.portfolio_draw_flag == 0 and month.debt > _ZERO else 0
        )
        assert month.draw_flag == month.draw_threshold_hit == getattr(month, draw_field)
        assert month.repay_signal == month.repay_flag == getattr(month, repay_field)


@pytest.mark.parametrize("b23,expected_flag", (("-0.2", 0), ("0.1", 1)))
@pytest.mark.parametrize("b25", ("1", "2", "3", "4"))
def test_initial_row_trigger_semantics_cover_all_branch_selections(
    b23: str,
    expected_flag: int,
    b25: str,
) -> None:
    evaluation = formula.evaluate_part52_workbook(
        _branch_spec(b25, b23=b23, b24="0"),
        _branch_rows(),
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    first = evaluation.months[0]

    assert first.spx_drawdown == first.spx_tr_drawdown == first.real_drawdown == _ZERO
    if b25 in {"1", "2", "3"}:
        assert first.spx_draw_flag == expected_flag
        assert first.spx_tr_draw_flag == expected_flag
        assert first.real_draw_flag == expected_flag
    else:
        assert first.on_track is not None
        assert first.portfolio_draw_flag == 1 - first.on_track
    assert first.draw_flag == first.draw_threshold_hit
    assert first.repay_flag == first.repay_signal == 0


def test_b25_4_solvency_fv_and_portfolio_triggers_follow_workbook_formulas() -> None:
    base_spec = _branch_spec("4")
    rows = _branch_rows()
    b7 = Decimal(base_spec["workbook_inputs"]["B7"])
    b8 = Decimal(base_spec["workbook_inputs"]["B8"])
    ae31 = Decimal(base_spec["workbook_inputs"]["AE31"])
    ae32 = Decimal(base_spec["workbook_inputs"]["AE32"])
    ae33 = Decimal(base_spec["workbook_inputs"]["AE33"])
    af35 = _test_monthly_rate(b7 * ae31 + b8 * ae32)
    af36 = _test_monthly_rate(ae33)
    horizon = int(base_spec["cohort"]["withdrawal_months"])

    for target in (Decimal("250000"), Decimal("1000000000")):
        spec = copy.deepcopy(base_spec)
        spec["limits"]["terminal_net_worth"]["value"] = str(target)
        evaluation = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )
        for month in evaluation.months:
            assert month.solvency_fv is not None
            remaining = horizon - month.t
            fv_component = _test_future_value(
                af35,
                remaining,
                evaluation.monthly_consumption,
                -month.portfolio,
            )
            expected_fv = fv_component - month.debt * (_ONE + af36) ** remaining
            _assert_decimal_close(
                month.solvency_fv,
                expected_fv,
                _CASH_TOLERANCE,
                f"row {month.row} solvency FV",
            )
            expected_on_track = 1 if expected_fv > target else 0
            assert month.on_track == expected_on_track
            if month.t == evaluation.withdrawal_months:
                assert month.portfolio_draw_flag is None
                assert month.portfolio_repay_flag is None
                continue
            assert month.portfolio_draw_flag == 1 - expected_on_track
            expected_repay = (
                1 if expected_on_track == 1 and month.debt > _ZERO else 0
            )
            assert month.portfolio_repay_flag == expected_repay
            assert month.draw_flag == month.portfolio_draw_flag
            assert month.repay_flag == month.portfolio_repay_flag

        if target == Decimal("1000000000"):
            first = evaluation.months[0]
            assert first.portfolio_draw_flag == 1
            assert first.draw_flag == 1
            assert first.loan_draw is not None
            assert first.loan_draw > _ZERO


def test_synthetic_spec_supports_terminal_row_without_withdrawal() -> None:
    spec = _synthetic_spec(observation_count=4)
    rows = _synthetic_rows(("1", "1", "1", "1"), ("1", "1", "1", "1"))

    evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    terminal = evaluation.months[-1]

    assert evaluation.withdrawal_months == 3
    assert terminal.t == 3
    assert terminal.consumption is None
    assert terminal.withdraw is None
    assert terminal.loan_draw is None
    assert terminal.debt_after_draw == terminal.debt
    assert terminal.portfolio_after_withdrawal == terminal.portfolio
    assert terminal.net_worth_after == terminal.net_worth


def test_missing_workbook_input_is_rejected() -> None:
    spec = copy.deepcopy(formula.load_spec())
    del spec["workbook_inputs"]["B23"]

    with pytest.raises(ValueError, match="missing required cell 'B23'"):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


def test_missing_input_column_is_rejected() -> None:
    rows = list(formula.load_input_rows())
    del rows[0]["cpi"]

    with pytest.raises(ValueError, match="missing required columns: cpi"):
        formula.evaluate_part52_workbook(
            formula.load_spec(),
            tuple(rows),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


def test_missing_input_column_in_non_initial_row_is_rejected() -> None:
    rows = list(formula.load_input_rows())
    del rows[1]["cpi"]

    with pytest.raises(ValueError, match="missing required columns: cpi"):
        formula.evaluate_part52_workbook(
            formula.load_spec(),
            tuple(rows),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


@pytest.mark.parametrize(
    ("source", "key"),
    (
        ("workbook_input", "B5"),
        ("limit", "max_ltv"),
        ("row", "cpi"),
    ),
)
def test_malformed_numeric_input_is_rejected(source: str, key: str) -> None:
    spec = copy.deepcopy(formula.load_spec())
    rows = list(formula.load_input_rows())
    if source == "workbook_input":
        spec["workbook_inputs"][key] = "not-a-number"
    elif source == "limit":
        spec["limits"][key]["value"] = "not-a-number"
    else:
        rows[1][key] = "not-a-number"

    with pytest.raises(
        ValueError,
        match="Part 52 numeric value is invalid: 'not-a-number'",
    ) as exc_info:
        formula.evaluate_part52_workbook(
            spec,
            tuple(rows),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )
    assert isinstance(exc_info.value.__cause__, InvalidOperation)


def test_missing_spec_section_is_rejected() -> None:
    spec = copy.deepcopy(formula.load_spec())
    del spec["limits"]

    with pytest.raises(ValueError, match="missing required object 'limits'"):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


def test_missing_limit_value_is_rejected() -> None:
    spec = copy.deepcopy(formula.load_spec())
    del spec["limits"]["max_ltv"]

    with pytest.raises(ValueError, match="missing required value 'max_ltv'"):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


def test_non_integer_b25_is_rejected() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = "3.5"

    with pytest.raises(ValueError, match="B25 must be an integer"):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


@pytest.mark.parametrize("b25", ("0", "5"))
def test_unsupported_b25_is_rejected(b25: str) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = b25

    with pytest.raises(
        ValueError,
        match="workbook input B25 must be one of 1, 2, 3, 4",
    ):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


@pytest.mark.parametrize("m36", ("-1", "2", "0.5"))
def test_invalid_m36_is_rejected(m36: str) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["M36"] = m36

    with pytest.raises(ValueError, match="workbook input M36 must be 0 or 1"):
        formula.evaluate_part52_workbook(
            spec,
            formula.load_input_rows(),
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )


def test_observation_count_mismatch_is_rejected() -> None:
    rows = formula.load_input_rows()

    with pytest.raises(ValueError, match="do not match cohort observation count"):
        formula.evaluate_part52_workbook(
            formula.load_spec(),
            rows[:-1],
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )
