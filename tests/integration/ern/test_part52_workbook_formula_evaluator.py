"""Independent formula-level reproduction of the Part 52 workbook.

These tests exercise the workbook recurrence directly from the recovered
specification and cached input fixture. They do not import or call the
production Part 52 trajectory kernel.
"""

from __future__ import annotations

import ast
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from tests.support.ern import part52_workbook_formula as formula

_REPO_ROOT = Path(__file__).resolve().parents[3]
_FIXTURE_PROVENANCE = formula.FIXTURE_PATH.with_name(
    "part52_solver_workbook_1965_10.provenance.json"
)
_EXPECTED_WORKBOOK_SHA256 = "e0a0dbea11543809b2f2e8544cc84e21a19e0ca864d8ef3664135b945bbcda38"
_CASH_TOLERANCE = Decimal("1e-6")
_LTV_TOLERANCE = Decimal("1e-9")
_RATE_TOLERANCE = Decimal("1e-12")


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
        "S40": "$B$5",
        "U40": "S40-T40",
        "X40": "V40*$B$21*AP40 - AU40*MIN(T40,V40*$B$22)",
        "Y40": "X40+T40",
        "Z40": "S40-W40",
        "AA40": "Z40-Y40",
        "AB40": "IF(Z40>0,  Y40/Z40, 1.01)",
        "K41": "G41/G40/$D41*$D40-1",
        "M41": "IF($M$36=1,$M$35,  (1+I40/12+$B$20/12)/D41*D40-1)",
        "N41": "MMULT(K41:L41,$B$7:$B$8)-$B$9/12",
        "S41": "Z40*(1+N41)",
        "T41": "Y40*(1+M41)",
        "AK41": "MIN(0,(1+AK40)*G41/G40/D41*D40-1)",
        "AN40": "IF(AK40<=$B$23,1,0)",
        "AP40": "OFFSET(AL40,0,$B$25-1)",
        "AS40": "IF(  AND(AN40=0,$T40>0,AK40>=$B$24), 1,0)",
        "AU40": "OFFSET(AQ40,0,$B$25-1)",
    }
    for cell, expression in expected.items():
        assert formulas[cell] == expression, cell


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
