"""Containment and branch tests for the Part 52 interval workbook evaluator."""

from __future__ import annotations

import ast
import copy
from decimal import (
    ROUND_CEILING,
    ROUND_DOWN,
    ROUND_FLOOR,
    ROUND_HALF_EVEN,
    ROUND_UP,
    Decimal,
    InvalidOperation,
    localcontext,
)
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from tests.support.ern import (
    part52_workbook_evidence as evidence,
    part52_workbook_formula as formula,
    part52_workbook_interval as interval_arithmetic,
    part52_workbook_interval_evaluator as interval_evaluator,
)
from tests.support.ern.part52_workbook_interval import (
    ROOT_MAX_PRECISION_DIGITS,
    DecimalInterval,
    IntervalContainmentError,
    IntervalPrecisionExhaustionError,
    UnsupportedIntervalInputError,
)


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
    spx: tuple[str, ...] | None = None,
) -> tuple[dict[str, str], ...]:
    spx_values = spx_tr if spx is None else spx
    if len(spx_values) != len(spx_tr):
        raise ValueError("synthetic spx and spx_tr series must have equal length")
    return tuple(
        {
            "date": f"2000-{index + 1:02d}-01",
            "cpi": cpi[index],
            "spx_tr": spx_tr[index],
            "bond_10y": bond_10y[index],
            "ffr": ffr[index],
            "spx": spx_values[index],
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
    else:
        if interval_evaluation.max_ltv_lower_bound is not None:
            assert interval_evaluation.max_ltv_lower_bound <= point_evaluation.max_ltv
        if interval_evaluation.max_ltv_upper_bound is not None:
            assert interval_evaluation.max_ltv_upper_bound >= point_evaluation.max_ltv


def _fraction(value: Decimal) -> Fraction:
    numerator, denominator = value.as_integer_ratio()
    return Fraction(numerator, denominator)


def _reference_solvency_fv(
    annual_rate: Decimal,
    *,
    portfolio: Decimal = Decimal("1000000"),
    withdrawal_rate: Decimal = Decimal("0.04"),
    months: int = 3,
) -> Decimal:
    with localcontext() as context:
        context.prec = 220
        monthly_rate = (
            (Decimal(1) + annual_rate) ** (Decimal(1) / Decimal(12)) - Decimal(1)
        )
        consumption = portfolio * withdrawal_rate / Decimal(12)
        growth = (Decimal(1) + monthly_rate) ** months
        payment_factor = Decimal(1) + monthly_rate
        return (
            portfolio * growth
            - consumption * payment_factor * (growth - Decimal(1)) / monthly_rate
        )


def _af35_counterexample_spec_and_reference() -> tuple[
    dict[str, Any],
    tuple[dict[str, str], ...],
    formula.Part52WorkbookEvaluation,
]:
    spec = _synthetic_spec(b25="4", m36="0")
    spec["cohort"]["observation_count"] = 4
    spec["cohort"]["withdrawal_months"] = 3
    inputs = spec["workbook_inputs"]
    inputs["B7"] = "0.333333"
    inputs["B8"] = "0.666667"
    inputs["AE31"] = "0.05"
    inputs["AE32"] = "0.01"
    rows = _synthetic_rows()

    exact_annual = (
        _fraction(Decimal("0.333333")) * _fraction(Decimal("0.05"))
        + _fraction(Decimal("0.666667")) * _fraction(Decimal("0.01"))
    )
    with localcontext() as context:
        context.prec = 220
        exact_annual_decimal = Decimal(exact_annual.numerator) / Decimal(
            exact_annual.denominator
        )
    with localcontext() as context:
        context.prec = 2
        rounded_annual_decimal = (
            Decimal("0.333333") * Decimal("0.05")
            + Decimal("0.666667") * Decimal("0.01")
        )
    exact_fv = _reference_solvency_fv(exact_annual_decimal)
    rounded_fv = _reference_solvency_fv(rounded_annual_decimal)
    with localcontext() as context:
        context.prec = 220
        target = (exact_fv + rounded_fv) / Decimal(2)
    spec["limits"]["terminal_net_worth"]["value"] = str(target)

    with localcontext() as context:
        context.prec = 220
        reference = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.5"),
        )
    return spec, rows, reference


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


def test_interval_evaluator_contains_1929_cohort_box_across_repayment_branches() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows(evidence.FIXTURE_1929_PATH)
    rows_1965 = formula.load_input_rows()
    assert len(rows) == 361
    assert rows[0]["date"] == "1929-08-01"
    assert rows[-1]["date"] == "1959-08-01"
    assert rows[0]["cpi"] == "17.3"
    assert rows[0]["spx_tr"] == "2.2785214"
    assert rows[0]["bond_10y"] == "114.4389219"
    assert rows[0]["ffr"] == "0.0316"
    assert rows[0]["spx"] == "31.82"
    assert rows != rows_1965

    box_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval(Decimal("0.01"), Decimal("0.03")),
        borrow_pct=DecimalInterval(Decimal("0"), Decimal("0.5")),
    )

    assert box_evaluation.max_ltv is not None
    assert box_evaluation.unresolved_reasons == ()

    observed_repayment_months: set[int] = set()
    for withdrawal_rate in ("0.01", "0.03"):
        for borrow_pct in ("0", "0.25", "0.5"):
            point_evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=Decimal(withdrawal_rate),
                borrow_pct=Decimal(borrow_pct),
            )
            assert point_evaluation.months[0].date.isoformat() == "1929-08-01"
            assert point_evaluation.months[-1].date.isoformat() == "1959-08-01"
            observed_repayment_months.add(point_evaluation.repayment_months)
            _assert_contains_point_metrics(box_evaluation, point_evaluation)
            if withdrawal_rate == "0.01" and borrow_pct == "0":
                point_1965 = formula.evaluate_part52_workbook(
                    spec,
                    rows_1965,
                    withdrawal_rate=Decimal(withdrawal_rate),
                    borrow_pct=Decimal(borrow_pct),
                )
                assert point_evaluation.min_net_worth != point_1965.min_net_worth

    assert 0 in observed_repayment_months
    assert any(months > 0 for months in observed_repayment_months)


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
    assert interval_evaluation.max_ltv_lower_bound is not None
    assert interval_evaluation.max_ltv_upper_bound is None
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
            assert interval_evaluation.max_ltv_lower_bound <= point_evaluation.max_ltv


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


