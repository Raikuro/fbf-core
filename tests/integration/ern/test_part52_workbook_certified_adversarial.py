"""Adversarial integration tests for the Part 52 Phase D2.3 validation."""

from __future__ import annotations

import copy
from decimal import Decimal

from tests.support.ern import (
    part52_workbook_certified_optimizer as certified,
    part52_workbook_formula as formula,
)

D = Decimal


def test_active_high_borrow_nonmonotonic_growth_box_is_not_pruned() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["limits"]["max_ltv"]["value"] = "1.01"
    rows = formula.load_input_rows()
    for borrow_pct, expected_feasible in (
        (D("0.975"), True),
        (D("0.98"), True),
        (D("0.99"), False),
        (D("1.0"), False),
    ):
        evaluation = formula.evaluate_part52_workbook(
            spec,
            rows,
            withdrawal_rate=D("0.0463"),
            borrow_pct=borrow_pct,
        )
        assert evaluation.strictly_feasible is expected_feasible

    config = certified.Part52CertifiedOptimizerConfig(
        withdrawal_rate_lower=D("0.0462"),
        withdrawal_rate_upper=D("0.0464"),
        borrow_pct_lower=D("0.97"),
        borrow_pct_upper=D("1.0"),
        tolerance=D("0.00001"),
        max_nodes=1,
        max_interval_evaluations=2,
        max_scalar_evaluations=100,
    )
    result = certified.certify_part52_workbook(
        spec,
        rows,
        config,
        initial_candidates=((D("0.0463"), D("0.975")),),
    )

    assert result.status is certified.CertifiedResultStatus.UNRESOLVED
    assert result.incumbent is not None
    assert result.incumbent.withdrawal_rate == D("0.0463")
    assert result.incumbent.borrow_pct == D("0.975")
    assert result.incumbent.min_net_worth.lower >= D("1000")
    assert result.incumbent.terminal_net_worth.lower >= D("250000")
    assert result.incumbent.max_ltv is not None
    assert result.incumbent.max_ltv.upper <= D("1.01")
    assert result.infeasible_pruned_boxes == 0
    assert result.failed_evaluations == 0
    assert result.containment_failures == 0
    assert result.unresolved_boxes == 1
    assert result.interval_evaluations == 2
    assert result.global_lower_bound == D("0.0463")
    assert result.global_upper_bound == D("0.0464")
    assert result.optimality_gap == D("0.0001")
    assert result.optimality_gap > result.tolerance


def test_active_near_zero_ltv_denominator_is_retained_and_subdivided() -> None:
    spec = copy.deepcopy(formula.load_spec())
    spec["workbook_inputs"]["B5"] = "0.000000000000000000000001"
    spec["limits"]["min_net_worth"]["value"] = "0"
    spec["limits"]["terminal_net_worth"]["value"] = "0"
    rows = formula.load_input_rows()
    config = certified.Part52CertifiedOptimizerConfig(
        tolerance=D("0.001"),
        max_nodes=1,
        max_interval_evaluations=1,
        max_scalar_evaluations=1,
    )

    result = certified.certify_part52_workbook(spec, rows, config)

    assert result.status is certified.CertifiedResultStatus.CERTIFIED_UPPER_ONLY
    assert result.incumbent is None
    assert result.processed_boxes == 1
    assert result.interval_evaluations == 1
    assert result.infeasible_pruned_boxes == 0
    assert result.failed_evaluations == 0
    assert result.unresolved_boxes >= 1
    assert result.global_upper_bound == D("0.06")
    assert result.optimality_gap is None
