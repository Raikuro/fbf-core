"""Containment and branch tests for the Part 52 interval workbook evaluator."""

from __future__ import annotations

import ast
import copy
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pytest

from tests.support.ern import (
    part52_workbook_formula as formula,
    part52_workbook_interval as interval_arithmetic,
    part52_workbook_interval_evaluator as interval_evaluator,
)
from tests.support.ern.part52_workbook_interval import DecimalInterval


def _point(value: str) -> DecimalInterval:
    return DecimalInterval.point(Decimal(value))


def _synthetic_spec(
    *,
    observation_count: int = 4,
    b25: str = "3",
    b23: str = "-0.1",
    b24: str = "-0.05",
    m36: str = "0",
) -> dict[str, Any]:
    spec = copy.deepcopy(formula.load_spec())
    spec["cohort"]["observation_count"] = observation_count
    spec["workbook_inputs"]["B25"] = b25
    spec["workbook_inputs"]["B23"] = b23
    spec["workbook_inputs"]["B24"] = b24
    spec["workbook_inputs"]["M36"] = m36
    return spec


def _synthetic_rows(
    spx_tr: tuple[str, ...] = ("100", "80", "95", "95"),
    bond_10y: tuple[str, ...] = ("100", "100", "100", "100"),
    cpi: tuple[str, ...] = ("1", "1", "1", "1"),
    ffr: tuple[str, ...] = ("0", "0", "0", "0"),
) -> tuple[dict[str, str], ...]:
    return tuple(
        {
            "date": f"2000-{index + 1:02d}-01",
            "cpi": cpi[index],
            "spx_tr": spx_tr[index],
            "bond_10y": bond_10y[index],
            "ffr": ffr[index],
            "spx": spx_tr[index],
        }
        for index in range(len(spx_tr))
    )


def _assert_contains_point_metrics(
    interval_evaluation: interval_evaluator.Part52WorkbookIntervalEvaluation,
    point_evaluation: formula.Part52WorkbookEvaluation,
) -> None:
    assert interval_evaluation.min_net_worth.contains(point_evaluation.min_net_worth)
    assert interval_evaluation.terminal_net_worth.contains(point_evaluation.final_net_worth)
    if interval_evaluation.max_ltv is not None:
        assert interval_evaluation.max_ltv.contains(point_evaluation.max_ltv)


def test_interval_evaluator_contains_active_recorded_point() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    active = spec["recorded_active"]
    withdrawal_rate = Decimal(active["B11"])
    borrow_pct = Decimal(active["B21"])

    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )
    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval.point(withdrawal_rate),
        borrow_pct=DecimalInterval.point(borrow_pct),
    )

    _assert_contains_point_metrics(interval_evaluation, point_evaluation)
    assert interval_evaluation.max_ltv is not None
    assert interval_evaluation.unresolved_reasons == ()


def test_interval_evaluator_contains_high_borrow_nonmonotone_points() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    withdrawal_rate = Decimal("0.0463")

    for borrow_text in ("0.975", "0.98", "0.99", "1.0"):
        borrow_pct = Decimal(borrow_text)
        point_evaluation = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=withdrawal_rate,
            borrow_pct=borrow_pct,
        )
        interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=DecimalInterval.point(withdrawal_rate),
            borrow_pct=DecimalInterval.point(borrow_pct),
        )
        assert interval_evaluation.max_ltv is not None
        _assert_contains_point_metrics(interval_evaluation, point_evaluation)


def test_interval_evaluator_contains_dense_synthetic_samples() -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    withdrawal_rates = (
        Decimal("0"),
        Decimal("0.01"),
        Decimal("0.02"),
        Decimal("0.03"),
        Decimal("0.04"),
        Decimal("0.06"),
    )
    borrow_pcts = (
        Decimal("0"),
        Decimal("0.25"),
        Decimal("0.5"),
        Decimal("0.75"),
        Decimal("1"),
    )

    for withdrawal_rate in withdrawal_rates:
        for borrow_pct in borrow_pcts:
            point_evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=withdrawal_rate,
                borrow_pct=borrow_pct,
            )
            interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
                spec,
                rows,
                withdrawal_rate=DecimalInterval.point(withdrawal_rate),
                borrow_pct=DecimalInterval.point(borrow_pct),
            )
            assert interval_evaluation.max_ltv is not None
            _assert_contains_point_metrics(interval_evaluation, point_evaluation)