@pytest.mark.parametrize("b25", ("1", "2", "3", "4"))
@pytest.mark.parametrize("m36", ("0", "1"))
def test_interval_evaluator_supports_all_recovered_branches(b25: str, m36: str) -> None:
    spec = _synthetic_spec(b25=b25, m36=m36, b23="-0.1", b24="-0.05")
    if b25 == "4":
        spec["limits"]["terminal_net_worth"]["value"] = "2000000"
    rows = _synthetic_rows(
        spx_tr=("100", "80", "95", "95"),
        cpi=("1", "1.05", "1.1", "1.1"),
        ffr=("0", "0.02", "0.01", "0.01"),
        spx=("100", "70", "90", "90"),
    )

    box_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval(Decimal("0.02"), Decimal("0.04")),
        borrow_pct=DecimalInterval(Decimal("0"), Decimal("0.5")),
    )
    assert box_evaluation.unresolved_reasons == ()
    for wr_text in ("0.02", "0.04"):
        for bp_text in ("0", "0.5"):
            point_evaluation = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=Decimal(wr_text),
                borrow_pct=Decimal(bp_text),
            )
            _assert_contains_point_metrics(box_evaluation, point_evaluation)


@pytest.mark.parametrize("b25", ("1", "2", "3"))
def test_interval_evaluator_handles_debt_zero_and_repayment_transitions(b25: str) -> None:
    spec = _synthetic_spec(b25=b25, m36="0", b23="-0.1", b24="-0.05")
    rows = _synthetic_rows(spx_tr=("100", "80", "95", "95"))

    zero_debt = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.03"),
        borrow_pct=_point("0"),
    )
    assert zero_debt.max_ltv is not None
    _assert_contains_point_metrics(
        zero_debt,
        formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.03"),
            borrow_pct=Decimal("0"),
        ),
    )

    levered_point = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    assert levered_point.repayment_months > 0
    box = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.03"),
        borrow_pct=DecimalInterval(Decimal("0"), Decimal("0.5")),
    )
    assert box.max_ltv is not None
    _assert_contains_point_metrics(box, levered_point)


