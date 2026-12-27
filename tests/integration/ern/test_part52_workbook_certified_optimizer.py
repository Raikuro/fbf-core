"""Integration tests for the Part 52 Phase D2.2 certified optimizer."""

from __future__ import annotations

import copy
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

import pytest

from tests.support.ern import (
    part52_workbook_certified_optimizer as certified,
    part52_workbook_evidence as evidence,
    part52_workbook_formula as formula,
    part52_workbook_interval as interval_arithmetic,
    part52_workbook_interval_evaluator as interval_evaluator,
)
from tests.support.ern.part52_workbook_interval import DecimalInterval

D = Decimal

_DEFAULT_WITHDRAWAL_RATE_LOWER = D("0")
_DEFAULT_WITHDRAWAL_RATE_UPPER = D("0.06")
_DEFAULT_BORROW_PCT_LOWER = D("0")
_DEFAULT_BORROW_PCT_UPPER = D("1")


def _active_initial_candidates() -> tuple[tuple[Decimal, Decimal], ...]:
    return ((D("0.038"), D("0.4")),)


def _active_config(
    *,
    withdrawal_rate_lower: Decimal = _DEFAULT_WITHDRAWAL_RATE_LOWER,
    withdrawal_rate_upper: Decimal = _DEFAULT_WITHDRAWAL_RATE_UPPER,
    borrow_pct_lower: Decimal = _DEFAULT_BORROW_PCT_LOWER,
    borrow_pct_upper: Decimal = _DEFAULT_BORROW_PCT_UPPER,
) -> certified.Part52CertifiedOptimizerConfig:
    return certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_lower=withdrawal_rate_lower,
        withdrawal_rate_upper=withdrawal_rate_upper,
        borrow_pct_lower=borrow_pct_lower,
        borrow_pct_upper=borrow_pct_upper,
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=2,
    )


def test_default_callbacks_certify_active_spec_with_verified_incumbent_bound() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = _active_config()
    withdrawal_rate, borrow_pct = _active_initial_candidates()[0]
    point_evaluation = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=withdrawal_rate,
        borrow_pct=borrow_pct,
    )

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.active_branch == "B25=3"
    assert result.specification_identity is not None
    assert "workbook_sha256=" in result.specification_identity
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == withdrawal_rate
    assert result.incumbent.borrow_pct == borrow_pct
    assert result.incumbent.monthly_consumption.contains(point_evaluation.monthly_consumption)
    assert result.incumbent.min_net_worth.contains(point_evaluation.min_net_worth)
    assert result.incumbent.terminal_net_worth.contains(point_evaluation.final_net_worth)
    assert result.incumbent.max_ltv is not None
    assert result.incumbent.max_ltv.contains(point_evaluation.max_ltv)
    assert result.global_lower_bound == withdrawal_rate
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap == D("0.06") - withdrawal_rate
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 2
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.pruned_boxes >= 1
    assert result.non_improving_pruned_boxes >= 1
    assert result.unresolved_boxes == 1
    assert result.assumptions
    assert result.limitations


def test_active_ltv_zero_crossing_box_is_subdivided_and_retained() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = _active_config(
        withdrawal_rate_lower=D("0.035"),
        withdrawal_rate_upper=D("0.045"),
        borrow_pct_lower=D("0.2"),
        borrow_pct_upper=D("0.8"),
    )

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.038")
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 2
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 2
    assert result.global_upper_bound == D("0.045")
    assert result.optimality_gap == D("0.045") - D("0.038")


def test_active_m36_extreme_root_input_is_supported_and_retained() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["M36"] = "1"
    spec["workbook_inputs"]["M34"] = "1e1000"
    rows = formula.load_input_rows()
    config = _active_config()

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert result.incumbent is None
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.resource_exhaustions == 0
    assert result.inconclusive_verifications == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 2
    assert result.global_upper_bound == D("0.06")