def test_interval_evaluator_box_encloses_sampled_active_points() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    withdrawal_rate = DecimalInterval(Decimal("0"), Decimal("0.03"))
    borrow_pct = DecimalInterval(Decimal("0"), Decimal("0.2"))

    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )

    assert interval_evaluation.max_ltv is not None
    assert interval_evaluation.unresolved_reasons == ()
    for wr_value in (Decimal("0"), Decimal("0.015"), Decimal("0.03")):
        for borrow_value in (Decimal("0"), Decimal("0.1"), Decimal("0.2")):
            point_evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=wr_value,
                borrow_pct=borrow_value,
            )
            _assert_contains_point_metrics(interval_evaluation, point_evaluation)


def test_interval_evaluator_reports_unresolved_ltv_when_portfolio_crosses_zero() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    withdrawal_rate = DecimalInterval(Decimal("0.035"), Decimal("0.045"))
    borrow_pct = DecimalInterval(Decimal("0.2"), Decimal("0.8"))

    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )

    assert interval_evaluation.max_ltv is None
    assert interval_evaluation.max_ltv_is_bounded is False
    assert interval_evaluation.unresolved_reasons
    assert "maximum LTV" in interval_evaluation.unresolved_reasons[0]

    for wr_value in (Decimal("0.035"), Decimal("0.045")):
        for borrow_value in (Decimal("0.2"), Decimal("0.8")):
            point_evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=wr_value,
                borrow_pct=borrow_value,
            )
            assert interval_evaluation.min_net_worth.contains(point_evaluation.min_net_worth)
            assert interval_evaluation.terminal_net_worth.contains(
                point_evaluation.final_net_worth
            )


def test_interval_evaluator_conservatively_hulls_uncertain_repayment_branches() -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    withdrawal_rate = Decimal("0.03")
    no_borrow = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=Decimal("0"),
    )
    levered = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=Decimal("0.5"),
    )

    assert no_borrow.repayment_months == 0
    assert levered.repayment_months > 0

    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval.point(withdrawal_rate),
        borrow_pct=DecimalInterval(Decimal("0"), Decimal("0.5")),
    )

    assert interval_evaluation.max_ltv is not None
    _assert_contains_point_metrics(interval_evaluation, no_borrow)
    _assert_contains_point_metrics(interval_evaluation, levered)


def test_interval_evaluator_hulls_alternative_branch_ltv_values() -> None:
    spec = _synthetic_spec(
        observation_count=4,
        b23="-0.142857142857142857142857143",
        b24="0",
        m36="0",
    )
    rows = _synthetic_rows(spx_tr=("7", "5", "6", "6"))
    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.04"),
        borrow_pct=Decimal("0.1"),
    )
    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval(Decimal("0.04"), Decimal("0.06")),
        borrow_pct=DecimalInterval(Decimal("0.1"), Decimal("0.5")),
    )

    assert interval_evaluation.max_ltv is not None
    _assert_contains_point_metrics(interval_evaluation, point_evaluation)


def test_interval_evaluator_supports_m36_one_branch() -> None:
    spec = _synthetic_spec(m36="1")
    rows = _synthetic_rows()
    withdrawal_rate = Decimal("0.03")
    borrow_pct = Decimal("0.5")

    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )
    interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval.point(withdrawal_rate),
        borrow_pct=DecimalInterval.point(borrow_pct),
    )

    assert interval_evaluation.max_ltv is not None
    _assert_contains_point_metrics(interval_evaluation, point_evaluation)


@pytest.mark.parametrize("b25", ("1", "2", "4"))
def test_interval_evaluator_rejects_unsupported_b25_branches(b25: str) -> None:
    spec = _synthetic_spec(b25=b25)
    rows = _synthetic_rows()

    with pytest.raises(
        interval_evaluator.UnsupportedPart52BranchError,
        match=f"B25={b25} is unsupported",
    ):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