def test_interval_evaluator_b25_four_crosses_solvency_threshold_and_repays() -> None:
    spec = _synthetic_spec(b25="4", m36="0", b23="-0.1", b24="-0.05")
    spec["limits"]["terminal_net_worth"]["value"] = "2000000"
    rows = _synthetic_rows(
        spx_tr=("100", "110", "121", "133"),
        cpi=("1", "1", "1", "1"),
        ffr=("0", "0", "0", "0"),
    )

    low_rate_point = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    high_rate_point = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.04"),
        borrow_pct=Decimal("0.5"),
    )
    assert low_rate_point.repayment_months > 0
    assert high_rate_point.repayment_months == 0

    box_evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval(Decimal("0.03"), Decimal("0.04")),
        borrow_pct=DecimalInterval(Decimal("0"), Decimal("0.5")),
    )
    assert box_evaluation.unresolved_reasons == ()
    assert box_evaluation.max_ltv is not None
    _assert_contains_point_metrics(box_evaluation, low_rate_point)
    _assert_contains_point_metrics(box_evaluation, high_rate_point)


def test_interval_evaluator_preserves_one_sided_ltv_bounds_on_zero_crossing() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    evaluation = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=DecimalInterval(Decimal("0.035"), Decimal("0.045")),
        borrow_pct=DecimalInterval(Decimal("0.2"), Decimal("0.8")),
    )

    assert evaluation.max_ltv is None
    assert evaluation.max_ltv_lower_bound is not None
    assert evaluation.max_ltv_upper_bound is None
    assert evaluation.unresolved_reasons
    for wr_value in (Decimal("0.035"), Decimal("0.045")):
        for borrow_value in (Decimal("0.2"), Decimal("0.8")):
            point = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=wr_value,
                borrow_pct=borrow_value,
            )
            assert evaluation.max_ltv_lower_bound <= point.max_ltv
    for wr_value in (Decimal("0.035"), Decimal("0.045")):
        for borrow_value in (Decimal("0.2"), Decimal("0.8")):
            _assert_contains_point_metrics(
                evaluation,
                formula.evaluate_part52_workbook(
                    spec,
                    rows,
                    withdrawal_rate=wr_value,
                    borrow_pct=borrow_value,
                ),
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


def test_interval_evaluator_distinguishes_unsupported_m34_input() -> None:
    rows = _synthetic_rows()

    for m36 in ("0", "1"):
        spec = _synthetic_spec(m36=m36)
        spec["workbook_inputs"]["M34"] = "-2"

        with pytest.raises(InvalidOperation):
            formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=Decimal("0.03"),
                borrow_pct=Decimal("0.5"),
            )
        with pytest.raises(
            UnsupportedIntervalInputError,
            match="annual_rate must be at least -1",
        ):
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


