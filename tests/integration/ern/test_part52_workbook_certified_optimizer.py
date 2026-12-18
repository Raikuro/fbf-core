"""Integration tests for the Part 52 Phase D2.2 certified optimizer."""

from __future__ import annotations

import copy
from decimal import Decimal

from tests.support.ern import (
    part52_workbook_certified_optimizer as certified,
    part52_workbook_formula as formula,
)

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
        max_interval_evaluations=1,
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
    assert result.incumbent.monthly_consumption == point_evaluation.monthly_consumption
    assert result.incumbent.min_net_worth == point_evaluation.min_net_worth
    assert result.incumbent.terminal_net_worth == point_evaluation.final_net_worth
    assert result.incumbent.max_ltv == point_evaluation.max_ltv
    assert result.global_lower_bound == withdrawal_rate
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap == D("0.06") - withdrawal_rate
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.failed_evaluations == 0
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
    assert result.interval_evaluations == 1
    assert result.failed_evaluations == 0
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 2
    assert result.global_upper_bound == D("0.045")
    assert result.optimality_gap == D("0.045") - D("0.038")


def test_active_m36_root_failure_is_retained_not_treated_as_infeasibility() -> None:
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
    assert result.failed_evaluations == 1
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.infeasible_pruned_boxes == 0
    assert result.unresolved_boxes == 1
    assert result.global_upper_bound == D("0.06")
    assert result.unresolved_details
    assert "RuntimeError" in result.unresolved_details[0]


def test_active_unsupported_b25_is_rejected_without_evaluation() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B25"] = "2"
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
    assert "B25=2" in result.termination_reason