def test_active_m36_root_resource_exhaustion_is_not_infeasibility(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["M36"] = "1"
    rows = formula.load_input_rows()
    config = _active_config()
    interval_arithmetic.twelfth_root_interval.cache_clear()
    interval_arithmetic.monthly_rate_interval.cache_clear()
    monkeypatch.setattr(
        interval_arithmetic,
        "ROOT_PRECISION_DIGITS",
        interval_arithmetic.ROOT_MAX_PRECISION_DIGITS + 1,
    )
    try:
        result = certified.certify_part52_workbook(
            spec,
            rows,
            config,
            initial_candidates=_active_initial_candidates(),
        )
    finally:
        interval_arithmetic.twelfth_root_interval.cache_clear()
        interval_arithmetic.monthly_rate_interval.cache_clear()

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert result.incumbent is None
    assert result.failed_evaluations == 2
    assert result.containment_failures == 0
    assert result.resource_exhaustions == 2
    assert result.inconclusive_verifications == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 2
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert any(
        "root resource or precision exhaustion" in detail
        for detail in result.unresolved_details
    )
    assert all("IntervalPrecisionExhaustionError" in detail for detail in result.unresolved_details)


def test_active_unsupported_b25_is_rejected_without_evaluation() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = "5"
    rows = formula.load_input_rows()
    config = _active_config()

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNSUPPORTED
    assert result.incumbent is None
    assert result.processed_boxes == 0
    assert result.interval_evaluations == 0
    assert result.scalar_evaluations == 0
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert "B25=5" in result.termination_reason


@pytest.mark.parametrize("b25", ("1", "2", "3", "4"))
@pytest.mark.parametrize("m36", ("0", "1"))
def test_default_callbacks_certify_recovered_branches_with_verified_incumbent(
    b25: str,
    m36: str,
) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = b25
    spec["workbook_inputs"]["M36"] = m36
    rows = formula.load_input_rows()
    config = _active_config()

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.active_branch == f"B25={b25}"
    assert result.incumbent is not None
    incumbent = result.incumbent
    observed = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=incumbent.withdrawal_rate,
        borrow_pct=incumbent.borrow_pct,
    )
    assert incumbent.min_net_worth.contains(observed.min_net_worth)
    assert incumbent.terminal_net_worth.contains(observed.final_net_worth)
    assert incumbent.max_ltv is not None
    assert incumbent.max_ltv.contains(observed.max_ltv)
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.global_lower_bound == incumbent.withdrawal_rate
    assert result.global_upper_bound == D("0.06")


@pytest.mark.parametrize("b25", ("1", "2", "3", "4"))
@pytest.mark.parametrize("m36", ("0", "1"))
def test_1929_cohort_branch_search_is_containment_evidence_only(
    b25: str,
    m36: str,
) -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = b25
    spec["workbook_inputs"]["M36"] = m36
    rows = formula.load_input_rows(evidence.FIXTURE_1929_PATH)
    rows_1965 = formula.load_input_rows()
    assert rows[0]["date"] == "1929-08-01"
    assert rows[-1]["date"] == "1959-08-01"
    config = _active_config()

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.active_branch == f"B25={b25}"
    assert result.incumbent is not None
    incumbent = result.incumbent
    observed = formula.evaluate_part52_workbook(
        spec,
        rows,
        withdrawal_rate=incumbent.withdrawal_rate,
        borrow_pct=incumbent.borrow_pct,
    )
    observed_1965 = formula.evaluate_part52_workbook(
        spec,
        rows_1965,
        withdrawal_rate=incumbent.withdrawal_rate,
        borrow_pct=incumbent.borrow_pct,
    )
    assert observed.months[0].date.isoformat() == "1929-08-01"
    assert observed.months[-1].date.isoformat() == "1959-08-01"
    assert observed.min_net_worth != observed_1965.min_net_worth
    assert observed.draw_months > 0
    assert observed.repayment_months > 0
    assert incumbent.monthly_consumption.contains(observed.monthly_consumption)
    assert incumbent.min_net_worth.contains(observed.min_net_worth)
    assert incumbent.terminal_net_worth.contains(observed.final_net_worth)
    assert incumbent.max_ltv is not None
    assert incumbent.max_ltv.contains(observed.max_ltv)
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.global_lower_bound == incumbent.withdrawal_rate
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap is not None
    assert result.optimality_gap > config.tolerance
    assert result.processed_boxes == 1
    assert result.unresolved_boxes == 1


def test_active_zero_crossing_box_pruned_by_one_sided_ltv_lower_bound() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["limits"]["max_ltv"]["value"] = "0.1"
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_lower=D("0.035"),
        withdrawal_rate_upper=D("0.045"),
        borrow_pct_lower=D("0.2"),
        borrow_pct_upper=D("0.8"),
        tolerance=D("0.0001"),
        max_nodes=1,
        max_interval_evaluations=1,
    )

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_INFEASIBLE
    assert result.infeasible_pruned_boxes == 1
    assert result.unresolved_boxes == 0
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.global_upper_bound == D("0.045")


def test_explicit_expanded_wr_domain_is_reported_without_changing_default() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_upper=certified.EXPANDED_WITHDRAWAL_RATE_UPPER,
        tolerance=certified.TIGHT_TOLERANCE,
        max_nodes=1,
        max_interval_evaluations=2,
    )

    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=_active_initial_candidates(),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.038")
    assert result.global_upper_bound == D("0.10")
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.resource_exhaustions == 0
    assert "WR in [0, 0.10]" in result.assumptions[0]
    assert "Borrow% in [0, 1]" in result.assumptions[0]
    assert "0.06" not in result.assumptions[0]
    assert "not a workbook or historical canonical limit" in result.assumptions[0]
    assert certified.DEFAULT_CONFIG.withdrawal_rate_upper == D("0.06")