@pytest.mark.parametrize(
    "m34_text",
    (
        "1e50",
        "1e53",
        "1e1000",
        "-0.9999999999999999999999999999",
    ),
)
def test_interval_evaluator_supports_m36_one_extreme_m34_values(
    m34_text: str,
) -> None:
    spec = _synthetic_spec(m36="1")
    rows = _synthetic_rows()
    spec["workbook_inputs"]["M34"] = m34_text

    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=Decimal("0.03"),
        borrow_pct=Decimal("0.5"),
    )
    assert point_evaluation.final_net_worth.is_finite()
    assert all(
        month.solvency_fv is None or month.solvency_fv.is_finite()
        for month in point_evaluation.months
    )

    with localcontext() as context:
        context.prec = 120
        high_precision_reference = formula.evaluate_part52_workbook(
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
    assert interval_evaluation.unresolved_reasons == ()
    _assert_contains_point_metrics(interval_evaluation, high_precision_reference)


def test_interval_evaluator_propagates_root_resource_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _synthetic_spec(m36="1")
    rows = _synthetic_rows()
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()
    monkeypatch.setattr(
        interval_arithmetic,
        "ROOT_PRECISION_DIGITS",
        ROOT_MAX_PRECISION_DIGITS + 1,
    )
    try:
        with pytest.raises(
            IntervalPrecisionExhaustionError,
            match="exceeds resource limit",
        ):
            interval_evaluator.evaluate_part52_workbook_interval(
                spec,
                rows,
                withdrawal_rate=_point("0.03"),
                borrow_pct=_point("0.5"),
            )
    finally:
        interval_arithmetic.twelfth_root_interval.cache_clear()
        interval_arithmetic.monthly_rate_interval.cache_clear()


def test_interval_evaluator_propagates_root_containment_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _synthetic_spec(m36="1")
    rows = _synthetic_rows()
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()
    monkeypatch.setattr(
        interval_arithmetic,
        "_scaled_integer_decimal",
        lambda _integer, exponent: Decimal((0, (0,), exponent)),
    )
    try:
        with pytest.raises(
            IntervalContainmentError,
            match="strictly positive",
        ):
            interval_evaluator.evaluate_part52_workbook_interval(
                spec,
                rows,
                withdrawal_rate=_point("0.03"),
                borrow_pct=_point("0.5"),
            )
    finally:
        interval_arithmetic.twelfth_root_interval.cache_clear()
        interval_arithmetic.monthly_rate_interval.cache_clear()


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


def test_af35_counterexample_is_sound_and_context_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec, rows, reference = _af35_counterexample_spec_and_reference()
    trace: list[tuple[DecimalInterval, tuple[tuple[int, int], ...]]] = []
    original_solvency_branches = interval_evaluator._branch_combinations_solvency

    def recording_solvency_branches(
        solvency_fv: DecimalInterval,
        debt: DecimalInterval,
        terminal_net_worth_target: Decimal,
    ) -> tuple[tuple[int, int], ...]:
        branches = original_solvency_branches(
            solvency_fv,
            debt,
            terminal_net_worth_target,
        )
        trace.append((solvency_fv, branches))
        return branches

    monkeypatch.setattr(
        interval_evaluator,
        "_branch_combinations_solvency",
        recording_solvency_branches,
    )

    def evaluate() -> tuple[
        interval_evaluator.Part52WorkbookIntervalEvaluation,
        tuple[tuple[DecimalInterval, tuple[tuple[int, int], ...]], ...],
    ]:
        interval_arithmetic.twelfth_root_interval.cache_clear()
        interval_arithmetic.monthly_rate_interval.cache_clear()
        trace.clear()
        result = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.04"),
            borrow_pct=_point("0.5"),
        )
        return result, tuple(trace)

    baseline, baseline_trace = evaluate()
    assert baseline.max_ltv is not None
    assert baseline.unresolved_reasons == ()
    assert reference.months[0].draw_flag == 1
    assert baseline_trace
    assert all(branches == ((1, 0),) for _, branches in baseline_trace)
    _assert_contains_point_metrics(baseline, reference)

    contexts: tuple[tuple[int | None, str | None], ...] = (
        (None, None),
        (2, ROUND_HALF_EVEN),
        (2, ROUND_UP),
        (2, ROUND_DOWN),
        (80, ROUND_CEILING),
        (120, ROUND_FLOOR),
    )
    for precision, rounding in contexts:
        if precision is None:
            result, branches = evaluate()
        else:
            assert rounding is not None
            with localcontext() as context:
                context.prec = precision
                context.rounding = rounding
                result, branches = evaluate()
        assert result == baseline
        assert branches == baseline_trace
        assert result.max_ltv is not None
        _assert_contains_point_metrics(result, reference)

    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()


@pytest.mark.parametrize(
    ("b25", "expected_af35_calls"),
    (("4", 2), ("1", 1)),
)
def test_af35_validation_and_branch_use_same_interval_enclosure(
    monkeypatch: pytest.MonkeyPatch,
    b25: str,
    expected_af35_calls: int,
) -> None:
    spec, rows, _ = _af35_counterexample_spec_and_reference()
    spec["workbook_inputs"]["B25"] = b25
    recorded: list[Decimal | DecimalInterval] = []
    original_monthly = interval_arithmetic.monthly_rate_interval

    def recording_monthly(
        annual_rate: Decimal | DecimalInterval,
    ) -> DecimalInterval:
        recorded.append(annual_rate)
        return original_monthly(annual_rate)

    monkeypatch.setattr(
        interval_evaluator,
        "monthly_rate_interval",
        recording_monthly,
    )
    interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.04"),
        borrow_pct=_point("0.5"),
    )
    af35_enclosures = [
        annual_rate
        for annual_rate in recorded
        if isinstance(annual_rate, DecimalInterval)
    ]
    assert len(af35_enclosures) == expected_af35_calls
    exact_annual = (
        _fraction(Decimal("0.333333")) * _fraction(Decimal("0.05"))
        + _fraction(Decimal("0.666667")) * _fraction(Decimal("0.01"))
    )
    for annual_rate in af35_enclosures:
        assert _fraction(annual_rate.lower) <= exact_annual <= _fraction(
            annual_rate.upper
        )
    assert all(annual_rate == af35_enclosures[0] for annual_rate in af35_enclosures)

    with localcontext() as context:
        context.prec = 220
        annual_decimal = Decimal(exact_annual.numerator) / Decimal(
            exact_annual.denominator
        )
        reference_monthly = (
            (Decimal(1) + annual_decimal) ** (Decimal(1) / Decimal(12)) - Decimal(1)
        )
    for annual_rate in af35_enclosures:
        monthly = original_monthly(annual_rate)
        assert monthly.lower <= reference_monthly <= monthly.upper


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