@pytest.mark.parametrize("b25", ("0", "5"))
def test_interval_evaluator_rejects_invalid_b25(b25: str) -> None:
    spec = _synthetic_spec(b25=b25)
    rows = _synthetic_rows()

    with pytest.raises(ValueError, match="B25 must be one of 1, 2, 3, 4"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_rejects_invalid_m36() -> None:
    spec = _synthetic_spec(m36="0.5")
    rows = _synthetic_rows()

    with pytest.raises(ValueError, match="M36 must be 0 or 1"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


@pytest.mark.parametrize("cell", ("AE31", "AE32", "AE33"))
def test_interval_evaluator_rejects_missing_scalar_required_inputs(cell: str) -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    del spec["workbook_inputs"][cell]

    with pytest.raises(ValueError, match=f"missing required cell '{cell}'"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


@pytest.mark.parametrize(
    "limit_name",
    ("min_net_worth", "terminal_net_worth", "max_ltv", "borrow_pct_upper"),
)
def test_interval_evaluator_rejects_missing_scalar_required_limits(
    limit_name: str,
) -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    del spec["limits"][limit_name]

    with pytest.raises(ValueError, match=f"missing required value '{limit_name}'"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_rejects_missing_limits_object() -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    del spec["limits"]

    with pytest.raises(ValueError, match="missing required object 'limits'"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


@pytest.mark.parametrize("b25", ("3.5", "3.0000000000000000000000000001"))
def test_interval_evaluator_rejects_non_integer_b25(b25: str) -> None:
    spec = _synthetic_spec(b25=b25)
    rows = _synthetic_rows()

    with pytest.raises(ValueError, match="must be an integer"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_requires_at_least_two_rows() -> None:
    spec = _synthetic_spec(observation_count=1)
    rows = _synthetic_rows(spx_tr=("100",))

    with pytest.raises(ValueError, match="at least two cohort rows"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


@pytest.mark.parametrize(
    ("column", "bad_value"),
    (("date", "not-a-date"), ("spx", "not-a-number")),
)
def test_interval_evaluator_rejects_malformed_row_values_like_scalar(
    column: str,
    bad_value: str,
) -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()

    for row_index in range(len(rows)):
        malformed_rows = [dict(row) for row in rows]
        malformed_rows[row_index][column] = bad_value
        malformed = tuple(malformed_rows)

        with pytest.raises(ValueError):
            formula.evaluate_part52_workbook(
                spec,
                malformed,
                withdrawal_rate=Decimal("0.03"),
                borrow_pct=Decimal("0.5"),
            )
        with pytest.raises(ValueError):
            interval_evaluator.evaluate_part52_workbook_interval(
                spec,
                malformed,
                withdrawal_rate=_point("0.03"),
                borrow_pct=_point("0.5"),
            )


def test_interval_evaluator_matches_scalar_m34_validation_when_m36_zero() -> None:
    spec = _synthetic_spec(m36="0")
    rows = _synthetic_rows()
    spec["workbook_inputs"]["M34"] = "-2"

    with pytest.raises(InvalidOperation):
        formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )
    with pytest.raises(InvalidOperation):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_supports_m34_negative_one_boundary() -> None:
    rows = _synthetic_rows()

    for m36 in ("0", "1"):
        spec = _synthetic_spec(m36=m36)
        spec["workbook_inputs"]["M34"] = "-1"
        point_evaluation = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0.5"),
        )
        interval_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )

        assert interval_evaluation.max_ltv is not None
        _assert_contains_point_metrics(interval_evaluation, point_evaluation)


def test_interval_evaluator_extreme_m34_requires_root_domain_when_m36_one() -> None:
    spec = _synthetic_spec(m36="1")
    rows = _synthetic_rows()
    spec["workbook_inputs"]["M34"] = "1e53"

    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    assert point_evaluation.final_net_worth.is_finite()

    m36_zero_spec = copy.deepcopy(spec)
    m36_zero_spec["workbook_inputs"]["M36"] = "0"
    accepted = interval_evaluator.evaluate_part52_workbook_interval(
        m36_zero_spec,
        rows,
        withdrawal_rate=_point("0.03"),
        borrow_pct=_point("0.5"),
    )
    assert accepted.max_ltv is not None

    with pytest.raises(RuntimeError, match="twelfth-root bisection failed to converge"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_rejects_missing_input_and_row_count_mismatch() -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()

    missing_spec = copy.deepcopy(spec)
    del missing_spec["workbook_inputs"]["B23"]
    with pytest.raises(ValueError, match="missing required cell 'B23'"):
        interval_evaluator.evaluate_part52_workbook_interval(
            missing_spec,
            rows,
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )

    with pytest.raises(ValueError, match="do not match cohort observation count"):
        interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows[:-1],
            withdrawal_rate=_point("0.03"),
            borrow_pct=_point("0.5"),
        )


def test_interval_evaluator_is_deterministic() -> None:
    spec = _synthetic_spec()
    rows = _synthetic_rows()
    withdrawal_rate = DecimalInterval(Decimal("0.02"), Decimal("0.03"))
    borrow_pct = DecimalInterval(Decimal("0.2"), Decimal("0.5"))

    first = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )
    second = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )

    assert first == second


def test_interval_modules_have_no_production_part52_imports() -> None:
    for module in (interval_evaluator, interval_arithmetic):
        assert module.__file__ is not None
        source = Path(module.__file__).read_text(encoding="utf-8")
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