def test_b25_three_precision_two_scalar_discovery_differs_from_interval_containment() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    infeasible_point = (D("0.04"), D("0.5"))
    feasible_point = (D("0.038"), D("0.4"))

    with localcontext() as context:
        context.prec = 28
        context.rounding = ROUND_HALF_EVEN
        default_infeasible = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=infeasible_point[0],
            borrow_pct=infeasible_point[1],
        )
        default_feasible = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=feasible_point[0],
            borrow_pct=feasible_point[1],
        )
        default_interval = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=DecimalInterval.point(infeasible_point[0]),
            borrow_pct=DecimalInterval.point(infeasible_point[1]),
        )
    with localcontext() as context:
        context.prec = 2
        context.rounding = ROUND_HALF_EVEN
        rounded_infeasible = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=infeasible_point[0],
            borrow_pct=infeasible_point[1],
        )
        rounded_feasible = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=feasible_point[0],
            borrow_pct=feasible_point[1],
        )
        rounded_interval = interval_evaluator.evaluate_part52_workbook_interval(
            spec,
            rows,
            withdrawal_rate=DecimalInterval.point(infeasible_point[0]),
            borrow_pct=DecimalInterval.point(infeasible_point[1]),
        )

    assert default_infeasible.strictly_feasible is False
    assert default_infeasible.max_ltv > D("0.5")
    assert default_feasible.strictly_feasible is True
    assert rounded_infeasible.strictly_feasible is True
    assert rounded_infeasible.max_ltv <= D("0.5")
    assert rounded_feasible.strictly_feasible is True

    assert rounded_interval == default_interval
    assert default_interval.max_ltv is not None
    assert default_interval.max_ltv.lower > D("0.5")


def test_b25_three_precision_two_status_variation_is_scalar_discovery_driven() -> None:
    spec = formula.load_spec()
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_lower=D("0.038"),
        withdrawal_rate_upper=D("0.04"),
        borrow_pct_lower=D("0.4"),
        borrow_pct_upper=D("0.5"),
        tolerance=D("0.0005"),
        max_nodes=64,
        max_interval_evaluations=32,
        max_scalar_evaluations=256,
    )

    with localcontext() as context:
        context.prec = 28
        context.rounding = ROUND_HALF_EVEN
        default_result = certified.certify_part52_workbook(spec, rows, config)
    with localcontext() as context:
        context.prec = 2
        context.rounding = ROUND_HALF_EVEN
        rounded_result = certified.certify_part52_workbook(spec, rows, config)

    assert default_result.active_branch == "B25=3"
    assert rounded_result.active_branch == "B25=3"
    assert default_result.status is certified.CertifiedResultStatus.CERTIFIED_GAP
    assert rounded_result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert default_result.incumbent is not None
    assert rounded_result.incumbent is not None
    assert (
        default_result.incumbent.withdrawal_rate,
        default_result.incumbent.borrow_pct,
    ) == (D("0.039"), D("0.4125"))
    assert (
        rounded_result.incumbent.withdrawal_rate,
        rounded_result.incumbent.borrow_pct,
    ) == (D("0.039"), D("0.41"))
    assert default_result.interval_evaluations == 13
    assert rounded_result.interval_evaluations == 32
    assert default_result.inconclusive_verifications == 0
    assert rounded_result.inconclusive_verifications == 24
    assert default_result.scalar_evaluations == 45
    assert rounded_result.scalar_evaluations == 25
    assert default_result.failed_evaluations == 0
    assert rounded_result.failed_evaluations == 0
    assert default_result.containment_failures == 0
    assert rounded_result.containment_failures == 0
    assert default_result.resource_exhaustions == 0
    assert rounded_result.resource_exhaustions == 0
    assert default_result.optimality_gap is not None
    assert default_result.optimality_gap <= config.tolerance
    assert rounded_result.optimality_gap is not None
    assert rounded_result.optimality_gap > config.tolerance
    assert "verified optimality gap" in default_result.termination_reason
    assert "interval-evaluation budget exhausted" in rounded_result.termination_reason

    for result in (default_result, rounded_result):
        incumbent = result.incumbent
        assert incumbent is not None
        with localcontext() as context:
            context.prec = 220
            context.rounding = ROUND_HALF_EVEN
            reference = formula.evaluate_part52_workbook(
                spec,
                rows,
                withdrawal_rate=incumbent.withdrawal_rate,
                borrow_pct=incumbent.borrow_pct,
            )
        assert reference.strictly_feasible is True
        assert incumbent.monthly_consumption.contains(
            reference.monthly_consumption
        )
        assert incumbent.min_net_worth.contains(reference.min_net_worth)
        assert incumbent.terminal_net_worth.contains(reference.final_net_worth)
        assert incumbent.max_ltv is not None
        assert incumbent.max_ltv.contains(reference.max_ltv)