def _af35_spec(
    *,
    b7: str,
    b8: str,
    ae31: str,
    ae32: str,
    b25: str = "4",
) -> dict[str, Any]:
    spec = _synthetic_spec(b25=b25, m36="0")
    spec["cohort"]["observation_count"] = 4
    spec["cohort"]["withdrawal_months"] = 3
    spec["workbook_inputs"].update(
        {
            "B7": b7,
            "B8": b8,
            "AE31": ae31,
            "AE32": ae32,
        }
    )
    return spec


def _af35_annual_interval(
    *,
    b7: str,
    b8: str,
    ae31: str,
    ae32: str,
) -> DecimalInterval:
    return (
        _point(b7) * _point(ae31)
        + _point(b8) * _point(ae32)
    )


@pytest.mark.parametrize(
    ("b7", "b8", "ae31", "ae32", "expected_annual"),
    (
        ("-0.5", "1.5", "0.05", "0.01", Fraction(-1, 100)),
        ("1.5", "-0.5", "0.05", "0.01", Fraction(7, 100)),
        ("-0.75", "-0.25", "0.02", "0.04", Fraction(-1, 40)),
        (
            "-0.3333333333333333333333333333333333",
            "0.6666666666666666666666666666666667",
            "0.05",
            "-0.01",
            Fraction("-0.3333333333333333333333333333333333") * Fraction("0.05")
            + Fraction("0.6666666666666666666666666666666667") * Fraction("-0.01"),
        ),
    ),
)
def test_af35_negative_weights_are_enclosed_by_interval_evaluator(
    b7: str,
    b8: str,
    ae31: str,
    ae32: str,
    expected_annual: Fraction,
) -> None:
    spec = _af35_spec(b7=b7, b8=b8, ae31=ae31, ae32=ae32)
    rows = _synthetic_rows()
    with localcontext() as context:
        context.prec = 220
        reference = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.5"),
        )

    result = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.04"),
        borrow_pct=_point("0.5"),
    )

    assert result.unresolved_reasons == ()
    assert result.max_ltv is not None
    _assert_contains_point_metrics(result, reference)
    annual = _af35_annual_interval(
        b7=b7,
        b8=b8,
        ae31=ae31,
        ae32=ae32,
    )
    assert (
        Fraction(b7) * Fraction(ae31) + Fraction(b8) * Fraction(ae32)
        == expected_annual
    )
    assert _fraction(annual.lower) <= expected_annual <= _fraction(annual.upper)
    monthly = interval_arithmetic.monthly_rate_interval(annual)
    target_growth = Fraction(1) + expected_annual
    assert (_fraction(monthly.lower) + 1) ** 12 <= target_growth
    assert target_growth <= (_fraction(monthly.upper) + 1) ** 12


def test_af35_exact_negative_one_is_accepted_at_evaluator_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _af35_spec(b7="1", b8="1", ae31="-0.5", ae32="-0.5")
    rows = _synthetic_rows()
    trace: list[tuple[Decimal | DecimalInterval, DecimalInterval]] = []
    original_monthly = interval_arithmetic.monthly_rate_interval

    def recording_monthly(annual_rate: Decimal | DecimalInterval) -> DecimalInterval:
        monthly = original_monthly(annual_rate)
        if isinstance(annual_rate, DecimalInterval):
            trace.append((annual_rate, monthly))
        return monthly

    monkeypatch.setattr(
        interval_evaluator,
        "monthly_rate_interval",
        recording_monthly,
    )

    result = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.04"),
        borrow_pct=_point("0.5"),
    )

    assert result.max_ltv is not None
    assert trace
    assert all(annual == _point("-1") for annual, _ in trace)
    assert all(monthly == _point("-1") for _, monthly in trace)
    assert interval_arithmetic.monthly_rate_interval(
        _af35_annual_interval(b7="1", b8="1", ae31="-0.5", ae32="-0.5")
    ) == _point("-1")
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()


def test_af35_outward_rounded_lower_below_negative_one_is_rejected() -> None:
    values = {
        "b7": "0.3333333333333333333333333333333333",
        "b8": "1",
        "ae31": "-3",
        "ae32": "-0.0000000000000000000000000000000001",
    }
    exact_annual = (
        Fraction(values["b7"]) * Fraction(values["ae31"])
        + Fraction(values["b8"]) * Fraction(values["ae32"])
    )
    assert exact_annual == -1
    annual = _af35_annual_interval(**values)
    assert _fraction(annual.lower) + 1 < 0
    assert _fraction(annual.upper) + 1 > 0

    with pytest.raises(UnsupportedIntervalInputError, match="at least -1"):
        interval_arithmetic.monthly_rate_interval(annual)
    with pytest.raises(UnsupportedIntervalInputError, match="at least -1"):
        interval_evaluator.evaluate_part52_workbook_interval(
            _af35_spec(**values),
            _synthetic_rows(),
            withdrawal_rate=_point("0.04"),
            borrow_pct=_point("0.5"),
        )


def test_af35_annual_rate_below_negative_one_is_rejected() -> None:
    values = {
        "b7": "1",
        "b8": "1",
        "ae31": "-1",
        "ae32": "-0.0001",
    }
    assert (
        Fraction(values["b7"]) * Fraction(values["ae31"])
        + Fraction(values["b8"]) * Fraction(values["ae32"])
        < -1
    )
    with pytest.raises(UnsupportedIntervalInputError, match="at least -1"):
        interval_evaluator.evaluate_part52_workbook_interval(
            _af35_spec(**values),
            _synthetic_rows(),
            withdrawal_rate=_point("0.04"),
            borrow_pct=_point("0.5"),
        )


def test_af35_nonzero_width_interval_is_sound_and_context_independent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    values = {
        "b7": "0.3333333333333333333333333333333333",
        "b8": "0.6666666666666666666666666666666667",
        "ae31": "0.05",
        "ae32": "0.01",
    }
    spec = _af35_spec(**values)
    rows = _synthetic_rows()
    with localcontext() as context:
        context.prec = 220
        reference = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=Decimal("0.04"),
            borrow_pct=Decimal("0.5"),
        )

    trace: list[tuple[DecimalInterval, DecimalInterval]] = []
    original_monthly = interval_arithmetic.monthly_rate_interval

    def recording_monthly(
        annual_rate: Decimal | DecimalInterval,
    ) -> DecimalInterval:
        monthly = original_monthly(annual_rate)
        if isinstance(annual_rate, DecimalInterval):
            trace.append((annual_rate, monthly))
        return monthly

    monkeypatch.setattr(
        interval_evaluator,
        "monthly_rate_interval",
        recording_monthly,
    )
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()
    baseline = interval_evaluator.evaluate_part52_workbook_interval(
        spec,
        rows,
        withdrawal_rate=_point("0.04"),
        borrow_pct=_point("0.5"),
    )

    assert baseline.unresolved_reasons == ()
    assert baseline.min_net_worth.lower < baseline.min_net_worth.upper
    assert baseline.terminal_net_worth.lower < baseline.terminal_net_worth.upper
    assert baseline.max_ltv is not None
    _assert_contains_point_metrics(baseline, reference)
    assert trace
    exact_annual = (
        Fraction(values["b7"]) * Fraction(values["ae31"])
        + Fraction(values["b8"]) * Fraction(values["ae32"])
    )
    exact_growth = Fraction(1) + exact_annual
    for annual, monthly in trace:
        assert annual.lower < annual.upper
        assert _fraction(annual.lower) <= exact_annual <= _fraction(annual.upper)
        assert (_fraction(monthly.lower) + 1) ** 12 <= exact_growth
        assert exact_growth <= (_fraction(monthly.upper) + 1) ** 12

    with localcontext() as context:
        context.prec = 2
        context.rounding = ROUND_HALF_EVEN
        interval_arithmetic.twelfth_root_interval.cache_clear()
        interval_arithmetic.monthly_rate_interval.cache_clear()
        rounded = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=_point("0.04"),
            borrow_pct=_point("0.5"),
        )
    assert rounded == baseline
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()
